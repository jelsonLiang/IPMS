"""实现业务模块页面和 JSON API，涵盖产品、供应商、合同、生产、入库、出库、客户、销售、库存、仓库管理。提供列表展示、记录增删改、合同编辑、下拉选项、库存详情和列表列偏好设置等功能。"""

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import connections, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from decimal import Decimal, InvalidOperation
import json

from .constants import (
    DELETE_KIND_CONFIG, DELETE_KIND_ROLES, DELETE_REFERENCE_CHECKS, FIXED_COLUMNS,
    HIDDEN_MENU_COLUMNS, PAGE_SIZE_CHOICES, PRODUCT_UNITS, RECORD_DETAIL_CONFIG, RECORD_EDIT_ROLES,
    RECORD_FIELDS, RECORD_LABELS, RECORD_TABLE_CONFIG,
)
from .models import ListColumnPreference
from accounts.models import AuditLog, Role, UserProfile
from assistant.models import AssistantConfig
from core.constants import LIST_COLUMNS, ORM_SORT_FIELDS, default_order_sql, default_sort_state
from core.list_views import list_login_required, render_list
from core.middleware import DEFAULT_IDLE_TIMEOUT_HOURS, idle_timeout_hours_for
from core.services import (
    _audit, _canonical_user_role_code, _can_manage_assistants, _can_manage_users,
    _json_body, _parse_idle_timeout_hours, _role_change_allowed,
    _role_for_request, _ui_user_role_code, _user_scope, _visible_user_queryset,
    audit_write_failure, base_context, business_rows, positive_decimal,
    require_roles, role_code_for, safe_business_row, safe_business_rows,
)



@list_login_required
def products(request):
    """渲染产品管理列表页，按请求参数对产品数据进行搜索、筛选、排序和分页。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的产品管理列表页面。
    """
    context = _sql_list_context(
        request, 'products', '产品管理',
        'SELECT id, name, product_model, loading_batch, price, net_price, unit, is_on_the_shelf',
        'FROM product', LIST_COLUMNS['products'],
        ['id', 'name', 'product_model'],
        delete_kind='products', can_delete=_can_delete(request, 'products'), id_key='id',
    )
    return render_list(request, 'business/list.html', context)


@list_login_required
def suppliers(request):
    """渲染供应商管理列表页，按请求参数对供应商数据进行搜索、筛选、排序和分页。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的供应商管理列表页面。
    """
    context = _sql_list_context(
        request, 'suppliers', '供应商管理',
        'SELECT bank_account, opening_bank, name, address, person, number, add_time',
        'FROM supplier', LIST_COLUMNS['suppliers'],
        ['bank_account', 'name', 'opening_bank'],
        delete_kind='suppliers', can_delete=_can_delete(request, 'suppliers'), id_key='bank_account',
    )
    return render_list(request, 'business/list.html', context)


@list_login_required
def contracts(request):
    """渲染合同管理列表页，按请求参数对合同数据进行搜索、筛选、排序和分页，并传递合同相关模板标识。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的合同管理列表页面。
    """
    context = _sql_list_context(
        request, 'contracts', '合同管理',
        'SELECT id, contract_name, signing_day, deadline, scale, rate, contract_batch, is_active',
        'FROM contract', LIST_COLUMNS['contracts'],
        ['id', 'contract_name', 'contract_batch'],
        delete_kind='contracts', can_delete=_can_delete(request, 'contracts'), id_key='id',
        is_contract=True,
    )
    return render_list(request, 'business/list.html', context)


@list_login_required
def production(request):
    """渲染生产管理列表页，展示生产订单并支持合同筛选、约定交付时间过滤、搜索、排序和分页。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的生产管理列表页面。
    """
    return _relation_page(
        request, 'production', '生产管理',
        'SELECT id, contract_id, supplier_bank_account, delivery_point, sign_date, '
        'agreement_delivery_time, order_amount',
        'FROM relationship_production',
        ['id', 'contract_id', 'supplier_bank_account'],
        filter_column='contract_id',
        filter_options=_filter_options('SELECT id AS value, contract_name AS label FROM contract ORDER BY contract_name'),
        date_column='agreement_delivery_time', delete_kind='production', id_key='id',
    )


@list_login_required
def inbound(request):
    """渲染入库管理列表页，展示入库单并支持仓库筛选、入库时间过滤、搜索、排序和分页。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的入库管理列表页面。
    """
    return _relation_page(
        request, 'inbound', '入库管理',
        'SELECT production_order_id, warehouses_id, inbound_order_amount, inbound_time, consignee, reviewer',
        'FROM relationship_inbound',
        ['production_order_id', 'consignee', 'reviewer'],
        filter_column='warehouses_id',
        filter_options=_filter_options('SELECT id AS value, name AS label FROM warehouses ORDER BY name'),
        date_column='inbound_time', delete_kind='inbound', id_key='production_order_id',
    )


@list_login_required
def outbound(request):
    """渲染出库管理列表页，展示出库单并支持出库时间过滤、搜索、排序和分页。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的出库管理列表页面。
    """
    return _relation_page(
        request, 'outbound', '出库管理',
        'SELECT sale_order_id, outbound_time, outbound_order_amount, outbound_order_revenue, '
        'outbound_order_cost, outbound_order_profit',
        'FROM relationship_outbound',
        ['sale_order_id'], date_column='outbound_time',
        delete_kind='outbound', id_key='sale_order_id',
    )


@list_login_required
def sales(request):
    """渲染销售订单列表页，展示销售订单并支持销售日期过滤、搜索、排序和分页。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的销售订单列表页面。
    """
    return _relation_page(
        request, 'sales', '销售订单',
        'SELECT id, customer_id, order_amount, order_revenue, sales_date, invoice_date, done_date',
        'FROM relationship_sales',
        ['id', 'customer_id'], date_column='sales_date',
        delete_kind='sales', id_key='id',
    )


@list_login_required
def inventory(request):
    """渲染库存管理列表页，仅展示库存数量大于零的记录，并支持仓库筛选、搜索、排序和分页。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的库存管理列表页面。
    """
    return _relation_page(
        request, 'inventory', '库存管理',
        'SELECT i.product_id, p.name AS product_name, p.product_model, '
        'w.name AS warehouse_name, w.address AS warehouse_address, i.inventory_amount',
        'FROM relationship_inventory i '
        'LEFT JOIN product p ON p.id=i.product_id '
        'LEFT JOIN warehouses w ON w.id=i.warehouses_id '
        'WHERE i.inventory_amount > 0',
        ['i.product_id', 'p.name', 'p.product_model', 'w.name', 'w.address'],
        filter_column='i.warehouses_id',
        filter_options=_filter_options('SELECT id AS value, name AS label FROM warehouses ORDER BY name'),
        id_key='product_id',
    )


@list_login_required
def warehouses(request):
    """渲染仓库档案列表页，按请求参数对仓库数据进行搜索、排序、分页和删除权限控制。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的仓库档案列表页面。
    """
    context = _sql_list_context(
        request, 'warehouses', '仓库档案',
        'SELECT id, name, address, administrator, number',
        'FROM warehouses', LIST_COLUMNS['warehouses'],
        ['id', 'name', 'administrator'],
        delete_kind='warehouses', can_delete=_can_delete(request, 'warehouses'), id_key='id',
    )
    return render_list(request, 'business/list.html', context)


@list_login_required
def customers(request):
    """渲染客户管理列表页，按请求参数对客户数据进行搜索、排序、分页和删除权限控制。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        HttpResponse: 渲染后的客户管理列表页面。
    """
    context = _sql_list_context(
        request, 'customers', '客户管理',
        'SELECT id, customer_name, address_province, address_city, address_district, '
        'address_details, customer_person, number',
        'FROM customer', LIST_COLUMNS['customers'],
        ['customer_name', 'customer_person', 'number'],
        delete_kind='customers', can_delete=_can_delete(request, 'customers'), id_key='id',
        can_manage=True,
    )
    return render_list(request, 'business/list.html', context)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_products(request):
    """返回最近 100 条产品简要信息的 JSON 列表，供前端产品选择等场景使用。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        JsonResponse: 包含产品结果列表或错误详情的 JSON 响应。
    """
    try:
        return JsonResponse({'results': business_rows(
            'SELECT id, name, product_model, price, is_on_the_shelf FROM product ORDER BY id DESC LIMIT 100'
        )})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@audit_write_failure('toggle', action_label='状态切换')
@login_required
@require_POST
@require_roles('admin', 'super_admin')
def toggle_product(request, product_id):
    """切换指定产品的上架状态，并写入状态变更审计日志。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含目标 value。
        product_id (str): 要切换状态的产品编号。

    Returns:
        JsonResponse: 切换结果或错误详情。
    """
    payload = _json_body(request)
    value = 1 if payload.get('value') in (True, 1, '1', 'true') else 0
    try:
        with connections['business'].cursor() as cursor:
            cursor.execute('SELECT is_on_the_shelf FROM product WHERE id=%s', [product_id])
            row = cursor.fetchone()
            if not row:
                return JsonResponse({'detail': '产品不存在'}, status=404)
            old = int(row[0])
            cursor.execute('UPDATE product SET is_on_the_shelf=%s WHERE id=%s', [value, product_id])
        _audit(request, 'update', 'product', product_id, {'is_on_the_shelf': [old, value]})
        return JsonResponse({'ok': True, 'value': value})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@audit_write_failure('toggle', action_label='状态切换')
@login_required
@require_POST
@require_roles('admin', 'super_admin')
def toggle_contract(request, contract_id):
    """切换指定合同的启用状态，启用前校验合同至少关联一个供应商和一个产品约束，并记录审计日志。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含目标 value。
        contract_id (str): 要切换状态的合同编号。

    Returns:
        JsonResponse: 切换结果或错误详情。

    Raises:
        ValueError: 启用合同前供应商或产品约束数量不满足要求。
    """
    payload = _json_body(request)
    value = 1 if payload.get('value') in (True, 1, '1', 'true') else 0
    try:
        with connections['business'].cursor() as cursor:
            cursor.execute('SELECT is_active FROM contract WHERE id=%s', [contract_id])
            row = cursor.fetchone()
            if not row:
                return JsonResponse({'detail': '合同不存在'}, status=404)
            old = int(row[0])
            if value == 1:
                cursor.execute(
                    'SELECT (SELECT COUNT(*) FROM relationship_supply WHERE contract_id=%s) AS suppliers, '
                    '(SELECT COUNT(*) FROM relationship_contract_constraint WHERE contract_id=%s) AS constraints',
                    [contract_id, contract_id],
                )
                counts = cursor.fetchone()
                if not counts or int(counts[0]) < 1 or int(counts[1]) < 1:
                    raise ValueError('启用合同前请至少维护1个供应商和1个产品')
            cursor.execute('UPDATE contract SET is_active=%s WHERE id=%s', [value, contract_id])
        _audit(request, 'update', 'contract', contract_id, {'is_active': [old, value]})
        return JsonResponse({'ok': True, 'value': value})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@login_required
