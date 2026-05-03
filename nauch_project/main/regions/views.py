import json
import numpy as np
from collections import Counter, defaultdict
from django.db.models import Max
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from sklearn.linear_model import LinearRegression

from regions.models import Country, DataPoint, IndexScore, Indicator


def _clamp(val, lo=0, hi=100):
    if hi is not None:
        val = min(hi, val)
    return max(lo, val)


def _forecast(values_dict, lo=0, hi=100):
    if len(values_dict) < 2:
        return []
    X = np.array([[float(y)] for y in values_dict.keys()])
    y = np.array([[float(v)] for v in values_dict.values()])
    model = LinearRegression()
    model.fit(X, y)
    max_year = max(values_dict.keys())
    future_years = [max_year + i for i in range(1, 4)]
    preds = model.predict(np.array([[float(y)] for y in future_years]))
    return [
        {'year': str(future_years[i]), 'value': round(_clamp(float(preds[i][0]), lo, hi), 2)}
        for i in range(len(future_years))
    ]


def _group_avgs(components, name_to_group):
    group_vals = defaultdict(list)
    for ind_name, val in components.items():
        grp = name_to_group.get(ind_name, 'ИЦИ')
        group_vals[grp].append(val)
    return {grp: round(sum(vlist) / len(vlist), 2) for grp, vlist in group_vals.items()}


def _get_weights(request):
    try:
        w1 = float(request.GET.get('w_ici', '0.40'))
        w2 = float(request.GET.get('w_iii', '0.35'))
        w3 = float(request.GET.get('w_ice', '0.25'))
    except ValueError:
        w1, w2, w3 = 0.40, 0.35, 0.25
    return {'ИЦИ': w1, 'ИИИ': w2, 'ИЦЭ': w3}, w1, w2, w3


def _calculate_dynamic_score(index_score, weights, name_to_group):
    gavgs = _group_avgs(index_score.components, name_to_group)
    available = {g: v for g, v in gavgs.items() if g in weights}
    total_w = sum(weights.get(g, 0) for g in available.keys())
    if total_w > 0:
        new_score = sum(available[g] * (weights[g] / total_w) for g in available)
    else:
        new_score = index_score.score
    return round(new_score, 2), gavgs


def _get_year_list():
    years = list(IndexScore.objects.values_list('year', flat=True).distinct().order_by('-year'))
    return [str(y) for y in years]


def _get_latest_datapoint(country, indicator, target_year):
    """Вернуть значение за target_year или последнее доступное ранее."""
    pt = DataPoint.objects.filter(country=country, indicator=indicator, year=target_year, value__isnull=False).first()
    if pt:
        return pt
    # последний доступный год <= target_year
    pt = DataPoint.objects.filter(country=country, indicator=indicator, value__isnull=False, year__lte=target_year).order_by('-year').first()
    if pt:
        return pt
    # если нет ранее, берем любой последний
    pt = DataPoint.objects.filter(country=country, indicator=indicator, value__isnull=False).order_by('-year').first()
    return pt


