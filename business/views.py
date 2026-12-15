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
    PAGE_SIZE_CHOICES, RECORD_DETAIL_CONFIG, RECORD_EDIT_ROLES, RECORD_FIELDS,
    RECORD_LABELS, RECORD_TABLE_CONFIG,
)
from .models import ListColumnPreference
from accounts.models import AuditLog, Role, UserProfile
from assistant.models import AssistantConfig
from core.constants import LIST_COLUMNS, ORM_SORT_FIELDS
from core.middleware import DEFAULT_IDLE_TIMEOUT_HOURS, idle_timeout_hours_for
from core.services import (
    _audit, _canonical_user_role_code, _can_manage_assistants, _can_manage_users,
    _json_body, _parse_idle_timeout_hours, _role_change_allowed,
    _role_for_request, _ui_user_role_code, _user_scope, _visible_user_queryset,
    audit_write_failure, base_context, business_rows, positive_decimal,
    require_roles, role_code_for, safe_business_row, safe_business_rows,
)



@login_required
def products(request):
    context = _sql_list_context(
        request, 'products', '产品管理',
        'SELECT id, name, product_model, loading_batch, price, net_price, unit, is_on_the_shelf',
        'FROM product', 'ORDER BY id DESC', LIST_COLUMNS['products'],
        ['id', 'name', 'product_model'],
        delete_kind='products', can_delete=_can_delete(request, 'products'), id_key='id',
    )
    return render(request, 'business/list.html', context)


@login_required
def suppliers(request):
    context = _sql_list_context(
        request, 'suppliers', '供应商管理',
        'SELECT bank_account, opening_bank, name, address, person, number',
        'FROM supplier', 'ORDER BY name', LIST_COLUMNS['suppliers'],
        ['bank_account', 'name', 'opening_bank'],
        delete_kind='suppliers', can_delete=_can_delete(request, 'suppliers'), id_key='bank_account',
    )
    return render(request, 'business/list.html', context)


@login_required
def contracts(request):
    context = _sql_list_context(
        request, 'contracts', '合同管理',
        'SELECT id, contract_name, signing_day, deadline, scale, rate, contract_batch, is_active',
        'FROM contract', 'ORDER BY signing_day DESC', LIST_COLUMNS['contracts'],
        ['id', 'contract_name', 'contract_batch'],
        delete_kind='contracts', can_delete=_can_delete(request, 'contracts'), id_key='id',
        is_contract=True,
    )
    return render(request, 'business/list.html', context)


@login_required
def production(request):
    return _relation_page(
        request, 'production', '生产管理',
        'SELECT id, contract_id, supplier_bank_account, delivery_point, sign_date, '
        'agreement_delivery_time, order_amount',
        'FROM relationship_production', 'ORDER BY agreement_delivery_time DESC',
        ['id', 'contract_id', 'supplier_bank_account'],
        filter_column='contract_id',
        filter_options=_filter_options('SELECT id AS value, contract_name AS label FROM contract ORDER BY contract_name'),
        date_column='agreement_delivery_time', delete_kind='production', id_key='id',
    )


@login_required
def inbound(request):
    return _relation_page(
        request, 'inbound', '入库管理',
        'SELECT production_order_id, warehouses_id, inbound_order_amount, inbound_time, consignee, reviewer',
        'FROM relationship_inbound', 'ORDER BY inbound_time DESC',
        ['production_order_id', 'consignee', 'reviewer'],
        filter_column='warehouses_id',
        filter_options=_filter_options('SELECT id AS value, name AS label FROM warehouses ORDER BY name'),
        date_column='inbound_time', delete_kind='inbound', id_key='production_order_id',
    )


@login_required
def outbound(request):
    return _relation_page(
        request, 'outbound', '出库管理',
        'SELECT sale_order_id, outbound_time, outbound_order_amount, outbound_order_revenue, '
        'outbound_order_cost, outbound_order_profit',
        'FROM relationship_outbound', 'ORDER BY outbound_time DESC',
        ['sale_order_id'], date_column='outbound_time',
        delete_kind='outbound', id_key='sale_order_id',
    )


@login_required
def sales(request):
    return _relation_page(
        request, 'sales', '销售订单',
        'SELECT id, customer_id, order_amount, order_revenue, sales_date, invoice_date, done_date',
        'FROM relationship_sales', 'ORDER BY sales_date DESC',
        ['id', 'customer_id'], date_column='sales_date',
        delete_kind='sales', id_key='id',
    )