def api_options(request):
    """根据 kind 参数返回产品、合同、仓库、客户、销售订单或生产订单全量原始字段选项。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数中包含 kind，可选 q。

    Returns:
        JsonResponse: 对应类型的原始字段行数组或错误详情。
    """
    kind = request.GET.get('kind')
    queries = {
        'products': {
            'sql': 'SELECT id, name, product_model FROM product WHERE is_on_the_shelf=1',
            'search_fields': ['id', 'name', 'product_model'],
            'order': 'id DESC',
        },
        'contracts': {
            'sql': 'SELECT id, contract_name FROM contract',
            'search_fields': ['contract_name', 'id'],
            'order': 'contract_name',
        },
        'warehouses': {
            'sql': 'SELECT id, name FROM warehouses',
            'search_fields': ['name', 'id'],
            'order': 'name',
        },
        'customers': {
            'sql': 'SELECT id, customer_name FROM customer',
            'search_fields': ['customer_name', 'id'],
            'order': 'customer_name',
        },
        'sales': {
            'sql': 'SELECT id, sales_date FROM relationship_sales',
            'search_fields': ['sales_date', 'id'],
            'order': 'sales_date DESC',
        },
        'production': {
            'sql': 'SELECT id, contract_id FROM relationship_production',
            'search_fields': ['id', 'contract_id'],
            'order': 'id DESC',
        },
    }
    if kind not in queries:
        return JsonResponse({'detail': '未知的选项类型'}, status=400)
    config = queries[kind]
    q = (request.GET.get('q') or '').strip()
    where = ''
    params = []
    if q:
        like = f'%{q}%'
        where = ' WHERE ' + ' OR '.join(f'{field} LIKE %s' for field in config['search_fields'])
        params = [like] * len(config['search_fields'])
    try:
        rows = business_rows(f"{config['sql']}{where} ORDER BY {config['order']}", params)
        return JsonResponse({'results': rows, 'total': len(rows)})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@audit_write_failure('delete', action_label='删除')
@login_required
@require_POST
def delete_business_rows(request):
    """按业务类型批量删除选中记录，校验角色权限、登录密码、引用关系和级联配置，并写入删除审计日志。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含 kind、ids 和 password。

    Returns:
        JsonResponse: 删除结果或错误详情。

    Raises:
        ValueError: 部分条目不存在、已被删除，或目标记录仍被其他业务数据引用。
    """
    data = _json_body(request)
    kind = data.get('kind')
    ids = []
    for value in data.get('ids') or []:
        text = str(value).strip()
        if text and text not in ids:
            ids.append(text)
    if kind not in DELETE_KIND_CONFIG:
        return JsonResponse({'detail': '未知的删除类型'}, status=400)
    if not ids:
        return JsonResponse({'detail': '请先选择要删除的条目'}, status=400)
    if not _can_delete(request, kind):
        return JsonResponse({'detail': '当前角色无权删除该类条目'}, status=403)

    password = data.get('password') or ''
    if not request.user.check_password(password):
        return JsonResponse({'detail': '密码错误'}, status=403)

    config = DELETE_KIND_CONFIG[kind]
    try:
        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            placeholders = ','.join(['%s'] * len(ids))
            cursor.execute(
                f'SELECT COUNT(*) FROM {config["table"]} WHERE {config["key"]} IN ({placeholders})',
                ids,
            )
            count = cursor.fetchone()
            if not count or int(count[0]) != len(ids):
                raise ValueError('部分条目不存在或已被删除，请刷新后重试')
            for table, column, label in DELETE_REFERENCE_CHECKS.get(kind, []):
                cursor.execute(
                    f'SELECT 1 FROM {table} WHERE {column} IN ({placeholders}) LIMIT 1',
                    ids,
                )
                if cursor.fetchone():
                    raise ValueError(f'{config["label"]}已被{label}引用，不能删除')
            for table, column in config.get('cascades', []):
                _delete_placeholders(cursor, table, column, ids)
            _delete_placeholders(cursor, config['table'], config['key'], ids)
        _audit(request, 'delete', kind, ','.join(ids), {'ids': ids})
        return JsonResponse({'ok': True, 'deleted': len(ids)})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@login_required
def api_record_detail(request, kind, record_id):
    """返回指定记录类型的单条记录及关联明细；用户类型记录从当前用户可见的用户集合中查询。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        kind (str): 记录类型。
        record_id (str): 记录标识，库存等复合主键使用竖线分隔。

    Returns:
        JsonResponse: 记录详情或错误详情。
    """
    if kind == 'users':
        user = _visible_user_queryset(request, User.objects.using('default')).filter(username=record_id).first()
        if not user:
            return JsonResponse({'detail': '用户不存在'}, status=404)
        try:
            role_code = user.profile.role.code
        except (UserProfile.DoesNotExist, AttributeError):
            role_code = 'superadmin' if user.is_superuser else 'user'
        return JsonResponse({'data': _json_safe({
            'username': user.username, 'last_name': user.last_name, 'first_name': user.first_name,
            'email': user.email, 'role': _ui_user_role_code(_canonical_user_role_code(role_code)),
            'idle_timeout_hours': idle_timeout_hours_for(user),
        })})
    config = RECORD_TABLE_CONFIG.get(kind)
    if not config:
        return JsonResponse({'detail': '未知的记录类型'}, status=400)
    try:
        where, params = _record_where(config, record_id)
        if kind == 'production':
            fields = (', '.join(f'r.{field}' for field in RECORD_FIELDS[kind])
                      + ', c.contract_name, s.name AS supplier_name')
            where = ' AND '.join(f'r.{key}=%s' for key in config['keys'])
            from_sql = (f'{config["table"]} r LEFT JOIN contract c ON c.id=r.contract_id '
                        'LEFT JOIN supplier s ON s.bank_account=r.supplier_bank_account')
        elif kind == 'inbound':
            fields = (', '.join(f'r.{field}' for field in RECORD_FIELDS[kind])
                      + ', w.name AS warehouse_name')
            where = ' AND '.join(f'r.{key}=%s' for key in config['keys'])
            from_sql = f'{config["table"]} r LEFT JOIN warehouses w ON w.id=r.warehouses_id'
        elif kind == 'sales':
            fields = (', '.join(f'r.{field}' for field in RECORD_FIELDS[kind])
                      + ', c.customer_name')
            where = ' AND '.join(f'r.{key}=%s' for key in config['keys'])
            from_sql = f'{config["table"]} r LEFT JOIN customer c ON c.id=r.customer_id'
        else:
            fields = ', '.join(RECORD_FIELDS[kind])
            from_sql = config['table']
        rows = business_rows(f'SELECT {fields} FROM {from_sql} WHERE {where}', params)
        if not rows:
            return JsonResponse({'detail': '记录不存在'}, status=404)
        data = dict(rows[0])
        detail_config = RECORD_DETAIL_CONFIG.get(kind)
        if detail_config:
            data['details'] = business_rows(
                f'{detail_config["select"]} WHERE d.{detail_config["key"]}=%s', [params[0]],
            )
        return JsonResponse({'data': _json_safe(data)})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@login_required
def api_inventory_detail(request, product_id):
    """返回指定产品的库存详情，包括产品信息、按仓库汇总、按合同与仓库分组的库存明细及库存总量。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        product_id (str): 产品编号。

    Returns:
        JsonResponse: 产品库存详情或错误详情。
    """
    try:
        products = business_rows('SELECT * FROM product WHERE id=%s', [product_id])
        product = dict(products[0]) if products else {'id': product_id}
        warehouses_rows = business_rows(
            'SELECT i.product_id, i.warehouses_id, i.inventory_amount, w.name AS warehouse_name '
            'FROM relationship_inventory i LEFT JOIN warehouses w ON w.id=i.warehouses_id '
            'WHERE i.product_id=%s AND i.inventory_amount>0 ORDER BY w.name',
            [product_id],
        )
        detail_rows = business_rows('SELECT * FROM inventory_details WHERE product_id=%s', [product_id])
        contract_names = {
            str(row['id']): row['contract_name']
            for row in business_rows('SELECT id, contract_name FROM contract')
        }
        warehouse_names = {
            str(row['id']): row['name']
            for row in business_rows('SELECT id, name FROM warehouses')
        }

        def amount_of(row):
            """从库存明细行的多种可能字段名中读取数量。

            Args:
                row (dict): 库存明细数据行。

            Returns:
                数量值；所有候选字段均不存在时返回 0。
            """
            for key in ('inventory_amount', 'amount', 'inventory_num', 'num', 'quantity', 'inventory'):
                if row.get(key) is not None:
                    return row[key]
            return 0

        by_contract = []
        for row in detail_rows:
            contract_id = str(row.get('contract_id') or '')
            warehouses_id = str(row.get('warehouses_id') or '')
            amount = amount_of(row)
            if float(amount or 0) <= 0:
                continue
            by_contract.append({
                'contract_id': contract_id,
                'contract_name': contract_names.get(contract_id, contract_id or '—'),
                'warehouses_id': warehouses_id,
                'warehouse_name': warehouse_names.get(warehouses_id, warehouses_id or '—'),
                'amount': amount,
            })
        return JsonResponse({'data': _json_safe({
            'product': product,
            'by_warehouse': warehouses_rows,
            'by_contract': by_contract,
            'total': sum(float(row.get('inventory_amount') or 0) for row in warehouses_rows),
        })})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@audit_write_failure('update', action_label='编辑')
