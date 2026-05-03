#!/usr/bin/env python3
import json, re, requests
from concurrent.futures import ThreadPoolExecutor

BASE_URL = "https://statbase.ru"
API_BASE = "https://topic.ws/include/confcountrynew"
_main_sess = requests.Session()
_main_sess.headers.update({"User-Agent": "Mozilla/5.0"})

def get_indicators(category):
    html = _main_sess.get(f"{BASE_URL}/datasets/{category}/", timeout=30).text
    slugs = re.findall(rf'href="/datasets/{category}/([^/]+)/"', html)
    return sorted(set(s for s in slugs if s != category))

def get_meta(category, slug):
    html = _main_sess.get(f"{BASE_URL}/datasets/{category}/{slug}/", timeout=30).text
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
    r = _main_sess.get(url, timeout=30)
    try:
        data = r.json()
    except Exception:
        return []
    return [str(item["bitrixID"]) for item in data if item.get("bitrixID")]

def explore(category):
    print(f"\n=== Category: {category} ===")
    slugs = get_indicators(category)
    print(f"Found {len(slugs)} indicators")
    results = []
    for slug in slugs:
        meta = get_meta(category, slug)
        if not meta["id"]:
            continue
        countries = get_countries(meta["id"])
        results.append({"slug": slug, "name": meta["name"], "unit": meta["unit"], "countries": len(countries)})
    for r in sorted(results, key=lambda x: -x["countries"]):
        print(f"{r['countries']:4d} | {r['slug']} | {r['name']} | {r['unit']}")

for cat in ["social-media", "indexes-and-ratings", "science-and-education", "finance", "trade"]:
    explore(cat)
