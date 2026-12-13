from django.contrib.auth import authenticate, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import connections, transaction
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from django.views.decorators.http import require_POST
from django.utils import timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
import json

from .models import AssistantConfig, AuditLog, DashboardTemplate, ListColumnPreference, Role, UserProfile


NAV_ITEMS = [
    ('dashboard', '数据看板', 'grid', 'overview'),
    ('products', '产品管理', 'cube', 'business'),
    ('suppliers', '供应商管理', 'building', 'business'),
    ('contracts', '合同管理', 'file', 'business'),
    ('production', '生产管理', 'gear', 'business'),
    ('inbound', '入库管理', 'download', 'business'),
    ('outbound', '出库管理', 'upload', 'business'),
    ('sales', '销售订单', 'cart', 'business'),
    ('inventory', '库存管理', 'box', 'business'),
    ('warehouses', '仓库档案', 'building', 'business'),
    ('assistants', '智能助手', 'spark', 'system'),
    ('users', '用户与权限', 'users', 'system'),
    ('audit', '审计日志', 'audit', 'system'),
]

NAV_GROUPS = [
    ('overview', '总览'),
    ('business', '业务'),
    ('system', '系统'),
]

UI_LANGUAGE_CHOICES = (
    ('zh-hans', '简体中文'),
    ('en', 'English'),
)
UI_LANGUAGE_LABELS = dict(UI_LANGUAGE_CHOICES)

LIST_COLUMNS = {
    'products': [
        ('id', '产品编号'), ('name', '产品名称'), ('product_model', '型号'),
        ('loading_batch', '上架批次'), ('price', '销售价格'), ('net_price', '销售净价'),
        ('unit', '单位'), ('is_on_the_shelf', '在架状态'),
    ],
    'suppliers': [
        ('bank_account', '银行收款账号'), ('name', '供应商名称'), ('opening_bank', '开户行'),
        ('address', '地址'), ('person', '联系人'), ('number', '联系电话'),
    ],
    'contracts': [
        ('id', '合同编号'), ('contract_name', '合同名称'), ('signing_day', '签订时间'),
        ('deadline', '到期时间'), ('scale', '标的规模'), ('rate', '中标费率'), ('is_active', '生效状态'),
    ],
    'warehouses': [
        ('id', '仓库ID'), ('name', '仓库名称'), ('address', '地址'),
        ('administrator', '仓库管理员'), ('number', '联系电话'),
    ],
    'production': [
        ('id', '生产订单编号'), ('contract_id', '合同编号'), ('supplier_bank_account', '供应商账号'),
        ('delivery_point', '交付地点'), ('sign_date', '签发时间'),
        ('agreement_delivery_time', '协定交付时间'), ('order_amount', '订单金额'),
    ],
    'inbound': [
        ('production_order_id', '生产订单编号'), ('warehouses_id', '仓库ID'),
        ('inbound_order_amount', '入库金额'), ('inbound_time', '入库时间'),
        ('consignee', '收货人'), ('reviewer', '复核人'),
    ],
    'outbound': [
        ('sale_order_id', '销售订单编号'), ('outbound_time', '出库时间'),
        ('outbound_order_amount', '出库金额'), ('outbound_order_revenue', '出库收入'),
        ('outbound_order_cost', '出库成本'), ('outbound_order_profit', '出库利润'),
    ],
    'sales': [
        ('id', '销售订单编号'), ('customer_id', '客户编号'), ('order_amount', '订单金额'),
        ('order_revenue', '订单收入'), ('sales_date', '下单时间'),
        ('invoice_date', '开票时间'), ('done_date', '完成时间'),
    ],
    'inventory': [
        ('product_id', '产品编号'), ('warehouses_id', '仓库ID'), ('inventory_amount', '库存数量'),
    ],
    'users': [
        ('username', '用户名'), ('name', '姓名'), ('role', '角色'), ('is_active', '状态'),
        ('date_joined', '创建时间'), ('last_login', '最后登录时间'),
    ],
    'audit': [
        ('created_at', '时间'), ('actor', '操作人'), ('action', '操作类型'),
        ('object_type', '业务对象'), ('object_id', '对象编号'),
    ],
}

ORM_SORT_FIELDS = {
    'users': {
        'username': 'username',
        'name': 'last_name',
        'role': 'profile__role__name',
        'is_active': 'is_active',
        'date_joined': 'date_joined',
        'last_login': 'last_login',
    },
    'audit': {
        'created_at': 'created_at',
        'actor': 'actor__username',
        'action': 'action',
        'object_type': 'object_type',
        'object_id': 'object_id',
    },
}


