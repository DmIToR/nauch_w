#!/usr/bin/env python3
"""Fetch additional indicators from statbase.ru and append to statbase_data.csv"""
import csv
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

BASE_URL = "https://statbase.ru"
API_BASE = "https://topic.ws/include/confcountrynew"
CSV_PATH = Path("statbase_data.csv")
MAX_WORKERS = 16

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0"})

ADDITIONAL = [
    # ИЦИ
    ("indexes-and-ratings", "global-cybersecurity-index", "ИЦИ"),
    ("society", "access-to-electricity", "ИЦИ"),
    # ИИИ
    ("indexes-and-ratings", "global-innovation-index", "ИИИ"),
    ("science-and-education", "patent-applications", "ИИИ"),
    ("science-and-education", "research-and-development-expenditure", "ИИИ"),
    ("science-and-education", "researchers-per-million-inhabitants", "ИИИ"),
    # ИЦЭ
    ("indexes-and-ratings", "e-government-development-index", "ИЦЭ"),
    ("finance", "credit-card-ownership", "ИЦЭ"),
    ("finance", "debit-card-ownership", "ИЦЭ"),
    ("finance", "saved-at-financial-institution", "ИЦЭ"),
]


def get_meta(category, slug):
    html = sess.get(f"{BASE_URL}/datasets/{category}/{slug}/", timeout=30).text
    ind_id = None
    for pat in [r'data-item="(\d+)"', r'window\.AI_PAGE\s*=\s*\{[^}]*elementId\s*:\s*(\d+)', r'data-selind="(\d+)"']:
        m = re.search(pat, html)
        if m:
            ind_id = m.group(1)
            break
    name = slug.replace("-", " ").title()
    m = re.search(r'<title>([^<|]+)', html)
    if m:
        name = m.group(1).strip().split(".")[0].strip()
    unit = ""
    m = re.search(r'var\s+exportData\s*=\s*(\[.*?\]);', html, re.DOTALL)
    if m:
        raw = re.sub(r',(\s*[}\]])', r'\1', m.group(1))
        raw = re.sub(r'([{,])\s*([a-zA-Z_]+)\s*:', r'\1"\2":', raw)
        try:
            export_data = json.loads(raw)
            if export_data:
                unit = export_data[0].get("unit", "")
        except Exception:
            pass
    if not unit:
        m = re.search(r'<div[^>]*class="[^"]*col_cell_c[^"]*"[^>]*>(.*?)</div>', html)
        if m:
            unit = re.sub(r"<[^>]+>", "", m.group(1)).strip()
    return {"id": ind_id, "name": name, "unit": unit}


def get_countries(ind_id):
    url = f"{API_BASE}/get_countries_by_indicator.php?indicator={ind_id}&lang=ru"
    r = sess.get(url, timeout=30)
    try:
        data = r.json()
    except Exception:
        return []
    return [
        {"bitrix_id": str(item["bitrixID"]), "code": item.get("code", ""), "name": item.get("name", "")}
        for item in data if item.get("bitrixID")
    ]


def get_series(ind_id, country_id):
    url = f"{API_BASE}/get_ax_graph_country.php?indicator={ind_id}&country={country_id}"
    r = sess.get(url, timeout=30)
    try:
        data = r.json()
    except Exception:
        return []
    return [
        {"year": str(item.get("year", "")), "value": item.get("value")}
        for item in data if item.get("year") is not None
    ]


def fetch_country_data(args):
    ind_id, c = args
    series = get_series(ind_id, c["bitrix_id"])
    return c, series


def main():
    all_rows = []
    for category, slug, group in ADDITIONAL:
        print(f"Fetching {category}/{slug} (group {group})...")
        meta = get_meta(category, slug)
        if not meta["id"]:
            print(f"  SKIP: no indicator ID")
            continue
        countries = get_countries(meta["id"])
        print(f"  ID={meta['id']}, countries={len(countries)}, name={meta['name']}, unit={meta['unit']}")
        if not countries:
            continue

        tasks = [(meta["id"], c) for c in countries]
        results = []
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            for result in ex.map(fetch_country_data, tasks):
                results.append(result)

        for c, series in results:
            for p in series:
                all_rows.append({
                    "category": category,
                    "indicator_slug": slug,
                    "indicator_name": meta["name"],
                    "indicator_id": meta["id"],
                    "unit": meta["unit"],
                    "country_code": c["code"],
                    "country_name": c["name"],
                    "year": p["year"],
                    "value": p["value"],
                })
        print(f"  Collected {sum(len(s) for _, s in results)} data points")
        time.sleep(0.5)

    # Append to existing CSV
    fieldnames = [
        "category", "indicator_slug", "indicator_name", "indicator_id",
        "unit", "country_code", "country_name", "year", "value",
    ]
    write_header = not CSV_PATH.exists() or CSV_PATH.stat().st_size == 0
    with open(CSV_PATH, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerows(all_rows)
    print(f"\nAppended {len(all_rows)} rows to {CSV_PATH}")


if __name__ == "__main__":
    main()
