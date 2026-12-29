"""实现用户管理、操作日志、账户信息、密码与语言设置等视图。"""

from django.contrib.auth import authenticate, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods
from decimal import Decimal, InvalidOperation
import json

from .models import AuditLog, Role, UserProfile
from assistant.services import _visible_assistants
from business.constants import PAGE_SIZE_CHOICES, RECORD_EDIT_ROLES
from business.views import (
    _list_page_args, _orm_list_context, _pagination_info, _sort_state, _visible_columns,
)
from core.constants import (
    DEFAULT_SORT_CONFIG, LIST_COLUMNS, ORM_SORT_FIELDS, UI_LANGUAGE_CHOICES, USER_ROLE_LABELS,
)
from core.list_views import list_filter_params, list_login_required, render_list
from core.middleware import DEFAULT_IDLE_TIMEOUT_HOURS
from core.services import (
    _audit, _audit_failure, _canonical_user_role_code, _can_manage_users,
    _json_body, _parse_idle_timeout_hours, _role_assignable, _role_change_allowed,
    _role_for_request, _ui_user_role_code, _user_scope, _visible_user_queryset,
    audit_write_failure, base_context, require_roles,
)


def _default_order_fields(page_key):
    """按统一默认排序配置生成 ORM 查询的排序字段列表。

    Args:
        page_key (str): 列表页标识。

    Returns:
        list[str]: 可直接传入 order_by 的字段列表。
    """
    fields = []
    for key, direction in DEFAULT_SORT_CONFIG[page_key]:
        field = ORM_SORT_FIELDS[page_key].get(key, key)
        fields.append(f'-{field}' if direction == 'desc' else field)
    return fields


@list_login_required
def users(request):
    """展示带搜索、筛选、排序和分页的用户与权限管理页面。

    Args:
        request: 当前 HTTP 请求，包含查询参数和登录用户。

    Returns:
        HttpResponse: 用户管理页面，或当前角色无权限时的拒绝响应。
    """
    context = base_context(request, 'users')
    if not context['can_user_admin']:
        return HttpResponseForbidden('当前角色无用户管理权限')
    page, page_size = _list_page_args(request)
    filters = list_filter_params(request)
    query = filters['q']
    filter_value = filters['filter']
    date_from = filters['date_from']
    date_to = filters['date_to']
    queryset = _visible_user_queryset(request, User.objects.select_related('profile__role').all())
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
        order_fields = _default_order_fields('users')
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
    scope = _user_scope(request)
    all_roles = list(Role.objects.all())
    if scope['visible_roles'] is None:
        visible_role_codes = {role.code for role in all_roles}
    else:
        visible_role_codes = set(scope['visible_roles'])
        if scope['include_self']:
            visible_role_codes.add(scope['role_code'])
    roles = [('active', '启用'), ('inactive', '停用')]
    roles += [(role.code, role.name) for role in all_roles if role.code in visible_role_codes]
    context.update(_orm_list_context(
        request, 'users', '用户与权限', rows, total, roles,
        {'q': query, 'filter': filter_value, 'date_from': date_from, 'date_to': date_to},
        sort_state=sort_state, id_key='username',
    ))
    context['user_management_config'] = {
        'role_options': scope['role_options'],
        'current_username': request.user.username,
        'can_edit_role': scope['can_edit_role'],
    }
    return render_list(request, 'accounts/users.html', context)


ROLE_SNAPSHOT_LABELS = {
    'super_admin': '超级管理员', 'admin': '管理员',
    'user': '一般用户', 'guest': '游客',
}


