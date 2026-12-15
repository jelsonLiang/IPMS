from accounts.models import UserProfile
from assistant.context import assistant_shortcut_context
from .authz import _user_scope, role_code_for
from .constants import NAV_GROUPS, NAV_ITEMS, UI_LANGUAGE_CHOICES, UI_LANGUAGE_LABELS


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
    user_scope = _user_scope(request)
    can_manage = role_code in ('superadmin', 'super_admin', 'admin')
    can_system = role_code in ('superadmin', 'super_admin')
    can_assistant = request.user.is_authenticated
    can_user_admin = user_scope['access']
    can_audit = role_code in ('superadmin', 'super_admin', 'admin', 'user')
    is_guest = not request.user.is_authenticated
    nav_items = NAV_ITEMS
    if is_guest:
        # 游客模式：仅保留数据看板，其他菜单全部隐藏
        nav_items = [item for item in NAV_ITEMS if item[0] == 'dashboard']
    elif can_system:
        # 超级管理员：全部菜单
        nav_items = NAV_ITEMS
    elif role_code == 'admin':
        # 管理员：开放用户与权限、智能助手和操作日志
        nav_items = [item for item in NAV_ITEMS if item[0] != 'users' or can_user_admin]
    else:
        # 一般用户：开放智能助手和操作日志（仅业务日志子页），不含用户与权限
        nav_items = [item for item in NAV_ITEMS if item[0] != 'users']
    show_system_tab = role_code in ('superadmin', 'super_admin', 'admin')
    nav_groups = []
    for group_key, group_label in NAV_GROUPS:
        group_items = [item for item in nav_items if item[3] == group_key]
        if group_items:
            nav_groups.append((group_key, group_label, group_items))
    language = _ui_language(request)
    general_assistant_links = assistant_shortcut_context(request)
    return {
        'nav_items': nav_items,
        'general_assistant_links': general_assistant_links,
        'nav_groups': nav_groups,
        'active': active,
        'role_name': role_name,
        'is_guest': is_guest,
        'can_manage': can_manage,
        'can_system': can_system,
        'can_assistant': can_assistant,
        'can_user_admin': can_user_admin,
        'can_audit': can_audit,
        'show_system_tab': show_system_tab,
        'role_code': role_code,
        'ui_language': language,
        'language_label': UI_LANGUAGE_LABELS.get(language, '简体中文'),
        'language_choices': UI_LANGUAGE_CHOICES,
    }
