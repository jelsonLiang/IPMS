from functools import wraps

from django.contrib.auth.models import User
from django.db.models import Q
from django.http import JsonResponse

from accounts.models import UserProfile
from .constants import ASSIGNABLE_USER_ROLE_CODES, BUILTIN_ADMIN_USERNAME, USER_ROLE_LABELS


def role_code_for(request):
    if not request.user.is_authenticated:
        return 'guest'
    try:
        code = request.user.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        code = 'super_admin' if request.user.is_superuser else 'user'
    return 'super_admin' if code == 'superadmin' else code


def _canonical_user_role_code(code):
    return 'super_admin' if code == 'superadmin' else code


def _ui_user_role_code(code):
    return 'superadmin' if code == 'super_admin' else code


def _user_role_option(code):
    ui_code = _ui_user_role_code(_canonical_user_role_code(code))
    return {'code': ui_code, 'name': USER_ROLE_LABELS.get(ui_code, ui_code)}


def _user_scope(request):
    if not request.user.is_authenticated:
        return {
            'access': False,
            'visible_roles': set(),
            'include_self': False,
            'assignable_roles': set(),
            'role_options': [],
            'can_edit_role': False,
            'is_builtin_admin': False,
            'role_code': 'guest',
        }

    role_code = role_code_for(request)
    is_builtin_admin = request.user.username == BUILTIN_ADMIN_USERNAME and request.user.is_superuser
    if is_builtin_admin:
        return {
            'access': True,
            'visible_roles': None,
            'include_self': True,
            'assignable_roles': set(ASSIGNABLE_USER_ROLE_CODES),
            'role_options': [_user_role_option(code) for code in ('superadmin', 'admin', 'user')],
            'can_edit_role': True,
            'is_builtin_admin': True,
            'role_code': 'super_admin',
        }
    if role_code == 'admin':
        return {
            'access': True,
            'visible_roles': {'user'},
            'include_self': True,
            'assignable_roles': {'user'},
            'role_options': [_user_role_option('user')],
            'can_edit_role': False,
            'is_builtin_admin': False,
            'role_code': role_code,
        }
    if role_code == 'super_admin':
        return {
            'access': True,
            'visible_roles': {'user', 'admin'},
            'include_self': True,
            'assignable_roles': {'user', 'admin'},
            'role_options': [_user_role_option('admin'), _user_role_option('user')],
            'can_edit_role': False,
            'is_builtin_admin': False,
            'role_code': role_code,
        }
    return {
        'access': False,
        'visible_roles': set(),
        'include_self': False,
        'assignable_roles': set(),
        'role_options': [],
        'can_edit_role': False,
        'is_builtin_admin': False,
        'role_code': role_code,
    }


def _visible_user_queryset(request, queryset=None):
    scope = _user_scope(request)
    users = queryset if queryset is not None else User.objects.all()
    if not scope['access']:
        return users.none()
    if scope['visible_roles'] is None:
        return users
    condition = Q(profile__role__code__in=scope['visible_roles'])
    if scope['include_self']:
        condition |= Q(username=request.user.username)
    return users.filter(condition)


def _can_manage_users(request):
    return _user_scope(request)['access']


def _can_manage_assistants(request):
    return request.user.is_authenticated


def _can_configure_shared_assistants(request):
    return _role_for_request(request) in ('superadmin', 'super_admin')


def _role_for_request(request):
    if not request.user.is_authenticated:
        return None
    try:
        code = request.user.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        return 'super_admin' if request.user.is_superuser else 'user'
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


def _role_assignable(request, role_code):
    normalized = _canonical_user_role_code(role_code)
    scope = _user_scope(request)
    if not scope['access']:
        return False
    if normalized == 'super_admin':
        return scope['is_builtin_admin']
    return normalized in scope['assignable_roles']


def _role_change_allowed(request, target_username, role_code):
    if not _role_assignable(request, role_code):
        return False
    if request.user.username == target_username:
        return False
    try:
        target = User.objects.select_related('profile__role').get(username=target_username)
    except User.DoesNotExist:
        return False
    try:
        target_code = target.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        target_code = 'super_admin' if target.is_superuser else 'user'
    target_code = _canonical_user_role_code(target_code)
    if target_code == 'super_admin' and not _user_scope(request)['is_builtin_admin']:
        return False
    return True
