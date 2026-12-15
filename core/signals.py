import json

from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from accounts.models import AuditLog, UserProfile


def _snapshot_role(user):
    try:
        code = user.profile.role.code
    except (UserProfile.DoesNotExist, AttributeError):
        code = 'super_admin' if user.is_superuser else 'user'
    return 'super_admin' if code == 'superadmin' else code


def _client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR') or None


@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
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