@login_required
@require_POST
def api_record_save(request):
    """创建或更新通用业务记录及用户资料，校验角色权限、密码、字段、明细、合同状态和库存唯一性，并在业务库事务中保存。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含 kind、data、id、create 及编辑密码。

    Returns:
        JsonResponse: 保存结果或错误详情。

    Raises:
        ValueError: 参数校验、字段约束、明细校验、合同状态或库存记录约束不满足。
    """
    payload_request = _json_body(request)
    kind = payload_request.get('kind')
    record_id = str(payload_request.get('id') or '')
    data = payload_request.get('data') or {}
    creating = bool(payload_request.get('create'))
    if not creating and not request.user.check_password(str(payload_request.get('password') or '')):
        return JsonResponse({'detail': '密码错误'}, status=403)
    if kind not in RECORD_EDIT_ROLES:
        return JsonResponse({'detail': '未知的记录类型'}, status=400)
    if not _can_edit_record(request, kind):
        return JsonResponse({'detail': '当前角色无权修改该类记录'}, status=403)
    if kind == 'users':
        if not _visible_user_queryset(request, User.objects.using('default')).filter(username=record_id).exists():
            return JsonResponse({'detail': '用户不存在'}, status=404)
        if data.get('role') and not _role_change_allowed(request, record_id, data['role']):
            return JsonResponse({'detail': '当前角色无权修改该用户角色'}, status=403)
    try:
        if kind == 'users':
            user = _visible_user_queryset(request, User.objects.using('default')).filter(username=record_id).first()
            if not user:
                raise ValueError('用户不存在')
            idle_hours = None
            if 'idle_timeout_hours' in data:
                idle_hours = _parse_idle_timeout_hours(data.get('idle_timeout_hours'))
            role = None
            if data.get('role'):
                role_code = _canonical_user_role_code(data['role'])
                role = Role.objects.using('default').filter(code=role_code).first()
            user.last_name = data.get('last_name') or ''
            user.first_name = data.get('first_name') or ''
            user.email = data.get('email') or ''
            if data.get('password'):
                user.set_password(data['password'])
            user.save(using='default')
            profile_update_fields = []
            if role or idle_hours is not None:
                profile, _ = UserProfile.objects.get_or_create(user=user, defaults={
                    'role': role or Role.objects.using('default').filter(code='user').first(),
                    'idle_timeout_hours': idle_hours if idle_hours is not None else DEFAULT_IDLE_TIMEOUT_HOURS,
                })
                if role:
                    profile.role = role
                    profile_update_fields.append('role')
                if idle_hours is not None:
                    profile.idle_timeout_hours = idle_hours
                    profile_update_fields.append('idle_timeout_hours')
                if profile_update_fields:
                    profile.save(update_fields=profile_update_fields)
            _audit(request, 'user_update', kind, record_id, {
                'role': data.get('role'),
                'idle_timeout_hours': idle_hours,
            }, category=AuditLog.CATEGORY_SYSTEM, action_label='用户编辑')
            return JsonResponse({'ok': True})
        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            config = RECORD_TABLE_CONFIG[kind]
            if creating:
                where, params = '1=1', []
            else:
                where, params = _record_where(config, record_id)
            if kind == 'customers':
                data = _prepare_customer_record(cursor, data, None if creating else params[0])
            elif kind == 'warehouses':
                data = _prepare_warehouse_record(cursor, data, None if creating else params[0])
            if kind == 'inventory':
                product_id = data.get('product_id')
                warehouses_id = data.get('warehouses_id')
                amount = positive_decimal(data.get('inventory_amount'), '库存数量', 4)
                if not product_id or not warehouses_id:
                    raise ValueError('产品和仓库不能为空')
                if creating:
                    cursor.execute('SELECT 1 FROM relationship_inventory WHERE product_id=%s AND warehouses_id=%s',
                                   [product_id, warehouses_id])
                    if cursor.fetchone():
                        raise ValueError('该库存记录已存在')
                    cursor.execute('INSERT INTO relationship_inventory (product_id,warehouses_id,inventory_amount) VALUES (%s,%s,%s)',
                                   [product_id, warehouses_id, str(amount)])
                else:
                    cursor.execute(f'UPDATE relationship_inventory SET inventory_amount=%s WHERE {where}',
                                   [str(amount)] + params)
            else:
                if kind == 'products' and 'unit' in data:
                    data['unit'] = data.get('unit') or '套'
                    if data['unit'] not in PRODUCT_UNITS:
                        raise ValueError('单位不在允许列表中')
                sets, values = [], []
                for field in RECORD_FIELDS[kind]:
                    if field in config['keys'] or field not in data:
                        continue
                    sets.append(f'{field}=%s')
                    values.append(data.get(field) or None)
                if kind == 'products':
                    if not str(data.get('name') or '').strip():
                        raise ValueError('产品名称不能为空')
                    Decimal(str(data.get('price') or 0))
                if (kind == 'production' and (creating or 'sign_date' in data)
                        and not str(data.get('sign_date') or '').strip()):
                    raise ValueError('签发时间不能为空')
                if kind == 'contracts' and str(data.get('is_active') or '0') == '1':
                    cursor.execute('SELECT is_active FROM contract WHERE id=%s', params)
                    current = cursor.fetchone()
                    if current and int(current[0] or 0) == 1:
                        raise ValueError('合同已生效，请先停用后再修改')
                detail_config = RECORD_DETAIL_CONFIG.get(kind)
                if detail_config:
                    contract_id = None
                    if kind == 'production':
                        if creating:
                            contract_id = data.get('contract_id')
                            supplier_account = data.get('supplier_bank_account')
                        else:
                            cursor.execute(f'SELECT contract_id, supplier_bank_account FROM {config["table"]} WHERE {where}', params)
                            current = cursor.fetchone() or (None, None)
                            contract_id = data.get('contract_id') or current[0]
                            supplier_account = data.get('supplier_bank_account') or current[1]
                        if not contract_id or not supplier_account:
                            raise ValueError('生产订单的合同和供应商不能为空')
                        cursor.execute('SELECT 1 FROM relationship_supply WHERE contract_id=%s AND supplier_bank_account=%s',
                                       [contract_id, supplier_account])
                        if not cursor.fetchone():
                            raise ValueError('供应商不属于该合同')
                    details = data.get('details') or []
                    if not details:
                        raise ValueError('请至少保留一条明细')
                    normalized = []
                    for detail in details:
                        amount_field = detail_config['amount_field']
                        amount = positive_decimal(detail.get(amount_field), '明细数量', 4)
                        if kind == 'production':
                            if not detail.get('product_id'):
                                raise ValueError('生产明细必须选择产品')
                            cursor.execute('SELECT 1 FROM relationship_contract_constraint WHERE contract_id=%s AND product_id=%s',
                                           [contract_id, detail['product_id']])
                            if not cursor.fetchone():
                                raise ValueError(f'产品{detail["product_id"]}不在该合同约束范围内')
                            normalized.append((detail['product_id'], str(amount)))
                        elif kind == 'inbound':
                            if not detail.get('product_id'):
                                raise ValueError('入库明细必须选择产品')
                            normalized.append((detail['product_id'], str(amount)))
                        elif kind == 'sales':
                            if not detail.get('product_id'):
                                raise ValueError('销售明细必须选择产品')
                            normalized.append((detail['product_id'], str(amount)))
                        else:
                            if not detail.get('product_id'):
                                raise ValueError('出库明细必须选择产品')
                            normalized.append((detail['product_id'], str(amount)))
                if not creating and not sets and not detail_config:
                    raise ValueError('没有可修改的字段')
                if creating:
                    columns = [field for field in RECORD_FIELDS[kind]]
                    cursor.execute(
                        f'INSERT INTO {config["table"]} ({",".join(columns)}) VALUES ({",".join(["%s"] * len(columns))})',
                        [data.get(field) or None for field in columns],
                    )
                elif sets:
                    cursor.execute(f'UPDATE {config["table"]} SET {",".join(sets)} WHERE {where}', values + params)
                if detail_config:
                    cursor.execute(f'DELETE FROM {detail_config["table"]} WHERE {detail_config["key"]}=%s', [params[0]])
                    if kind == 'outbound':
                        cursor.executemany(
                            'INSERT INTO outbound_details (sale_order_id,product_id,outbound_num,detail_amount) '
                            'VALUES (%s,%s,%s,0)',
                            [(params[0],) + row for row in normalized],
                        )
                    else:
                        cursor.executemany(
                            f'INSERT INTO {detail_config["table"]} ({detail_config["key"]},{detail_config["amount_field"]},product_id) '
                            'VALUES (%s,%s,%s)',
                            [(params[0], row[1], row[0]) for row in normalized],
                        )
        _audit(request, 'update' if not creating else 'create', kind, record_id or data.get('id'), data)
        return JsonResponse({'ok': True})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@audit_write_failure('delete', action_label='删除')
@login_required
@require_POST
def api_record_delete(request):
    """校验登录密码、角色权限和引用关系后删除指定业务记录或平台用户，并写入删除审计日志。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含 kind、id 和 password。

    Returns:
        JsonResponse: 删除结果或错误详情。

    Raises:
        ValueError: 删除当前账号、记录不存在或记录仍被其他业务数据引用。
    """
    data = _json_body(request)
    kind = data.get('kind')
    record_id = str(data.get('id') or '')
    if not request.user.check_password(str(data.get('password') or '')):
        return JsonResponse({'detail': '密码错误'}, status=403)
    if kind not in RECORD_EDIT_ROLES:
        return JsonResponse({'detail': '未知的记录类型'}, status=400)
    if not _can_edit_record(request, kind):
        return JsonResponse({'detail': '当前角色无权删除该类记录'}, status=403)
    if kind == 'users' and not _visible_user_queryset(request, User.objects.using('default')).filter(username=record_id).exists():
        return JsonResponse({'detail': '用户不存在'}, status=404)
    try:
        if kind == 'users':
            if record_id == request.user.username:
                raise ValueError('不能删除当前登录账号')
            deleted = _visible_user_queryset(request, User.objects.using('default')).filter(username=record_id).delete()[0]
            if not deleted:
                raise ValueError('用户不存在')
        else:
            config = RECORD_TABLE_CONFIG[kind]
            where, params = _record_where(config, record_id)
            with transaction.atomic(using='business'):
                cursor = connections['business'].cursor()
                cursor.execute(f'SELECT 1 FROM {config["table"]} WHERE {where}', params)
                if not cursor.fetchone():
                    raise ValueError('记录不存在')
                for table, column, label in DELETE_REFERENCE_CHECKS.get(kind, []):
                    cursor.execute(f'SELECT 1 FROM {table} WHERE {column}=%s LIMIT 1', [params[0]])
                    if cursor.fetchone():
                        raise ValueError(f'{RECORD_LABELS[kind]}已被{label}引用，不能删除')
                for table, column in DELETE_KIND_CONFIG.get(kind, {}).get('cascades', []):
                    cursor.execute(f'DELETE FROM {table} WHERE {column}=%s', [params[0]])
                cursor.execute(f'DELETE FROM {config["table"]} WHERE {where}', params)
        if kind == 'users':
            _audit(request, 'user_delete', kind, record_id, {'id': record_id},
                   category=AuditLog.CATEGORY_SYSTEM, action_label='用户删除')
        else:
            _audit(request, 'delete', kind, record_id, {'id': record_id})
        return JsonResponse({'ok': True})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@audit_write_failure('create', action_label='新增')
@login_required
@require_POST
@require_roles('user', 'admin', 'super_admin')
def create_production(request):
    """创建生产订单及生产明细，校验订单编号、合同生效状态、供应商存在、明细产品上架状态和明细去重。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含生产订单头和 details 明细。

    Returns:
        JsonResponse: 新建生产订单结果或错误详情。

    Raises:
        ValueError: 必填项缺失、明细重复、合同或供应商无效、产品不存在或未上架。
    """
    data = _json_body(request)
    details = data.pop('details', [])
    try:
        if not data.get('id') or not data.get('contract_id') or not data.get('supplier_bank_account'):
            return JsonResponse({'detail': '订单编号、合同和供应商不能为空'}, status=400)
        if not data.get('agreement_delivery_time'):
            return JsonResponse({'detail': '协定交付时间不能为空'}, status=400)
        if not data.get('sign_date'):
            return JsonResponse({'detail': '签发时间不能为空'}, status=400)
        if not details:
            return JsonResponse({'detail': '请至少添加一条生产明细'}, status=400)
        normalized_details = []
        seen_products = set()
        for detail in details:
            product_id = (detail.get('product_id') or '').strip()
            if not product_id:
                raise ValueError('生产明细必须选择产品')
            if product_id in seen_products:
                raise ValueError(f'产品{product_id}在生产明细中重复')
            seen_products.add(product_id)
            normalized_details.append((product_id, positive_decimal(detail.get('amount'), '生产数量', 4)))
        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            cursor.execute('SELECT id,is_active FROM contract WHERE id=%s', [data['contract_id']])
            contract = cursor.fetchone()
            if not contract:
                raise ValueError('生产订单关联的合同不存在')
            if int(contract[1] or 0) != 1:
                raise ValueError('生产订单只能关联生效合同')
            cursor.execute('SELECT bank_account FROM supplier WHERE bank_account=%s', [data['supplier_bank_account']])
            if not cursor.fetchone():
                raise ValueError('生产订单关联的供应商不存在')
            cursor.execute('SELECT 1 FROM relationship_supply WHERE contract_id=%s AND supplier_bank_account=%s',
                           [data['contract_id'], data['supplier_bank_account']])
            if not cursor.fetchone():
                raise ValueError('供应商不属于该合同')
            cursor.execute('SELECT id FROM relationship_production WHERE id=%s', [data['id']])
            if cursor.fetchone():
                raise ValueError('生产订单编号已存在')
            cursor.execute(
                'INSERT INTO relationship_production '
                '(id,supplier_bank_account,contract_id,delivery_point,sign_date,'
                'agreement_delivery_time,consignor,reviewer,consignee) '
                'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                [data['id'], data['supplier_bank_account'], data['contract_id'],
                 data.get('delivery_point') or None, data['sign_date'],
                 data['agreement_delivery_time'], data.get('consignor') or None,
                 data.get('reviewer') or None, data.get('consignee') or None],
            )
            for product_id, amount in normalized_details:
                cursor.execute('SELECT id,is_on_the_shelf FROM product WHERE id=%s', [product_id])
                product = cursor.fetchone()
                if not product:
                    raise ValueError(f'产品{product_id}不存在')
                if int(product[1] or 0) != 1:
                    raise ValueError(f'产品{product_id}当前未在架')
                cursor.execute('SELECT 1 FROM relationship_contract_constraint WHERE contract_id=%s AND product_id=%s',
                               [data['contract_id'], product_id])
                if not cursor.fetchone():
                    raise ValueError(f'产品{product_id}不在该合同约束范围内')
                cursor.execute(
                    'INSERT INTO production_details '
                    '(production_order_id,product_id,amount,total_amount) '
                    'VALUES (%s,%s,%s,0)',
                    [data['id'], product_id, str(amount)],
                )
        _audit(request, 'create', 'production', data['id'], data)
        return JsonResponse({'ok': True, 'id': data['id']})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@audit_write_failure('create', action_label='新增')
