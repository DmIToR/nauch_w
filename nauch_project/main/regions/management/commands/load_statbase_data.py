import csv
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand
from regions.models import Country, DataPoint, Indicator, IndexScore

CSV_PATH = Path(__file__).resolve().parents[4] / "statbase_data.csv"
POP_PATH = Path(__file__).resolve().parents[4] / "population.csv"
MIN_COUNTRIES = 1

# Показатели, полностью исключаемые из расчёта
EXCLUDED_SLUGS = {
    'government-spending-on-space',
    'number-of-satellites-orbiting-earth',
    'industrial-robots-installations',
    'debit-card-ownership',
    # worldwide-агрегаты не имеют разбивки по странам
    'browser-market-share-worldwide',
    'operating-system-market-share-worldwide',
    'search-engine-market-share-worldwide',
    # Слишком мало данных или сомнительная релевантность
    'number-of-data-processing-centers',
    'distribution-of-the-500-most-powerful-computers',
    'population-using-internet-by-type-of-activity',
    'number-of-sms-messages-sent',
    'search-engine-market-share-by-country',
    'saved-at-financial-institution',
}

INDICATOR_GROUPS = {
    # ИЦИ — базовая цифровая инфраструктура
    'population-coverage-by-mobile-network-technology': 'ИЦИ',
    'mobile-cellular-subscriptions': 'ИЦИ',
    'mobile-broadband-subscriptions': 'ИЦИ',
    'fixed-broadband-subscriptions': 'ИЦИ',
    'fixed-broadband-internet-speed': 'ИЦИ',
    'mobile-internet-speed': 'ИЦИ',
    'global-cybersecurity-index': 'ИЦИ',
    'access-to-electricity': 'ИЦИ',

    # ИИИ — интенсивность использования и человеческий капитал
    'population-using-internet': 'ИИИ',
    'fixed-broadband-internet-traffic': 'ИИИ',
    'mobile-broadband-internet-traffic': 'ИИИ',
    'domestic-mobile-telephone-traffic': 'ИИИ',
    'global-innovation-index': 'ИИИ',
    'patent-applications': 'ИИИ',
    'research-and-development-expenditure': 'ИИИ',
    'researchers-per-million-inhabitants': 'ИИИ',
    'average-each-day-time-users-spend-using-internet': 'ИИИ',

    # ИЦЭ — цифровая экономика, общество и доступность услуг
    'used-the-internet-to-buy-something-online': 'ИЦЭ',
    'used-the-internet-to-send-money': 'ИЦЭ',
    'data-only-mobile-broadband-basket': 'ИЦЭ',
    'fixed-broadband-internet-basket': 'ИЦЭ',
    'e-government-development-index': 'ИЦЭ',
    'credit-card-ownership': 'ИЦЭ',
    'online-smartphone-purchases': 'ИЦЭ',
}

# Показатели, для которых меньшее значение означает лучший результат
INVERTED_INDICATORS = {
    'data-only-mobile-broadband-basket',
    'fixed-broadband-internet-basket',
}

# Абсолютные показатели, которые нужно пересчитать на душу населения
PER_CAPITA_SLUGS = {
    'mobile-cellular-subscriptions',
    'mobile-broadband-subscriptions',
    'fixed-broadband-subscriptions',
    'fixed-broadband-internet-traffic',
    'mobile-broadband-internet-traffic',
    'domestic-mobile-telephone-traffic',
    'number-of-sms-messages-sent',
}

# Абсолютные показатели, которые нужно пересчитать на 1 млн населения
PER_MILLION_SLUGS = {
    'number-of-data-processing-centers',
    'distribution-of-the-500-most-powerful-computers',
    'patent-applications',
}

UNIT_OVERRIDES = {
    'mobile-cellular-subscriptions': 'шт. на чел.',
    'mobile-broadband-subscriptions': 'шт. на чел.',
    'fixed-broadband-subscriptions': 'шт. на чел.',
    'fixed-broadband-internet-traffic': 'ТБ на чел.',
    'mobile-broadband-internet-traffic': 'ТБ на чел.',
    'domestic-mobile-telephone-traffic': 'мин. на чел.',
    'number-of-sms-messages-sent': 'шт. на чел.',
    'number-of-data-processing-centers': 'шт. на 1 млн чел.',
    'distribution-of-the-500-most-powerful-computers': 'шт. на 1 млн чел.',
    'patent-applications': 'шт. на 1 млн чел.',
    'global-cybersecurity-index': 'баллы',
    'global-innovation-index': 'баллы',
    'e-government-development-index': 'индекс (0–1)',
    'population-coverage-by-mobile-network-technology': '% населения',
    'access-to-electricity': '%',
}


