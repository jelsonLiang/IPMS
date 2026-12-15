from django.db.models import Q

from .models import AssistantConfig


def assistant_shortcut_context(request):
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
