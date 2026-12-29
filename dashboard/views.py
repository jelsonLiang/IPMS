"""实现数据看板页面、统计接口和看板布局保存读取视图。"""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST, require_http_methods
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
import json

from .models import DashboardTemplate
from accounts.models import AuditLog
from assistant.models import SQLBotDashboard
from assistant.services import (
    _sqlbot_dashboard_json, _sync_sqlbot_dashboards, _visible_assistants,
)
from core.services import _audit, _json_body, base_context, safe_business_row, safe_business_rows



def dashboard(request):
    """汇总业务统计与 SQLBot 仪表盘信息并渲染数据看板首页。

    Args:
        request: 当前 HTTP 请求，包含看板视图与仪表盘选择参数。

    Returns:
        HttpResponse: 数据看板页面。
    """
    context = base_context(request, 'dashboard')
    if not request.user.is_authenticated and not request.session.get('guest_visit_logged'):
        _audit(request, 'guest_visit', 'auth', '', {},
               category=AuditLog.CATEGORY_SYSTEM, action_label='游客访问', actor=None)
        request.session['guest_visit_logged'] = True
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
    # 月度经营趋势：销售 / 出库 / 入库金额（近 12 个月，含跨月补齐）
    sales_trend = safe_business_rows(
        'SELECT DATE_FORMAT(sales_date,%s) AS month, '
        'COALESCE(SUM(order_amount),0) AS amount FROM relationship_sales '
        'GROUP BY DATE_FORMAT(sales_date,%s) ORDER BY month DESC LIMIT 12',
        params=['%Y-%m', '%Y-%m'])
    outbound_trend = safe_business_rows(
        'SELECT DATE_FORMAT(outbound_time,%s) AS month, '
        'COALESCE(SUM(outbound_order_amount),0) AS amount FROM relationship_outbound '
        'GROUP BY DATE_FORMAT(outbound_time,%s) ORDER BY month DESC LIMIT 12',
        params=['%Y-%m', '%Y-%m'])
    inbound_trend = safe_business_rows(
        'SELECT DATE_FORMAT(inbound_time,%s) AS month, '
        'COALESCE(SUM(inbound_order_amount),0) AS amount FROM relationship_inbound '
        'GROUP BY DATE_FORMAT(inbound_time,%s) ORDER BY month DESC LIMIT 12',
        params=['%Y-%m', '%Y-%m'])

    def _trend_index(rows):
        return {str(row['month']): float(row['amount'] or 0) for row in rows}

    sales_map = _trend_index(sales_trend)
    outbound_map = _trend_index(outbound_trend)
    inbound_map = _trend_index(inbound_trend)
    trend_months = sorted(set(sales_map) | set(outbound_map) | set(inbound_map))[-12:]
    trend_series = {
        'sales': [sales_map.get(month, 0) for month in trend_months],
        'outbound': [outbound_map.get(month, 0) for month in trend_months],
        'inbound': [inbound_map.get(month, 0) for month in trend_months],
    }
    trend_max = max(
        max(trend_series['sales'], default=0),
        max(trend_series['outbound'], default=0),
        max(trend_series['inbound'], default=0),
    )

    def _trend_points(values):
        count = len(values)
        if count < 2 or trend_max <= 0:
            return ''
        return ' '.join(
            f'{round(index * 100 / (count - 1), 2)},'
            f'{round(100 - (value / trend_max) * 100, 2)}'
            for index, value in enumerate(values)
        )

    trend_points = {
        'sales': _trend_points(trend_series['sales']),
        'outbound': _trend_points(trend_series['outbound']),
        'inbound': _trend_points(trend_series['inbound']),
    }
    trend_months = [f'{month[5:]}月' for month in trend_months]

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
    contracts['production_rate'] = min(100.0, max(0.0, contracts['production_rate']))
    contracts['inbound_rate'] = min(100.0, max(0.0, contracts['inbound_rate']))

    # 毛利率：出库利润 ÷ 出库营收
    outbound_revenue = float(outbound.get('revenue') or 0)
    margin_rate = round(float(outbound.get('profit') or 0) / outbound_revenue * 100, 2) \
        if outbound_revenue else 0

    # 库存总价值：库存数量 × 销售净价（净价缺失回退销售价）
    inventory_value = safe_business_row(
        'SELECT COALESCE(SUM(i.inventory_amount * COALESCE(p.net_price, p.price, 0)), 0) AS value '
        'FROM relationship_inventory i LEFT JOIN product p ON p.id = i.product_id '
        'WHERE i.inventory_amount > 0', {'value': 0})

    # 本月新增订单（自然月）
    month_sales_rows = safe_business_rows(
        'SELECT COUNT(*) AS count, COALESCE(SUM(order_amount), 0) AS amount '
        'FROM relationship_sales WHERE DATE_FORMAT(sales_date, %s) = DATE_FORMAT(NOW(), %s)',
        params=['%Y-%m', '%Y-%m'])
    month_sales = month_sales_rows[0] if month_sales_rows else {'count': 0, 'amount': 0}

    # 在架产品占比
    product_total = int(products.get('total') or 0)
    product_active = int(products.get('active') or 0)
    product_rate = round(product_active / product_total * 100, 2) if product_total else 0

    supplier_count = safe_business_row('SELECT COUNT(*) AS count FROM supplier', {'count': 0})
    customer_count = safe_business_row('SELECT COUNT(*) AS count FROM customer', {'count': 0})

    # 客户销售额 Top10
    top_customers = safe_business_rows(
        'SELECT COALESCE(c.customer_name, %s) AS name, '
        'COALESCE(SUM(s.order_amount), 0) AS amount '
        'FROM relationship_sales s LEFT JOIN customer c ON c.id = s.customer_id '
        'GROUP BY s.customer_id, c.customer_name ORDER BY amount DESC LIMIT 10',
        params=['未命名客户'])
    customer_max = max([float(row['amount'] or 0) for row in top_customers], default=0)

    # 仓库库存分布
    warehouse_stock = safe_business_rows(
        'SELECT COALESCE(w.name, %s) AS name, COALESCE(SUM(i.inventory_amount), 0) AS amount '
        'FROM relationship_inventory i LEFT JOIN warehouses w ON w.id = i.warehouses_id '
        'WHERE i.inventory_amount > 0 GROUP BY i.warehouses_id, w.name ORDER BY amount DESC LIMIT 8',
        params=['未命名仓库'])
    warehouse_max = max([float(row['amount'] or 0) for row in warehouse_stock], default=0)

    context.update({
        'sales': sales,
        'outbound': outbound,
        'inbound': inbound,
        'products': products,
        'contracts': contracts,
        'inventory': inventory,
        'margin_rate': margin_rate,
        'product_rate': product_rate,
        'inventory_value': inventory_value,
        'month_sales': month_sales,
        'supplier_count': supplier_count,
        'customer_count': customer_count,
        'trend_months': trend_months,
        'trend_points': trend_points,
        'top_customers': top_customers,
        'customer_max': customer_max,
        'warehouse_stock': warehouse_stock,
        'warehouse_max': warehouse_max,
        'contract_execution': contract_execution,
    })
    sqlbot_assistants = []
    sqlbot_dashboards = []
    if request.user.is_authenticated:
        sqlbot_configs = list(
            _visible_assistants(request)
            .filter(assistant_type='sqlbot', enabled=True)
            .order_by('name')
        )
        sqlbot_assistants = [
            {
                'id': config.id,
                'name': config.name,
                'default_datasource_id': getattr(config, 'default_datasource_id', ''),
            }
            for config in sqlbot_configs
        ]
        for config in sqlbot_configs:
            _sync_sqlbot_dashboards(config)
            dashboards = SQLBotDashboard.objects.filter(assistant=config, enabled=True)
            sqlbot_dashboards.extend(_sqlbot_dashboard_json(item) for item in dashboards)
    selected_dashboard_id = str(request.GET.get('dashboard_id') or '').strip()
    active_dashboard = next(
        (item for item in sqlbot_dashboards if str(item['id']) == selected_dashboard_id),
        sqlbot_dashboards[0] if sqlbot_dashboards else None,
    )
    context.update({
        'sqlbot_view': request.GET.get('view') == 'sqlbot',
        'sqlbot_assistants': sqlbot_assistants,
        'sqlbot_dashboards': sqlbot_dashboards,
        'sqlbot_dashboard': active_dashboard,
    })
    return render(request, 'dashboard/dashboard.html', context)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_dashboard(request):
    """以 JSON 返回销售、出入库、库存、产品和合同等看板统计数据。

    Args:
        request: 当前已认证请求。

    Returns:
        JsonResponse: 看板统计结果，查询失败时返回错误详情。
    """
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


@login_required
@require_http_methods(['GET', 'POST'])
def dashboard_template(request):
    """读取或保存当前用户的自定义看板布局。

    Args:
        request: 当前 HTTP 请求，POST 时包含模板名称与布局数据。

    Returns:
        JsonResponse: 保存成功返回模板编号，GET 返回布局数据。
    """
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
