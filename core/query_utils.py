from django.db import connections


def business_rows(sql, params=None):
    with connections['business'].cursor() as cursor:
        cursor.execute(sql, params or [])
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def safe_business_row(sql, default):
    try:
        rows = business_rows(sql)
        return rows[0] if rows else default
    except Exception:
        return default


def safe_business_rows(sql, default=None, params=None):
    try:
        return business_rows(sql, params)
    except Exception:
        return default or []