def role_code_for(request):
    if not request.user.is_authenticated:
        return 'guest'
    try:
        code = request.user.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        code = 'super_admin' if request.user.is_superuser else 'user'
    return 'super_admin' if code == 'superadmin' else code


def require_roles(*allowed_codes):
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            code = role_code_for(request)
            if code not in allowed_codes:
                return JsonResponse({'detail': '当前角色无此操作权限'}, status=403)
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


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


def entry(request):
    return redirect('dashboard')


@require_http_methods(['GET', 'POST'])
def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    error = ''
    if request.method == 'POST':
        user = authenticate(
            request,
            username=request.POST.get('username', '').strip(),
            password=request.POST.get('password', ''),
        )
        if user:
            login(request, user)
            request.session['ui_language'] = _ui_language(request)
            return redirect('dashboard')
        error = '用户名或密码错误'
    return render(request, 'core/login.html', {'error': error})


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


def _ui_language(request):
    language = request.session.get('ui_language') or ''
    if not language and request.user.is_authenticated:
        try:
            language = request.user.profile.language
        except (UserProfile.DoesNotExist, AttributeError):
            language = ''
    if language not in UI_LANGUAGE_LABELS:
        language = 'zh-hans'
    return language


def base_context(request, active):
    role_name = '游客'
    role_code = 'guest'
    can_manage = False
    can_system = False
    if request.user.is_authenticated:
        try:
            role_name = request.user.profile.role.name
            role_code = role_code_for(request)
        except (UserProfile.DoesNotExist, AttributeError):
            role_name = '超级管理员' if request.user.is_superuser else '一般用户'
            role_code = 'super_admin' if request.user.is_superuser else 'user'
    can_manage = role_code in ('superadmin', 'super_admin', 'admin')
    can_system = role_code in ('superadmin', 'super_admin')
    can_audit = role_code in ('superadmin', 'super_admin', 'admin')
    is_guest = not request.user.is_authenticated
    nav_items = NAV_ITEMS
    if is_guest:
        # 游客模式：仅保留数据看板，其他菜单全部隐藏
        nav_items = [item for item in NAV_ITEMS if item[0] == 'dashboard']
    elif can_system:
        # 超级管理员：全部菜单
        nav_items = NAV_ITEMS
    elif role_code == 'admin':
        # 管理员：开放审计日志，但不含用户与权限、智能助手
        nav_items = [item for item in NAV_ITEMS if item[0] not in ('users', 'assistants')]
    else:
        # 一般用户：不含系统类菜单
        nav_items = [item for item in NAV_ITEMS if item[0] not in ('users', 'audit', 'assistants')]
    nav_groups = []
    for group_key, group_label in NAV_GROUPS:
        group_items = [item for item in nav_items if item[3] == group_key]
        if group_items:
            nav_groups.append((group_key, group_label, group_items))
    language = _ui_language(request)
    return {
        'nav_items': nav_items,
        'nav_groups': nav_groups,
        'active': active,
        'role_name': role_name,
        'is_guest': is_guest,
        'can_manage': can_manage,
        'can_system': can_system,
        'can_audit': can_audit,
        'role_code': role_code,
        'ui_language': language,
        'language_label': UI_LANGUAGE_LABELS.get(language, '简体中文'),
        'language_choices': UI_LANGUAGE_CHOICES,
    }


