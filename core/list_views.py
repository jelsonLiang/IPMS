"""列表页整页渲染与就地刷新片段响应的共用工具。

前端通过 fragment=1 请求同一列表地址，服务端复用原有模板与上下文，
仅切换 base 模板为只输出表格区域的片段 base，并返回结构化的 JSON 信封。
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string


def list_filter_params(request):
    """读取并规范化列表页共用的搜索筛选参数。"""
    return {
        key: (request.GET.get(key) or '').strip()
        for key in ('q', 'filter', 'date_from', 'date_to')
    }


def list_login_required(view_func):
    """列表页登录校验：fragment 的 AJAX 请求未登录时返回 401 JSON，其余行为保持 login_required。

    Args:
        view_func (Callable): 被装饰的列表视图函数。

    Returns:
        Callable: 装饰后的视图函数。
    """
    protected = login_required(view_func)

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if (request.GET.get('fragment') == '1'
                and request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                and not request.user.is_authenticated):
            return JsonResponse({'detail': '登录已超时，请重新登录', 'code': 'idle_timeout'}, status=401)
        return protected(request, *args, **kwargs)

    return _wrapped


def render_list(request, template, context):
    """按 fragment 参数返回整页 HTML 或就地刷新用的 JSON 片段信封。

    Args:
        request (HttpRequest): 当前请求，fragment=1 时返回片段 JSON。
        template (str): 列表页模板路径。
        context (dict): 列表页模板上下文。

    Returns:
        HttpResponse: 整页响应或片段 JSON 响应。
    """
    fragment = request.GET.get('fragment') == '1'
    context['base_template'] = 'core/list_fragment.html' if fragment else 'core/base.html'
    if not fragment:
        return render(request, template, context)

    table_html = render_to_string(template, context, request=request)
    query_state = context.get('query_state') or {}
    return JsonResponse({
        'table_html': table_html,
        'toolbar_data': {
            'q': query_state.get('q', ''),
            'filter': query_state.get('filter', ''),
            'dateFrom': query_state.get('date_from', ''),
            'dateTo': query_state.get('date_to', ''),
            'visibleColumns': context.get('visible_column_keys', ''),
            'columnWidths': context.get('column_widths_json', '{}'),
            'columnWidthLocked': 'true' if context.get('column_width_locked') else 'false',
            'pagination': context.get('pagination_json', '{}'),
            'pageKey': context.get('page_key', ''),
            'allColumns': context.get('all_columns_json', '[]'),
            'filterOptions': context.get('filter_options_json', '[]'),
            'fixedColumns': context.get('fixed_column_keys', ''),
            'defaultSortKey': context.get('default_sort_key', ''),
            'defaultSortOrder': context.get('default_sort_order', ''),
        },
        'pagination_json': context.get('pagination_json', '{}'),
        'query_state': query_state,
    })
