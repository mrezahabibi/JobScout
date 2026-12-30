import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import scout


def job(**extra):
    return dict(
        {
            "company": "Example",
            "title": "Payments Associate",
            "location": "Singapore",
            "description": "Working with Visa and Mastercard",
            "url": "https://example.org/jobs/1",
        },
        **extra
    )


class TestScout(unittest.TestCase):
    def test_locations(self):
        self.assertEqual(len(scout.MARKETS), 24)
        self.assertEqual(
            list(scout.markets("Dublin / Cardiff / Prague")), ["Ireland", "Wales", "Czechia"]
        )
        self.assertFalse(list(scout.markets("Belfast, Northern Ireland")))

    def test_negative_overrides_signal(self):
        for text in [
            "No visa sponsorship",
            "We cannot provide visa sponsorship",
            "Must have the right to work",
            "Visa sponsorship is not available",
            "You must speak Swedish",
            "Position has been filled",
        ]:
            self.assertFalse(
                list(scout.classify(job(description=text + "; we provide visa sponsorship")))
            )

    def test_signal_is_not_a_guarantee(self):
        for text in ["Visa card", "Do you require visa sponsorship?", "We offer relocation."]:
            self.assertEqual(next(scout.classify(job(description=text)))["visa"], "Unknown")
        self.assertEqual(
            next(scout.classify(job(description="We offer visa sponsorship.")))["visa"],
            "Check wording",
        )

    def test_source_data(self):
        with patch(
            "scout.fetch",
            return_value={
                "jobs": [
                    {
                        "title": "Treasury",
                        "location": {"name": "Helsinki"},
                        "absolute_url": "https://example.org/2",
                        "content": "&lt;p&gt;Banking&lt;/p&gt;",
                    }
                ]
            },
        ):
            self.assertEqual(next(scout.classify(scout.board("demo")[0]))["destination"], "Finland")
        with patch("scout.fetch", return_value={"data": {"web": [job()]}}):
            self.assertIn("unverified", scout.firecrawl("Finland")[0]["source"])

    def test_dedup(self):
        rows, seen = scout.shortlist([job(), job(url=job()["url"] + "?utm_source=x")], set())
        self.assertEqual(len(rows), 1)
        self.assertEqual(scout.shortlist([job()], seen)[0][0]["new"], "No")

    def test_safe_report(self):
        self.assertRaises(ValueError, scout.clean_url, "javascript:void(0)")
        rows, _ = scout.shortlist([job(company="=1+1", title="Payments & Risk")], set())
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            scout.write_report(folder, rows, [])
            self.assertIn(
                "Payments &amp; Risk", (folder / "index.html").read_text(encoding="utf-8")
            )
            self.assertIn("'=1+1", (folder / "jobs.csv").read_text(encoding="utf-8-sig"))

    def test_offline_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            sample = folder / "sample.json"
            sample.write_text(json.dumps({"results": [job(), job(status="closed")]}))
            with patch("sys.argv", ["scout", "--input", str(sample), "--out", tmp]), patch(
                "scout.fetch"
            ) as request:
                self.assertEqual(scout.main(), 0)
                request.assert_not_called()
            self.assertEqual(len(json.loads((folder / "seen.json").read_text())), 1)


if __name__ == "__main__":
    unittest.main()