@list_login_required
def audit_log(request):
    """展示按角色权限过滤的业务或系统操作日志列表。

    Args:
        request: 当前 HTTP 请求，包含日志页签、查询筛选与分页参数。

    Returns:
        HttpResponse: 操作日志页面，或当前角色无权限时的拒绝响应。
    """
    ctx = base_context(request, 'audit')
    if not ctx['can_audit']:
        return HttpResponseForbidden('当前角色无操作日志权限')
    log_tab = request.GET.get('log') or 'business'
    if log_tab not in ('business', 'system'):
        log_tab = 'business'
    if log_tab == 'system' and not ctx['show_system_tab']:
        log_tab = 'business'
    is_system = log_tab == 'system'
    page_key = 'audit_system' if is_system else 'audit'
    page_title = '系统日志' if is_system else '业务日志'

    page, page_size = _list_page_args(request)
    filters = list_filter_params(request)
    query = filters['q']
    filter_value = filters['filter']
    date_from = filters['date_from']
    date_to = filters['date_to']
    queryset = AuditLog.objects.select_related('actor').all()
    role_code = ctx['role_code']
    if role_code == 'user':
        # 一般用户：仅一般用户角色的业务日志
        queryset = queryset.filter(category=AuditLog.CATEGORY_BUSINESS, role_snapshot='user')
    elif role_code == 'admin':
        # 管理员：一般用户/管理员/游客的业务+系统日志，排除超管
        queryset = queryset.filter(role_snapshot__in=('user', 'admin', 'guest'))
    else:
        # 超级管理员：全部
        pass
    # 子页分类过滤：业务日志子页不显示系统日志，反之亦然
    queryset = queryset.filter(category=(AuditLog.CATEGORY_SYSTEM if is_system else AuditLog.CATEGORY_BUSINESS))
    audit_scope = queryset
    if query:
        queryset = queryset.filter(
            Q(action__icontains=query) | Q(object_type__icontains=query) |
            Q(object_id__icontains=query) | Q(actor__username__icontains=query) |
            Q(role_snapshot__icontains=query),
        )
    if filter_value and filter_value != 'all':
        queryset = queryset.filter(object_type=filter_value)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    total = queryset.count()
    offset = (page - 1) * page_size
    sort_state = _sort_state(request, ORM_SORT_FIELDS[page_key])
    if sort_state:
        field = sort_state['field']
        order_fields = [f'-{field}' if sort_state['order'] == 'desc' else field, '-id']
    else:
        order_fields = _default_order_fields(page_key)
    rows = []
    for log in queryset.order_by(*order_fields)[offset:offset + page_size]:
        if log.actor:
            actor_label = log.actor.username
        elif log.role_snapshot == 'guest':
            actor_label = f'游客@{log.ip_address or "-"}'
        else:
            actor_label = '系统'
        result_label = log.result
        if log.result == AuditLog.RESULT_FAILURE and log.error:
            result_label = f'失败：{log.error}'
        row = {
            'created_at': timezone.localtime(log.created_at).strftime('%Y-%m-%d %H:%M:%S'),
            'actor': actor_label,
            'role_snapshot': ROLE_SNAPSHOT_LABELS.get(log.role_snapshot, log.role_snapshot or '—'),
            'action': log.action,
            'result': result_label,
        }
        if is_system:
            row['ip_address'] = log.ip_address or '—'
        else:
            row['object_type'] = log.object_type
            row['object_id'] = log.object_id or '—'
        rows.append(row)
    object_types = sorted(audit_scope.values_list('object_type', flat=True).distinct())
    context = _orm_list_context(
        request, page_key, page_title, rows, total,
        [(value, value) for value in object_types],
        {'q': query, 'filter': filter_value, 'date_from': date_from, 'date_to': date_to},
        sort_state=sort_state,
    )
    context['log_tab'] = log_tab
    context['show_system_tab'] = ctx['show_system_tab']
    return render_list(request, 'accounts/audit.html', context)


