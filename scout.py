"""Read-only, local job discovery. Python 3.10+ and the standard library."""

import argparse
import csv
import hashlib
import html
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
MARKETS = json.loads((ROOT / "destinations.json").read_text(encoding="utf-8"))
BOARDS = ["straitsx", "adyen", "wolt", "flowtraders", "imc", "airbnb"]
PATTERNS = {
    "Banking": r"\b(?:banking|treasury|payments?|settlements?|reconciliation|ky[cb]|aml|cdd|onboarding|credit risk|fraud|cash management|financial crime|disputes?)\b",
    "Finance": r"\b(?:accounting|accountants?|accounts payable|accounts receivable|bookkeep\w*|financ\w*|controllers?|internal controls?|product control|payroll|audit\w*)\b",
    "Support": r"\b(?:customer (?:support|service|care)|client services?|service desk|technical support|back office|it support|operations (?:associate|specialist|analyst))\b",
    "Design": r"\b(?:graphic design\w*|web design\w*|front[ -]?end|visual design\w*)\b",
    "General": r"\b(?:warehouse|picker|packer|hotel|cleaner|housekeep\w*|kitchen assistant|cashier|room attendant|production worker|receptionist|stock clerk)\b",
}
BLOCK = (
    r"\b(?:no (?:work )?(?:visa )?sponsorship|without (?:the need for )?(?:visa )?sponsorship|"
    r"(?:cannot|unable to|do not|will not|does not|don't|can't|won't|not able to).{0,55}sponsor(?:ship)?|"
    r"no (?:work )?visa (?:support|provided)|sponsorship (?:is )?(?:unavailable|not (?:available|provided|offered))|"
    r"(?:must|need to) (?:already )?(?:have|hold|be legally authorized).{0,35}(?:work permit|right to work|to work)|"
    r"(?:citizens|permanent residents|local candidates) only)\b"
)
SIGNAL = (
    r"\b(?:we (?:can |will )?sponsor (?:your |work )?visas?|"
    r"(?:provide|offer|include|provides|offers|includes|provide you with).{0,65}(?:visa sponsorship|work permit support)|"
    r"(?:visa sponsorship|work permit support) (?:is |may be )?(?:available|offered|provided|where necessary))\b"
)
LANGUAGE = r"(?:fluent|native|professional|proficien\w*|mandatory|required).{0,30}\b(?:finnish|swedish|dutch|french|german|polish|spanish|mandarin|portuguese|czech|norwegian|danish)\b"
FIELDS = [
    "destination",
    "company",
    "title",
    "location",
    "category",
    "visa",
    "source",
    "updated",
    "new",
    "url",
]


