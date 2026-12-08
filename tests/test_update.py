import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.update import (  # noqa: E402
    build_csv_rows,
    parse_category_deal,
    render_csv,
    render_markdown_section,
    replace_marker_section,
)


SAMPLE_PAYLOAD = {
    "generated_at": 1796647944,
    "total_priced": 345,
    "countries": {
        "ae": {
            "currency": "AED",
            "n_priced": 200,
            "categories": {
                "condo::rent": {"median": 15000, "avg": 17200, "n": 120},
                "villa::sale": {"median": 8000000, "avg": 9100000, "n": 80},
            },
        },
        "ru": {
            "currency": "RUB",
            "n_priced": 145,
            "categories": {
                "job::job": {"median": 5500, "avg": 33531, "n": 100},
                "single:sale": {"median": 1500, "avg": 1600, "n": 45},
            },
        },
    },
}


class UpdateTests(unittest.TestCase):
    def test_parse_category_deal_variants(self) -> None:
        self.assertEqual(parse_category_deal("condo::rent"), ("condo", "rent"))
        self.assertEqual(parse_category_deal("job::job"), ("job", "job"))
        self.assertEqual(parse_category_deal("single:sale"), ("single", "sale"))
        self.assertEqual(parse_category_deal("misc"), ("misc", ""))

    def test_csv_rows_have_no_trailing_colon(self) -> None:
        rows = build_csv_rows(SAMPLE_PAYLOAD)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["country"], "ae")
        self.assertEqual(rows[0]["category"], "condo")
        self.assertEqual(rows[0]["deal_type"], "rent")

        ru_job = next(r for r in rows if r["category_deal"] == "job::job")
        self.assertEqual(ru_job["category"], "job")
        self.assertEqual(ru_job["deal_type"], "job")

        csv_text = render_csv(rows)
        self.assertNotIn(",job:,job,", csv_text)
        self.assertIn(",job::job,job,job,", csv_text)

    def test_readme_marker_replacement(self) -> None:
        template = "Header\n<!-- prices:start -->\nstale\n<!-- prices:end -->\nFooter\n"
        section = render_markdown_section(SAMPLE_PAYLOAD, "2026-12-07")
        updated = replace_marker_section(template, section)
        self.assertIn("**Updated 2026-12-07** · **345 priced listings** · **2 countries** · **4 categories**", updated)
        self.assertIn("🇦🇪 UAE / Dubai", updated)
        self.assertIn("15,000 AED", updated)
        self.assertNotIn("stale", updated)


if __name__ == "__main__":
    unittest.main()
