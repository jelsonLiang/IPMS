"""实现操作审计日志的写入与失败补记，统一记录操作人、角色快照、IP、结果、分类与变更内容。"""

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
    """从请求头 X-Forwarded-For 或 REMOTE_ADDR 中提取客户端 IP。

    Args:
        request: 当前 HTTP 请求对象，包含 META 头信息。

    Returns:
        str 或 None: 客户端 IP 地址；无法获取时返回 None。
    """
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR') or None


def _role_snapshot(request):
    """获取请求用户规范化后的角色编码，作为审计日志的角色快照。

    Args:
        request: 当前 HTTP 请求对象。

    Returns:
        str: 将 superadmin 归一为 super_admin 后的角色编码。
    """
    code = role_code_for(request)
    return 'super_admin' if code == 'superadmin' else code


def _action_label(action, category):
    """根据操作编码返回对应的中文显示标签。

    Args:
        action (str): 操作编码，如 create、login。
        category: 日志分类，当前未参与标签判定。

    Returns:
        str: 已配置的中文标签，未配置时返回原操作编码。
    """
    return ACTION_LABELS.get(action, action)


def _resolve_category(action, object_type, category):
    """确定审计日志的分类，未显式指定时按业务对象类型自动推断。

    Args:
        action: 操作编码，当前未参与分类判定。
        object_type (str): 操作对象类型。
        category: 显式指定的日志分类。

    Returns:
        str: AuditLog 分类常量；系统类对象归类为 system，其余归类为 business。
    """
    if category:
        return category
    if object_type in SYSTEM_OBJECT_TYPES:
        return AuditLog.CATEGORY_SYSTEM
    return AuditLog.CATEGORY_BUSINESS


def _audit(request, action, object_type, object_id, changes, category=None,
           result=AuditLog.RESULT_SUCCESS, error='', actor=None, action_label=None):
    """创建一条操作审计日志记录。

    Args:
        request: 当前 HTTP 请求，用于提取操作人与客户端 IP。
        action (str): 操作编码。
        object_type (str): 操作对象类型。
        object_id: 操作对象编号，写入前转为字符串。
        changes (dict): 变更内容，序列化为 JSON 字符串。
        category: 日志分类，未传时按对象类型推断。
        result: 操作结果，默认成功。
        error (str): 失败原因文本。
        actor: 显式指定的操作人，未传时取请求中的登录用户。
        action_label (str): 自定义操作显示标签。
    """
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
    """便捷写入一条操作结果为失败的审计日志。

    Args:
        request: 当前 HTTP 请求对象。
        action (str): 操作编码。
        object_type (str): 操作对象类型。
        object_id: 操作对象编号。
        message: 失败原因，写入前转为字符串。
        category: 日志分类，未传时自动推断。
        action_label (str): 自定义操作显示标签。
    """
    _audit(request, action, object_type, object_id, {}, category=category,
           result=AuditLog.RESULT_FAILURE, error=str(message), action_label=action_label)


def audit_write_failure(action='update', category=None, action_label=None):
    """写操作 API 失败（4xx）时自动补一条失败操作日志，成功时不动。

    Args:
        action (str): 默认操作编码，缺省为 update。
        category: 默认日志分类，未传时按对象类型推断。
        action_label (str): 默认操作显示标签。

    Returns:
        callable: 返回用于包装视图的装饰器，包装后会在响应状态码不小于 400 时补记失败日志。
    """
    def deco(view):
        """包装目标视图，使其在写操作失败时自动补记审计日志。

        Args:
            view (callable): 待包装的视图函数。

        Returns:
            callable: 包装后的视图函数。
        """
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            """执行视图并在响应状态码不小于 400 时补写失败审计日志。

            Args:
                request: 当前 HTTP 请求。
                *args: 视图位置参数。
                **kwargs: 视图关键字参数。

            Returns:
                HttpResponse: 原视图返回的响应。
            """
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