@login_required
def account_settings(request):
    """展示用户设置页，集中呈现账号资料、密码修改与语言设置。

    Args:
        request: 当前 HTTP 请求，用于获取登录用户和构建页面上下文。

    Returns:
        HttpResponse: 用户设置页面。
    """
    context = base_context(request, 'settings')
    user = request.user
    full_name = f'{user.last_name}{user.first_name}'.strip()
    context.update({
        'title': '用户设置',
        'account_user': user,
        'account_name': full_name or user.username,
        'account_username': user.username,
        'account_email': user.email or '—',
        'account_role': context['role_name'],
        'account_status': '启用' if user.is_active else '停用',
        'account_joined': timezone.localtime(user.date_joined).strftime('%Y-%m-%d %H:%M'),
        'account_last_login': timezone.localtime(user.last_login).strftime('%Y-%m-%d %H:%M') if user.last_login else '—',
        'account_language': context['language_label'],
        'current_language': context.get('ui_language', 'zh-hans'),
    })
    llm_assistants = _visible_assistants(request).filter(
        assistant_type='llm', enabled=True,
    ).order_by('name', 'id')
    context.update({
        'llm_choices': [(assistant.id, assistant.name) for assistant in llm_assistants],
        'current_default_llm': getattr(user.profile, 'default_llm_assistant_id', None),
    })
    return render(request, 'accounts/settings.html', context)


@login_required
def account_profile(request):
    """重定向旧的用户信息页到用户设置页，避免旧书签失效。

    Args:
        request: 当前 HTTP 请求。

    Returns:
        HttpResponseRedirect: 跳转到用户设置页。
    """
    return redirect('account-settings')


@login_required
def account_password(request):
    """重定向旧的密码修改页到用户设置页，避免旧书签失效。

    Args:
        request: 当前 HTTP 请求。

    Returns:
        HttpResponse: 跳转到用户设置页面。
    """
    return redirect('account-settings')


@login_required
def account_about(request):
    """展示系统版本、模块、架构和部署信息。

    Args:
        request: 当前 HTTP 请求，用于构建页面上下文。

    Returns:
        HttpResponse: 关于页面。
    """
    context = base_context(request, 'about')
    context.update({
        'title': '关于',
        'app_version': 'V1.12',
        'app_modules': '数据看板、产品、供应商、合同、生产、出入库、销售、仓储库存、智能助手、用户与权限、操作日志',
        'app_arch': 'Django + REST API + 双数据库（系统库 / 业务库）',
        'app_deploy': '私有化部署，默认服务端口 8080',
    })
    return render(request, 'accounts/about.html', context)


@login_required
def account_help(request):
    """展示系统帮助页面。

    Args:
        request: 当前 HTTP 请求，用于构建页面上下文。

    Returns:
        HttpResponse: 帮助页面。
    """
    context = base_context(request, 'help')
    context['title'] = '帮助'
    return render(request, 'accounts/help.html', context)


@audit_write_failure('password_change', category=AuditLog.CATEGORY_SYSTEM, action_label='修改密码')
@login_required
@require_POST
def api_change_password(request):
    """校验当前密码并更新登录用户密码，清除强制修改标记。

    Args:
        request: 当前 HTTP 请求，请求体包含当前密码、新密码和确认密码。

    Returns:
        JsonResponse: 修改结果，失败时返回错误原因。
    """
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
    _audit(request, 'password_change', 'user', user.username, {'password_changed': True},
           category=AuditLog.CATEGORY_SYSTEM, action_label='修改密码')
    return JsonResponse({'ok': True})


@audit_write_failure('language_change', category=AuditLog.CATEGORY_SYSTEM, action_label='切换语言')
@login_required
@require_POST
def api_change_language(request):
    """校验并切换当前界面语言，同时保存到会话和用户资料。

    Args:
        request: 当前 POST 请求，包含目标语言。

    Returns:
        JsonResponse: 切换结果，失败时返回错误原因。
    """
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
    _audit(request, 'language_change', 'user', request.user.username, {'language': language},
           category=AuditLog.CATEGORY_SYSTEM, action_label='切换语言')
    return JsonResponse({'ok': True, 'language': language})