def dashboard(request):
    context = base_context(request, 'dashboard')
    sales = safe_business_row(
        'SELECT COUNT(*) AS count, COALESCE(SUM(order_amount),0) AS amount, '
        'COALESCE(SUM(order_revenue),0) AS revenue FROM relationship_sales',
        {'count': 0, 'amount': 0, 'revenue': 0})
    outbound = safe_business_row(
        'SELECT COUNT(*) AS count, COALESCE(SUM(outbound_order_amount),0) AS amount, '
        'COALESCE(SUM(outbound_order_revenue),0) AS revenue, '
        'COALESCE(SUM(outbound_order_cost),0) AS cost, '
        'COALESCE(SUM(outbound_order_profit),0) AS profit FROM relationship_outbound',
        {'count': 0, 'amount': 0, 'revenue': 0, 'cost': 0, 'profit': 0})
    inbound = safe_business_row(
        'SELECT COUNT(*) AS count, COALESCE(SUM(inbound_order_amount),0) AS amount '
        'FROM relationship_inbound',
        {'count': 0, 'amount': 0})
    products = safe_business_row(
        'SELECT COUNT(*) AS total, SUM(is_on_the_shelf=1) AS active FROM product',
        {'total': 0, 'active': 0})
    contracts = safe_business_row(
        'SELECT COUNT(*) AS total, SUM(is_active=1) AS active, '
        'COALESCE(SUM(scale),0) AS scale, '
        'COALESCE(SUM(scale_production_done),0) AS production_done, '
        'COALESCE(SUM(scale_inbound_done),0) AS inbound_done FROM contract',
        {'total': 0, 'active': 0, 'scale': 0, 'production_done': 0, 'inbound_done': 0})
    inventory = safe_business_row(
        'SELECT COUNT(*) AS count, COALESCE(SUM(inventory_amount),0) AS amount '
        'FROM relationship_inventory WHERE inventory_amount > 0',
        {'count': 0, 'amount': 0})
    trend = safe_business_rows(
        'SELECT DATE_FORMAT(sales_date,%s) AS month, '
        'COALESCE(SUM(order_amount),0) AS amount FROM relationship_sales '
        'GROUP BY DATE_FORMAT(sales_date,%s) ORDER BY month DESC LIMIT 12',
        params=['%Y-%m', '%Y-%m'])
    trend = list(reversed(trend))
    trend_max = max([row['amount'] or 0 for row in trend], default=0)
    contract_execution = safe_business_rows(
        'SELECT id, contract_name, scale, scale_production_done, scale_inbound_done, '
        'CASE WHEN scale > 0 THEN ROUND(scale_production_done / scale * 100, 2) ELSE 0 END '
        'AS production_rate, '
        'CASE WHEN scale > 0 THEN ROUND(scale_inbound_done / scale * 100, 2) ELSE 0 END '
        'AS inbound_rate '
        'FROM contract WHERE is_active=1 ORDER BY scale_production_done DESC LIMIT 5')
    scale = float(contracts.get('scale') or 0)
    production_done = float(contracts.get('production_done') or 0)
    inbound_done = float(contracts.get('inbound_done') or 0)
    contracts['production_rate'] = round(production_done / scale * 100, 2) if scale else 0
    contracts['inbound_rate'] = round(inbound_done / scale * 100, 2) if scale else 0
    context.update({
        'sales': sales,
        'outbound': outbound,
        'inbound': inbound,
        'products': products,
        'contracts': contracts,
        'inventory': inventory,
        'trend': trend,
        'trend_max': trend_max,
        'contract_execution': contract_execution,
    })
    return render(request, 'core/dashboard.html', context)


@login_required
def products(request):
    context = _sql_list_context(
        request, 'products', '产品管理',
        'SELECT id, name, product_model, loading_batch, price, net_price, unit, is_on_the_shelf',
        'FROM product', 'ORDER BY id DESC', LIST_COLUMNS['products'],
        ['id', 'name', 'product_model'],
        delete_kind='products', can_delete=_can_delete(request, 'products'), id_key='id',
    )
    return render(request, 'core/list.html', context)


@login_required
def suppliers(request):
    context = _sql_list_context(
        request, 'suppliers', '供应商管理',
        'SELECT bank_account, opening_bank, name, address, person, number',
        'FROM supplier', 'ORDER BY name', LIST_COLUMNS['suppliers'],
        ['bank_account', 'name', 'opening_bank'],
        delete_kind='suppliers', can_delete=_can_delete(request, 'suppliers'), id_key='bank_account',
    )
    return render(request, 'core/list.html', context)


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
    return render(request, 'core/list.html', context)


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
    return render(request, 'core/relation.html', context)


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
    return render(request, 'core/list.html', context)


@login_required
def assistants(request):
    context = base_context(request, 'assistants')
    if not context['can_system']:
        return HttpResponseForbidden('当前角色无智能体管理权限')
    configs = AssistantConfig.objects.all()
    context.update({'title': '智能助手管理', 'configs': configs})
    return render(request, 'core/assistants.html', context)


