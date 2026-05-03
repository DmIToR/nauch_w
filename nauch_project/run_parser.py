#!/usr/bin/env python3
"""Ускоренный многопоточный сбор данных только для internet-and-technology"""
import csv
import json
import re
import threading
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import requests

API_BASE = "https://topic.ws/include/confcountrynew"
CATEGORY = "internet-and-technology"
BASE_URL = "https://statbase.ru"
OUTPUT = Path("statbase_data.csv")
MAX_WORKERS = 16

_main_sess = requests.Session()
_main_sess.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
})
_thread_local = threading.local()


def get_thread_session():
    if not hasattr(_thread_local, "sess"):
        _thread_local.sess = requests.Session()
        _thread_local.sess.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        })
    return _thread_local.sess


def fetch(url, timeout=15):
    sess = get_thread_session()
    try:
        r = sess.get(url, timeout=timeout)
        r.raise_for_status()
        return r
    except Exception:
        return None


def get_indicators():
    html = _main_sess.get(f"{BASE_URL}/datasets/{CATEGORY}/", timeout=30).text
    slugs = re.findall(rf'href="/datasets/{CATEGORY}/([^/]+)/"', html)
    return sorted(set(s for s in slugs if s != CATEGORY))


def get_meta(slug):
    html = _main_sess.get(f"{BASE_URL}/datasets/{CATEGORY}/{slug}/", timeout=30).text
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
    return {"id": ind_id, "name": name, "unit": unit, "html": html}


def parse_worldwide_series(html):
    m = re.search(r'var\s+data\s*=\s*\[([^\]]*)\];', html)
    if not m:
        return []
    raw = m.group(1)
    raw = re.sub(r',(\s*[}\]])', r'\1', raw)
    raw = re.sub(r',\s*$', '', raw)
    raw = re.sub(r'([{,])\s*([a-zA-Z_]+)\s*:', r'\1"\2":', raw)
    try:
        data = json.loads("[" + raw + "]")
    except Exception:
        return []
    return [{"year": str(item.get("year", "")), "value": item.get("value")}
            for item in data if item.get("year") is not None]


def parse_export_data(html):
    """Парсим exportData -> список {year, country, value, unit}"""
    m = re.search(r'var\s+exportData\s*=\s*(\[.*?\]);', html, re.DOTALL)
    if not m:
        return []
    raw = re.sub(r',(\s*[}\]])', r'\1', m.group(1))
    raw = re.sub(r'([{,])\s*([a-zA-Z_]+)\s*:', r'\1"\2":', raw)
    try:
        data = json.loads(raw)
    except Exception:
        return []
    return [
        {"year": str(item.get("year", "")), "country": item.get("country", ""), "value": item.get("value"), "unit": item.get("unit", "")}
        for item in data if item.get("year") is not None and item.get("country")
    ]


def parse_all_data(html):
    """Парсим allData (race chart) -> dict {year: {country: value}}"""
    m = re.search(r'var\s+allData\s*=\s*({.*?});', html, re.DOTALL)
    if not m:
        return {}
    raw = re.sub(r',(\s*[}\]])', r'\1', m.group(1))
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    return {
        str(year): {str(k): v for k, v in countries.items()}
        for year, countries in data.items()
    }


def get_countries(ind_id):
    url = f"{API_BASE}/get_countries_by_indicator.php?indicator={ind_id}&lang=ru"
    r = _main_sess.get(url, timeout=30)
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
    r = fetch(url)
    if not r:
        return []
    try:
        data = r.json()
    except Exception:
        return []
    return [{"year": str(item.get("year", "")), "value": item.get("value")}
            for item in data if item.get("year") is not None]


def fetch_country_data(args):
    ind_id, c = args
    series = get_series(ind_id, c["bitrix_id"])
    return c, series


def main():
    slugs = get_indicators()
    print(f"Found {len(slugs)} indicators")
    all_rows = []

    for slug in slugs:
        meta = get_meta(slug)
        ind_id = meta["id"]
        if not ind_id:
            print(f"SKIP {slug}: no ID")
            continue
        countries = get_countries(ind_id)
        print(f"{slug}: id={ind_id}, countries={len(countries)}")

        if len(countries) == 0:
            # worldwide показатель: парсим временной ряд
            series = parse_worldwide_series(meta["html"])
            print(f"  -> worldwide series: {len(series)} points")
            for p in series:
                all_rows.append({
                    "category": CATEGORY,
                    "indicator_slug": slug,
                    "indicator_name": meta["name"],
                    "indicator_id": ind_id,
                    "unit": meta["unit"],
                    "country_code": "ww",
                    "country_name": "World",
                    "year": p["year"],
                    "value": p["value"],
                })
        else:
            # Проверим, работает ли API для первой страны
            test_series = get_series(ind_id, countries[0]["bitrix_id"])
            api_works = len(test_series) > 0
            if not api_works:
                print(f"  -> API не работает, используем exportData/allData")
                # Сначала пробуем allData (история по топ-странам)
                all_data = parse_all_data(meta["html"])
                export_data = parse_export_data(meta["html"])
                # Собираем данные из allData + exportData
                country_years = {}
                for year, cdict in all_data.items():
                    for cname, val in cdict.items():
                        country_years.setdefault(cname, {})[year] = val
                for item in export_data:
                    cname = item["country"]
                    year = item["year"]
                    val = item["value"]
                    country_years.setdefault(cname, {})[year] = val
                for cname, years in country_years.items():
                    for year, val in years.items():
                        all_rows.append({
                            "category": CATEGORY,
                            "indicator_slug": slug,
                            "indicator_name": meta["name"],
                            "indicator_id": ind_id,
                            "unit": meta["unit"],
                            "country_code": "",
                            "country_name": cname,
                            "year": year,
                            "value": val,
                        })
                print(f"  -> собрано {len(country_years)} стран, {sum(len(v) for v in country_years.values())} точек")
            else:
                tasks = [(ind_id, c) for c in countries]
                results = []
                with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                    for result in ex.map(fetch_country_data, tasks):
                        results.append(result)
                for c, series in results:
                    for p in series:
                        all_rows.append({
                            "category": CATEGORY,
                            "indicator_slug": slug,
                            "indicator_name": meta["name"],
                            "indicator_id": ind_id,
                            "unit": meta["unit"],
                            "country_code": c["code"],
                            "country_name": c["name"],
                            "year": p["year"],
                            "value": p["value"],
                        })

    fieldnames = [
        "category", "indicator_slug", "indicator_name", "indicator_id",
        "unit", "country_code", "country_name", "year", "value",
    ]
    with open(OUTPUT, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"Saved {len(all_rows)} rows to {OUTPUT}")


if __name__ == "__main__":
    main()