@login_required
def inventory(request):
    return _relation_page(
        request, 'inventory', '库存管理',
        'SELECT product_id, warehouses_id, inventory_amount',
        'FROM relationship_inventory WHERE inventory_amount > 0',
        'ORDER BY inventory_amount DESC', ['product_id'],
        filter_column='warehouses_id',
        filter_options=_filter_options('SELECT id AS value, name AS label FROM warehouses ORDER BY name'),
        id_key='product_id',
    )


@login_required
def warehouses(request):
    context = _sql_list_context(
        request, 'warehouses', '仓库档案',
        'SELECT id, name, address, administrator, number',
        'FROM warehouses', 'ORDER BY id', LIST_COLUMNS['warehouses'],
        ['id', 'name', 'administrator'],
        delete_kind='warehouses', can_delete=_can_delete(request, 'warehouses'), id_key='id',
    )
    return render(request, 'business/list.html', context)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_products(request):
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
    kind = request.GET.get('kind')
    queries = {
        'contracts': 'SELECT id, contract_name FROM contract ORDER BY contract_name',
        'warehouses': 'SELECT id, name FROM warehouses ORDER BY name',
        'customers': 'SELECT id, customer_name FROM customer ORDER BY customer_name',
        'sales': 'SELECT id, sales_date FROM relationship_sales ORDER BY sales_date DESC',
        'production': 'SELECT id, contract_id FROM relationship_production ORDER BY id DESC',
    }
    if kind not in queries:
        return JsonResponse({'detail': '未知的选项类型'}, status=400)
    try:
        return JsonResponse({'results': business_rows(queries[kind])})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@audit_write_failure('delete', action_label='删除')
