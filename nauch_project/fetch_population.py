#!/usr/bin/env python3
"""Загрузка данных о населении для пересчёта абсолютных показателей"""
import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

BASE_URL = "https://statbase.ru"
API_BASE = "https://topic.ws/include/confcountrynew"
CSV_PATH = Path("population.csv")
MAX_WORKERS = 16

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0"})


def get_meta(category, slug):
    html = sess.get(f"{BASE_URL}/datasets/{category}/{slug}/", timeout=30).text
    ind_id = None
    for pat in [r'data-item="(\d+)"', r'window\.AI_PAGE\s*=\s*\{[^}]*elementId\s*:\s*(\d+)', r'data-selind="(\d+)"']:
        m = re.search(pat, html)
        if m:
            ind_id = m.group(1)
            break
    return {"id": ind_id}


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
    meta = get_meta("demographics", "population")
    if not meta["id"]:
        print("Не удалось получить ID показателя населения")
        return
    countries = get_countries(meta["id"])
    print(f"ID={meta['id']}, countries={len(countries)}")

    tasks = [(meta["id"], c) for c in countries]
    all_rows = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        for c, series in ex.map(fetch_country_data, tasks):
            for p in series:
                all_rows.append({
                    "country_code": c["code"],
                    "country_name": c["name"],
                    "year": p["year"],
                    "value": p["value"],
                })

    fieldnames = ["country_code", "country_name", "year", "value"]
    with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"Saved {len(all_rows)} rows to {CSV_PATH}")


if __name__ == "__main__":
    main()
