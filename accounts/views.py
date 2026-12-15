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
from business.constants import PAGE_SIZE_CHOICES, RECORD_EDIT_ROLES
from business.views import (
    _list_page_args, _orm_list_context, _pagination_info, _sort_state, _visible_columns,
)
from core.constants import LIST_COLUMNS, ORM_SORT_FIELDS, UI_LANGUAGE_CHOICES, USER_ROLE_LABELS
from core.middleware import DEFAULT_IDLE_TIMEOUT_HOURS, idle_timeout_hours_for
from core.services import (
    _audit, _audit_failure, _canonical_user_role_code, _can_manage_users,
    _json_body, _parse_idle_timeout_hours, _role_assignable, _role_change_allowed,
    _role_for_request, _ui_user_role_code, _user_scope, _visible_user_queryset,
    audit_write_failure, base_context, require_roles,
)



@login_required
def users(request):
    context = base_context(request, 'users')
    if not context['can_user_admin']:
        return HttpResponseForbidden('当前角色无用户管理权限')
    page, page_size = _list_page_args(request)
    query = (request.GET.get('q') or '').strip()
    filter_value = (request.GET.get('filter') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()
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
        # 默认按创建时间增序，最早创建的用户排在前面
        order_fields = ['date_joined']
    rows = []
    for account in queryset.order_by(*order_fields)[offset:offset + page_size]:
        rows.append({
            'username': account.username,
            'name': f'{account.last_name}{account.first_name}'.strip() or '—',
            'role': account.profile.role.name if hasattr(account, 'profile') and account.profile else '未分配',
            'is_active': account.is_active,
            'idle_timeout_hours': f'{idle_timeout_hours_for(account)} 小时',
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
    return render(request, 'accounts/users.html', context)


ROLE_SNAPSHOT_LABELS = {
    'super_admin': '超级管理员', 'admin': '管理员',
    'user': '一般用户', 'guest': '游客',
}


@login_required
def audit_log(request):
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
    query = (request.GET.get('q') or '').strip()
    filter_value = (request.GET.get('filter') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()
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
        order_fields = ['-created_at', '-id']
    rows = []
    for log in queryset.order_by(*order_fields)[offset:offset + page_size]:
        if log.actor:
            actor_label = log.actor.username
        elif log.role_snapshot == 'guest':
            actor_label = f'游客@{log.ip_address or "-"}'
        else:
            actor_label = '系统'
        row = {
            'created_at': timezone.localtime(log.created_at).strftime('%Y-%m-%d %H:%M:%S'),
            'actor': actor_label,
            'role_snapshot': ROLE_SNAPSHOT_LABELS.get(log.role_snapshot, log.role_snapshot or '—'),
            'action': log.action,
            'result': log.result,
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
    return render(request, 'accounts/audit.html', context)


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
    return render(request, 'accounts/profile.html', context)


@login_required
def account_password(request):
    context = base_context(request, 'password')
    context['title'] = '密码修改'
    return render(request, 'accounts/change_password.html', context)


@login_required
def account_about(request):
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
    context = base_context(request, 'help')
    context['title'] = '帮助'
    return render(request, 'accounts/help.html', context)


@audit_write_failure('password_change', category=AuditLog.CATEGORY_SYSTEM, action_label='修改密码')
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
    _audit(request, 'password_change', 'user', user.username, {'password_changed': True},
           category=AuditLog.CATEGORY_SYSTEM, action_label='修改密码')
    return JsonResponse({'ok': True})


@audit_write_failure('language_change', category=AuditLog.CATEGORY_SYSTEM, action_label='切换语言')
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
    _audit(request, 'language_change', 'user', request.user.username, {'language': language},
           category=AuditLog.CATEGORY_SYSTEM, action_label='切换语言')
    return JsonResponse({'ok': True, 'language': language})


@login_required
@require_POST
def verify_delete_password(request):
    data = _json_body(request)
    if not request.user.check_password(str(data.get('password') or '')):
        return JsonResponse({'detail': '密码错误'}, status=403)
    return JsonResponse({'ok': True})




@audit_write_failure('user_create', category=AuditLog.CATEGORY_SYSTEM, action_label='用户新增')
@login_required
@require_POST
def create_user(request):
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
