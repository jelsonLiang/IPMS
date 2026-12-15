import json
from functools import wraps

from accounts.models import AuditLog
from .authz import role_code_for
from .validation import _json_body


ACTION_LABELS = {
    'create': '新增', 'update': '编辑', 'delete': '删除',
    'login': '登录', 'login_failed': '登录失败', 'logout': '登出',
    'guest_visit': '游客访问', 'password_change': '修改密码',
    'language_change': '切换语言', 'user_create': '用户新增',
    'user_update': '用户编辑', 'user_delete': '用户删除',
    'toggle': '状态切换',
}

SYSTEM_OBJECT_TYPES = {'user', 'users', 'auth', 'session', 'system'}


def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR') or None


def _role_snapshot(request):
    code = role_code_for(request)
    return 'super_admin' if code == 'superadmin' else code


def _action_label(action, category):
    return ACTION_LABELS.get(action, action)


def _resolve_category(action, object_type, category):
    if category:
        return category
    if object_type in SYSTEM_OBJECT_TYPES:
        return AuditLog.CATEGORY_SYSTEM
    return AuditLog.CATEGORY_BUSINESS


def _audit(request, action, object_type, object_id, changes, category=None,
           result=AuditLog.RESULT_SUCCESS, error='', actor=None, action_label=None):
    user = actor if actor is not None else (request.user if request.user.is_authenticated else None)
    resolved_category = _resolve_category(action, object_type, category)
    AuditLog.objects.create(
        actor=user,
        action=action_label or _action_label(action, resolved_category),
        object_type=object_type,
        object_id=str(object_id) if object_id is not None else '',
        changes=json.dumps(changes or {}, ensure_ascii=False),
        ip_address=_client_ip(request),
        category=resolved_category,
        role_snapshot=_role_snapshot(request),
        result=result,
        error=error or '',
    )


def _audit_failure(request, action, object_type, object_id, message, category=None, action_label=None):
    _audit(request, action, object_type, object_id, {}, category=category,
           result=AuditLog.RESULT_FAILURE, error=str(message), action_label=action_label)


def audit_write_failure(action='update', category=None, action_label=None):
    """写操作 API 失败（4xx）时自动补一条失败操作日志，成功时不动。"""
    def deco(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            response = view(request, *args, **kwargs)
            if getattr(response, 'status_code', 200) < 400:
                return response
            payload = _json_body(request)
            kind = payload.get('kind') or ''
            cat = category
            act = action
            label = action_label
            obj_id = str(payload.get('id') or kwargs.get('product_id') or
                         kwargs.get('contract_id') or kwargs.get('assistant_id') or '')
            if kind in ('user', 'users'):
                cat = AuditLog.CATEGORY_SYSTEM
                if action in ('user_delete', 'delete'):
                    act, label = 'user_delete', '用户删除'
                elif payload.get('create'):
                    act, label = 'user_create', '用户新增'
                else:
                    act, label = 'user_update', '用户编辑'
            detail = ''
            try:
                detail = (json.loads(response.content.decode('utf-8') or '{}').get('detail') or '')
            except Exception:
                detail = ''
            try:
                _audit(request, act, kind or 'business', obj_id, {}, category=cat,
                       result=AuditLog.RESULT_FAILURE, error=str(detail), action_label=label)
            except Exception:
                pass
            return response
        return wrapped
    return deco
