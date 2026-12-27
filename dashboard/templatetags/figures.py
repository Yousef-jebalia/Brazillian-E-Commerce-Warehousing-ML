from django import template

register = template.Library()


@register.filter
def num(value):
    return "n/a" if value is None else f"{value:,.0f}"


@register.filter
def pct(value, digits=1):
    return "n/a" if value is None else f"{100 * value:.{digits}f}%"


@register.filter
def signed(value):
    return "n/a" if value is None else f"{100 * value:+.1f}%".replace("-", "\u2212")


@register.filter
def times(value, factor):
    return f"{value * factor:.2f}"
