"""注册 Django 用户登出信号，在用户登出时自动写入系统类审计日志。"""

import json

from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from accounts.models import AuditLog, UserProfile


def _snapshot_role(user):
    """获取用户规范化后的角色编码快照。

    Args:
        user: 当前用户对象，可包含 profile.role.code。

    Returns:
        str: super_admin、admin 或 user 等角色编码。
    """
    try:
        code = user.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        code = 'super_admin' if user.is_superuser else 'user'
    return 'super_admin' if code == 'superadmin' else code


def _client_ip(request):
    """从请求中提取客户端 IP，请求为空时返回 None。

    Args:
        request: 当前 HTTP 请求对象，可为 None。

    Returns:
        str 或 None: 客户端 IP 地址；无请求或无可用来源时为 None。
    """
    if request is None:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR') or None


@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
    """在 user_logged_out 信号触发时写入一条登出审计日志，写入失败时静默忽略。

    Args:
        sender: 发送信号的类。
        request: 当前 HTTP 请求对象，可为 None。
        user: 已登出的用户对象。
        **kwargs: 信号机制传入的额外参数。
    """
    try:
        AuditLog.objects.create(
            actor=user,
            action='登出',
            object_type='auth',
            object_id=user.username,
            changes=json.dumps({}, ensure_ascii=False),
            ip_address=_client_ip(request),
            category=AuditLog.CATEGORY_SYSTEM,
            role_snapshot=_snapshot_role(user),
            result=AuditLog.RESULT_SUCCESS,
            error='',
        )
    except Exception:
        pass
