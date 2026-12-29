"""实现基于角色的权限矩阵与用户可见范围控制，提供视图角色校验装饰器及角色分配、变更判断。"""

from functools import wraps

from django.contrib.auth.models import User
from django.db.models import Q
from django.http import JsonResponse

from accounts.models import UserProfile
from .constants import ASSIGNABLE_USER_ROLE_CODES, BUILTIN_ADMIN_USERNAME, USER_ROLE_LABELS


def role_code_for(request):
    """返回请求用户规范化后的角色编码，未登录用户返回 guest。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        str: guest、super_admin、admin 或 user 等角色编码。
    """
    if not request.user.is_authenticated:
        return 'guest'
    try:
        code = request.user.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        code = 'super_admin' if request.user.is_superuser else 'user'
    return 'super_admin' if code == 'superadmin' else code


def _canonical_user_role_code(code):
    """将界面使用的 superadmin 角色编码统一规范化为 super_admin。

    Args:
        code (str): 原始角色编码。

    Returns:
        str: 规范化后的角色编码。
    """
    return 'super_admin' if code == 'superadmin' else code


def _ui_user_role_code(code):
    """将内部 super_admin 角色编码转换为界面使用的 superadmin。

    Args:
        code (str): 内部角色编码。

    Returns:
        str: 界面展示用角色编码。
    """
    return 'superadmin' if code == 'super_admin' else code


def _user_role_option(code):
    """生成角色下拉选项，包含编码与中文显示名称。

    Args:
        code (str): 角色编码。

    Returns:
        dict: 包含 code 与 name 两个键的角色选项字典。
    """
    ui_code = _ui_user_role_code(_canonical_user_role_code(code))
    return {'code': ui_code, 'name': USER_ROLE_LABELS.get(ui_code, ui_code)}


def _user_scope(request):
    """根据请求用户的角色生成用户管理权限范围矩阵，控制可见角色、可分配角色、是否包含自身及能否编辑角色。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        dict: 包含 access、visible_roles、include_self、assignable_roles、role_options、can_edit_role、is_builtin_admin 与 role_code 的权限范围字典。
    """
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
    # 内置管理员绕过角色矩阵限制，可见全部用户；其余角色按矩阵裁剪可见范围。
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
    """按当前用户的权限范围过滤用户查询集，无访问权限时返回空查询集。

    Args:
        request: 当前 HTTP 请求对象。
        queryset: 待过滤的用户查询集，默认取全部用户。

    Returns:
        QuerySet: 按可见角色与自身规则过滤后的用户查询集。
    """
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
    """判断当前用户是否具备用户管理访问权限。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        bool: 具备用户访问权限时为 True。
    """
    return _user_scope(request)['access']


def _can_manage_assistants(request):
    """判断当前用户是否可管理自己的智能助手。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        bool: 已登录返回 True，否则返回 False。
    """
    return request.user.is_authenticated


def _can_configure_shared_assistants(request):
    """判断当前用户是否有权配置全局共享助手。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        bool: 仅超级管理员角色返回 True。
    """
    return _role_for_request(request) in ('superadmin', 'super_admin')


def _role_for_request(request):
    """读取请求用户的角色编码，未登录时返回 None。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        str 或 None: 规范化后的角色编码；未登录为 None。
    """
    if not request.user.is_authenticated:
        return None
    try:
        code = request.user.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        return 'super_admin' if request.user.is_superuser else 'user'
    return 'super_admin' if code == 'superadmin' else code


def require_roles(*allowed_codes):
    """创建角色白名单校验装饰器，拒绝非允许角色的访问请求。

    Args:
        *allowed_codes (str): 允许访问的角色编码，可传入多个。

    Returns:
        callable: 视图装饰器；角色不符时返回 403 JSON 响应，符合时调用原视图。
    """
    def decorator(view):
        """应用角色白名单校验到目标视图。

        Args:
            view (callable): 待包装的视图函数。

        Returns:
            callable: 包装后的视图函数。
        """
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            """校验当前用户角色，允许时调用原视图，否则返回 403 响应。

            Args:
                request: 当前 HTTP 请求。
                *args: 视图位置参数。
                **kwargs: 视图关键字参数。

            Returns:
                HttpResponse: 视图响应或 403 拒绝响应。
            """
            code = role_code_for(request)
            if code not in allowed_codes:
                return JsonResponse({'detail': '当前角色无此操作权限'}, status=403)
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def _role_assignable(request, role_code):
    """判断当前用户是否有权分配指定角色。

    Args:
        request: 当前 HTTP 请求对象。
        role_code (str): 待分配的目标角色编码。

    Returns:
        bool: 允许分配该角色时返回 True。
    """
    normalized = _canonical_user_role_code(role_code)
    scope = _user_scope(request)
    if not scope['access']:
        return False
    if normalized == 'super_admin':
        return scope['is_builtin_admin']
    return normalized in scope['assignable_roles']


def _role_change_allowed(request, target_username, role_code):
    """判断当前用户能否将指定用户改为目标角色，禁止自我改角色及越权修改超级管理员。

    Args:
        request: 当前 HTTP 请求对象。
        target_username (str): 被修改用户的用户名。
        role_code (str): 目标角色编码。

    Returns:
        bool: 允许执行该角色变更时返回 True。
    """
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
