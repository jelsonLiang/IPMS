from django import template
from decimal import Decimal, InvalidOperation

register = template.Library()


@register.filter
def get_item(mapping, key):
    if not isinstance(mapping, dict):
        return ''
    return mapping.get(key, '')


@register.filter
def wan(value):
    try:
        amount = Decimal(str(value or 0))
        return f'{amount / Decimal("10000"):.2f}'
    except (InvalidOperation, ValueError, TypeError):
        return '0.00'
