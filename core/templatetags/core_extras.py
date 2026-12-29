"""提供模板自定义过滤器与标签，支持字典取值、金额格式化及静态资源版本化。"""

import os
from pathlib import Path

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from decimal import Decimal, InvalidOperation

register = template.Library()


@register.simple_tag
def static_v(path):
    """返回带内容版本号的静态资源 URL，文件变更后自动刷新浏览器缓存。

    Args:
        path (str): 相对 STATIC_URL 的静态资源路径。

    Returns:
        str: 附加 ?v=时间戳 的静态资源 URL；文件不存在时退化为普通 URL。
    """
    url = static(path)
    resolved = None
    for finder in (finders.AppDirectoriesFinder(), finders.FileSystemFinder()):
        found = finder.find(path)
        if found:
            resolved = found
            break
    if not resolved or not os.path.isfile(resolved):
        return url
    try:
        version = int(Path(resolved).stat().st_mtime)
    except OSError:
        return url
    return f'{url}?v={version}'


@register.filter
def get_item(mapping, key):
    """在模板中按键获取字典对应的值。

    Args:
        mapping (dict): 待查询的字典，非字典时直接返回空字符串。
        key: 要查询的字典键。

    Returns:
        str: 键对应的值；未找到或映射非字典时返回空字符串。
    """
    if not isinstance(mapping, dict):
        return ''
    return mapping.get(key, '')


@register.filter
def wan(value):
    """将金额按万元单位格式化为保留两位小数的字符串。

    Args:
        value: 原始金额，可转换为十进制数。

    Returns:
        str: 以万元为单位的格式化金额；转换失败时返回 0.00。
    """
    try:
        amount = Decimal(str(value or 0))
        return f'{amount / Decimal("10000"):.2f}'
    except (InvalidOperation, ValueError, TypeError):
        return '0.00'