@login_required
@require_POST
@require_roles('user', 'admin', 'super_admin')
def create_inbound(request):
    """为生产订单创建入库单及入库明细，校验生产订单、仓库、产品归属、明细去重和入库数量不超过生产数量。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含入库单头和 details 明细。

    Returns:
        JsonResponse: 新建入库单结果或错误详情。

    Raises:
        ValueError: 必填项缺失、明细重复、生产订单或仓库不存在、产品不在生产订单中或入库数量超限。
    """
    data = _json_body(request)
    details = data.pop('details', [])
    try:
        if not data.get('production_order_id') or not data.get('warehouses_id') or not data.get('inbound_time'):
            return JsonResponse({'detail': '生产订单、仓库和入库时间不能为空'}, status=400)
        if not details:
            return JsonResponse({'detail': '请至少添加一条入库明细'}, status=400)
        normalized_details = []
        seen_products = set()
        for detail in details:
            product_id = (detail.get('product_id') or '').strip()
            if not product_id:
                raise ValueError('入库明细必须选择产品')
            if product_id in seen_products:
                raise ValueError(f'产品{product_id}在入库明细中重复')
            seen_products.add(product_id)
            normalized_details.append((product_id, positive_decimal(detail.get('inbound_num'), '入库数量', 4)))
        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            cursor.execute('SELECT id FROM relationship_production WHERE id=%s', [data['production_order_id']])
            if not cursor.fetchone():
                raise ValueError('生产订单不存在')
            cursor.execute('SELECT id FROM relationship_inbound WHERE production_order_id=%s', [data['production_order_id']])
            if cursor.fetchone():
                raise ValueError('该生产订单已生成入库单')
            cursor.execute('SELECT id FROM warehouses WHERE id=%s', [data['warehouses_id']])
            if not cursor.fetchone():
                raise ValueError('仓库不存在')
            cursor.execute(
                'INSERT INTO relationship_inbound '
                '(production_order_id,warehouses_id,inbound_time,delivery_person,'
                'delivery_person_number,consignee,reviewer,file_address) '
                'VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                [data['production_order_id'], data['warehouses_id'], data['inbound_time'],
                 data.get('delivery_person') or None, data.get('delivery_person_number') or None,
                 data.get('consignee') or None, data.get('reviewer') or None,
                 data.get('file_address') or None],
            )
            for product_id, inbound_num in normalized_details:
                cursor.execute('SELECT id FROM product WHERE id=%s', [product_id])
                if not cursor.fetchone():
                    raise ValueError(f'产品{product_id}不存在')
                cursor.execute(
                    'SELECT amount FROM production_details '
                    'WHERE production_order_id=%s AND product_id=%s',
                    [data['production_order_id'], product_id],
                )
                production_detail = cursor.fetchone()
                if not production_detail:
                    raise ValueError(f'产品{product_id}不在该生产订单中')
                if inbound_num > Decimal(str(production_detail[0])):
                    raise ValueError(f'产品{product_id}入库数量不能超过生产数量')
                cursor.execute(
                    'INSERT INTO inbound_details '
                    '(production_order_id,product_id,inbound_num,detail_amount,last_endcode,current_endcode) '
                    'VALUES (%s,%s,%s,0,0,0)',
                    [data['production_order_id'], product_id, str(inbound_num)],
                )
        _audit(request, 'create', 'inbound', data['production_order_id'], data)
        return JsonResponse({'ok': True, 'id': data['production_order_id']})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@audit_write_failure('create', action_label='新增')
@login_required
@require_POST
@require_roles('user', 'admin', 'super_admin')
def create_sales(request):
    """创建销售订单及销售明细，校验订单编号、客户存在、明细产品上架状态和明细去重。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含销售订单头和 details 明细。

    Returns:
        JsonResponse: 新建销售订单结果或错误详情。

    Raises:
        ValueError: 必填项缺失、明细重复、客户不存在、产品不存在或未上架。
    """
    data = _json_body(request)
    details = data.pop('details', [])
    try:
        if not data.get('id') or not data.get('customer_id') or not data.get('sales_date'):
            return JsonResponse({'detail': '销售订单编号、客户和下单时间不能为空'}, status=400)
        if not details:
            return JsonResponse({'detail': '请至少添加一条销售明细'}, status=400)
        normalized_details = []
        seen_products = set()
        for detail in details:
            product_id = (detail.get('product_id') or '').strip()
            if not product_id:
                raise ValueError('销售明细必须选择产品')
            if product_id in seen_products:
                raise ValueError(f'产品{product_id}在销售明细中重复')
            seen_products.add(product_id)
            normalized_details.append((product_id, positive_decimal(detail.get('product_amount'), '销售数量', 4)))
        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            cursor.execute('SELECT id FROM customer WHERE id=%s', [data['customer_id']])
            if not cursor.fetchone():
                raise ValueError('客户不存在')
            cursor.execute('SELECT id FROM relationship_sales WHERE id=%s', [data['id']])
            if cursor.fetchone():
                raise ValueError('销售订单编号已存在')
            cursor.execute(
                'INSERT INTO relationship_sales '
                '(id,customer_id,sales_date,invoice_date,done_date) '
                'VALUES (%s,%s,%s,%s,%s)',
                [data['id'], data['customer_id'], data['sales_date'],
                 data.get('invoice_date') or None, data.get('done_date') or None],
            )
            for product_id, amount in normalized_details:
                cursor.execute('SELECT id,is_on_the_shelf FROM product WHERE id=%s', [product_id])
                product = cursor.fetchone()
                if not product:
                    raise ValueError(f'产品{product_id}不存在')
                if int(product[1] or 0) != 1:
                    raise ValueError(f'产品{product_id}当前未在架')
                cursor.execute(
                    'INSERT INTO sales_order_details '
                    '(sales_id,product_id,product_amount,total_amount,total_revenue) '
                    'VALUES (%s,%s,%s,0,0)',
                    [data['id'], product_id, str(amount)],
                )
        _audit(request, 'create', 'sales', data['id'], data)
        return JsonResponse({'ok': True, 'id': data['id']})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@audit_write_failure('create', action_label='新增')
@login_required
@require_POST
@require_roles('user', 'admin', 'super_admin')
def create_outbound(request):
    """创建出库单及出库明细，校验销售订单存在且未生成出库单、产品和数量有效并防止产品重复。

    明细的合同与仓库由数据库触发器补全，前端无需提交。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含出库单头和 details 明细。

    Returns:
        JsonResponse: 新建出库单结果或错误详情。

    Raises:
        ValueError: 必填项缺失、明细重复、销售订单或产品校验失败。
    """
    data = _json_body(request)
    details = data.pop('details', [])
    try:
        if not data.get('sale_order_id') or not data.get('outbound_time'):
            return JsonResponse({'detail': '销售订单和出库时间不能为空'}, status=400)
        if not details:
            return JsonResponse({'detail': '请至少添加一条出库明细'}, status=400)
        normalized_details = []
        seen_products = set()
        for detail in details:
            product_id = (detail.get('product_id') or '').strip()
            if not product_id:
                raise ValueError('出库明细必须选择产品')
            if product_id in seen_products:
                raise ValueError('相同产品的出库明细不能重复')
            seen_products.add(product_id)
            normalized_details.append((
                product_id,
                positive_decimal(detail.get('outbound_num'), '出库数量', 4),
            ))
        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            cursor.execute('SELECT id FROM relationship_sales WHERE id=%s', [data['sale_order_id']])
            if not cursor.fetchone():
                raise ValueError('销售订单不存在')
            cursor.execute('SELECT sale_order_id FROM relationship_outbound WHERE sale_order_id=%s', [data['sale_order_id']])
            if cursor.fetchone():
                raise ValueError('该销售订单已生成出库单')
            cursor.execute(
                'INSERT INTO relationship_outbound '
                '(sale_order_id,outbound_time,consignee,consignee_number,consigner,reviewer,file_address) '
                'VALUES (%s,%s,%s,%s,%s,%s,%s)',
                [data['sale_order_id'], data['outbound_time'], data.get('consignee') or None,
                 data.get('consignee_number') or None, data.get('consigner') or None,
                 data.get('reviewer') or None, data.get('file_address') or None],
            )
            for product_id, outbound_num in normalized_details:
                cursor.execute('SELECT id FROM product WHERE id=%s', [product_id])
                if not cursor.fetchone():
                    raise ValueError(f'产品{product_id}不存在')
                cursor.execute(
                    'INSERT INTO outbound_details '
                    '(sale_order_id,product_id,outbound_num,'
                    'detail_amount,detail_revenue,detail_cost,detail_profit,last_startcode,current_startcode) '
                    'VALUES (%s,%s,%s,0,0,0,0,0,0)',
                    [data['sale_order_id'], product_id, str(outbound_num)],
                )
        _audit(request, 'create', 'outbound', data['sale_order_id'], data)
        return JsonResponse({'ok': True, 'id': data['sale_order_id']})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


CUSTOMER_TEXT_FIELDS = (
    ('customer_name', '客户名称', 60),
    ('address_province', '省', 100),
    ('address_city', '市', 100),
    ('address_district', '区/县', 100),
    ('address_details', '详细地址', 255),
    ('customer_person', '联系人', 60),
    ('number', '联系电话', 32),
)

WAREHOUSE_TEXT_FIELDS = (
    ('name', '仓库名称', 60),
    ('address', '仓库地址', 255),
    ('administrator', '仓库管理员', 60),
    ('number', '联系电话', 32),
)


def _normalize_warehouse_data(cursor, data, exclude_id=None):
    """校验仓库必填字段、长度以及名称与地址唯一性，返回规范化后的字段字典。

    Args:
        cursor (Cursor): business 数据库游标。
        data (dict): 请求中的仓库字段数据。
        exclude_id (str或int或None): 编辑时的仓库编号，用于唯一性校验排除自身。

    Returns:
        dict: 各字段去除首尾空白后的仓库数据。

    Raises:
        ValueError: 必填字段缺失、超长或仓库名称/地址重复。
    """
    result = {}
    for field, label, max_length in WAREHOUSE_TEXT_FIELDS:
        value = str(data.get(field) or '').strip()
        if not value:
            raise ValueError(f'{label}不能为空')
        if len(value) > max_length:
            raise ValueError(f'{label}长度不能超过{max_length}个字符')
        result[field] = value
    for field, message in (('name', '仓库名称已存在'), ('address', '仓库地址已存在')):
        if exclude_id is None:
            cursor.execute(f'SELECT id FROM warehouses WHERE {field}=%s LIMIT 1', [result[field]])
        else:
            cursor.execute(
                f'SELECT id FROM warehouses WHERE {field}=%s AND id<>%s LIMIT 1',
                [result[field], exclude_id],
            )
        if cursor.fetchone():
            raise ValueError(message)
    return result