def plain(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", html.unescape(str(value)))).split())


def clean_url(value):
    p = urlsplit(value)
    if p.scheme != "https" or not p.hostname or p.username or p.password:
        raise ValueError("Non-public or malformed job URL")
    keep = [(k, v) for k, v in parse_qsl(p.query) if not k.startswith("utm_") and k != "gh_src"]
    return urlunsplit(("https", p.netloc.lower(), p.path, urlencode(keep), ""))


def markets(location):
    location = re.sub(r"\bNorthern Ireland\b", "", location, flags=re.I)
    for country, cities in MARKETS.items():
        if any(
            re.search(r"\b" + re.escape(place) + r"\b", location, re.I)
            for place in [country] + cities
        ):
            yield country


def classify(job):
    title = plain(job.get("title", ""))
    body = plain((job.get("description") or "") + " " + title).lower().replace("’", "'")
    if not title or job.get("status", "open") in ("closed", "expired", "filled"):
        return
    if re.search(
        r"\b(?:software engineer|staff engineer|product manager|people operations|hr operations|restaurant onboarding)\b",
        title,
        re.I,
    ):
        return
    if re.search(
        r"\b(?:german|swedish|finnish|dutch|french|spanish|mandarin)[ -]speaking\b", title, re.I
    ):
        return
    if re.search(
        r"(?:must (?:speak|be fluent in)|full professional or native) (?:swedish|finnish|german|french|dutch|mandarin)\b",
        body,
    ):
        return
    if re.search(BLOCK, body) or re.search(
        r"\b(?:internship|intern|vice president|head of|director)\b", title, re.I
    ):
        return
    if re.search(
        r"applications (?:are )?closed|no longer accepting applications|position has been filled",
        body,
    ):
        return
    category = next((name for name, rx in PATTERNS.items() if re.search(rx, title, re.I)), None)
    if not category:
        return
    link = clean_url(job.get("apply_url") or job.get("url", ""))
    signal = "Check wording" if re.search(SIGNAL, body) else "Unknown"
    if re.search(LANGUAGE, re.sub(r"[^.]*?(?:is an added advantage|is a plus)[^.]*", "", body)):
        signal += " / check language"
    for country in markets(job.get("location") or ""):
        yield dict(
            destination=country,
            company=plain(job.get("company", "")),
            title=title,
            location=plain(job.get("location", "")),
            category=category,
            visa=signal,
            source=job.get("source", "Import"),
            updated=str(job.get("updated_at") or job.get("posted_at") or "")[:10],
            url=link,
        )


def fetch(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"User-Agent": "JobScout-CLI/1.0", "Accept": "application/json"}
    if data:
        headers.update(
            {
                "Content-Type": "application/json",
                "Authorization": "Bearer " + os.environ["FIRECRAWL_API_KEY"],
            }
        )
    with urlopen(Request(url, data=data, headers=headers), timeout=30) as response:
        return json.load(response)


def board(token):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", token):
        raise ValueError("Invalid Greenhouse board name")
    jobs = fetch(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")["jobs"]
    return [
        dict(
            company=j.get("company_name") or token,
            title=j["title"],
            location=j["location"]["name"],
            description=j.get("content", ""),
            updated_at=j.get("updated_at"),
            url=j["absolute_url"],
            source="Greenhouse",
        )
        for j in jobs
    ]


def firecrawl(destination):
    response = fetch(
        "https://api.firecrawl.dev/v2/search",
        {
            "query": f'"{destination}" ("visa sponsorship" OR "work permit support") ("payments" OR "accountant" OR "warehouse" OR "housekeeping") (site:job-boards.greenhouse.io OR site:jobs.ashbyhq.com OR site:jobs.lever.co)',
            "limit": 5,
        },
    )
    if response.get("success") is False:
        raise ValueError("Search rejected")
    data = response["data"]
    results = data["web"] if isinstance(data, dict) else data
    # The search market is a hint, not an employer-verified job location.
    return [
        dict(
            title=j["title"],
            company="Verify employer",
            description=j.get("description", ""),
            location=destination + " (query only)",
            url=j["url"],
            source="Firecrawl · unverified",
        )
        for j in results
    ]


def shortlist(jobs, seen):
    rows = {}
    for job in jobs:
        try:
            for row in classify(job):
                key = hashlib.sha256((row["url"] + "|" + row["destination"]).encode()).hexdigest()
                row["new"] = "No" if key in seen else "Yes"
                rows.setdefault(key, row)
        except (ValueError, TypeError, AttributeError) as err:
            print("Skipped invalid listing:", type(err).__name__, file=sys.stderr)
    ordered = sorted(
        rows.values(),
        key=lambda r: (
            min(3, list(MARKETS).index(r["destination"])),
            r["new"] != "Yes",
            r["visa"].startswith("Unknown"),
            list(PATTERNS).index(r["category"]),
            r["company"],
        ),
    )
    return ordered, set(rows)


def safe_cell(value):
    s = str(value)
    return (
        "'" + s
        if s.lstrip().startswith(("=", "+", "-", "@")) or s.startswith(("\t", "\r", "\n"))
        else s
    )


def write_report(folder, rows, errors):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "jobs.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        writer.writerows([safe_cell(r[k]) for k in FIELDS] for r in rows)
    cards = []
    for row in rows:
        r = {k: html.escape(v, quote=True) for k, v in row.items()}
        cards.append(
            (
                "<article><small>{destination} · {category} · New: {new}</small>"
                '<h2><a href="{url}" rel="noreferrer">{title}</a></h2>'
                "<b>{company}</b> · {location}<p>Visa: {visa}</p>"
                "<small>{source} {updated}</small></article>"
            ).format(**r)
        )
    doc = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobScout | Daily review</title><style>body{background:#f3f6f7;color:#152e43;font:16px/1.55 system-ui;max-width:980px;margin:auto;padding:20px}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:16px}
article{background:white;border:1px solid #d5e0e6;border-radius:12px;padding:20px;overflow-wrap:anywhere}h2{font-size:19px;margin:9px 0}
a,small{color:#056961}aside{color:#a53622}</style><body>"""
    doc += f"<h1>JobScout · {date.today()}</h1><p>{len(rows)} leads by location. Verify the posting, language and visa terms. Wording flags are not confirmations.</p>"
    doc += (
        "<aside>"
        + html.escape(" · ".join(errors))
        + "</aside><main>"
        + "".join(cards)
        + "</main></body></html>"
    )
    (folder / "index.html").write_text(doc, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boards", nargs="+", default=BOARDS)
    parser.add_argument(
        "--input",
        type=Path,
        help="Local JSON array or Firecrawl jobs_search export; disables board requests",
    )
    parser.add_argument(
        "--firecrawl", choices=MARKETS, help="One optional API search. May consume credits."
    )
    parser.add_argument("--out", type=Path, default=ROOT / "out")
    args = parser.parse_args()
    errors, jobs, success = [], [], 0
    if args.firecrawl and not os.getenv("FIRECRAWL_API_KEY"):
        parser.error("Set FIRECRAWL_API_KEY before requesting an optional search")
    if args.input:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        jobs = data["results"] if isinstance(data, dict) else data
        if not isinstance(jobs, list):
            parser.error("Expected an array of job objects")
        success = 1
    else:
        with ThreadPoolExecutor(max_workers=4) as pool:
            tasks = {token: pool.submit(board, token) for token in dict.fromkeys(args.boards)}
            for token, task in tasks.items():
                try:
                    jobs.extend(task.result())
                    success += 1
                except (OSError, ValueError, KeyError, TypeError) as e:
                    errors.append(f"{token} unavailable ({type(e).__name__})")
    if args.firecrawl:
        try:
            jobs.extend(firecrawl(args.firecrawl))
            success += 1
        except (OSError, ValueError, KeyError, TypeError) as e:
            errors.append(f"Firecrawl unavailable ({type(e).__name__})")
    for error in errors:
        print(error, file=sys.stderr)
    if not success:
        sys.exit("No source was available. Previous report preserved.")
    state = args.out / "seen.json"
    seen = set(json.loads(state.read_text(encoding="utf-8"))) if state.exists() else set()
    rows, keys = shortlist(jobs, seen)
    write_report(args.out, rows, errors)
    temp = state.with_suffix(".tmp")
    temp.write_text(json.dumps(sorted(seen | keys)), encoding="utf-8")
    temp.replace(state)
    print(
        f"{len(jobs)} source rows, {len(rows)} leads, {len(keys-seen)} new. {args.out/'index.html'}"
    )
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
