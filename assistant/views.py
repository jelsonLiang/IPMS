from django.contrib.auth.decorators import login_required
from django.db.models import Max
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods
import json

from .models import AssistantConfig, SQLBotChatMessage, SQLBotChatSession, SQLBotDashboard
from .services import (
    _assistant_json, _audit_assistant_values, _call_sqlbot_provider, _can_edit_assistant,
    _clean_assistant_data, _normalize_assistant_endpoint, _normalize_sqlbot_answer,
    _recent_chat_reference, _sqlbot_dashboard_json, _sqlbot_ensure_widget_app,
    _sqlbot_message_json, _sqlbot_provider, _sqlbot_session_json,
    _sync_sqlbot_dashboards, _visible_assistant, _visible_assistants,
    _visible_sqlbot_assistant,
)
from accounts.models import AuditLog
from core.constants import ASSISTANT_TYPE_LABELS
from core.services import (
    _audit, _can_configure_shared_assistants, _can_manage_assistants, _json_body,
    audit_write_failure, base_context,
)



@login_required
def assistants(request):
    context = base_context(request, 'assistants')
    if not context['can_assistant']:
        return HttpResponseForbidden('请先登录后再使用智能助手')
    configs = []
    for config in _visible_assistants(request).select_related('owner').order_by('sort_order', 'id'):
        config.can_edit = _can_edit_assistant(request, config)
        configs.append(config)
    context.update({
        'title': '智能助手管理',
        'configs': configs,
        'can_create_shared': _can_configure_shared_assistants(request),
        'assistant_management_config': {
            'can_create_shared': _can_configure_shared_assistants(request),
            'ordered_ids': [config.id for config in configs],
        },
    })
    return render(request, 'assistant/assistants.html', context)


def _with_widget_app(values, request):
    if values.get('assistant_type') == 'sqlbot' and values.get('embed_mode') == 'widget':
        values['widget_app_id'] = _sqlbot_ensure_widget_app(
            values['widget_base_url'], values['access_key'], values['secret_key'],
            request.build_absolute_uri('/').rstrip('/'),
        )
    return values


@audit_write_failure('create', action_label='新增')
@login_required
@require_POST
def create_assistant(request):
    if not _can_manage_assistants(request):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    data = _json_body(request)
    try:
        values = _clean_assistant_data(data, request)
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    try:
        values = _with_widget_app(values, request)
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=502)
    owner = None if values['scope'] == 'shared' else request.user
    config = AssistantConfig.objects.create(**values, owner=owner)
    last_order = AssistantConfig.objects.aggregate(Max('sort_order'))['sort_order__max'] or 0
    config.sort_order = last_order + 1
    config.save(update_fields=['sort_order'])
    _sync_sqlbot_dashboards(config)
    _audit(request, 'create', 'assistant', config.id, _audit_assistant_values(values))
    return JsonResponse({'ok': True, 'id': config.id})


@login_required
@require_POST
def reorder_assistants(request):
    if not _can_manage_assistants(request):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    ids = _json_body(request).get('ids')
    if not isinstance(ids, list) or not ids:
        return JsonResponse({'detail': '排序数据无效'}, status=400)
    try:
        assistant_ids = [int(item) for item in ids]
    except (TypeError, ValueError):
        return JsonResponse({'detail': '排序数据无效'}, status=400)
    if len(set(assistant_ids)) != len(assistant_ids):
        return JsonResponse({'detail': '排序数据重复'}, status=400)
    visible = list(_visible_assistants(request).order_by('sort_order', 'id'))
    visible_ids = {item.id for item in visible}
    if any(assistant_id not in visible_ids for assistant_id in assistant_ids):
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    submitted = set(assistant_ids)
    if len(submitted) == len(visible):
        new_order = assistant_ids
    else:
        reordered = iter(assistant_ids)
        new_order = [
            next(reordered) if item.id in submitted else item.id
            for item in visible
        ]
    for index, assistant_id in enumerate(new_order):
        AssistantConfig.objects.filter(id=assistant_id).update(sort_order=index)
    _audit(request, 'update', 'assistant', 0, {'sort_order': assistant_ids})
    return JsonResponse({'ok': True})


@login_required
def assistant_detail(request, assistant_id):
    if not _can_manage_assistants(request):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    config = _visible_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    return JsonResponse({'data': _assistant_json(config, request)})