def _describe_group(name, value):
    if value is None:
        return {'status': 'нет данных', 'text': 'Недостаточно данных для оценки.'}
    if name == 'ИЦИ':
        if value < 30:
            return {'status': 'критически низкий', 'text': 'Цифровая инфраструктура находится на начальном этапе развития. Критически важно обеспечить базовое покрытие мобильной связью и электричеством, запустить программы строительства широкополосных сетей.'}
        elif value < 50:
            return {'status': 'средний', 'text': 'Базовая инфраструктура есть, но качество связи и скорость интернета отстают от мировых стандартов. Рекомендуется модернизировать сети, снижать стоимость подключения и повышать кибербезопасность.'}
        elif value < 70:
            return {'status': 'хороший', 'text': 'Инфраструктура развита на достаточном уровне. Следующий шаг — внедрение передовых технологий (5G/6G, оптоволокно, защита критической инфраструктуры от киберугроз).'}
        else:
            return {'status': 'высокий', 'text': 'Передовая цифровая инфраструктура. Следует сосредоточиться на поддержании лидерства, развитии квантовых коммуникаций и обеспечении равного доступа для всех регионов страны.'}
    elif name == 'ИИИ':
        if value < 30:
            return {'status': 'критически низкий', 'text': 'Низкая инновационная активность и слабое использование цифровых технологий. Необходимы масштабные программы цифровой грамотности, стимулирование научных исследований и привлечение инвестиций в НИОКР.'}
        elif value < 50:
            return {'status': 'средний', 'text': 'Использование интернета и цифровых сервисов ограничено, инновационная база требует усиления. Рекомендуется развивать IT-образование, поддерживать стартапы и патентную активность.'}
        elif value < 70:
            return {'status': 'хороший', 'text': 'Население активно использует цифровые сервисы, инновационный потенциал растёт. Важно масштабировать успешные практики и усиливать связь между наукой и бизнесом.'}
        else:
            return {'status': 'высокий', 'text': 'Высокий человеческий капитал и мощная инновационная экосистема. Приоритет — удержание талантов, коммерциализация исследований и экспорт высокотехнологичных решений.'}
    else:  # ИЦЭ
        if value < 30:
            return {'status': 'критически низкий', 'text': 'Цифровая экономика и электронное правительство практически не развиты. Требуется создание базовых цифровых сервисов госуправления, развитие платёжной инфраструктуры и электронной торговли.'}
        elif value < 50:
            return {'status': 'средний', 'text': 'Отдельные цифровые сервисы присутствуют, но их охват и качество недостаточны. Необходимо упрощать доступ к госуслугам онлайн, стимулировать безналичные расчёты и e-commerce.'}
        elif value < 70:
            return {'status': 'хороший', 'text': 'Цифровые сервисы активно используются населением и бизнесом. Следующий этап — интеграция сервисов, развитие открытых данных и цифровизация ключевых отраслей экономики.'}
        else:
            return {'status': 'высокий', 'text': 'Развитое цифровое общество с высоким уровнем доверия к электронным сервисам. Задача — снижение цифрового неравенства, защита данных граждан и развитие цифровой идентичности.'}


