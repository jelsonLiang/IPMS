"""封装 business 业务库的只读查询，提供异常时安全降级的查询辅助函数。"""

from django.db import connections


def business_rows(sql, params=None):
    """在 business 数据库连接上执行 SQL，并将查询结果转换为以列名为键的字典列表。

    Args:
        sql (str): 待执行的 SQL 语句。
        params (list): SQL 参数列表，默认使用空列表。

    Returns:
        list[dict]: 每行数据转换为字典后的结果列表。
    """
    with connections['business'].cursor() as cursor:
        cursor.execute(sql, params or [])
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def safe_business_row(sql, default):
    """执行业务库查询并返回首行数据，查询异常或无结果时返回默认值。

    Args:
        sql (str): 待执行的 SQL 语句。
        default: 查询失败或无数据时返回的默认值。

    Returns:
        dict 或 default: 首行字典，或调用方提供的默认值。
    """
    try:
        rows = business_rows(sql)
        return rows[0] if rows else default
    except Exception:
        return default


def safe_business_rows(sql, default=None, params=None):
    """执行业务库查询并返回全部数据行，查询异常时返回默认值。

    Args:
        sql (str): 待执行的 SQL 语句。
        default: 查询失败时返回的默认值，默认使用空列表。
        params (list): SQL 参数列表。

    Returns:
        list[dict] 或 default: 查询成功时返回字典列表，否则返回默认值。
    """
    try:
        return business_rows(sql, params)
    except Exception:
        return default or []