@login_required
@require_POST
def test_assistant_connection(request, assistant_id):
    if not _can_manage_assistants(request):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    config = _visible_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    if not config.access_key or not config.secret_key:
        return JsonResponse({'detail': '请先配置用户名和密码'}, status=400)

    data = _json_body(request)
    oid = str(data.get('oid') or '').strip()
    try:
        count = len(_call_sqlbot_provider(config, lambda provider: provider.list_datasources(oid)))
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=502)

    _audit(request, 'test', 'assistant', assistant_id, {
        'ok': True,
        'datasource_count': count,
    })
    return JsonResponse({'ok': True, 'datasource_count': count})


@login_required
@require_POST
def test_assistant_credentials(request):
    data = _json_body(request)
    config = None
    assistant_id = data.get('assistant_id')
    if assistant_id:
        config = _visible_assistant(request, assistant_id)
        if not config:
            return JsonResponse({'detail': '智能体不存在'}, status=404)

    access_key = str(data.get('access_key') or (config.access_key if config else '')).strip()
    secret_key = str(data.get('secret_key') or '').strip()
    if not secret_key and config:
        secret_key = config.secret_key
    if not access_key or not secret_key:
        return JsonResponse({'detail': '请先配置用户名和密码'}, status=400)
    try:
        widget_base_url = _normalize_assistant_endpoint(
            data.get('widget_base_url')
            or (getattr(config, 'widget_base_url', '') if config else ''),
            'IP:端口',
        )
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    if not widget_base_url:
        return JsonResponse({'detail': '请先配置 IP:端口'}, status=400)

    credentials = AssistantConfig(
        embed_mode='widget',
        widget_base_url=widget_base_url,
        access_key=access_key,
        secret_key=secret_key,
    )
    try:
        request_oid = str(data.get('oid') or '').strip()
        results = _call_sqlbot_provider(credentials, lambda provider: provider.list_datasources(request_oid))
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=502)
    count = len(results)

    if config:
        _audit(request, 'test', 'assistant', config.id, {'ok': True, 'datasource_count': count})
    return JsonResponse({'ok': True, 'datasource_count': count, 'results': results})


@audit_write_failure('update', action_label='智能助手编辑')
@login_required
@require_POST
def update_assistant(request, assistant_id):
    if not _can_manage_assistants(request):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    config = _visible_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    if not _can_edit_assistant(request, config):
        return JsonResponse({'detail': '只能修改自己的智能助手'}, status=403)
    try:
        values = _clean_assistant_data(_json_body(request), request, existing=config)
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    try:
        values = _with_widget_app(values, request)
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=502)
    for field, value in values.items():
        setattr(config, field, value)
    config.owner = None if values['scope'] == 'shared' else request.user
    config.save()
    _sync_sqlbot_dashboards(config)
    _audit(request, 'update', 'assistant', assistant_id, _audit_assistant_values(values))
    return JsonResponse({'ok': True})


@audit_write_failure('delete', action_label='智能助手删除')
@login_required
@require_POST
def delete_assistant(request, assistant_id):
    if not _can_manage_assistants(request):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    config = _visible_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    if not _can_edit_assistant(request, config):
        return JsonResponse({'detail': '只能删除自己的智能助手'}, status=403)
    name = config.name
    config.delete()
    _audit(request, 'delete', 'assistant', assistant_id, {'name': name})
    return JsonResponse({'ok': True})


@audit_write_failure('toggle', action_label='状态切换')
@login_required
@require_POST
def toggle_assistant(request, assistant_id):
    if not _can_manage_assistants(request):
        return JsonResponse({'detail': '无智能体配置权限'}, status=403)
    data = _json_body(request)
    config = _visible_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    if not _can_edit_assistant(request, config):
        return JsonResponse({'detail': '只能修改自己的智能助手'}, status=403)
    config.enabled = data.get('enabled') in (True, 1, '1', 'true')
    config.save(update_fields=['enabled', 'updated_at'])
    _audit(request, 'update', 'assistant', assistant_id, {'enabled': config.enabled})
    return JsonResponse({'ok': True, 'enabled': config.enabled})


