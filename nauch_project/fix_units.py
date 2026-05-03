#!/usr/bin/env python3
"""Исправление некорректных единиц измерения в statbase_data.csv"""
import csv
from pathlib import Path

CSV_PATH = Path("statbase_data.csv")

UNIT_FIXES = {
    'Глобальный индекс инноваций': 'баллы',
    'Глобальный индекс кибербезопасности': 'баллы',
    'Индекс развития электронного правительства': 'баллы',
    'Количество SMS-сообщений': 'шт.',
    'Количество патентных заявок резидентов': 'шт.',
    'Количество подключений к мобильной связи': 'шт.',
    'Количество подключений к мобильному интернету': 'шт.',
    'Количество подключений к широкополосному интернету': 'шт.',
    'Количество суперкомпьютеров из списка ТОП-500': 'шт.',
    'Количество центров обработки данных': 'шт.',
    'Установки промышленных роботов': 'шт.',
}


def main():
    rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8-sig")))
    fixed = 0
    for r in rows:
        name = r['indicator_name']
        if name in UNIT_FIXES:
            r['unit'] = UNIT_FIXES[name]
            fixed += 1

    fieldnames = [
        "category", "indicator_slug", "indicator_name", "indicator_id",
        "unit", "country_code", "country_name", "year", "value",
    ]
    with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Fixed {fixed} rows, saved {len(rows)} rows to {CSV_PATH}")


if __name__ == "__main__":
    main()
