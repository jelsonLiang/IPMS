import json
from decimal import Decimal, InvalidOperation

from .middleware import MAX_IDLE_TIMEOUT_HOURS


def _parse_idle_timeout_hours(value):
    try:
        hours = int(value)
    except (TypeError, ValueError):
        raise ValueError('无操作登出时间必须为 1 至 %d 之间的整数小时' % MAX_IDLE_TIMEOUT_HOURS)
    if hours < 1 or hours > MAX_IDLE_TIMEOUT_HOURS:
        raise ValueError('无操作登出时间必须为 1 至 %d 之间的整数小时' % MAX_IDLE_TIMEOUT_HOURS)
    return hours


def positive_decimal(value, field_name, decimal_places=4):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f'{field_name}必须填写有效数字')
    if not number.is_finite() or number <= 0:
        raise ValueError(f'{field_name}必须大于0')
    quantum = Decimal('1').scaleb(-decimal_places)
    if number.quantize(quantum) != number:
        raise ValueError(f'{field_name}最多保留{decimal_places}位小数')
    return number


def _json_body(request):
    try:
        return json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return {}