def _prepare_warehouse_record(cursor, data, exclude_id=None):
    """合并已有仓库记录字段并执行仓库数据校验，供编辑保存接口使用。

    Args:
        cursor (Cursor): business 数据库游标。
        data (dict): 请求中的仓库字段数据。
        exclude_id (str或None): 编辑时的仓库编号；新增时为 None。

    Returns:
        dict: 规范化后的仓库字段字典。

    Raises:
        ValueError: 仓库不存在、必填字段缺失或仓库名称/地址重复。
    """
    fields = [field for field, _, _ in WAREHOUSE_TEXT_FIELDS]
    if exclude_id is not None:
        cursor.execute(f'SELECT {",".join(fields)} FROM warehouses WHERE id=%s', [exclude_id])
        current = cursor.fetchone()
        if not current:
            raise ValueError('仓库不存在')
        merged = dict(zip(fields, current))
        for field in fields:
            if field in data:
                merged[field] = data.get(field)
        data = merged
    return _normalize_warehouse_data(cursor, data, exclude_id)


def _normalize_customer_data(cursor, data, exclude_id=None):
    """校验客户必填字段、长度、名称唯一性与省市区层级关系，返回规范化后的字段字典。

    Args:
        cursor (Cursor): business 数据库游标。
        data (dict): 请求中的客户字段数据。
        exclude_id (str或int或None): 编辑时的客户编号，用于名称唯一性校验排除自身。

    Returns:
        dict: 各字段去除首尾空白后的客户数据。

    Raises:
        ValueError: 必填字段缺失、超长、客户名称重复或省市区层级不匹配。
    """
    result = {}
    for field, label, max_length in CUSTOMER_TEXT_FIELDS:
        value = str(data.get(field) or '').strip()
        if not value:
            raise ValueError(f'{label}不能为空')
        if len(value) > max_length:
            raise ValueError(f'{label}长度不能超过{max_length}个字符')
        result[field] = value
    if exclude_id is None:
        cursor.execute('SELECT 1 FROM customer WHERE customer_name=%s LIMIT 1', [result['customer_name']])
    else:
        cursor.execute(
            'SELECT 1 FROM customer WHERE customer_name=%s AND id<>%s LIMIT 1',
            [result['customer_name'], exclude_id],
        )
    if cursor.fetchone():
        raise ValueError('客户名称已存在')
    cursor.execute('SELECT id FROM region WHERE name=%s AND level=1 LIMIT 1', [result['address_province']])
    province = cursor.fetchone()
    if not province:
        raise ValueError('省份不存在，请重新选择')
    cursor.execute(
        'SELECT id FROM region WHERE name=%s AND level=2 AND pid=%s LIMIT 1',
        [result['address_city'], province[0]],
    )
    city = cursor.fetchone()
    if not city:
        raise ValueError('城市与所选省份不匹配，请重新选择')
    cursor.execute(
        'SELECT id FROM region WHERE name=%s AND level=3 AND pid=%s LIMIT 1',
        [result['address_district'], city[0]],
    )
    if not cursor.fetchone():
        raise ValueError('区/县与所选城市不匹配，请重新选择')
    return result


def _prepare_customer_record(cursor, data, exclude_id=None):
    """合并已有客户记录字段并执行客户数据校验，供编辑保存接口使用。

    Args:
        cursor (Cursor): business 数据库游标。
        data (dict): 请求中的客户字段数据。
        exclude_id (str或None): 编辑时的客户编号；新增时为 None。

    Returns:
        dict: 规范化后的客户字段字典。

    Raises:
        ValueError: 客户不存在、必填字段缺失、客户名称重复或省市区层级不匹配。
    """
    fields = [field for field, _, _ in CUSTOMER_TEXT_FIELDS]
    if exclude_id is not None:
        cursor.execute(f'SELECT {",".join(fields)} FROM customer WHERE id=%s', [exclude_id])
        current = cursor.fetchone()
        if not current:
            raise ValueError('客户不存在')
        merged = dict(zip(fields, current))
        for field in fields:
            if field in data:
                merged[field] = data.get(field)
        data = merged
    return _normalize_customer_data(cursor, data, exclude_id)


@audit_write_failure('create', action_label='新增')
@login_required
@require_POST
@require_roles('user', 'admin', 'super_admin')
def create_master(request):
    """根据档案类型创建产品、供应商、合同、仓库或客户主数据，执行唯一性、必填项、日期、数值范围和地区层级校验，并记录创建审计日志。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含 kind 和对应档案字段。

    Returns:
        JsonResponse: 创建结果或错误详情；客户创建成功时额外返回新增客户编号与名称。

    Raises:
        ValueError: 必填项缺失、编号或名称重复、价格、规模、费率、日期或地区层级等校验失败。
    """
    data = _json_body(request)
    kind = data.pop('kind', '')
    if kind != '客户管理' and role_code_for(request) not in ('admin', 'super_admin'):
        return JsonResponse({'detail': '当前角色无此操作权限'}, status=403)
    created_id = None
    try:
        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            if kind == '产品管理':
                if not (data.get('id') or '').strip() or not (data.get('name') or '').strip():
                    raise ValueError('产品编号和名称不能为空')
                cursor.execute('SELECT id FROM product WHERE id=%s', [data['id']])
                if cursor.fetchone():
                    raise ValueError('产品编号已存在')
                price = Decimal(str(data.get('price') or 0))
                if not price.is_finite() or price < 0:
                    raise ValueError('销售价格不能为负数')
                unit = data.get('unit') or '套'
                if unit not in PRODUCT_UNITS:
                    raise ValueError('单位不在允许列表中')
                cursor.execute(
                    'INSERT INTO product '
                    '(id,name,product_model,description,unit,loading_batch,price,is_self_developed,is_on_the_shelf) '
                    'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    [data['id'], data['name'], data.get('product_model'), data.get('description'),
                     unit, data.get('loading_batch'), str(price),
                     data.get('is_self_developed') or 0, data.get('is_on_the_shelf') or 1],
                )
            elif kind == '供应商管理':
                if not (data.get('bank_account') or '').strip() or not (data.get('name') or '').strip():
                    raise ValueError('银行收款账号和供应商名称不能为空')
                if not (data.get('address') or '').strip():
                    raise ValueError('供应商地址不能为空')
                cursor.execute('SELECT bank_account FROM supplier WHERE bank_account=%s', [data['bank_account']])
                if cursor.fetchone():
                    raise ValueError('供应商银行收款账号已存在')
                cursor.execute('SELECT bank_account FROM supplier WHERE name=%s', [data['name']])
                if cursor.fetchone():
                    raise ValueError('供应商名称已存在')
                cursor.execute(
                    'INSERT INTO supplier (bank_account,opening_bank,name,address,person,number) '
                    'VALUES (%s,%s,%s,%s,%s,%s)',
                    [data['bank_account'], data.get('opening_bank'), data['name'],
                     data.get('address'), data.get('person'), data.get('number')],
                )
            elif kind == '合同管理':
                if not (data.get('id') or '').strip() or not (data.get('contract_name') or '').strip():
                    raise ValueError('合同编号和名称不能为空')
                if not data.get('signing_day'):
                    raise ValueError('合同签订时间不能为空')
                cursor.execute('SELECT id FROM contract WHERE id=%s', [data['id']])
                if cursor.fetchone():
                    raise ValueError('合同编号已存在')
                scale = Decimal(str(data.get('scale') or 0))
                rate = Decimal(str(data.get('rate') or 1))
                if not scale.is_finite() or scale < 0:
                    raise ValueError('合同标的规模不能为负数')
                if not rate.is_finite() or rate < 0 or rate > 1:
                    raise ValueError('中标费率必须在0到1之间')
                if data.get('deadline') and data['deadline'] < data['signing_day']:
                    raise ValueError('合同到期时间不能早于签订时间')
                cursor.execute(
                    'INSERT INTO contract '
                    '(id,contract_name,signing_day,deadline,scale,rate,contract_batch,is_active,'
                    'scale_production_done,scale_inbound_done) '
                    'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0,0)',
                    [data['id'], data['contract_name'], data['signing_day'], data.get('deadline'),
                     str(scale), str(rate), data.get('contract_batch'),
                     data.get('is_active') or 1],
                )
            elif kind in ('仓库管理', '仓库档案'):
                normalized = _normalize_warehouse_data(cursor, data)
                cursor.execute(
                    'INSERT INTO warehouses (name,address,administrator,number) '
                    'VALUES (%s,%s,%s,%s)',
                    [normalized[field] for field, _, _ in WAREHOUSE_TEXT_FIELDS],
                )
                created_id = cursor.lastrowid
                data = normalized
            elif kind == '客户管理':
                normalized = _normalize_customer_data(cursor, data)
                cursor.execute(
                    'INSERT INTO customer (customer_name,address_province,address_city,address_district,'
                    'address_details,customer_person,number) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                    [normalized[field] for field, _, _ in CUSTOMER_TEXT_FIELDS],
                )
                created_id = cursor.lastrowid
                data = normalized
            else:
                return JsonResponse({'detail': '未知的档案类型'}, status=400)
        _audit(request, 'create', kind, data.get('id') or data.get('bank_account') or created_id, data)
        result = {'ok': True}
        if kind == '客户管理':
            result.update({'id': created_id, 'customer_name': data['customer_name']})
        return JsonResponse(result)
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@login_required
def api_list_columns(request):
    """读取或保存当前用户在指定列表页的列显示、列宽及列宽锁定偏好。

    Args:
        request (HttpRequest): 当前 HTTP 请求；GET 使用 page_key 查询，POST 使用请求体提交偏好。

    Returns:
        JsonResponse: GET 返回列偏好配置，POST 返回保存结果或错误详情。
    """
    if request.method == 'GET':
        page_key = request.GET.get('page_key') or ''
        preference = ListColumnPreference.objects.filter(user=request.user, page_key=page_key).first()
        columns = []
        widths = {}
        width_locked = False
        if preference:
            try:
                columns = json.loads(preference.columns)
            except (TypeError, ValueError):
                columns = []
            if isinstance(columns, list):
                markers = set(COLUMN_PREF_MARKERS.values())
                columns = [column for column in columns if column not in markers]
            try:
                widths = json.loads(preference.widths)
            except (TypeError, ValueError):
                widths = {}
            width_locked = preference.width_locked
        return JsonResponse({'columns': columns, 'widths': widths, 'width_locked': width_locked})
    data = _json_body(request)
    page_key = str(data.get('page_key') or '').strip()
    columns = data.get('columns')
    if not page_key or not isinstance(columns, list):
        return JsonResponse({'detail': '参数错误'}, status=400)
    preference = ListColumnPreference.objects.filter(user=request.user, page_key=page_key).first()
    widths = data.get('widths')
    if widths is None:
        widths = {}
        if preference:
            try:
                widths = json.loads(preference.widths)
            except (TypeError, ValueError):
                widths = {}
    if not isinstance(widths, dict):
        return JsonResponse({'detail': '列宽参数错误'}, status=400)
    width_locked = data.get('width_locked')
    if width_locked is None:
        width_locked = preference.width_locked if preference else False
    if not isinstance(width_locked, bool):
        return JsonResponse({'detail': '列宽锁定参数错误'}, status=400)
    marker = COLUMN_PREF_MARKERS.get(page_key)
    if marker and marker not in columns:
        columns = [*columns, marker]
    ListColumnPreference.objects.update_or_create(
        user=request.user, page_key=page_key,
        defaults={
            'columns': json.dumps(columns, ensure_ascii=False),
            'widths': json.dumps(widths, ensure_ascii=False),
            'width_locked': width_locked,
        },
    )
    return JsonResponse({'ok': True})


