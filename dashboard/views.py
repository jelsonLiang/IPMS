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