def _recommendations(score, groups, components, history):
    groups = {k: (v if v is not None else 0) for k, v in groups.items()}

    # Определение уровня
    if score < 25:
        level = 'Низкий уровень'
        level_desc = 'Страна находится на начальном этапе формирования информационного общества. Базовая цифровая инфраструктура либо отсутствует, либо крайне недоразвита. Большинство граждан не имеют регулярного доступа к интернету, а государственные и коммерческие цифровые сервисы практически не функционируют. Приоритетом должно стать обеспечение универсального доступа к электричеству и мобильной связи, запуск базовых программ цифровой грамотности и создание нормативной базы для развития информационного общества.'
    elif score < 50:
        level = 'Ниже среднего'
        level_desc = 'Информационное общество в стране находится в стадии активного становления. Отдельные сегменты цифровой инфраструктуры и сервисов уже функционируют, но их охват и качество ощутимо ниже мировых стандартов. Наблюдается значительный цифровой разрыв между городским и сельским населением, слабая интеграция цифровых технологий в экономику и госуправление. Ключевыми задачами являются масштабирование широкополосного доступа, развитие человеческого капитала и создание условий для цифровизации ключевых секторов экономики.'
    elif score < 75:
        level = 'Выше среднего'
        level_desc = 'Страна демонстрирует устойчивое развитие информационного общества. Большинство граждан имеют доступ к интернету, цифровые сервисы государства и бизнеса функционируют на достаточном уровне, инновационная активность растёт. Вместе с тем сохраняются отдельные пробелы в инфраструктуре, цифровых компетенциях населения или развитии цифровой экономики. Приоритетом становится повышение качества связи, углубление цифровой трансформации отраслей и снижение цифрового неравенства.'
    else:
        level = 'Высокий уровень'
        level_desc = 'Страна относится к лидерам по формированию информационного общества. Развита передовая цифровая инфраструктура, высокий уровень цифровой грамотности населения, активная инновационная экосистема и эффективные цифровые сервисы госуправления. Основные вызовы связаны с поддержанием технологического лидерства, обеспечением кибербезопасности, защитой персональных данных и преодолением остаточного цифрового неравенства между социальными группами и регионами.'

    # Динамика
    trend_desc = ''
    if len(history) >= 2:
        first = history[0]['score']
        last = history[-1]['score']
        diff = last - first
        if diff > 5:
            trend_desc = f'За последние {len(history)} лет наблюдается устойчивый рост индекса (на {diff:.1f} балла), что свидетельствует о последовательной цифровой трансформации страны. Положительная динамика должна быть сохранена и усилена за счёт целевых инвестиций в проблемные зоны.'
        elif diff > 0:
            trend_desc = f'Индекс демонстрирует слабый положительный тренд (рост на {diff:.1f} балла за {len(history)} лет). Для ускорения развития информационного общества необходимы более амбициозные программы цифровизации и увеличение финансирования ключевых направлений.'
        elif diff > -5:
            trend_desc = f'Динамика индекса близка к стагнации (изменение на {diff:.1f} балла за {len(history)} лет). Это сигнал о необходимости пересмотра стратегии цифрового развития, внедрения новых стимулов для инвестиций и усиления институциональной поддержки инноваций.'
        else:
            trend_desc = f'Зафиксировано снижение индекса (на {abs(diff):.1f} балла за {len(history)} лет), что является тревожным сигналом. Требуется срочный аудит причин отставания и разработка экстренного плана восстановления темпов цифровой трансформации.'
    else:
        trend_desc = 'Данных за несколько лет недостаточно для оценки динамики. Рекомендуется наладить регулярный мониторинг показателей информационного общества.'

    # Анализ групп
    group_analysis = []
    for gname in ['ИЦИ', 'ИИИ', 'ИЦЭ']:
        val = groups.get(gname)
        group_analysis.append({
            'name': gname,
            'value': round(val, 2) if val is not None else None,
            **_describe_group(gname, val)
        })

    # Самый слабый и сильный субиндикаторы
    weak_component = None
    strong_component = None
    if components:
        valid = [(k, v) for k, v in components.items() if v is not None]
        if valid:
            weak_name, weak_val = min(valid, key=lambda x: x[1])
            strong_name, strong_val = max(valid, key=lambda x: x[1])
            weak_component = {
                'name': weak_name,
                'value': round(weak_val, 2),
                'text': f'Наиболее слабое звено — показатель «{weak_name}» ({round(weak_val, 2)} балла). Этот сегмент требует первоочередного внимания и целевых инвестиций.'
            }
            strong_component = {
                'name': strong_name,
                'value': round(strong_val, 2),
                'text': f'Конкурентное преимущество формируется благодаря показателю «{strong_name}» ({round(strong_val, 2)} балла). Опыт этого направления следует использовать как драйвер для подтягивания остальных сфер.'
            }

    # Приоритетные действия
    actions = []
    min_group = min(group_analysis, key=lambda x: x['value'] if x['value'] is not None else 999)
    if min_group['name'] == 'ИЦИ':
        actions.append('Приоритет 1: Масштабирование цифровой инфраструктуры — увеличение охвата мобильной и фиксированной широкополосной связью, модернизация энергетических сетей, повышение кибербезопасности.')
    elif min_group['name'] == 'ИИИ':
        actions.append('Приоритет 1: Развитие человеческого капитала и инноваций — реформа образования в сторону цифровых компетенций, стимулирование НИОКР и патентной активности, создание технопарков и инкубаторов.')
    else:
        actions.append('Приоритет 1: Ускорение цифровой экономики и общества — цифровизация госуслуг, развитие электронной коммерции и платёжных сервисов, повышение доверия граждан к цифровым инструментам.')

    if score < 50:
        actions.append('Приоритет 2: Создание национальной стратегии информационного общества с чёткими целями, сроками и механизмами финансирования.')
        actions.append('Приоритет 3: Международное сотрудничество и привлечение технологических партнёров для переноса лучших практик цифровой трансформации.')
    else:
        actions.append('Приоритет 2: Углубление цифровой трансформации ключевых отраслей экономики (здравоохранение, образование, транспорт, сельское хозяйство).')
        actions.append('Приоритет 3: Социальная инклюзия — программы снижения цифрового неравенства для пожилых граждан, маломобильных групп и жителей отдалённых территорий.')

    return {
        'level': level,
        'level_desc': level_desc,
        'trend_desc': trend_desc,
        'group_analysis': group_analysis,
        'weak_component': weak_component,
        'strong_component': strong_component,
        'actions': actions,
    }


