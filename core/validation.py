"""提供参数校验工具，覆盖空闲超时、正数金额小数精度与请求体 JSON 解析。"""

import json
from decimal import Decimal, InvalidOperation

from .middleware import MAX_IDLE_TIMEOUT_HOURS


def _parse_idle_timeout_hours(value):
    """校验并解析空闲超时小时数。

    Args:
        value: 待解析的小时数。

    Returns:
        int: 解析通过的整数小时数。

    Raises:
        ValueError: 输入非整数或超出 1 至 720 小时范围时抛出。
    """
    try:
        hours = int(value)
    except (TypeError, ValueError):
        raise ValueError('无操作登出时间必须为 1 至 %d 之间的整数小时' % MAX_IDLE_TIMEOUT_HOURS)
    if hours < 1 or hours > MAX_IDLE_TIMEOUT_HOURS:
        raise ValueError('无操作登出时间必须为 1 至 %d 之间的整数小时' % MAX_IDLE_TIMEOUT_HOURS)
    return hours


def positive_decimal(value, field_name, decimal_places=4):
    """校验字段值为大于零且小数位数不超过指定上限的十进制数。

    Args:
        value: 待校验的数值。
        field_name (str): 字段名，用于构造错误信息。
        decimal_places (int): 允许的小数位数，默认 4。

    Returns:
        Decimal: 校验通过的正数十进制数。

    Raises:
        ValueError: 值非有效数字、非正数或小数位超限时抛出。
    """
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
    """解析请求体中的 JSON 数据，解析失败时返回空字典。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        dict: 解析得到的 JSON 对象；解析失败时为空字典。
    """
    try:
        return json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return {}