def load_population():
    """Загружаем данные по населению: {country_name: {year: value}}"""
    pop_data = defaultdict(dict)
    if not POP_PATH.exists():
        return pop_data
    with open(POP_PATH, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                val = float(r["value"]) if r["value"] not in (None, "") else None
            except ValueError:
                val = None
            if val is not None:
                pop_data[r["country_name"]][r["year"]] = val
    return pop_data


def get_population(pop_data, country_name, year):
    """Берём население для года, если нет — ближайший доступный год."""
    country_pops = pop_data.get(country_name, {})
    if not country_pops:
        return None
    if year in country_pops:
        return country_pops[year]
    best_year = min(country_pops.keys(), key=lambda y: abs(int(y) - int(year)))
    return country_pops[best_year]


class Command(BaseCommand):
    help = "Загрузка данных из statbase_data.csv и расчет итогового индекса"

    def handle(self, *args, **options):
        if not CSV_PATH.exists():
            self.stderr.write(f"Файл не найден: {CSV_PATH}")
            return

        self.stdout.write("Очистка старых данных...")
        IndexScore.objects.all().delete()
        DataPoint.objects.all().delete()
        Indicator.objects.all().delete()
        Country.objects.all().delete()

        self.stdout.write("Чтение population CSV...")
        pop_data = load_population()
        self.stdout.write(f"Загружено стран с данными о населении: {len(pop_data)}")

        self.stdout.write("Чтение statbase CSV...")
        rows = []
        with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for r in reader:
                rows.append(r)

        ind_countries = defaultdict(set)
        for r in rows:
            ind_countries[r["indicator_slug"]].add(r["country_name"])

        indicator_map = {}
        for slug, cset in ind_countries.items():
            name = slug.replace("-", " ").title()
            unit = ""
            for r in rows:
                if r["indicator_slug"] == slug:
                    name = r["indicator_name"]
                    unit = r["unit"]
                    break
            unit = UNIT_OVERRIDES.get(slug, unit)
            cnt = len(cset)
            is_included = (cnt >= MIN_COUNTRIES) and (slug not in EXCLUDED_SLUGS)
            group = INDICATOR_GROUPS.get(slug, 'ИЦИ')
            ind, _ = Indicator.objects.get_or_create(
                slug=slug,
                defaults={
                    "name": name,
                    "unit": unit,
                    "country_count": cnt,
                    "is_included": is_included,
                    "group": group,
                },
            )
            indicator_map[slug] = ind

        self.stdout.write(f"Создано показателей: {len(indicator_map)}")

        country_names = sorted({r["country_name"] for r in rows})
        country_map = {}
        for name in country_names:
            code = ""
            for r in rows:
                if r["country_name"] == name:
                    code = r["country_code"]
                    break
            c, _ = Country.objects.get_or_create(name=name, defaults={"code": code})
            country_map[name] = c

        self.stdout.write(f"Создано стран: {len(country_map)}")

        skipped_pop = 0
        skipped_excluded = 0
        batch = []
        for r in rows:
            slug = r["indicator_slug"]
            if slug in EXCLUDED_SLUGS:
                skipped_excluded += 1
                continue

            try:
                val = float(r["value"]) if r["value"] not in (None, "") else None
            except ValueError:
                val = None
            if val is None:
                continue

            country_name = r["country_name"]
            year = r["year"]

            # Пересчёт абсолютных показателей на душу населения
            if slug in PER_CAPITA_SLUGS or slug in PER_MILLION_SLUGS:
                pop = get_population(pop_data, country_name, year)
                if pop and pop > 0:
                    if slug in PER_MILLION_SLUGS:
                        val = (val / pop) * 1_000_000
                    else:
                        val = val / pop
                else:
                    skipped_pop += 1
                    continue

            # Покрытие населения не может превышать 100%
            if slug == 'population-coverage-by-mobile-network-technology':
                val = min(val, 100.0)

            batch.append(
                DataPoint(
                    indicator=indicator_map[slug],
                    country=country_map[country_name],
                    year=year,
                    value=val,
                )
            )
        DataPoint.objects.bulk_create(batch, batch_size=2000)
        self.stdout.write(
            f"Загружено точек данных: {len(batch)} "
            f"(пропущено из-за отсутствия населения: {skipped_pop}, "
            f"исключено: {skipped_excluded})"
        )

        self.calculate_index()

    def calculate_index(self):
        self.stdout.write("Расчет итогового индекса...")
        included = list(Indicator.objects.filter(is_included=True))
        self.stdout.write(f"Включено показателей: {len(included)}")

        name_to_group = {ind.name: ind.group for ind in included}
        year_indicator_values = defaultdict(lambda: defaultdict(dict))
        points = DataPoint.objects.filter(indicator__in=included).select_related('country')
        for p in points:
            year_indicator_values[p.year][p.indicator_id][p.country_id] = p.value

        scores_to_create = []
        min_components = max(5, len(included) * 0.3)
        self.stdout.write(f"Минимум показателей для попадания в рейтинг: {min_components:.1f}")

        for year, ind_map in year_indicator_values.items():
            country_scores = defaultdict(list)
            for ind in included:
                vals = ind_map.get(ind.id, {})
                if not vals:
                    continue
                valid_vals = {k: v for k, v in vals.items() if v is not None}
                if not valid_vals:
                    continue
                min_v = min(valid_vals.values())
                max_v = max(valid_vals.values())
                rng = max_v - min_v if max_v != min_v else 1
                for cid, val in valid_vals.items():
                    if max_v == min_v:
                        norm = 50.0
                    else:
                        norm = ((val - min_v) / rng) * 100
                    if ind.slug in INVERTED_INDICATORS:
                        norm = 100.0 - norm
                    country_scores[cid].append((ind.name, norm))

            for cid, components in country_scores.items():
                if len(components) < min_components:
                    continue
                group_vals = defaultdict(list)
                for ind_name, norm in components:
                    grp = name_to_group.get(ind_name, 'ИЦИ')
                    group_vals[grp].append(norm)
                group_avgs = {grp: sum(vlist) / len(vlist) for grp, vlist in group_vals.items()}
                weights = {'ИЦИ': 0.40, 'ИИИ': 0.35, 'ИЦЭ': 0.25}
                total_weight = sum(weights.get(g, 0) for g in group_avgs.keys())
                if total_weight == 0:
                    continue
                score = 0
                for grp, avg in group_avgs.items():
                    w = weights.get(grp, 0) / total_weight
                    score += avg * w
                scores_to_create.append(
                    IndexScore(
                        country_id=cid,
                        year=year,
                        score=round(score, 2),
                        components={k: round(v, 2) for k, v in components},
                    )
                )

        IndexScore.objects.bulk_create(scores_to_create, batch_size=2000)
        self.stdout.write(f"Рассчитано индексных оценок: {len(scores_to_create)}")