@login_required
def sqlbot_assistants(request):
    configs = _visible_assistants(request).filter(assistant_type='sqlbot', enabled=True).order_by('name')
    results = [
        {
            'id': config.id,
            'name': config.name,
            'description': config.description,
            'default_datasource_id': getattr(config, 'default_datasource_id', ''),
            'dashboard_count': SQLBotDashboard.objects.filter(assistant=config, enabled=True).count(),
        }
        for config in configs
    ]
    return JsonResponse({'results': results})


@login_required
def sqlbot_widget_config(request):
    config = _visible_assistants(request).filter(
        assistant_type='sqlbot', embed_mode='widget', enabled=True,
    ).order_by('-updated_at').first()
    if not config:
        return JsonResponse({'data': None})
    app_id = config.widget_app_id
    if not app_id:
        try:
            app_id = _sqlbot_ensure_widget_app(
                config.widget_base_url, config.access_key, config.secret_key,
                request.build_absolute_uri('/').rstrip('/'),
            )
            config.widget_app_id = app_id
            config.save(update_fields=['widget_app_id', 'updated_at'])
        except ValueError as exc:
            return JsonResponse({'detail': str(exc)}, status=502)
    return JsonResponse({'data': {
        'assistant_id': config.id,
        'app_id': app_id,
        'base_url': config.widget_base_url,
        'online': True,
        'user_flag': request.user.id,
    }})


@login_required
@require_http_methods(['GET', 'POST'])
def sqlbot_chats(request, assistant_id):
    config = _visible_sqlbot_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    if not config.enabled:
        return JsonResponse({'detail': '智能助手未启用，无法调用'}, status=403)

    if request.method == 'GET':
        sessions = SQLBotChatSession.objects.filter(
            owner=request.user, assistant=config, enabled=True,
        ).order_by('-last_active_at')[:50]
        return JsonResponse({'results': [_sqlbot_session_json(item) for item in sessions]})

    data = _json_body(request)
    oid = str(data.get('oid') or '').strip()
    if not oid:
        oid = _recent_chat_reference(request, config)
    datasource_id = str(
        data.get('datasource_id') or getattr(config, 'default_datasource_id', '') or ''
    ).strip()
    try:
        chat_id = _call_sqlbot_provider(config, lambda provider: provider.create_chat(oid))
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=502)
    session = SQLBotChatSession.objects.create(
        owner=request.user,
        assistant=config,
        chat_id=str(chat_id),
        title=str(data.get('title') or '').strip() or '新会话',
        datasource_id=datasource_id,
        oid=oid,
    )
    _audit(request, 'create', 'assistant', assistant_id, {
        'chat_id': session.chat_id,
        'datasource_id': datasource_id,
    })
    return JsonResponse({'session': _sqlbot_session_json(session)})


@login_required
def sqlbot_messages(request, assistant_id, session_id):
    config = _visible_sqlbot_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    session = SQLBotChatSession.objects.filter(
        id=session_id, assistant=config, owner=request.user, enabled=True,
    ).first()
    if not session:
        return JsonResponse({'detail': '会话不存在'}, status=404)
    messages = session.messages.all()
    return JsonResponse({'results': [_sqlbot_message_json(item) for item in messages]})


@login_required
@require_POST
def sqlbot_delete_chat(request, assistant_id, session_id):
    config = _visible_sqlbot_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    session = SQLBotChatSession.objects.filter(
        id=session_id, assistant=config, owner=request.user, enabled=True,
    ).first()
    if not session:
        return JsonResponse({'detail': '会话不存在'}, status=404)
    chat_id = session.chat_id
    SQLBotChatMessage.objects.filter(session=session).delete()
    session.delete()
    _audit(request, 'delete', 'assistant', assistant_id, {'chat_id': chat_id})
    return JsonResponse({'ok': True})


@login_required
@require_POST
def sqlbot_datasources(request, assistant_id):
    config = _visible_sqlbot_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    if not config.enabled:
        return JsonResponse({'detail': '智能助手未启用，无法调用'}, status=403)
    if not config.access_key or not config.secret_key:
        return JsonResponse({'detail': '请先配置用户名和密码'}, status=400)

    data = _json_body(request)
    oid = str(data.get('oid') or '').strip()
    try:
        results = _call_sqlbot_provider(config, lambda provider: provider.list_datasources(oid))
    except ValueError as exc:
        return JsonResponse({'detail': str(exc)}, status=502)
    return JsonResponse({'results': results})