@login_required
@require_POST
def delete_business_rows(request):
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
        fields = ', '.join(RECORD_FIELDS[kind])
        rows = business_rows(f'SELECT {fields} FROM {config["table"]} WHERE {where}', params)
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
                if kind == 'contracts' and str(data.get('is_active') or '0') == '1':
                    cursor.execute('SELECT is_active FROM contract WHERE id=%s', params)
                    current = cursor.fetchone()
                    if current and int(current[0] or 0) == 1:
                        raise ValueError('合同已生效，请先停用后再修改')
                detail_config = RECORD_DETAIL_CONFIG.get(kind)
                if detail_config:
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
                            if not detail.get('contract_id') or not detail.get('product_id') or not detail.get('warehouses_id'):
                                raise ValueError('出库明细必须选择合同、产品和仓库')
                            normalized.append((detail['contract_id'], detail['product_id'], detail['warehouses_id'], str(amount)))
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
                            'INSERT INTO outbound_details (sale_order_id,contract_id,product_id,warehouses_id,outbound_num,detail_amount) '
                            'VALUES (%s,%s,%s,%s,%s,0)',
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
    data = _json_body(request)
    details = data.pop('details', [])
    try:
        if not data.get('id') or not data.get('contract_id') or not data.get('supplier_bank_account'):
            return JsonResponse({'detail': '订单编号、合同和供应商不能为空'}, status=400)
        if not data.get('agreement_delivery_time'):
            return JsonResponse({'detail': '协定交付时间不能为空'}, status=400)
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
            cursor.execute('SELECT id FROM relationship_production WHERE id=%s', [data['id']])
            if cursor.fetchone():
                raise ValueError('生产订单编号已存在')
            cursor.execute(
                'INSERT INTO relationship_production '
                '(id,supplier_bank_account,contract_id,delivery_point,sign_date,'
                'agreement_delivery_time,consignor,reviewer,consignee) '
                'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                [data['id'], data['supplier_bank_account'], data['contract_id'],
                 data.get('delivery_point') or None, data.get('sign_date') or None,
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
    data = _json_body(request)
    details = data.pop('details', [])
    try:
        if not data.get('sale_order_id') or not data.get('outbound_time'):
            return JsonResponse({'detail': '销售订单和出库时间不能为空'}, status=400)
        if not details:
            return JsonResponse({'detail': '请至少添加一条出库明细'}, status=400)
        normalized_details = []
        seen_keys = set()
        for detail in details:
            contract_id = (detail.get('contract_id') or '').strip()
            product_id = (detail.get('product_id') or '').strip()
            warehouses_id = detail.get('warehouses_id')
            if not contract_id or not product_id or not warehouses_id:
                raise ValueError('出库明细必须选择合同、产品和仓库')
            key = (contract_id, product_id, str(warehouses_id))
            if key in seen_keys:
                raise ValueError('相同合同、产品和仓库的出库明细不能重复')
            seen_keys.add(key)
            normalized_details.append((
                contract_id,
                product_id,
                warehouses_id,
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
            for contract_id, product_id, warehouses_id, outbound_num in normalized_details:
                cursor.execute('SELECT id,is_active FROM contract WHERE id=%s', [contract_id])
                contract = cursor.fetchone()
                if not contract:
                    raise ValueError(f'合同{contract_id}不存在')
                if int(contract[1] or 0) != 1:
                    raise ValueError(f'合同{contract_id}未生效')
                cursor.execute('SELECT id FROM product WHERE id=%s', [product_id])
                if not cursor.fetchone():
                    raise ValueError(f'产品{product_id}不存在')
                cursor.execute('SELECT id FROM warehouses WHERE id=%s', [warehouses_id])
                if not cursor.fetchone():
                    raise ValueError(f'仓库{warehouses_id}不存在')
                cursor.execute(
                    'INSERT INTO outbound_details '
                    '(sale_order_id,contract_id,product_id,warehouses_id,outbound_num,'
                    'detail_amount,detail_revenue,detail_cost,detail_profit,last_startcode,current_startcode) '
                    'VALUES (%s,%s,%s,%s,%s,0,0,0,0,0,0)',
                    [data['sale_order_id'], contract_id, product_id,
                     warehouses_id, str(outbound_num)],
                )
        _audit(request, 'create', 'outbound', data['sale_order_id'], data)
        return JsonResponse({'ok': True, 'id': data['sale_order_id']})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@audit_write_failure('create', action_label='新增')
@login_required
@require_POST
@require_roles('admin', 'super_admin')
def create_master(request):
    data = _json_body(request)
    kind = data.pop('kind', '')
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
                cursor.execute(
                    'INSERT INTO product '
                    '(id,name,product_model,description,unit,loading_batch,price,is_self_developed,is_on_the_shelf) '
                    'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    [data['id'], data['name'], data.get('product_model'), data.get('description'),
                     data.get('unit') or '套', data.get('loading_batch'), str(price),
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
            elif kind == '仓库管理':
                if not (data.get('name') or '').strip() or not (data.get('address') or '').strip():
                    raise ValueError('仓库名称和地址不能为空')
                cursor.execute('SELECT id FROM warehouses WHERE name=%s', [data['name']])
                if cursor.fetchone():
                    raise ValueError('仓库名称已存在')
                cursor.execute('SELECT id FROM warehouses WHERE address=%s', [data['address']])
                if cursor.fetchone():
                    raise ValueError('仓库地址已存在')
                if not (data.get('administrator') or '').strip():
                    raise ValueError('仓库管理员不能为空')
                cursor.execute(
                    'INSERT INTO warehouses (id,name,address,administrator,number) '
                    'VALUES (%s,%s,%s,%s,%s)',
                    [data['id'], data['name'], data.get('address'), data.get('administrator'), data.get('number')],
                )
            else:
                return JsonResponse({'detail': '未知的档案类型'}, status=400)
        _audit(request, 'create', kind, data.get('id') or data.get('bank_account'), data)
        return JsonResponse({'ok': True})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@login_required
def api_list_columns(request):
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
    q, page, page_size = _page_args(request)
    where = ['is_on_the_shelf=1']
    params = []
    if q:
        like = f'%{q}%'
        where.append('(id LIKE %s OR name LIKE %s OR product_model LIKE %s)')
        params.extend([like, like, like])
    sql_where = ' AND '.join(where)
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM product WHERE {sql_where}', params)[0]['total']
        rows = business_rows(
            f'SELECT id, name, product_model FROM product WHERE {sql_where} '
            'ORDER BY id DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_supplier_options(request):
    q, page, page_size = _page_args(request)
    where = []
    params = []
    if q:
        like = f'%{q}%'
        where.append('(bank_account LIKE %s OR name LIKE %s)')
        params.extend([like, like])
    sql_where = ' WHERE ' + ' AND '.join(where) if where else ''
    try:
        total = business_rows(f'SELECT COUNT(*) AS total FROM supplier{sql_where}', params)[0]['total']
        rows = business_rows(
            f'SELECT bank_account, name FROM supplier{sql_where} '
            'ORDER BY bank_account DESC LIMIT %s OFFSET %s',
            params + [page_size, (page - 1) * page_size],
        )
        return JsonResponse({'results': rows, 'total': int(total), 'page': page, 'page_size': page_size})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@login_required
def api_contract_details(request, contract_id):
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
    try:
        rows = business_rows(sql)
    except Exception:
        rows = []
    return [(str(row[value_key]), str(row[label_key])) for row in rows]


def _relation_page(request, active, title, select_sql, from_sql, order_sql, search_columns,
                   filter_column=None, filter_options=None, date_column=None,
                   delete_kind=None, id_key=None):
    context = _sql_list_context(
        request, active, title, select_sql, from_sql, order_sql, LIST_COLUMNS[active],
        search_columns, filter_column=filter_column, filter_options=filter_options,
        date_column=date_column,
        delete_kind=delete_kind,
        can_delete=bool(delete_kind and _can_delete(request, delete_kind)),
        id_key=id_key,
    )
    return render(request, 'business/relation.html', context)


def _can_delete(request, kind):
    return role_code_for(request) in DELETE_KIND_ROLES.get(kind, ())


def _delete_placeholders(cursor, table, key, ids):
    placeholders = ','.join(['%s'] * len(ids))
    cursor.execute(f'DELETE FROM {table} WHERE {key} IN ({placeholders})', ids)


def _json_safe(value):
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
    values = [part for part in str(record_id or '').split('|') if part != '']
    if len(values) != len(config['keys']):
        raise ValueError('记录标识无效')
    return ' AND '.join(f'{key}=%s' for key in config['keys']), values


def _can_edit_record(request, kind):
    if kind == 'users':
        return _can_manage_users(request)
    return _role_for_request(request) in RECORD_EDIT_ROLES.get(kind, ())


def _page_args(request):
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


def _sql_order_clause(request, all_columns, default_order_sql):
    state = _sort_state(request, {key: key for key, _ in all_columns})
    if not state:
        return default_order_sql, None
    return f"ORDER BY {state['field']} {state['order'].upper()}", state


def _list_page_args(request):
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


def _visible_columns(request, page_key, all_columns):
    preference = ListColumnPreference.objects.filter(user=request.user, page_key=page_key).first()
    if preference:
        try:
            keys = json.loads(preference.columns)
        except (TypeError, ValueError):
            keys = None
        if isinstance(keys, list):
            selected = set(keys) | set(FIXED_COLUMNS.get(page_key, ()))
            visible = [column for column in all_columns if column[0] in selected]
            if visible:
                return visible
    return all_columns


def _column_widths(request, page_key):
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
    preference = ListColumnPreference.objects.filter(user=request.user, page_key=page_key).first()
    return bool(preference and preference.width_locked)


def _pagination_info(page, page_size, total):
    return {
        'page': page,
        'page_size': page_size,
        'total': int(total),
        'total_pages': max(1, (int(total) + page_size - 1) // page_size),
    }


def _sql_filter_args(request, search_columns, filter_column, date_column):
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


def _sql_list_context(request, page_key, title, select_sql, from_sql, order_sql, all_columns,
                      search_columns, filter_column=None, filter_options=None, date_column=None,
                      extra_params=None, **extra):
    page, page_size = _list_page_args(request)
    filter_clause, params, query_state = _sql_filter_args(request, search_columns, filter_column, date_column)
    order_sql, sort_state = _sql_order_clause(request, all_columns, order_sql)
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
        'column_widths_json': json.dumps(_column_widths(request, page_key), ensure_ascii=False),
        'column_width_locked': _column_width_locked(request, page_key),
        'rows': rows,
        'columns': visible,
        'all_columns': all_columns,
        'all_columns_json': json.dumps(all_columns, ensure_ascii=False),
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
        'column_widths_json': json.dumps(_column_widths(request, page_key), ensure_ascii=False),
        'column_width_locked': _column_width_locked(request, page_key),
        'rows': rows,
        'columns': visible,
        'all_columns': LIST_COLUMNS[page_key],
        'all_columns_json': json.dumps(LIST_COLUMNS[page_key], ensure_ascii=False),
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
