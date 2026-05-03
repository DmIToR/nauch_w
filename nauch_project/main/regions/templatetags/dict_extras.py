from django import template

register = template.Library()


@register.filter
def dict_key(d, key):
    return d.get(key)


@register.filter
def filter_group(queryset, group):
    return [item for item in queryset if item.group == group]


@register.filter
def index(value, i):
    try:
        return value[int(i)]
    except (IndexError, ValueError, TypeError):
        return None


@register.filter
def smartformat(value):
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        if value == int(value):
            return f"{int(value):,}".replace(",", "\u202f")
        # для очень маленьких положительных чисел показываем до 4 знаков
        if 0 < abs(value) < 0.01:
            formatted = f"{value:,.4f}".replace(",", "\u202f")
        else:
            formatted = f"{value:,.2f}".replace(",", "\u202f")
        parts = formatted.split(".")
        if len(parts) == 2:
            return parts[0] + "," + parts[1]
        return formatted
    return str(value)