@login_required
def sqlbot_dashboards(request, assistant_id):
    config = _visible_sqlbot_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    _sync_sqlbot_dashboards(config)
    dashboards = SQLBotDashboard.objects.filter(assistant=config, enabled=True)
    return JsonResponse({'results': [_sqlbot_dashboard_json(item) for item in dashboards]})


@login_required
@require_POST
def sqlbot_ask(request, assistant_id):
    config = _visible_sqlbot_assistant(request, assistant_id)
    if not config:
        return JsonResponse({'detail': '智能体不存在'}, status=404)
    if not config.enabled:
        return JsonResponse({'detail': '智能助手未启用，无法调用'}, status=403)
    if not config.access_key or not config.secret_key:
        return JsonResponse({'detail': '请先配置用户名和密码'}, status=400)

    data = _json_body(request)
    question = str(data.get('question') or '').strip()
    if not question:
        return JsonResponse({'detail': '提问内容不能为空'}, status=400)

    session = None
    session_id = data.get('session_id')
    chat_id = data.get('chat_id') or data.get('chatId')
    oid = str(data.get('oid') or '').strip()
    datasource_id = data.get('datasource_id') or data.get('datasourceId') or ''
    if session_id:
        session = SQLBotChatSession.objects.filter(
            id=session_id, owner=request.user, assistant=config, enabled=True,
        ).first()
        if not session:
            return JsonResponse({'detail': '会话不存在'}, status=404)
        chat_id = chat_id or session.chat_id
        oid = oid or session.oid
        datasource_id = datasource_id or session.datasource_id
    elif chat_id:
        session = SQLBotChatSession.objects.filter(
            owner=request.user, assistant=config, chat_id=str(chat_id), enabled=True,
        ).first()
        if not session:
            session = SQLBotChatSession.objects.create(
                owner=request.user,
                assistant=config,
                chat_id=str(chat_id),
                title=question[:30],
                datasource_id=str(datasource_id or ''),
                oid=oid,
            )

    provider = _sqlbot_provider(config)
    if not chat_id:
        try:
            chat_id = provider.create_chat(oid)
        except ValueError as exc:
            provider.close()
            return JsonResponse({'detail': str(exc)}, status=502)
    if not session:
        session, _ = SQLBotChatSession.objects.get_or_create(
            owner=request.user,
            assistant=config,
            chat_id=str(chat_id),
            defaults={
                'title': question[:30],
                'datasource_id': str(datasource_id or getattr(config, 'default_datasource_id', '') or ''),
                'oid': oid or _recent_chat_reference(request, config),
            },
        )

    if not datasource_id:
        datasource_id = session.datasource_id or getattr(config, 'default_datasource_id', '') or ''
    if not oid:
        oid = session.oid or _recent_chat_reference(request, config)

    try:
        payload, used_chat_id = provider.ask(
            chat_id,
            question,
            datasource_id=datasource_id,
            lang=str(data.get('lang') or 'zh-CN'),
            oid=oid,
            return_img=bool(data.get('return_img', False)),
        )
    except ValueError as exc:
        provider.close()
        return JsonResponse({'detail': str(exc)}, status=502)

    provider.close()
    answer = _normalize_sqlbot_answer(payload)
    SQLBotChatMessage.objects.create(session=session, role=SQLBotChatMessage.ROLE_USER, content=question)
    answer_message = SQLBotChatMessage.objects.create(
        session=session,
        role=SQLBotChatMessage.ROLE_ASSISTANT,
        content=answer.get('summary') or '查询完成',
        answer_json=json.dumps(answer, ensure_ascii=False),
    )
    session.title = session.title if session.title and session.title != '新会话' else question[:30]
    session.datasource_id = str(datasource_id or '')
    session.last_active_at = timezone.now()
    session.save(update_fields=['title', 'datasource_id', 'last_active_at'])

    _audit(request, 'query', 'assistant', assistant_id, {
        'chat_id': used_chat_id,
        'session_id': session.id,
        'datasource_id': datasource_id or '',
    })
    return JsonResponse({
        'chat_id': used_chat_id,
        'data': payload,
        'session_id': session.id,
        'message_id': answer_message.id,
        'answer': answer,
    })
