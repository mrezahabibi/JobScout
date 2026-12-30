# JobScout

A read-only Python CLI for reviewing international job postings. Run it locally with Python 3.10+ and the standard library. No database or API key is needed for the default run.

## Quick start

Extract the archive before running. On Windows, double-click **run.cmd** or use PowerShell:

    py -3 scout.py
    py -3 -m unittest -v

On Linux or macOS:

    python3 scout.py
    python3 -m unittest -v

The default run reads six public [Greenhouse job boards](https://developers.greenhouse.io/job-board.html) concurrently. It checks title keywords and locations against the 24 markets in **destinations.json**. It ranks Singapore, Finland and the Netherlands first. You can edit the location aliases or pass a different set of board tokens.

    python scout.py --boards adyen wolt --out out/review

Open **out/index.html** to review links, or **out/jobs.csv** in a spreadsheet. Each row represents one posting and market. Newness uses a local SHA-256 digest of the normalized job URL and market in **out/seen.json**. Delete that file to reset history. A partial fetch returns exit code 2 with a warning. A total failure preserves the previous report. Check the report date before relying on it.

## Optional sources

    python scout.py --input private/jobs.json --out out/offline

The offline importer accepts an array or a Firecrawl jobs_search export with a results array. Each object needs title, location (text) and an HTTPS url or apply_url. Optional fields include company, source, posted_at, description and status.

    python scout.py --firecrawl Singapore

This adds one [Firecrawl Search](https://docs.firecrawl.dev/features/search) request for the named market. It requires FIRECRAWL_API_KEY in the process environment and may spend API credits. Search results use the query location as a hint and are always unverified. Keep keys outside source files.

## Review and privacy

Filtering is heuristic. The tool screens for common restrictions in English and flags potential sponsorship wording. A form asking about a visa, a card brand or relocation benefits alone do not establish sponsorship. Check the employer page for availability, location, language, pay, deadlines and immigration requirements. Some postings may appear under several locations. A market filter does not guarantee local coverage.

There is no sign-in, application submission or background scheduler in this script. Run it when needed or use a local scheduler. Keep reports, exports, credentials and personal documents outside version control.
