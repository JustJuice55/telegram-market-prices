#!/usr/bin/env python3
"""Fetch live TGDen market price stats and update CSV/JSON snapshots + README."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

FEED_URL = "https://tgden.com/market-prices.json"
SOURCE_URL = "https://tgden.com/en/market/prices"
UTM_QS = "utm_source=github&utm_medium=referral&utm_campaign=market-prices"

COUNTRY_ORDER = ["ae", "th", "vn", "tr", "us", "ru"]
COUNTRY_META: dict[str, tuple[str, str]] = {
    "ae": ("🇦🇪", "UAE / Dubai"),
    "th": ("🇹🇭", "Thailand"),
    "vn": ("🇻🇳", "Vietnam"),
    "tr": ("🇹🇷", "Turkey"),
    "us": ("🇺🇸", "USA"),
    "ru": ("🇷🇺", "Russia"),
}

CSV_FIELDS = [
    "country",
    "currency",
    "category_deal",
    "category",
    "deal_type",
    "median",
    "avg",
    "count",
    "generated_at",
    "source",
]


def parse_category_deal(key: str) -> tuple[str, str]:
    """Split a category::deal key cleanly without trailing/leading colons."""
    if "::" in key:
        raw_cat, raw_deal = key.split("::", 1)
    elif ":" in key:
        raw_cat, raw_deal = key.split(":", 1)
    else:
        raw_cat, raw_deal = key, ""
    return raw_cat.rstrip(":"), raw_deal.lstrip(":")


def _country_sort_key(cc: str) -> tuple[int, str]:
    cc_low = cc.lower()
    if cc_low in COUNTRY_ORDER:
        return (COUNTRY_ORDER.index(cc_low), cc_low)
    return (len(COUNTRY_ORDER), cc_low)


def _format_num(value: Any) -> str:
    if value is None:
        return "0"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"{int(round(float(value))):,}"


def _generated_iso(payload: dict[str, Any]) -> str:
    ts = payload.get("generated_at")
    if not ts:
        return ""
    return dt.datetime.fromtimestamp(float(ts), tz=dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _snapshot_date(payload: dict[str, Any]) -> str:
    ts = payload.get("generated_at")
    if ts:
        return dt.datetime.fromtimestamp(float(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d")
    return dt.datetime.now(tz=dt.timezone.utc).strftime("%Y-%m-%d")


def build_csv_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Build normalized rows sorted by curated country order then descending count."""
    gen_iso = _generated_iso(payload)
    countries: dict[str, Any] = payload.get("countries") or {}
    rows: list[dict[str, Any]] = []

    for cc in sorted(countries.keys(), key=_country_sort_key):
        block = countries[cc] or {}
        currency = block.get("currency") or ""
        categories: dict[str, Any] = block.get("categories") or {}
        sorted_cats = sorted(
            categories.items(),
            key=lambda kv: (-int((kv[1] or {}).get("n") or 0), kv[0]),
        )
        for key, stats in sorted_cats:
            stats = stats or {}
            category, deal_type = parse_category_deal(key)
            rows.append(
                {
                    "country": cc,
                    "currency": currency,
                    "category_deal": key,
                    "category": category,
                    "deal_type": deal_type,
                    "median": stats.get("median") or 0,
                    "avg": stats.get("avg") or 0,
                    "count": int(stats.get("n") or 0),
                    "generated_at": gen_iso,
                    "source": SOURCE_URL,
                }
            )
    return rows


def render_csv(rows: list[dict[str, Any]]) -> str:
    """Serialize normalized price rows to CSV string."""
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def _top_highlight(block: dict[str, Any]) -> str:
    currency = block.get("currency") or ""
    cats: dict[str, Any] = block.get("categories") or {}
    preferred = [
        (k, v)
        for k, v in cats.items()
        if parse_category_deal(k)[1] in ("rent", "sale")
    ]
    pool = preferred or list(cats.items())
    if not pool:
        return "—"
    top_key, top_stats = max(pool, key=lambda kv: int((kv[1] or {}).get("n") or 0))
    cat, deal = parse_category_deal(top_key)
    med = _format_num((top_stats or {}).get("median") or 0)
    label = f"{cat} ({deal})" if deal else cat
    return f"{label}: {med} {currency}".strip()