@login_required
def api_product_options(request):
    """分页返回上架产品选项，支持按关键字搜索及按合同约束过滤。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数中包含 q、page、page_size，可选 contract_id。

    Returns:
        JsonResponse: 产品选项列表、分页信息或错误详情。
    """
    q, page, page_size = _page_args(request)
    where = ['p.is_on_the_shelf=1']
    params = []
    join_sql = ''
    contract_id = request.GET.get('contract_id')
    if contract_id is not None:
        contract_id = contract_id.strip()
        if not contract_id:
            return JsonResponse({'results': [], 'total': 0, 'page': page, 'page_size': page_size})
        join_sql = ' JOIN relationship_contract_constraint cc ON cc.product_id=p.id AND cc.contract_id=%s'
        params.append(contract_id)
    if q:
        like = f'%{q}%'
        where.append('(p.id LIKE %s OR p.name LIKE %s OR p.product_model LIKE %s)')
        params.extend([like, like, like])
    sql_where = ' AND '.join(where)
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM product p{join_sql} WHERE {sql_where}', params)[0]['total']
        rows = business_rows(
            f'SELECT p.id, p.name, p.product_model FROM product p{join_sql} WHERE {sql_where} '
            'ORDER BY p.id DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_supplier_options(request):
    """分页返回供应商选项，支持按银行收款账号或供应商名称关键字模糊搜索及按合同过滤。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数中包含 q、page、page_size，可选 contract_id。

    Returns:
        JsonResponse: 供应商选项列表、分页信息或错误详情。
    """
    q, page, page_size = _page_args(request)
    where = []
    params = []
    join_sql = ''
    contract_id = request.GET.get('contract_id')
    if contract_id is not None:
        contract_id = contract_id.strip()
        if not contract_id:
            return JsonResponse({'results': [], 'total': 0, 'page': page, 'page_size': page_size})
        join_sql = ' JOIN relationship_supply rs ON rs.supplier_bank_account=s.bank_account AND rs.contract_id=%s'
        params.append(contract_id)
    if q:
        like = f'%{q}%'
        where.append('(s.bank_account LIKE %s OR s.name LIKE %s)')
        params.extend([like, like])
    sql_where = ' WHERE ' + ' AND '.join(where) if where else ''
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM supplier s{join_sql}{sql_where}', params)[0]['total']
        rows = business_rows(
            f'SELECT s.bank_account, s.name FROM supplier s{join_sql}{sql_where} '
            'ORDER BY s.bank_account DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_contract_options(request):
    """分页返回生效合同选项，支持按合同编号、名称或批次关键字模糊搜索。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数中包含 q、page 和 page_size。

    Returns:
        JsonResponse: 合同选项列表、分页信息或错误详情。
    """
    q, page, page_size = _page_args(request)
    where = ['is_active=1']
    params = []
    if q:
        like = f'%{q}%'
        where.append('(id LIKE %s OR contract_name LIKE %s OR contract_batch LIKE %s)')
        params.extend([like, like, like])
    sql_where = ' AND '.join(where)
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM contract WHERE {sql_where}', params)[0]['total']
        rows = business_rows(
            f'SELECT id, contract_name FROM contract WHERE {sql_where} '
            'ORDER BY id DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_production_options(request):
    """分页返回生产订单选项，支持按生产订单编号关键字模糊搜索。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数中包含 q、page、page_size。

    Returns:
        JsonResponse: 生产订单选项列表、分页信息或错误详情。
    """
    q, page, page_size = _page_args(request)
    where = ' WHERE id LIKE %s' if q else ''
    params = [f'%{q}%'] if q else []
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM relationship_production{where}', params)[0]['total']
        rows = business_rows(
            f'SELECT id FROM relationship_production{where} ORDER BY id DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_warehouses_options(request):
    """分页返回仓库选项，支持按仓库名称或编号关键字模糊搜索。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数中包含 q、page、page_size。

    Returns:
        JsonResponse: 仓库选项列表、分页信息或错误详情。
    """
    q, page, page_size = _page_args(request)
    where = ' WHERE (id LIKE %s OR name LIKE %s)' if q else ''
    params = [f'%{q}%', f'%{q}%'] if q else []
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM warehouses{where}', params)[0]['total']
        rows = business_rows(
            f'SELECT id, name FROM warehouses{where} ORDER BY id DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_customer_options(request):
    """分页返回客户选项，支持按客户名称或客户编号关键字模糊搜索。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数中包含 q、page、page_size。

    Returns:
        JsonResponse: 客户选项列表、分页信息或错误详情。
    """
    q, page, page_size = _page_args(request)
    where = ' WHERE (customer_name LIKE %s OR id LIKE %s)' if q else ''
    params = [f'%{q}%', f'%{q}%'] if q else []
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM customer{where}', params)[0]['total']
        rows = business_rows(
            f'SELECT id, customer_name FROM customer{where} ORDER BY id DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_region_options(request):
    """分页返回地区选项，支持按父级编号过滤及按名称、拼音、首字母关键字模糊搜索。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数包含可选的 pid、q、page、page_size。

    Returns:
        JsonResponse: 地区选项列表、分页信息或错误详情。
    """
    pid = (request.GET.get('pid') or '').strip()
    q, page, page_size = _page_args(request)
    where = []
    params = []
    if pid:
        if not pid.isdigit():
            return JsonResponse({'detail': '地区编号无效'}, status=400)
        where.append('pid=%s')
        params.append(int(pid))
    else:
        where.append('level=1')
    if q:
        like = f'%{q}%'
        where.append('(name LIKE %s OR pinyin LIKE %s OR first LIKE %s)')
        params.extend([like, like, like])
    sql_where = ' WHERE ' + ' AND '.join(where)
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM region{sql_where}', params)[0]['total']
        rows = business_rows(
            f'SELECT id, name FROM region{sql_where} ORDER BY id LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_sales_options(request):
    """分页返回销售订单选项，支持按销售订单编号或下单时间关键字模糊搜索。

    Args:
        request (HttpRequest): 当前 HTTP 请求，查询参数中包含 q、page、page_size。

    Returns:
        JsonResponse: 销售订单选项列表、分页信息或错误详情。
    """
    q, page, page_size = _page_args(request)
    where = ' WHERE (id LIKE %s OR sales_date LIKE %s)' if q else ''
    params = [f'%{q}%', f'%{q}%'] if q else []
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM relationship_sales{where}', params)[0]['total']
        rows = business_rows(
            f'SELECT id FROM relationship_sales{where} ORDER BY id DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_contract_details(request, contract_id):
    """返回指定合同的基本信息、关联供应商列表和产品约束明细。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        contract_id (str): 合同编号。

    Returns:
        JsonResponse: 合同详情、供应商、产品约束或错误详情。
    """
    try:
        contracts = business_rows(
            'SELECT id, contract_name, signing_day, deadline, scale, rate, contract_batch, is_active '
            'FROM contract WHERE id=%s',
            [contract_id],
        )
        if not contracts:
            return JsonResponse({'detail': '合同不存在'}, status=404)
        suppliers = business_rows(
            'SELECT s.bank_account, s.name FROM relationship_supply rs '
            'JOIN supplier s ON s.bank_account=rs.supplier_bank_account '
            'WHERE rs.contract_id=%s ORDER BY s.bank_account ASC',
            [contract_id],
        )
        constraints = business_rows(
            'SELECT rc.product_id, p.name AS product_name, rc.price_limit, rc.cost_per_unit '
            'FROM relationship_contract_constraint rc JOIN product p ON p.id=rc.product_id '
            'WHERE rc.contract_id=%s ORDER BY rc.product_id ASC',
            [contract_id],
        )
        return JsonResponse({'contract': contracts[0], 'suppliers': suppliers, 'constraints': constraints})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


def _filter_options(sql, value_key='value', label_key='label'):
    """执行给定 SQL 查询并将结果转换为下拉筛选选项，查询异常时返回空列表。

    Args:
        sql (str): 用于查询选项的 SQL 语句。
        value_key (str): 选项值字段名。
        label_key (str): 选项显示名字段名。

    Returns:
        list[tuple[str, str]]: 由选项值和显示名组成的二元组列表。
    """
    try:
        rows = business_rows(sql)
    except Exception:
        rows = []
    return [(str(row[value_key]), str(row[label_key])) for row in rows]


def _relation_page(request, active, title, select_sql, from_sql, search_columns,
                   filter_column=None, filter_options=None, date_column=None,
                   delete_kind=None, id_key=None):
    """基于通用 SQL 列表上下文渲染关系型业务列表页面，并传递删除权限与主键配置。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        active (str): 当前页面标识，用于查询列配置和列偏好。
        title (str): 页面标题。
        select_sql (str): 列表数据查询字段 SQL。
        from_sql (str): 列表数据表及固定条件 SQL。
        search_columns (list[str]): 支持模糊搜索的列名列表。
        filter_column (str或None): 下拉筛选对应的数据库列。
        filter_options (list或None): 下拉筛选选项。
        date_column (str或None): 日期范围过滤对应的数据库列。
        delete_kind (str或None): 删除业务类型。
        id_key (str或None): 用于行操作的记录标识字段。

    Returns:
        HttpResponse: 渲染后的关系型业务列表页面。
    """
    context = _sql_list_context(
        request, active, title, select_sql, from_sql, LIST_COLUMNS[active],
        search_columns, filter_column=filter_column, filter_options=filter_options,
        date_column=date_column,
        delete_kind=delete_kind,
        can_delete=bool(delete_kind and _can_delete(request, delete_kind)),
        id_key=id_key,
    )
    return render_list(request, 'business/relation.html', context)


def _can_delete(request, kind):
    """检查当前请求角色是否允许删除指定业务类型的数据。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        kind (str): 业务类型。

    Returns:
        bool: 当前角色具有删除权限时返回 True，否则返回 False。
    """
    return role_code_for(request) in DELETE_KIND_ROLES.get(kind, ())


def _delete_placeholders(cursor, table, key, ids):
    """在指定数据库游标上按主键集合批量删除目标表记录。

    Args:
        cursor (Cursor): business 数据库游标。
        table (str): 要删除记录的数据表名。
        key (str): 用于匹配的列名。
        ids (list): 要删除的主键值列表。
    """
    placeholders = ','.join(['%s'] * len(ids))
    cursor.execute(f'DELETE FROM {table} WHERE {key} IN ({placeholders})', ids)


def _json_safe(value):
    """递归将 Decimal、日期时间、字典和列表等对象转换为可 JSON 序列化形式。

    Args:
        value (object): 待转换的值。

    Returns:
        object: JSON 可序列化的值。
    """
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def _record_where(config, record_id):
    """根据记录类型配置将复合主键标识拆分为 SQL WHERE 条件和参数列表。

    Args:
        config (dict): 记录类型配置，包含主键 keys。
        record_id (str): 记录标识，复合主键使用竖线分隔。

    Returns:
        tuple[str, list[str]]: WHERE 条件字符串和参数列表。

    Raises:
        ValueError: 记录标识拆分后的数量与配置主键数量不一致。
    """
    values = [part for part in str(record_id or '').split('|') if part != '']
    if len(values) != len(config['keys']):
        raise ValueError('记录标识无效')
    return ' AND '.join(f'{key}=%s' for key in config['keys']), values


def _can_edit_record(request, kind):
    """检查当前请求角色是否允许编辑或删除指定记录类型，用户类型使用专门的用户管理权限判断。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        kind (str): 记录类型。

    Returns:
        bool: 当前角色具有编辑权限时返回 True，否则返回 False。
    """
    if kind == 'users':
        return _can_manage_users(request)
    return _role_for_request(request) in RECORD_EDIT_ROLES.get(kind, ())


def _page_args(request):
    """解析选项接口的搜索关键字、页码和每页条数，并限制分页参数范围。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        tuple[str, int, int]: 搜索关键字、规范化页码和每页条数。
    """
    try:
        page = int(request.GET.get('page') or 1)
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(request.GET.get('page_size') or 10)
    except (TypeError, ValueError):
        page_size = 10
    return (request.GET.get('q') or '').strip(), max(1, page), min(max(1, page_size), 50)




def _sort_state(request, allowed_fields):
    """校验请求中的排序字段和排序方向，返回规范化排序状态。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        allowed_fields (dict): 排序键到安全 SQL 字段名的映射。

    Returns:
        dict或None: 排序状态字典；排序字段非法时返回 None。
    """
    key = (request.GET.get('sort') or '').strip()
    if key not in allowed_fields:
        return None
    field = allowed_fields[key]
    if not isinstance(field, str) or not field.replace('_', '').isalnum():
        return None
    order = (request.GET.get('order') or '').lower()
    if order not in ('asc', 'desc'):
        order = 'asc'
    return {'key': key, 'field': field, 'order': order}


def _sql_order_clause(request, all_columns, fallback_order_sql):
    """根据请求排序参数生成 SQL ORDER BY 子句，非法排序时沿用默认排序。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        all_columns (list[tuple]): 列表列定义。
        fallback_order_sql (str): 默认排序 SQL。

    Returns:
        tuple[str, dict或None]: 排序 SQL 和排序状态。
    """
    state = _sort_state(request, {key: key for key, _ in all_columns})
    if not state:
        return fallback_order_sql, None
    return f"ORDER BY {state['field']} {state['order'].upper()}", state


def _list_page_args(request):
    """解析列表页分页参数，校验每页条数白名单并将结果写入会话。

    Args:
        request (HttpRequest): 当前 HTTP 请求。

    Returns:
        tuple[int, int]: 规范化页码和每页条数。
    """
    try:
        page = max(1, int(request.GET.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(request.GET.get('page_size') or request.session.get('list_page_size', 15))
    except (TypeError, ValueError):
        page_size = 15
    if page_size not in PAGE_SIZE_CHOICES:
        page_size = 15
    request.session['list_page_size'] = page_size
    return page, page_size


LEGACY_COLUMN_KEYS = {
    'inventory': {'product_id', 'warehouses_id', 'inventory_amount'},
}
COLUMN_PREF_MARKERS = {
    'inventory': '__inventory_v2',
}


def _visible_columns(request, page_key, all_columns):
    """读取当前用户的列表列偏好并合并固定列，返回当前页面应显示的列。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        page_key (str): 列表页标识。
        all_columns (list[tuple]): 页面全部可选列定义。

    Returns:
        list[tuple]: 当前用户可见的列定义。
    """
    preference = ListColumnPreference.objects.filter(user=request.user, page_key=page_key).first()
    if preference:
        try:
            keys = json.loads(preference.columns)
        except (TypeError, ValueError):
            keys = None
        if isinstance(keys, list):
            selected = set(keys) | set(FIXED_COLUMNS.get(page_key, ()))
            legacy_keys = LEGACY_COLUMN_KEYS.get(page_key)
            if legacy_keys and selected and legacy_keys.issuperset(selected):
                # 旧版列偏好（仅包含已下线或原有旧列键）自动补入新增列，并保留用户原有隐藏选择。
                selected |= {column[0] for column in all_columns} - legacy_keys
                marker = COLUMN_PREF_MARKERS.get(page_key)
                if marker:
                    selected.add(marker)
                ListColumnPreference.objects.filter(pk=preference.pk).update(
                    columns=json.dumps(sorted(selected), ensure_ascii=False),
                )
            visible = [column for column in all_columns if column[0] in selected]
            if visible:
                return visible
    return all_columns


def _column_widths(request, page_key):
    """读取当前用户在指定列表页保存的列宽配置，缺失或解析失败时返回空字典。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        page_key (str): 列表页标识。

    Returns:
        dict: 列名到列宽值的映射。
    """
    preference = ListColumnPreference.objects.filter(user=request.user, page_key=page_key).first()
    if preference:
        try:
            widths = json.loads(preference.widths)
            if isinstance(widths, dict):
                return widths
        except (TypeError, ValueError):
            pass
    return {}


def _column_width_locked(request, page_key):
    """读取当前用户在指定列表页的列宽锁定偏好。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        page_key (str): 列表页标识。

    Returns:
        bool: 用户锁定列宽时返回 True，否则返回 False。
    """
    preference = ListColumnPreference.objects.filter(user=request.user, page_key=page_key).first()
    return bool(preference and preference.width_locked)


def _pagination_info(page, page_size, total):
    """根据当前页码、每页条数和总记录数构造分页信息字典。

    Args:
        page (int): 当前页码。
        page_size (int): 每页条数。
        total (int): 总记录数。

    Returns:
        dict: 包含页码、每页条数、总数和总页数的分页信息。
    """
    return {
        'page': page,
        'page_size': page_size,
        'total': int(total),
        'total_pages': max(1, (int(total) + page_size - 1) // page_size),
    }


def _sql_filter_args(request, search_columns, filter_column, date_column):
    """根据搜索关键字、筛选值、日期起止参数构造 SQL 过滤条件、参数和查询状态。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        search_columns (list[str]): 支持模糊搜索的列名列表。
        filter_column (str或None): 普通筛选对应的数据库列。
        date_column (str或None): 日期范围过滤对应的数据库列。

    Returns:
        tuple[str, list, dict]: WHERE 条件片段、SQL 参数和查询状态字典。
    """
    # 列名来自配置白名单，用户输入仅作为 %s 参数绑定，避免 SQL 注入。
    clauses = []
    params = []
    query = (request.GET.get('q') or '').strip()
    if query and search_columns:
        clauses.append('(' + ' OR '.join(f'{column} LIKE %s' for column in search_columns) + ')')
        params.extend([f'%{query}%'] * len(search_columns))
    filter_value = (request.GET.get('filter') or '').strip()
    if filter_value and filter_value != 'all' and filter_column:
        clauses.append(f'{filter_column}=%s')
        params.append(filter_value)
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()
    if date_from and date_column:
        clauses.append(f'{date_column}>=%s')
        params.append(date_from)
    if date_to and date_column:
        clauses.append(f'{date_column}<=%s')
        params.append(date_to)
    return ' AND '.join(clauses), params, {
        'q': query, 'filter': filter_value, 'date_from': date_from, 'date_to': date_to,
    }


def _sql_list_context(request, page_key, title, select_sql, from_sql, all_columns,
                      search_columns, filter_column=None, filter_options=None, date_column=None,
                      extra_params=None, **extra):
    """构造 SQL 驱动列表页的统一模板上下文，包括查询、过滤、排序、分页、列偏好和附加参数。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        page_key (str): 列表页标识。
        title (str): 页面标题。
        select_sql (str): 查询字段 SQL。
        from_sql (str): 数据表及固定条件 SQL。
        all_columns (list[tuple]): 全部列定义。
        search_columns (list[str]): 支持模糊搜索的列名列表。
        filter_column (str或None): 下拉筛选对应的数据库列。
        filter_options (list或None): 下拉筛选选项。
        date_column (str或None): 日期范围过滤对应的数据库列。
        extra_params (list或None): 追加到统计和列表查询中的 SQL 参数。
        **extra (dict): 需要覆盖或追加到模板上下文的键值对。

    Returns:
        dict: 列表页模板上下文。
    """
    page, page_size = _list_page_args(request)
    filter_clause, params, query_state = _sql_filter_args(request, search_columns, filter_column, date_column)
    order_sql, sort_state = _sql_order_clause(request, all_columns, default_order_sql(page_key))
    default_state = default_sort_state(page_key)
    prefix = ' WHERE ' if ' WHERE ' not in from_sql else ' AND '
    where_sql = (prefix + filter_clause) if filter_clause else ''
    all_params = list(extra_params or []) + params
    try:
        total = business_rows(f'SELECT COUNT(*) AS total {from_sql}{where_sql}', all_params)[0]['total']
        rows = business_rows(
            f'{select_sql} {from_sql}{where_sql} {order_sql} LIMIT %s OFFSET %s',
            all_params + [page_size, (page - 1) * page_size],
        )
    except Exception:
        rows, total = [], 0
    visible = _visible_columns(request, page_key, all_columns)
    context = base_context(request, page_key)
    context.update({
        'title': title,
        'page_key': page_key,
        'visible_column_keys': ','.join(column[0] for column in visible),
        'fixed_column_keys': ','.join(FIXED_COLUMNS.get(page_key, ())),
        'sort_key': sort_state['key'] if sort_state else '',
        'sort_order': sort_state['order'] if sort_state else '',
        'default_sort_key': default_state['key'] if default_state else '',
        'default_sort_order': default_state['order'] if default_state else '',
        'column_widths_json': json.dumps(_column_widths(request, page_key), ensure_ascii=False),
        'column_width_locked': _column_width_locked(request, page_key),
        'rows': rows,
        'columns': visible,
        'all_columns': all_columns,
        'all_columns_json': json.dumps(
            [column for column in all_columns if column[0] not in HIDDEN_MENU_COLUMNS.get(page_key, ())],
            ensure_ascii=False,
        ),
        'pagination': _pagination_info(page, page_size, total),
        'pagination_json': json.dumps(_pagination_info(page, page_size, total), ensure_ascii=False),
        'page_size': page_size,
        'page_sizes': PAGE_SIZE_CHOICES,
        'filter_options': filter_options or [],
        'filter_options_json': json.dumps(filter_options or [], ensure_ascii=False),
        'query_state': query_state,
    })
    context.update(extra)
    return context


def _orm_list_context(request, page_key, title, rows, total, filter_options=None, query_state=None,
                      sort_state=None, **extra):
    """基于已查询出的行数据构造 ORM 风格列表页模板上下文，包括分页、列偏好、筛选状态和排序状态。

    Args:
        request (HttpRequest): 当前 HTTP 请求。
        page_key (str): 列表页标识。
        title (str): 页面标题。
        rows (list): 当前页数据行。
        total (int): 总记录数。
        filter_options (list或None): 下拉筛选选项。
        query_state (dict或None): 当前查询状态。
        sort_state (dict或None): 当前排序状态。
        **extra (dict): 需要覆盖或追加到模板上下文的键值对。

    Returns:
        dict: 列表页模板上下文。
    """
    page, page_size = _list_page_args(request)
    pagination = _pagination_info(page, page_size, total)
    visible = _visible_columns(request, page_key, LIST_COLUMNS[page_key])
    context = base_context(request, page_key)
    context.update({
        'title': title,
        'page_key': page_key,
        'visible_column_keys': ','.join(column[0] for column in visible),
        'fixed_column_keys': ','.join(FIXED_COLUMNS.get(page_key, ())),
        'sort_key': sort_state['key'] if sort_state else '',
        'sort_order': sort_state['order'] if sort_state else '',
        'default_sort_key': (default_sort_state(page_key) or {}).get('key', ''),
        'default_sort_order': (default_sort_state(page_key) or {}).get('order', ''),
        'column_widths_json': json.dumps(_column_widths(request, page_key), ensure_ascii=False),
        'column_width_locked': _column_width_locked(request, page_key),
        'rows': rows,
        'columns': visible,
        'all_columns': LIST_COLUMNS[page_key],
        'all_columns_json': json.dumps(
            [column for column in LIST_COLUMNS[page_key]
             if column[0] not in HIDDEN_MENU_COLUMNS.get(page_key, ())],
            ensure_ascii=False,
        ),
        'pagination': pagination,
        'pagination_json': json.dumps(pagination, ensure_ascii=False),
        'page_size': page_size,
        'page_sizes': PAGE_SIZE_CHOICES,
        'filter_options': filter_options or [],
        'filter_options_json': json.dumps(filter_options or [], ensure_ascii=False),
        'query_state': query_state or {'q': '', 'filter': '', 'date_from': '', 'date_to': ''},
    })
    context.update(extra)
    return context


def _normalize_supplier_keys(items):
    """规范化并校验供应关系明细中的供应商银行账号，去重后返回账号列表。

    Args:
        items (list): 供应商账号或包含 bank_account 字段的明细项。

    Returns:
        list[str]: 去重后的供应商银行账号列表。

    Raises:
        ValueError: 明细未选择供应商或同一供应商重复出现。
    """
    result = []
    seen = set()
    for item in items or []:
        key = str((item.get('bank_account') if isinstance(item, dict) else item) or '').strip()
        if not key:
            raise ValueError('供应关系明细必须选择供应商')
        if key in seen:
            raise ValueError(f'供应商{key}在明细中重复')
        seen.add(key)
        result.append(key)
    return result


def _normalize_constraint_map(items):
    """规范化并校验合同产品约束明细，返回产品编号到限价的映射。

    Args:
        items (list): 包含 product_id 和 price_limit 的合同约束明细。

    Returns:
        dict[str, Decimal]: 产品编号到两位小数限价的映射。

    Raises:
        ValueError: 明细未选择产品、产品重复或最高限价为负数。
    """
    result = {}
    for item in items or []:
        product_id = str((item.get('product_id') if isinstance(item, dict) else item) or '').strip()
        if not product_id:
            raise ValueError('合同约束明细必须选择产品')
        if product_id in result:
            raise ValueError(f'产品{product_id}在明细中重复')
        raw_price = item.get('price_limit') if isinstance(item, dict) else 0
        price_limit = Decimal(str(raw_price or 0))
        if not price_limit.is_finite() or price_limit < 0:
            raise ValueError(f'产品{product_id}的最高限价不能为负数')
        result[product_id] = price_limit.quantize(Decimal('0.01'))
    return result


def _assert_product_detail_unused(cursor, contract_id, product_id):
    """检查合同下指定产品是否已被生产、入库或出库明细引用，引用时抛错以阻止删除合同约束。

    Args:
        cursor (Cursor): business 数据库游标。
        contract_id (str): 合同编号。
        product_id (str): 产品编号。

    Raises:
        ValueError: 产品已关联生产明细、入库明细或出库明细。
    """
    cursor.execute(
        'SELECT 1 FROM production_details pd JOIN relationship_production rp '
        'ON pd.production_order_id=rp.id WHERE rp.contract_id=%s AND pd.product_id=%s LIMIT 1',
        [contract_id, product_id],
    )
    if cursor.fetchone():
        raise ValueError(f'产品{product_id}已关联生产明细，不能删除')
    cursor.execute(
        'SELECT 1 FROM inbound_details i JOIN relationship_production rp '
        'ON i.production_order_id=rp.id WHERE rp.contract_id=%s AND i.product_id=%s LIMIT 1',
        [contract_id, product_id],
    )
    if cursor.fetchone():
        raise ValueError(f'产品{product_id}已关联入库明细，不能删除')
    cursor.execute(
        'SELECT 1 FROM outbound_details WHERE contract_id=%s AND product_id=%s LIMIT 1',
        [contract_id, product_id],
    )
    if cursor.fetchone():
        raise ValueError(f'产品{product_id}已关联出库明细，不能删除')


@audit_write_failure('update', action_label='编辑')
@login_required
@require_POST
@require_roles('admin', 'super_admin')
def save_contract(request):
    """创建或更新合同头、关联供应商和产品约束，合同生效后禁止编辑头和明细，并在保存后写入审计日志。

    Args:
        request (HttpRequest): 当前 HTTP 请求，请求体中包含 contract、suppliers、constraints、原始明细和 create 标识。

    Returns:
        JsonResponse: 保存结果或错误详情。

    Raises:
        ValueError: 合同头校验失败、合同已生效、供应商或产品无效、产品未在架，或删除的产品约束仍被业务明细引用。
    """
    data = _json_body(request)
    header = data.get('contract') or {}
    create = bool(data.get('create'))
    try:
        contract_id = str(header.get('id') or '').strip()
        contract_name = str(header.get('contract_name') or '').strip()
        signing_day = str(header.get('signing_day') or '').strip()
        deadline = str(header.get('deadline') or '').strip() or None
        if not contract_id or not contract_name or not signing_day:
            raise ValueError('合同编号、名称和签订时间不能为空')
        if deadline and deadline < signing_day:
            raise ValueError('合同到期时间不能早于签订时间')
        scale = Decimal(str(header.get('scale') or 0))
        rate = Decimal(str(header.get('rate') or 1))
        if not scale.is_finite() or scale < 0:
            raise ValueError('合同标的规模不能为负数')
        if not rate.is_finite() or rate < 0 or rate > 1:
            raise ValueError('中标费率必须在0到1之间')
        contract_batch = str(header.get('contract_batch') or '').strip() or None

        suppliers = _normalize_supplier_keys(data.get('suppliers'))
        old_suppliers = _normalize_supplier_keys(data.get('original_suppliers'))
        constraints = _normalize_constraint_map(data.get('constraints'))
        old_constraints = _normalize_constraint_map(data.get('original_constraints'))
        changes = {
            'header': {'op': 'create' if create else 'update', 'id': contract_id},
            'suppliers': {'added': [], 'removed': []},
            'constraints': {'added': [], 'updated': [], 'removed': []},
        }

        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            if create:
                cursor.execute('SELECT id FROM contract WHERE id=%s', [contract_id])
                if cursor.fetchone():
                    raise ValueError('合同编号已存在')
                cursor.execute(
                    'INSERT INTO contract '
                    '(id,contract_name,signing_day,deadline,scale,rate,contract_batch,is_active,'
                    'scale_production_done,scale_inbound_done) VALUES (%s,%s,%s,%s,%s,%s,%s,0,0,0)',
                    [contract_id, contract_name, signing_day, deadline, str(scale), str(rate), contract_batch],
                )
            else:
                lock = '' if connections['business'].vendor == 'sqlite' else ' FOR UPDATE'
                cursor.execute(
                    f'SELECT id,is_active,contract_name,signing_day,deadline,scale,rate,contract_batch '
                    f'FROM contract WHERE id=%s{lock}',
                    [contract_id],
                )
                current = cursor.fetchone()
                if not current:
                    raise ValueError('合同不存在')
                if int(current[1] or 0) != 0:
                    raise ValueError('合同已生效，不能编辑头和明细')
                cursor.execute(
                    'UPDATE contract SET contract_name=%s,signing_day=%s,deadline=%s,scale=%s,rate=%s,'
                    'contract_batch=%s WHERE id=%s',
                    [contract_name, signing_day, deadline, str(scale), str(rate), contract_batch, contract_id],
                )
                changes['header']['before'] = {
                    'contract_name': current[2], 'signing_day': str(current[3]), 'deadline': str(current[4] or ''),
                    'scale': str(current[5]), 'rate': str(current[6]), 'contract_batch': current[7],
                }
                changes['header']['after'] = {
                    'contract_name': contract_name, 'signing_day': signing_day, 'deadline': deadline or '',
                    'scale': str(scale), 'rate': str(rate), 'contract_batch': contract_batch,
                }

            for key in sorted(set(old_suppliers) - set(suppliers)):
                cursor.execute(
                    'SELECT 1 FROM relationship_production WHERE contract_id=%s AND supplier_bank_account=%s LIMIT 1',
                    [contract_id, key],
                )
                if cursor.fetchone():
                    raise ValueError(f'供应商{key}已关联生产订单，不能删除')
                cursor.execute(
                    'DELETE FROM relationship_supply WHERE contract_id=%s AND supplier_bank_account=%s',
                    [contract_id, key],
                )
                changes['suppliers']['removed'].append(key)
            for key in sorted(set(suppliers) - set(old_suppliers)):
                cursor.execute('SELECT bank_account FROM supplier WHERE bank_account=%s', [key])
                if not cursor.fetchone():
                    raise ValueError(f'供应商{key}不存在')
                cursor.execute(
                    'INSERT INTO relationship_supply (supplier_bank_account,contract_id) VALUES (%s,%s)',
                    [key, contract_id],
                )
                changes['suppliers']['added'].append(key)

            for product_id in sorted(set(old_constraints) - set(constraints)):
                _assert_product_detail_unused(cursor, contract_id, product_id)
                cursor.execute(
                    'DELETE FROM relationship_contract_constraint WHERE contract_id=%s AND product_id=%s',
                    [contract_id, product_id],
                )
                changes['constraints']['removed'].append(product_id)
            for product_id in sorted(set(constraints) - set(old_constraints)):
                cursor.execute('SELECT id,is_on_the_shelf FROM product WHERE id=%s', [product_id])
                product = cursor.fetchone()
                if not product:
                    raise ValueError(f'产品{product_id}不存在')
                if int(product[1] or 0) != 1:
                    raise ValueError(f'产品{product_id}当前未在架，不能新增关联')
                cursor.execute(
                    'INSERT INTO relationship_contract_constraint '
                    '(contract_id,product_id,price_limit,cost_per_unit) VALUES (%s,%s,%s,0)',
                    [contract_id, product_id, str(constraints[product_id])],
                )
                changes['constraints']['added'].append(
                    {'product_id': product_id, 'price_limit': str(constraints[product_id])}
                )
            for product_id in sorted(set(constraints) & set(old_constraints)):
                if constraints[product_id] != old_constraints[product_id]:
                    cursor.execute(
                        'UPDATE relationship_contract_constraint SET price_limit=%s '
                        'WHERE contract_id=%s AND product_id=%s',
                        [str(constraints[product_id]), contract_id, product_id],
                    )
                    changes['constraints']['updated'].append({
                        'product_id': product_id,
                        'price_limit': [str(old_constraints[product_id]), str(constraints[product_id])],
                    })

        _audit(request, 'create' if create else 'update', 'contract', contract_id, changes)
        return JsonResponse({'ok': True, 'id': contract_id})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