def index(request):
    included = Indicator.objects.filter(is_included=True)
    name_to_group = {ind.name: ind.group for ind in included}
    weights, w1, w2, w3 = _get_weights(request)
    years = _get_year_list()
    selected_year = request.GET.get('year')
    if not selected_year and years:
        selected_year = years[0]

    scores = []
    if selected_year:
        qs = IndexScore.objects.filter(year=selected_year).select_related('country')
        search = request.GET.get('search', '').strip().lower()
        sort = request.GET.get('sort', 'score')
        order = request.GET.get('order', 'desc')

        for s in qs:
            s.dynamic_score, s.group_avgs = _calculate_dynamic_score(s, weights, name_to_group)

        scores = list(qs)
        if search:
            scores = [s for s in scores if search in s.country.name.lower()]
        if sort == 'name':
            scores.sort(key=lambda s: s.country.name, reverse=(order == 'desc'))
        else:
            scores.sort(key=lambda s: s.dynamic_score, reverse=(order == 'desc'))

    ctx = {
        'years': years,
        'selected_year': selected_year,
        'scores': scores,
        'indicators': included,
        'indicator_count': included.count(),
        'w1': w1,
        'w2': w2,
        'w3': w3,
    }
    return render(request, 'regions/index.html', ctx)


def country_detail(request, country_id):
    country = get_object_or_404(Country, pk=country_id)
    scores = list(IndexScore.objects.filter(country=country).order_by('year'))
    included = Indicator.objects.filter(is_included=True)
    name_to_group = {ind.name: ind.group for ind in included}
    weights, w1, w2, w3 = _get_weights(request)

    group_scores = []
    for s in scores:
        dynamic_score, gavgs = _calculate_dynamic_score(s, weights, name_to_group)
        s.dynamic_score = dynamic_score
        group_scores.append({
            'year': s.year,
            'score': dynamic_score,
            'groups': gavgs,
            'components': s.components,
        })

    forecast_index = _forecast({int(s.year): s.dynamic_score for s in scores})

    # Прогноз по подиндексам (всем включенным индикаторам)
    forecast_components = {}
    for ind in included:
        points = DataPoint.objects.filter(country=country, indicator=ind).order_by('year')
        vals = {int(p.year): p.value for p in points if p.value is not None}
        if len(vals) >= 2:
            forecast_components[ind.name] = _forecast(vals, lo=0, hi=None)

    # Прогноз по группам (ИЦИ, ИИИ, ИЦЭ)
    forecast_groups = {}
    for grp_name in ['ИЦИ', 'ИИИ', 'ИЦЭ']:
        grp_vals = {}
        for gs in group_scores:
            val = gs['groups'].get(grp_name)
            if val is not None:
                grp_vals[int(gs['year'])] = val
        if len(grp_vals) >= 2:
            forecast_groups[grp_name] = _forecast(grp_vals, lo=0, hi=100)

    latest_gs = group_scores[-1] if group_scores else None
    recommendations = _recommendations(
        latest_gs['score'] if latest_gs else 0,
        latest_gs['groups'] if latest_gs else {},
        latest_gs['components'] if latest_gs else {},
        group_scores
    ) if latest_gs else None

    # Все субиндексы для последнего доступного года (или последнего доступного значения)
    target_year = str(latest_gs['year']) if latest_gs else None
    all_indicators_data = []
    for ind in included:
        pt = None
        if target_year:
            pt = _get_latest_datapoint(country, ind, target_year)
        if pt:
            note = ""
            if pt.year != target_year:
                note = f" (данные за {pt.year} г.)"
            all_indicators_data.append({
                'name': ind.name,
                'group': ind.group,
                'value': pt.value,
                'unit': ind.unit,
                'year': pt.year,
                'note': note,
                'missing': False,
            })
        else:
            all_indicators_data.append({
                'name': ind.name,
                'group': ind.group,
                'value': None,
                'unit': ind.unit,
                'year': None,
                'note': '',
                'missing': True,
            })

    ctx = {
        'country': country,
        'scores': scores,
        'group_scores': group_scores,
        'forecast_index': forecast_index,
        'forecast_components': forecast_components,
        'forecast_groups': forecast_groups,
        'indicators': included,
        'name_to_group': name_to_group,
        'w1': w1,
        'w2': w2,
        'w3': w3,
        'recommendations': recommendations,
        'all_indicators_data': all_indicators_data,
    }
    return render(request, 'regions/country_detail.html', ctx)


def methodology(request):
    included = Indicator.objects.filter(is_included=True).order_by('group', 'name')
    excluded = Indicator.objects.filter(is_included=False).order_by('-country_count')
    # Сгруппировать по группам
    group_indicators = defaultdict(list)
    for ind in included:
        group_indicators[ind.group].append(ind)
    ctx = {
        'included': included,
        'excluded': excluded,
        'group_indicators': dict(group_indicators),
    }
    return render(request, 'regions/methodology.html', ctx)