def render_markdown_section(payload: dict[str, Any], updated_date: str | None = None) -> str:
    """Render the auto-updated markdown block between README markers."""
    date_str = updated_date or _snapshot_date(payload)
    countries: dict[str, Any] = payload.get("countries") or {}
    total_priced = int(payload.get("total_priced") or 0)
    total_cats = sum(len((b or {}).get("categories") or {}) for b in countries.values())

    parts: list[str] = [
        f"**Updated {date_str}** · **{_format_num(total_priced)} priced listings** · "
        f"**{len(countries)} countries** · **{_format_num(total_cats)} categories**",
        "",
        "### Overview by country",
        "",
        "| Country | Currency | Priced listings | Top rental / sale median | Live explorer |",
        "|---|---|---:|---|---|",
    ]

    ordered_cc = sorted(countries.keys(), key=_country_sort_key)
    for cc in ordered_cc:
        block = countries[cc] or {}
        flag, cname = COUNTRY_META.get(cc.lower(), ("🌍", cc.upper()))
        currency = block.get("currency") or ""
        n_priced = int(block.get("n_priced") or 0)
        highlight = _top_highlight(block)
        link = f"https://tgden.com/en/market/prices?country={cc.lower()}&{UTM_QS}"
        parts.append(
            f"| {flag} {cname} | `{currency}` | {_format_num(n_priced)} | {highlight} | [tgden.com]({link}) |"
        )

    parts.append("")
    for cc in ordered_cc:
        block = countries[cc] or {}
        flag, cname = COUNTRY_META.get(cc.lower(), ("🌍", cc.upper()))
        currency = block.get("currency") or ""
        n_priced = int(block.get("n_priced") or 0)
        cats: dict[str, Any] = block.get("categories") or {}
        top_cats = sorted(
            cats.items(),
            key=lambda kv: (-int((kv[1] or {}).get("n") or 0), kv[0]),
        )[:15]
        parts.append(
            f"<details><summary><b>{flag} {cname} ({currency})</b> — {_format_num(n_priced)} priced listings</summary>"
        )
        parts.append("")
        parts.append("| Category | Deal type | Median | Average | Listings |")
        parts.append("|---|---|---:|---:|---:|")
        for key, stats in top_cats:
            stats = stats or {}
            cat, deal = parse_category_deal(key)
            med = f"{_format_num(stats.get('median') or 0)} {currency}".strip()
            avg = f"{_format_num(stats.get('avg') or 0)} {currency}".strip()
            cnt = _format_num(stats.get("n") or 0)
            parts.append(f"| {cat} | {deal or '—'} | {med} | {avg} | {cnt} |")
        parts.append("")
        parts.append("</details>")
        parts.append("")

    return "\n".join(parts).strip()


def replace_marker_section(readme_text: str, replacement: str) -> str:
    """Replace content between <!-- prices:start --> and <!-- prices:end -->."""
    pattern = re.compile(r"<!-- prices:start -->.*?<!-- prices:end -->", re.DOTALL)
    if not pattern.search(readme_text):
        raise ValueError("Missing <!-- prices:start --> / <!-- prices:end --> markers in README.md")
    block = f"<!-- prices:start -->\n{replacement}\n<!-- prices:end -->"
    return pattern.sub(lambda _m: block, readme_text, count=1)


def fetch_feed(url: str = FEED_URL) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "telegram-market-prices/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_update(root: Path, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = payload if payload is not None else fetch_feed()
    rows = build_csv_rows(data)
    csv_text = render_csv(rows)
    snap_date = _snapshot_date(data)

    data_dir = root / "data"
    hist_dir = data_dir / "history"
    hist_dir.mkdir(parents=True, exist_ok=True)

    (data_dir / "latest.json").write_text(
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (data_dir / "latest.csv").write_text(csv_text, encoding="utf-8")
    (hist_dir / f"{snap_date}.csv").write_text(csv_text, encoding="utf-8")

    readme_path = root / "README.md"
    readme_text = readme_path.read_text(encoding="utf-8")
    updated_md = replace_marker_section(readme_text, render_markdown_section(data, snap_date))
    readme_path.write_text(updated_md, encoding="utf-8")
    return {"date": snap_date, "rows": len(rows), "total_priced": data.get("total_priced", 0)}


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    result = run_update(root)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