@login_required
def users(request):
    if not base_context(request, 'users')['can_system']:
        return HttpResponseForbidden('当前角色无用户管理权限')
    page, page_size = _list_page_args(request)
    query = (request.GET.get('q') or '').strip()
    filter_value = (request.GET.get('filter') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()
    queryset = User.objects.select_related('profile__role').all()
    if query:
        queryset = queryset.filter(
            Q(username__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query),
        )
    if filter_value in ('active', 'inactive'):
        queryset = queryset.filter(is_active=(filter_value == 'active'))
    elif filter_value and filter_value != 'all':
        queryset = queryset.filter(profile__role__code=filter_value)
    total = queryset.count()
    offset = (page - 1) * page_size
    sort_state = _sort_state(request, ORM_SORT_FIELDS['users'])
    if sort_state:
        order_fields = [sort_state['field']]
        if sort_state['key'] == 'name':
            order_fields.append('first_name')
        if sort_state['order'] == 'desc':
            order_fields = [f'-{field}' for field in order_fields]
    else:
        # 默认按创建时间增序，最早创建的用户排在前面
        order_fields = ['date_joined']
    rows = []
    for account in queryset.order_by(*order_fields)[offset:offset + page_size]:
        rows.append({
            'username': account.username,
            'name': f'{account.last_name}{account.first_name}'.strip() or '—',
            'role': account.profile.role.name if hasattr(account, 'profile') and account.profile else '未分配',
            'is_active': account.is_active,
            'date_joined': timezone.localtime(account.date_joined).strftime('%Y-%m-%d %H:%M') if account.date_joined else '—',
            'last_login': timezone.localtime(account.last_login).strftime('%Y-%m-%d %H:%M') if account.last_login else '—',
        })
    roles = [('active', '启用'), ('inactive', '停用')]
    roles += [(role.code, role.name) for role in Role.objects.all()]
    context = _orm_list_context(
        request, 'users', '用户与权限', rows, total, roles,
        {'q': query, 'filter': filter_value, 'date_from': date_from, 'date_to': date_to},
        sort_state=sort_state, id_key='username',
    )
    return render(request, 'core/users.html', context)


@login_required
def audit_log(request):
    ctx = base_context(request, 'audit')
    if not ctx['can_audit']:
        return HttpResponseForbidden('当前角色无审计日志权限')
    page, page_size = _list_page_args(request)
    query = (request.GET.get('q') or '').strip()
    filter_value = (request.GET.get('filter') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()
    queryset = AuditLog.objects.select_related('actor').all()
    if not ctx['can_system']:
        # 管理员仅可查看一般用户与管理员的操作日志，排除超级管理员
        queryset = queryset.exclude(
            Q(actor__is_superuser=True) |
            Q(actor__profile__role__code__in=('superadmin', 'super_admin'))
        )
    audit_scope = queryset
    if query:
        queryset = queryset.filter(
            Q(action__icontains=query) | Q(object_type__icontains=query) |
            Q(object_id__icontains=query) | Q(actor__username__icontains=query),
        )
    if filter_value and filter_value != 'all':
        queryset = queryset.filter(object_type=filter_value)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    total = queryset.count()
    offset = (page - 1) * page_size
    sort_state = _sort_state(request, ORM_SORT_FIELDS['audit'])
    if sort_state:
        field = sort_state['field']
        order_fields = [f'-{field}' if sort_state['order'] == 'desc' else field, '-id']
    else:
        order_fields = ['-created_at', '-id']
    rows = []
    for log in queryset.order_by(*order_fields)[offset:offset + page_size]:
        rows.append({
            'created_at': timezone.localtime(log.created_at).strftime('%Y-%m-%d %H:%M:%S'),
            'actor': log.actor.username if log.actor else '系统',
            'action': log.action,
            'object_type': log.object_type,
            'object_id': log.object_id or '—',
        })
    object_types = sorted(audit_scope.values_list('object_type', flat=True).distinct())
    context = _orm_list_context(
        request, 'audit', '审计日志', rows, total,
        [(value, value) for value in object_types],
        {'q': query, 'filter': filter_value, 'date_from': date_from, 'date_to': date_to},
        sort_state=sort_state,
    )
    return render(request, 'core/audit.html', context)


@login_required
def account_profile(request):
    context = base_context(request, 'profile')
    user = request.user
    full_name = f'{user.last_name}{user.first_name}'.strip()
    context.update({
        'title': '用户信息',
        'account_user': user,
        'account_name': full_name or user.username,
        'account_username': user.username,
        'account_email': user.email or '—',
        'account_role': context['role_name'],
        'account_status': '启用' if user.is_active else '停用',
        'account_joined': timezone.localtime(user.date_joined).strftime('%Y-%m-%d %H:%M'),
        'account_last_login': timezone.localtime(user.last_login).strftime('%Y-%m-%d %H:%M') if user.last_login else '—',
        'account_language': context['language_label'],
    })
    return render(request, 'core/profile.html', context)


@login_required
def account_password(request):
    context = base_context(request, 'password')
    context['title'] = '密码修改'
    return render(request, 'core/change_password.html', context)


@login_required
def account_about(request):
    context = base_context(request, 'about')
    context.update({
        'title': '关于',
        'app_version': 'V1.12',
        'app_modules': '数据看板、产品、供应商、合同、生产、出入库、销售、仓储库存、智能助手、用户与权限、审计日志',
        'app_arch': 'Django + REST API + 双数据库（系统库 / 业务库）',
        'app_deploy': '私有化部署，默认服务端口 8080',
    })
    return render(request, 'core/about.html', context)


@login_required
def account_help(request):
    context = base_context(request, 'help')
    context['title'] = '帮助'
    return render(request, 'core/help.html', context)


@require_http_methods(['GET'])
def api_host_time(request):
    """返回主机（服务器）当前时间，供前端时钟校准。"""
    now = timezone.now()
    return JsonResponse({
        'epoch_ms': int(now.timestamp() * 1000),
        'iso': now.isoformat(),
        'timezone': str(timezone.get_current_timezone()),
    })


@login_required
@require_POST
def api_change_password(request):
    data = _json_body(request)
    current_password = data.get('current_password') or ''
    new_password = data.get('new_password') or ''
    confirm_password = data.get('confirm_password') or ''
    user = request.user
    if not user.check_password(current_password):
        return JsonResponse({'detail': '当前密码不正确'}, status=400)
    if not new_password:
        return JsonResponse({'detail': '请输入新密码'}, status=400)
    if new_password != confirm_password:
        return JsonResponse({'detail': '两次输入的新密码不一致'}, status=400)
    try:
        validate_password(new_password, user)
    except ValidationError as exc:
        return JsonResponse({'detail': '；'.join(exc.messages)}, status=400)
    user.set_password(new_password)
    user.save(update_fields=['password'])
    try:
        profile = user.profile
        if profile.must_change_password:
            profile.must_change_password = False
            profile.save(update_fields=['must_change_password'])
    except (UserProfile.DoesNotExist, AttributeError):
        pass
    update_session_auth_hash(request, user)
    _audit(request, 'update', 'user', user.username, {'password_changed': True})
    return JsonResponse({'ok': True})


@login_required
@require_POST
def api_change_language(request):
    data = _json_body(request)
    language = str(data.get('language') or '')
    if language not in UI_LANGUAGE_LABELS:
        return JsonResponse({'detail': '不支持的语言'}, status=400)
    request.session['ui_language'] = language
    try:
        profile = request.user.profile
        profile.language = language
        profile.save(update_fields=['language'])
    except (UserProfile.DoesNotExist, AttributeError):
        pass
    _audit(request, 'update', 'user', request.user.username, {'language': language})
    return JsonResponse({'ok': True, 'language': language})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_dashboard(request):
    try:
        return JsonResponse({
            'sales': business_rows(
                'SELECT COUNT(*) AS count, COALESCE(SUM(order_amount),0) AS amount, '
                'COALESCE(SUM(order_revenue),0) AS revenue FROM relationship_sales'
            )[0],
            'outbound': business_rows(
                'SELECT COUNT(*) AS count, COALESCE(SUM(outbound_order_amount),0) AS amount, '
                'COALESCE(SUM(outbound_order_revenue),0) AS revenue, '
                'COALESCE(SUM(outbound_order_cost),0) AS cost, '
                'COALESCE(SUM(outbound_order_profit),0) AS profit FROM relationship_outbound'
            )[0],
            'inbound': business_rows(
                'SELECT COUNT(*) AS count, COALESCE(SUM(inbound_order_amount),0) AS amount '
                'FROM relationship_inbound'
            )[0],
            'inventory': business_rows(
                'SELECT COUNT(*) AS count, COALESCE(SUM(inventory_amount),0) AS amount '
                'FROM relationship_inventory WHERE inventory_amount>0'
            )[0],
            'products': business_rows(
                'SELECT COUNT(*) AS total, COALESCE(SUM(is_on_the_shelf=1),0) AS active FROM product'
            )[0],
            'contracts': business_rows(
                'SELECT COUNT(*) AS total, COALESCE(SUM(is_active=1),0) AS active, '
                'COALESCE(SUM(scale),0) AS scale, '
                'COALESCE(SUM(scale_production_done),0) AS production_done, '
                'COALESCE(SUM(scale_inbound_done),0) AS inbound_done FROM contract'
            )[0],
            'trend': business_rows(
                'SELECT DATE_FORMAT(sales_date,%s) AS month, '
                'COALESCE(SUM(order_amount),0) AS amount FROM relationship_sales '
                'GROUP BY DATE_FORMAT(sales_date,%s) ORDER BY month DESC LIMIT 12',
                ['%Y-%m', '%Y-%m'],
            ),
        })
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_products(request):
    try:
        return JsonResponse({'results': business_rows(
            'SELECT id, name, product_model, price, is_on_the_shelf FROM product ORDER BY id DESC LIMIT 100'
        )})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=503)


def _audit(request, action, object_type, object_id, changes):
    if request.user.is_authenticated:
        AuditLog.objects.create(
            actor=request.user,
            action=action,
            object_type=object_type,
            object_id=str(object_id),
            changes=json.dumps(changes, ensure_ascii=False),
            ip_address=request.META.get('REMOTE_ADDR'),
        )


def _json_body(request):
    try:
        return json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return {}


@login_required
@require_POST
def verify_delete_password(request):
    data = _json_body(request)
    if not request.user.check_password(str(data.get('password') or '')):
        return JsonResponse({'detail': '密码错误'}, status=403)
    return JsonResponse({'ok': True})


DELETE_KIND_CONFIG = {
    'products': {'table': 'product', 'key': 'id', 'label': '产品'},
    'suppliers': {'table': 'supplier', 'key': 'bank_account', 'label': '供应商'},
    'contracts': {
        'table': 'contract', 'key': 'id', 'label': '合同',
        'cascades': [
            ('relationship_supply', 'contract_id'),
            ('relationship_contract_constraint', 'contract_id'),
            ('inventory_details', 'contract_id'),
        ],
    },
    'production': {'table': 'relationship_production', 'key': 'id', 'label': '生产订单'},
    'inbound': {'table': 'relationship_inbound', 'key': 'production_order_id', 'label': '入库单'},
    'outbound': {'table': 'relationship_outbound', 'key': 'sale_order_id', 'label': '出库单'},
    'sales': {'table': 'relationship_sales', 'key': 'id', 'label': '销售订单'},
    'warehouses': {'table': 'warehouses', 'key': 'id', 'label': '仓库'},
}

DELETE_KIND_ROLES = {
    'production': ('user', 'admin', 'super_admin'),
    'inbound': ('user', 'admin', 'super_admin'),
    'outbound': ('user', 'admin', 'super_admin'),
    'sales': ('user', 'admin', 'super_admin'),
    'products': ('admin', 'super_admin'),
    'suppliers': ('admin', 'super_admin'),
    'contracts': ('admin', 'super_admin'),
    'warehouses': ('admin', 'super_admin'),
}

DELETE_REFERENCE_CHECKS = {
    'products': [
        ('relationship_contract_constraint', 'product_id', '合同约束明细'),
        ('production_details', 'product_id', '生产明细'),
        ('inbound_details', 'product_id', '入库明细'),
        ('outbound_details', 'product_id', '出库明细'),
        ('sales_order_details', 'product_id', '销售明细'),
        ('relationship_inventory', 'product_id', '库存记录'),
    ],
    'suppliers': [
        ('relationship_supply', 'supplier_bank_account', '供应关系明细'),
        ('relationship_production', 'supplier_bank_account', '生产订单'),
    ],
    'contracts': [
        ('relationship_production', 'contract_id', '生产订单'),
        ('outbound_details', 'contract_id', '出库明细'),
    ],
    'production': [
        ('production_details', 'production_order_id', '生产明细'),
        ('relationship_inbound', 'production_order_id', '入库单'),
        ('inbound_details', 'production_order_id', '入库明细'),
    ],
    'inbound': [
        ('inbound_details', 'production_order_id', '入库明细'),
    ],
    'outbound': [
        ('outbound_details', 'sale_order_id', '出库明细'),
    ],
    'sales': [
        ('sales_order_details', 'sales_id', '销售明细'),
        ('relationship_outbound', 'sale_order_id', '出库单'),
        ('outbound_details', 'sale_order_id', '出库明细'),
    ],
    'warehouses': [
        ('relationship_inbound', 'warehouses_id', '入库单'),
        ('outbound_details', 'warehouses_id', '出库明细'),
        ('relationship_inventory', 'warehouses_id', '库存记录'),
    ],
}


RECORD_TABLE_CONFIG = {
    'products': {'table': 'product', 'keys': ('id',)},
    'suppliers': {'table': 'supplier', 'keys': ('bank_account',)},
    'contracts': {'table': 'contract', 'keys': ('id',)},
    'warehouses': {'table': 'warehouses', 'keys': ('id',)},
    'production': {'table': 'relationship_production', 'keys': ('id',)},
    'inbound': {'table': 'relationship_inbound', 'keys': ('production_order_id',)},
    'outbound': {'table': 'relationship_outbound', 'keys': ('sale_order_id',)},
    'sales': {'table': 'relationship_sales', 'keys': ('id',)},
    'inventory': {'table': 'relationship_inventory', 'keys': ('product_id', 'warehouses_id')},
}

RECORD_FIELDS = {
    'products': ('id', 'name', 'product_model', 'loading_batch', 'price', 'net_price', 'unit',
                 'is_on_the_shelf', 'description', 'is_self_developed'),
    'suppliers': ('bank_account', 'opening_bank', 'name', 'address', 'person', 'number'),
    'contracts': ('id', 'contract_name', 'signing_day', 'deadline', 'scale', 'rate',
                  'contract_batch', 'is_active'),
    'warehouses': ('id', 'name', 'address', 'administrator', 'number'),
    'production': ('id', 'contract_id', 'supplier_bank_account', 'delivery_point', 'sign_date',
                   'agreement_delivery_time', 'order_amount', 'consignor', 'reviewer', 'consignee'),
    'inbound': ('production_order_id', 'warehouses_id', 'inbound_time', 'inbound_order_amount',
                'delivery_person', 'delivery_person_number', 'consignee', 'reviewer'),
    'outbound': ('sale_order_id', 'outbound_time', 'outbound_order_amount', 'outbound_order_revenue',
                 'outbound_order_cost', 'outbound_order_profit', 'consignee', 'consignee_number',
                 'consigner', 'reviewer'),
    'sales': ('id', 'customer_id', 'order_amount', 'order_revenue', 'sales_date', 'invoice_date',
              'done_date'),
    'inventory': ('product_id', 'warehouses_id', 'inventory_amount'),
}

RECORD_DETAIL_CONFIG = {
    'production': {
        'table': 'production_details', 'key': 'production_order_id', 'amount_field': 'amount',
        'select': 'SELECT d.product_id, p.name AS product_name, d.amount FROM production_details d '
                  'LEFT JOIN product p ON p.id=d.product_id',
    },
    'inbound': {
        'table': 'inbound_details', 'key': 'production_order_id', 'amount_field': 'inbound_num',
        'select': 'SELECT d.product_id, p.name AS product_name, d.inbound_num FROM inbound_details d '
                  'LEFT JOIN product p ON p.id=d.product_id',
    },
    'sales': {
        'table': 'sales_order_details', 'key': 'sales_id', 'amount_field': 'product_amount',
        'select': 'SELECT d.product_id, p.name AS product_name, d.product_amount FROM sales_order_details d '
                  'LEFT JOIN product p ON p.id=d.product_id',
    },
    'outbound': {
        'table': 'outbound_details', 'key': 'sale_order_id', 'amount_field': 'outbound_num',
        'select': 'SELECT d.contract_id, c.contract_name, d.product_id, p.name AS product_name, '
                  'd.warehouses_id, w.name AS warehouse_name, d.outbound_num FROM outbound_details d '
                  'LEFT JOIN contract c ON c.id=d.contract_id LEFT JOIN product p ON p.id=d.product_id '
                  'LEFT JOIN warehouses w ON w.id=d.warehouses_id',
    },
}

RECORD_LABELS = {
    'products': '产品', 'suppliers': '供应商', 'contracts': '合同', 'warehouses': '仓库',
    'production': '生产订单', 'inbound': '入库单', 'outbound': '出库单', 'sales': '销售订单',
    'inventory': '库存记录', 'users': '平台用户',
}

RECORD_EDIT_ROLES = {
    'products': ('admin', 'super_admin'), 'suppliers': ('admin', 'super_admin'),
    'contracts': ('admin', 'super_admin'), 'warehouses': ('admin', 'super_admin'),
    'production': ('user', 'admin', 'super_admin'), 'inbound': ('user', 'admin', 'super_admin'),
    'outbound': ('user', 'admin', 'super_admin'), 'sales': ('user', 'admin', 'super_admin'),
    'inventory': ('user', 'admin', 'super_admin'), 'users': ('super_admin',),
}


def _can_delete(request, kind):
    return role_code_for(request) in DELETE_KIND_ROLES.get(kind, ())


def _delete_placeholders(cursor, table, key, ids):
    placeholders = ','.join(['%s'] * len(ids))
    cursor.execute(f'DELETE FROM {table} WHERE {key} IN ({placeholders})', ids)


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
    return _role_for_request(request) in RECORD_EDIT_ROLES.get(kind, ())


@login_required
def api_record_detail(request, kind, record_id):
    if kind == 'users':
        user = User.objects.using('default').filter(username=record_id).first()
        if not user:
            return JsonResponse({'detail': '用户不存在'}, status=404)
        try:
            role_code = user.profile.role.code
        except (UserProfile.DoesNotExist, AttributeError):
            role_code = 'superadmin' if user.is_superuser else 'user'
        return JsonResponse({'data': _json_safe({
            'username': user.username, 'last_name': user.last_name, 'first_name': user.first_name,
            'email': user.email, 'role': 'superadmin' if role_code in ('superadmin', 'super_admin') else role_code,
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
    try:
        with transaction.atomic(using='business'):
            cursor = connections['business'].cursor()
            if kind == 'users':
                user = User.objects.using('default').filter(username=record_id).first()
                if not user:
                    raise ValueError('用户不存在')
                user.last_name = data.get('last_name') or ''
                user.first_name = data.get('first_name') or ''
                user.email = data.get('email') or ''
                if data.get('password'):
                    user.set_password(data['password'])
                user.save(using='default')
                if data.get('role'):
                    role_code = 'super_admin' if data['role'] == 'superadmin' else data['role']
                    role = Role.objects.filter(code=role_code).first() or Role.objects.filter(code=data['role']).first()
                    if role:
                        profile, _ = UserProfile.objects.get_or_create(user=user, defaults={'role': role})
                        profile.role = role
                        profile.save(update_fields=['role'])
                _audit(request, 'update', kind, record_id, {'role': data.get('role')})
                return JsonResponse({'ok': True})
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
    try:
        if kind == 'users':
            if record_id == request.user.username:
                raise ValueError('不能删除当前登录账号')
            deleted = User.objects.using('default').filter(username=record_id).delete()[0]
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
        _audit(request, 'delete', kind, record_id, {'id': record_id})
        return JsonResponse({'ok': True})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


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


PAGE_SIZE_CHOICES = (15, 30, 50)
FIXED_COLUMNS = {
    'products': ('is_on_the_shelf',),
    'contracts': ('is_active',),
}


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


@login_required
@require_http_methods(['GET', 'POST'])
def dashboard_template(request):
    if request.method == 'POST':
        data = _json_body(request)
        template, _ = DashboardTemplate.objects.update_or_create(
            user=request.user,
            name=data.get('name', '我的看板'),
            defaults={'layout': json.dumps(data.get('layout', {}), ensure_ascii=False)},
        )
        return JsonResponse({'ok': True, 'id': template.id})
    template = DashboardTemplate.objects.filter(user=request.user).order_by('-updated_at').first()
    if not template:
        return JsonResponse({'layout': {}})
    try:
        layout = json.loads(template.layout)
    except (TypeError, json.JSONDecodeError):
        layout = {}
    return JsonResponse({'layout': layout})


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


def _role_for_request(request):
    if not request.user.is_authenticated:
        return None
    try:
        code = request.user.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        return 'super_admin' if request.user.is_superuser else 'user'
    return 'super_admin' if code == 'superadmin' else code


@login_required
@require_POST
def create_user(request):
    if _role_for_request(request) not in ('superadmin', 'super_admin'):
        return JsonResponse({'detail': '无用户管理权限'}, status=403)
    data = _json_body(request)
    if not data.get('username') or not data.get('password') or not data.get('role'):
        return JsonResponse({'detail': '用户名、密码和角色不能为空'}, status=400)
    try:
        role_code = 'super_admin' if data['role'] == 'superadmin' else data['role']
        role = Role.objects.filter(code=role_code).first() or Role.objects.filter(code=data['role']).first()
        if not role:
            return JsonResponse({'detail': '角色不存在'}, status=400)
        user = User.objects.create_user(
            username=data['username'],
            password=data['password'],
            first_name=data.get('first_name', ''),
            last_name=data.get('last_name', ''),
            email=data.get('email', ''),
        )
        UserProfile.objects.create(user=user, role=role)
        _audit(request, 'create', 'user', user.username, {'role': role.code})
        return JsonResponse({'ok': True})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)


@login_required
@require_POST
def create_assistant(request):
    if _role_for_request(request) not in ('superadmin', 'super_admin'):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    data = _json_body(request)
    if not data.get('name') or not data.get('assistant_type'):
        return JsonResponse({'detail': '助手名称和类型不能为空'}, status=400)
    config = AssistantConfig.objects.create(
        name=data['name'],
        assistant_type=data['assistant_type'],
        embed_mode=data.get('embed_mode') or 'menu',
        entry_url=data.get('entry_url') or '',
        domain_allowlist=data.get('domain_allowlist') or '',
        token_mapping=data.get('token_mapping') or '',
        enabled=data.get('enabled') in (True, 1, '1', 'true'),
    )
    _audit(request, 'create', 'assistant', config.id, data)
    return JsonResponse({'ok': True, 'id': config.id})


@login_required
@require_POST
def toggle_assistant(request, assistant_id):
    if _role_for_request(request) not in ('superadmin', 'super_admin'):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    data = _json_body(request)
    config = AssistantConfig.objects.filter(id=assistant_id).first()
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    config.enabled = data.get('enabled') in (True, 1, '1', 'true')
    config.save(update_fields=['enabled', 'updated_at'])
    _audit(request, 'update', 'assistant', assistant_id, {'enabled': config.enabled})
    return JsonResponse({'ok': True, 'enabled': config.enabled})