@audit_write_failure('default_llm_change', category=AuditLog.CATEGORY_SYSTEM, action_label='设置默认大模型')
@login_required
@require_POST
def api_change_default_llm(request):
    """设置或清除当前用户的默认大模型助手。

    Args:
        request: 当前 POST 请求，包含 assistant_id（空表示清除）。

    Returns:
        JsonResponse: 设置结果，失败时返回错误原因。
    """
    data = _json_body(request)
    raw_id = str(data.get('assistant_id') or '').strip()
    assistant = None
    if raw_id:
        try:
            assistant_id = int(raw_id)
        except (TypeError, ValueError):
            return JsonResponse({'detail': '大模型助手无效'}, status=400)
        assistant = _visible_assistants(request).filter(
            id=assistant_id, assistant_type='llm', enabled=True,
        ).first()
        if not assistant:
            return JsonResponse({'detail': '大模型助手无效'}, status=400)

    try:
        profile = request.user.profile
        profile.default_llm_assistant = assistant
        profile.save(update_fields=['default_llm_assistant'])
    except (UserProfile.DoesNotExist, AttributeError):
        return JsonResponse({'detail': '用户资料不存在'}, status=400)
    _audit(request, 'default_llm_change', 'user', request.user.username, {
        'assistant_id': assistant.id if assistant else None,
        'assistant_name': assistant.name if assistant else '',
    }, category=AuditLog.CATEGORY_SYSTEM, action_label='设置默认大模型')
    return JsonResponse({
        'ok': True,
        'assistant_id': assistant.id if assistant else None,
        'assistant_name': assistant.name if assistant else '',
    })


@login_required
@require_POST
def verify_delete_password(request):
    """校验请求中提交的密码是否与当前用户密码一致。

    Args:
        request: 当前 POST 请求，包含待校验密码。

    Returns:
        JsonResponse: 校验结果，密码错误时返回 403。
    """
    data = _json_body(request)
    if not request.user.check_password(str(data.get('password') or '')):
        return JsonResponse({'detail': '密码错误'}, status=403)
    return JsonResponse({'ok': True})




@audit_write_failure('user_create', category=AuditLog.CATEGORY_SYSTEM, action_label='用户新增')
@login_required
@require_POST
def create_user(request):
    """在权限和角色约束下创建新用户及用户资料。

    Args:
        request: 当前 POST 请求，包含用户名、密码、角色及可选资料字段。

    Returns:
        JsonResponse: 创建结果，失败时返回权限或参数错误。
    """
    if not _can_manage_users(request):
        return JsonResponse({'detail': '无用户管理权限'}, status=403)
    data = _json_body(request)
    if not data.get('username') or not data.get('password') or not data.get('role'):
        return JsonResponse({'detail': '用户名、密码和角色不能为空'}, status=400)
    if not _role_assignable(request, data['role']):
        return JsonResponse({'detail': '无权创建该角色用户'}, status=403)
    try:
        idle_hours = DEFAULT_IDLE_TIMEOUT_HOURS
        if 'idle_timeout_hours' in data:
            idle_hours = _parse_idle_timeout_hours(data.get('idle_timeout_hours'))
        role_code = _canonical_user_role_code(data['role'])
        role = Role.objects.using('default').filter(code=role_code).first()
        if not role:
            return JsonResponse({'detail': '角色不存在'}, status=400)
        user = User.objects.create_user(
            username=data['username'],
            password=data['password'],
            first_name=data.get('first_name', ''),
            last_name=data.get('last_name', ''),
            email=data.get('email', ''),
        )
        UserProfile.objects.create(user=user, role=role, idle_timeout_hours=idle_hours)
        _audit(request, 'user_create', 'user', user.username, {
            'role': role.code,
            'idle_timeout_hours': idle_hours,
        }, category=AuditLog.CATEGORY_SYSTEM, action_label='用户新增')
        return JsonResponse({'ok': True})
    except Exception as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