def about(request):
    return render(request, 'regions/about.html')


def compare_select(request):
    countries = Country.objects.filter(index_scores__isnull=False).distinct().order_by('name')
    search = request.GET.get('search', '').strip().lower()
    if search:
        countries = [c for c in countries if search in c.name.lower()]

    grouped = defaultdict(list)
    for c in countries:
        first_letter = c.name[0].upper()
        grouped[first_letter].append(c)

    ctx = {
        'grouped': dict(sorted(grouped.items())),
        'search': search,
    }
    return render(request, 'regions/compare_select.html', ctx)


def compare_result(request):
    ids = request.GET.getlist('country_ids')
    if ids and len(ids) == 1 and (' ' in ids[0] or ',' in ids[0]):
        ids = [x.strip() for x in ids[0].replace(',', ' ').split() if x.strip()]
    if not ids:
        return render(request, 'regions/compare_result.html', {'error': 'Не выбрано ни одной страны'})

    countries = Country.objects.filter(pk__in=ids)
    years = _get_year_list()
    selected_year = request.GET.get('year')
    if not selected_year and years:
        selected_year = years[0]

    scores = (
        IndexScore.objects.filter(country__in=countries, year=selected_year)
        .select_related('country')
        .order_by('-score')
    )
    included = Indicator.objects.filter(is_included=True)
    name_to_group = {ind.name: ind.group for ind in included}
    weights, _, _, _ = _get_weights(request)

    # Данные для таблицы сырьевых показателей
    raw_data = []
    for ind in included:
        row = {'indicator': ind, 'unit': ind.unit}
        country_vals = []
        for c in countries:
            pt = _get_latest_datapoint(c, ind, selected_year)
            if pt:
                note = ""
                if pt.year != selected_year:
                    note = f" ({pt.year})"
                country_vals.append({'value': pt.value, 'note': note, 'year': pt.year})
            else:
                country_vals.append({'value': None, 'note': '', 'year': None})
        row['values'] = country_vals
        raw_data.append(row)


    scores_list = list(scores)
    for s in scores_list:
        s.dynamic_score, s.group_avgs = _calculate_dynamic_score(s, weights, name_to_group)

    ctx = {
        'countries': countries,
        'years': years,
        'selected_year': selected_year,
        'scores': scores_list,
        'indicators': included,
        'raw_data': raw_data,
    }
    return render(request, 'regions/compare_result.html', ctx)


def map_view(request):
    years = _get_year_list()
    selected_year = request.GET.get('year')
    if not selected_year and years:
        selected_year = years[0]

    weights, w1, w2, w3 = _get_weights(request)
    included = Indicator.objects.filter(is_included=True)
    name_to_group = {ind.name: ind.group for ind in included}

    map_data = []
    if selected_year:
        scores = IndexScore.objects.filter(year=selected_year).select_related('country')
        for s in scores:
            code = (s.country.code or '').upper()
            if not code:
                continue
            dynamic_score, _ = _calculate_dynamic_score(s, weights, name_to_group)
            map_data.append({
                'code': code,
                'value': float(dynamic_score),
                'name': s.country.name,
                'country_id': s.country.id,
            })

    ctx = {
        'years': years,
        'selected_year': selected_year,
        'map_data_json': json.dumps(map_data),
        'w1': w1,
        'w2': w2,
        'w3': w3,
    }
    return render(request, 'regions/map.html', ctx)


def api_map_data(request):
    """AJAX endpoint для обновления карты в реальном времени."""
    years = _get_year_list()
    selected_year = request.GET.get('year')
    if not selected_year and years:
        selected_year = years[0]

    weights, _, _, _ = _get_weights(request)
    included = Indicator.objects.filter(is_included=True)
    name_to_group = {ind.name: ind.group for ind in included}

    map_data = []
    if selected_year:
        scores = IndexScore.objects.filter(year=selected_year).select_related('country')
        for s in scores:
            code = (s.country.code or '').upper()
            if not code:
                continue
            dynamic_score, _ = _calculate_dynamic_score(s, weights, name_to_group)
            map_data.append({
                'code': code,
                'value': float(dynamic_score),
                'name': s.country.name,
                'country_id': s.country.id,
            })
    return JsonResponse({'map_data': map_data})
