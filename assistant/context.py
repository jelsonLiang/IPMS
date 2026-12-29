"""提供智能助手快捷入口的上下文数据。"""

from django.db.models import Q

from .models import AssistantConfig


def assistant_shortcut_context(request):
    """返回当前用户可见且启用的通用助手快捷入口。

    Args:
        request: 当前 HTTP 请求，用于获取登录用户。

    Returns:
        list: 助手快捷入口字典列表；未登录时为空列表。
    """
    if not request.user.is_authenticated:
        return []
    return [
        {
            'id': item.id, 'name': item.name, 'entry_url': item.entry_url,
            'can_edit': item.owner_id == request.user.id or (item.scope == 'shared' and request.user.is_superuser),
        }
        for item in AssistantConfig.objects.filter(
            Q(owner=request.user) | Q(scope='shared'),
            assistant_type='general',
            enabled=True,
        ).order_by('sort_order', 'id')
    ]
