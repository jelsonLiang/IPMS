from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models import Q
import json
import urllib.error
import urllib.request

from .models import AssistantConfig, SQLBotChatMessage, SQLBotChatSession, SQLBotDashboard
from accounts.models import AuditLog
from core.constants import (
    ASSISTANT_EMBED_MODE_LABELS, ASSISTANT_SCOPE_LABELS, ASSISTANT_TYPE_LABELS,
    DEFAULT_SQLBOT_API_BASE_URL,
)
from core.services import _audit, _can_configure_shared_assistants, _can_manage_assistants, _role_for_request



class SQLBotRestProvider:
    def __init__(self, config):
        self.config = config
        self._token = None

    def close(self):
        return None

    def _get_token(self):
        if not self._token:
            self._token = _sqlbot_access_token(self.config)
        return self._token

    def _oid(self, oid=None):
        return oid or ''

    def list_datasources(self, oid=None):
        body = {'token': self._get_token()}
        selected_oid = self._oid(oid)
        if selected_oid:
            body['oid'] = selected_oid
        payload = _sqlbot_post_json(self.config, '/api/v1/mcp/mcp_ds_list', body)
        return _sqlbot_items(payload)

    def create_chat(self, oid=None):
        body = {'token': self._get_token()}
        selected_oid = self._oid(oid)
        if selected_oid:
            body['oid'] = selected_oid
        payload = _sqlbot_post_json(self.config, '/api/v1/mcp/mcp_start', body)
        chat_id = _extract_chat_id(payload)
        if not chat_id:
            raise ValueError('SQLBot 未返回有效会话 ID')
        return chat_id

    def ask(self, chat_id, question, datasource_id=None, lang='zh-CN', oid=None, return_img=False):
        token = self._get_token()
        if not chat_id:
            chat_id = self.create_chat(oid)
        try:
            normalized_chat_id = int(chat_id)
        except (TypeError, ValueError):
            normalized_chat_id = chat_id
        body = {
            'question': question,
            'chat_id': normalized_chat_id,
            'token': token,
            'stream': False,
            'lang': lang or 'zh-CN',
            'return_img': bool(return_img),
        }
        selected_oid = self._oid(oid)
        if selected_oid:
            body['oid'] = selected_oid
        if datasource_id not in (None, ''):
            body['datasource_id'] = datasource_id
        payload = _sqlbot_post_json(self.config, '/api/v1/mcp/mcp_question', body, timeout=90)
        return payload, normalized_chat_id

    def tools(self):
        return [
            {'name': 'list_datasources', 'description': '获取 SQLBot 数据源列表', 'inputSchema': {'properties': {'oid': {}}}},
            {'name': 'create_chat', 'description': '创建 SQLBot 会话', 'inputSchema': {'properties': {'oid': {}}}},
            {
                'name': 'ask',
                'description': '自然语言问数',
                'inputSchema': {'properties': {'question': {}, 'chat_id': {}, 'datasource_id': {}, 'lang': {}}},
            },
        ]

    def call(self, tool, arguments):
        arguments = arguments or {}
        if tool == 'list_datasources':
            return {'results': self.list_datasources(arguments.get('oid'))}
        if tool == 'create_chat':
            return {'chat_id': self.create_chat(arguments.get('oid'))}
        if tool == 'ask':
            payload, chat_id = self.ask(
                arguments.get('chat_id'),
                arguments.get('question') or '',
                arguments.get('datasource_id'),
                arguments.get('lang') or 'zh-CN',
                arguments.get('oid'),
            )
            return {'chat_id': chat_id, 'data': payload}
        raise ValueError(f'不支持的 SQLBot 工具：{tool}')


def _normalize_dashboard_config(value):
    raw = value if value not in (None, '') else '[]'
    if isinstance(raw, str):
        try:
            items = json.loads(raw)
        except (TypeError, ValueError):
            raise ValueError('仪表板配置必须是 JSON 数组')
    else:
        items = raw
    if not isinstance(items, list):
        raise ValueError('仪表板配置必须是 JSON 数组')
    normalized = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or '').strip()
        embed_url = str(item.get('embed_url') or '').strip()
        if not name or not embed_url:
            continue
        if '://' not in embed_url:
            embed_url = 'http://' + embed_url
        try:
            URLValidator()(embed_url)
        except ValidationError:
            raise ValueError(f'仪表板「{name}」地址无效')
        try:
            sort_order = int(item.get('sort_order') or 0)
        except (TypeError, ValueError):
            sort_order = 0
        normalized.append({
            'name': name,
            'embed_url': embed_url.rstrip('/'),
            'oid': str(item.get('oid') or '').strip(),
            'sort_order': sort_order,
            'enabled': item.get('enabled', True) not in (False, 0, '0', 'false', 'False'),
        })
    return json.dumps(normalized, ensure_ascii=False)


def _normalize_assistant_endpoint(value, label):
    text = str(value or '').strip().rstrip('/')
    if not text:
        return ''
    if '://' not in text:
        text = 'http://' + text.lstrip('/')
    if not text.lower().startswith(('http://', 'https://')):
        raise ValueError(f'{label}无效')
    try:
        URLValidator()(text)
    except ValidationError:
        raise ValueError(f'{label}无效')
    return text


def _clean_assistant_data(data, request, existing=None):
    scope = str(data.get('scope') or (getattr(existing, 'scope', '') if existing else '') or 'personal').strip()
    if scope not in ASSISTANT_SCOPE_LABELS:
        raise ValueError('助手类型无效')
    if scope == 'shared' and not _can_configure_shared_assistants(request):
        raise ValueError('只有超级管理员可以配置全局助手')

    name = str(data.get('name') or '').strip()
    if not name:
        raise ValueError('助手名称不能为空')
    if len(name) > 16:
        raise ValueError('助手名称不能超过 16 个字')

    description = str(data.get('description') or (getattr(existing, 'description', '') if existing else '')).strip()
    if len(description) > 60:
        raise ValueError('助手简介不能超过 60 个字')

    assistant_type = str(data.get('assistant_type') or '').strip()
    if assistant_type not in ASSISTANT_TYPE_LABELS:
        raise ValueError('应用模板无效')

    if assistant_type == 'general':
        embed_mode = 'link'
        entry_url = _normalize_assistant_endpoint(data.get('entry_url'), 'URL')
        if not entry_url:
            raise ValueError('URL不能为空')
        widget_base_url = ''
        widget_app_id = ''
        access_key = ''
        secret_key = ''
    else:
        embed_mode = str(data.get('embed_mode') or 'widget').strip()
        if embed_mode not in ('widget', 'api'):
            raise ValueError('接入方式无效')
        entry_url = ''
        widget_base_url = _normalize_assistant_endpoint(
            data.get('widget_base_url')
            or (getattr(existing, 'widget_base_url', '') if existing else ''),
            'IP:端口',
        )
        if not widget_base_url:
            raise ValueError('IP:端口不能为空')
        widget_app_id = str(
            data.get('widget_app_id') or (getattr(existing, 'widget_app_id', '') if existing else '')
        ).strip()
        access_key = str(data.get('access_key') or '').strip()
        if not access_key and existing:
            access_key = getattr(existing, 'access_key', '')
        secret_key = str(data.get('secret_key') or '').strip()
        if not secret_key and existing:
            secret_key = getattr(existing, 'secret_key', '')
        if not access_key or not secret_key:
            raise ValueError('用户名和密码不能为空')

    default_datasource_id = str(
        data.get('default_datasource_id')
        or (getattr(existing, 'default_datasource_id', '') if existing else '')
        or ''
    ).strip()
    dashboard_config = _normalize_dashboard_config(
        data.get('dashboard_config')
        if 'dashboard_config' in data
        else (getattr(existing, 'dashboard_config', '[]') if existing else '[]')
    )

    return {
        'scope': scope,
        'name': name,
        'description': description,
        'assistant_type': assistant_type,
        'embed_mode': embed_mode,
        'widget_base_url': widget_base_url,
        'widget_app_id': widget_app_id,
        'entry_url': entry_url,
        'default_datasource_id': default_datasource_id,
        'dashboard_config': dashboard_config,
        'access_key': access_key,
        'secret_key': secret_key,
        'enabled': data.get('enabled', getattr(existing, 'enabled', False)) in (True, 1, '1', 'true', 'True'),
    }


def _sqlbot_admin_token(base_url, username, password):
    url = (base_url or DEFAULT_SQLBOT_API_BASE_URL).rstrip('/') + '/api/v1/mcp/access_token'
    body = json.dumps({'username': username, 'password': password}).encode()
    request_obj = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request_obj, timeout=20) as response:
            payload = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf-8', 'ignore')[:200]
        raise ValueError(f'SQLBot 登录失败：HTTP {exc.code} {detail}')
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError(f'无法连接 SQLBot：{exc}')
    data = payload.get('data') if isinstance(payload, dict) else None
    token = data.get('access_token') or data.get('token') if isinstance(data, dict) else None
    if not token:
        raise ValueError('SQLBot 未返回有效 Token，请检查用户名和密码')
    return str(token)


def _sqlbot_admin_json(base_url, token, path, method='GET', payload=None):
    url = base_url.rstrip('/') + path
    body = json.dumps(payload).encode() if payload is not None else None
    request_obj = urllib.request.Request(
        url,
        data=body,
        headers={'X-SQLBOT-TOKEN': 'Bearer ' + token, 'Content-Type': 'application/json'},
        method=method,
    )
    try:
        with urllib.request.urlopen(request_obj, timeout=20) as response:
            payload = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf-8', 'ignore')[:200]
        raise ValueError(f'SQLBot 接口调用失败：HTTP {exc.code} {detail}')
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError(f'无法连接 SQLBot：{exc}')
    if isinstance(payload, dict) and payload.get('code') not in (None, 0, '0', 200, '200'):
        raise ValueError(str(payload.get('msg') or payload.get('message') or 'SQLBot 接口调用失败'))
    return payload.get('data') if isinstance(payload, dict) else payload


def _sqlbot_widget_datasource_ids(base_url, token):
    url = base_url.rstrip('/') + '/api/v1/mcp/mcp_ds_list'
    request_obj = urllib.request.Request(
        url,
        data=json.dumps({'token': token}).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(request_obj, timeout=20) as response:
            payload = json.loads(response.read().decode('utf-8'))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, ValueError):
        return []
    items = payload.get('data') if isinstance(payload, dict) else payload
    if isinstance(items, dict):
        items = next((items[key] for key in ('data_sources', 'datasources', 'list', 'items') if isinstance(items.get(key), list)), [])
    return [item['id'] for item in items if isinstance(item, dict) and item.get('id') not in (None, '')] if isinstance(items, list) else []


def _sqlbot_ensure_widget_app(base_url, username, password, host_origin):
    token = _sqlbot_admin_token(base_url, username, password)
    base_url = base_url.rstrip('/')
    apps = _sqlbot_admin_json(base_url, token, '/api/v1/system/assistant')
    apps = apps if isinstance(apps, list) else []
    origin = str(host_origin or '').strip().rstrip('/')
    basics = [app for app in apps if str(app.get('type')) in ('0', '0.0')]
    datasource_ids = _sqlbot_widget_datasource_ids(base_url, token)

    def allows_origin(app):
        domains = [item.strip().rstrip('/') for item in str(app.get('domain') or '').split(';') if item.strip()]
        return origin in domains

    if not basics:
        configuration = {'oid': '1', 'public_list': datasource_ids, 'private_list': datasource_ids, 'auto_ds': False}
        created = _sqlbot_admin_json(base_url, token, '/api/v1/system/assistant', method='POST', payload={
            'name': 'IPMS 智能助手',
            'description': 'IPMS 浮窗小助手',
            'type': 0,
            'domain': origin + ';',
            'configuration': json.dumps(configuration, ensure_ascii=False),
            'oid': 1,
            'enable_custom_model': False,
            'custom_model': '',
        })
        return str(created.get('id') or '')

    app = next((item for item in basics if allows_origin(item)), basics[0])
    changed = False
    domains = [item.strip().rstrip('/') for item in str(app.get('domain') or '').split(';') if item.strip()]
    if origin not in domains:
        app['domain'] = (str(app.get('domain') or '').strip().strip(';') + ';' + origin + ';').lstrip(';')
        changed = True
    try:
        configuration = json.loads(app.get('configuration') or '{}')
    except (TypeError, ValueError):
        configuration = {}
    if not isinstance(configuration, dict):
        configuration = {}
    if datasource_ids and not configuration.get('public_list') and not configuration.get('private_list'):
        configuration['public_list'] = datasource_ids
        configuration['private_list'] = datasource_ids
        app['configuration'] = json.dumps(configuration, ensure_ascii=False)
        changed = True
    if changed:
        _sqlbot_admin_json(base_url, token, '/api/v1/system/assistant', method='PUT', payload=app)
    return str(app.get('id') or '')


def _audit_assistant_values(values):
    data = {
        key: value for key, value in values.items()
        if key not in ('access_key', 'secret_key')
    }
    data.update({
        'access_key_configured': bool(values.get('access_key')),
        'secret_key_configured': bool(values.get('secret_key')),
    })
    return data


def _assistant_json(config, request=None):
    can_edit = _can_edit_assistant(request, config) if request is not None else True
    data = {
        'id': config.id,
        'scope': config.scope,
        'scope_label': ASSISTANT_SCOPE_LABELS.get(config.scope, config.scope),
        'owner_label': config.owner.username if config.owner_id else '全局助手',
        'name': config.name,
        'description': config.description,
        'assistant_type': config.assistant_type,
        'assistant_type_label': ASSISTANT_TYPE_LABELS.get(config.assistant_type, config.assistant_type),
        'embed_mode': config.embed_mode,
        'embed_mode_label': ASSISTANT_EMBED_MODE_LABELS.get(config.embed_mode, config.embed_mode),
        'widget_base_url': getattr(config, 'widget_base_url', ''),
        'widget_app_id': getattr(config, 'widget_app_id', ''),
        'default_datasource_id': getattr(config, 'default_datasource_id', ''),
        'enabled': 1 if config.enabled else 0,
        'can_edit': can_edit,
        'limited': not can_edit,
    }
    if can_edit:
        data.update({
            'entry_url': config.entry_url,
            'dashboard_config': getattr(config, 'dashboard_config', '[]'),
            'access_key': config.access_key,
            'access_key_configured': bool(config.access_key),
            'secret_key_configured': bool(config.secret_key),
        })
    return data


def _sqlbot_post_json(config, path, body, timeout=20):
    base_url = str(getattr(config, 'widget_base_url', '') or DEFAULT_SQLBOT_API_BASE_URL).strip().rstrip('/')
    request_obj = urllib.request.Request(
        base_url + path,
        data=json.dumps(body).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(request_obj, timeout=timeout) as response:
            raw = response.read().decode('utf-8')
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf-8', 'ignore')[:200]
        raise ValueError(f'SQLBot API 返回 HTTP {exc.code}：{detail}')
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, 'reason', exc)
        raise ValueError(f'无法连接 SQLBot API：{reason}')
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError('SQLBot API 返回内容不是有效 JSON')
    if isinstance(payload, dict) and payload.get('code') not in (None, 0, '0', 200, '200', True):
        message = payload.get('message') or payload.get('msg') or 'SQLBot API 调用失败'
        raise ValueError(str(message))
    return payload


def _sqlbot_access_token(config):
    payload = _sqlbot_post_json(config, '/api/v1/mcp/access_token', {
        'username': config.access_key,
        'password': config.secret_key,
    })
    token = None
    if isinstance(payload, dict):
        token = payload.get('token') or payload.get('access_token')
        data_payload = payload.get('data')
        if not token and isinstance(data_payload, dict):
            token = data_payload.get('token') or data_payload.get('access_token')
    if not token:
        raise ValueError('SQLBot 未返回有效 Token，请检查用户名和密码')
    return token


def _sqlbot_items(payload):
    items = payload.get('data') if isinstance(payload, dict) else payload
    if isinstance(items, dict):
        for key in ('data_sources', 'datasources', 'list', 'items'):
            if isinstance(items.get(key), list):
                return items[key]
    return items if isinstance(items, list) else []


def _extract_chat_id(payload):
    containers = []
    if isinstance(payload, dict):
        containers.append(payload)
        if isinstance(payload.get('data'), dict):
            containers.append(payload['data'])
    for container in containers:
        for key in ('chat_id', 'chatId', 'chatID', 'id'):
            value = container.get(key)
            if value not in (None, ''):
                return value
    return None


def _unwrap_sqlbot_payload(payload):
    current = payload
    for _ in range(3):
        if not isinstance(current, dict):
            break
        if any(key in current for key in ('columns', 'rows', 'sql', 'answer', 'chart')):
            break
        nested = None
        for key in ('data', 'result', 'output'):
            if isinstance(current.get(key), dict):
                nested = current[key]
                break
        if nested is None:
            break
        current = nested
    return current if isinstance(current, dict) else {}


def _normalize_sqlbot_answer(payload):
    data = _unwrap_sqlbot_payload(payload)
    columns = data.get('columns') or data.get('fields') or data.get('headers') or []
    rows = data.get('rows')
    if rows is None:
        rows = data.get('records')
    if rows is None and isinstance(data.get('data'), list):
        rows = data['data']
    if not isinstance(columns, list):
        columns = []
    if not isinstance(rows, list):
        rows = []
    if not columns and rows and isinstance(rows[0], dict):
        columns = list(rows[0].keys())
    chart = data.get('chart') or data.get('chart_config') or data.get('charts') or {}
    answer = data.get('answer')
    summary = data.get('summary') or data.get('analysis')
    if not summary and isinstance(answer, str):
        summary = answer
    sql = data.get('sql') or data.get('query_sql') or data.get('sql_text') or ''
    return {
        'title': data.get('title') or '',
        'sql': sql,
        'columns': columns,
        'rows': rows,
        'chart': chart,
        'summary': summary or '',
    }


def _visible_assistants(request):
    return AssistantConfig.objects.filter(Q(owner=request.user) | Q(scope='shared'))


def _visible_assistant(request, assistant_id):
    return _visible_assistants(request).filter(id=assistant_id).first()


def _can_edit_assistant(request, config):
    if config.scope == 'shared' or not config.owner_id:
        return _can_configure_shared_assistants(request)
    return config.owner_id == request.user.id


def _sqlbot_provider(config):
    return SQLBotRestProvider(config)


def _call_sqlbot_provider(config, callback):
    provider = _sqlbot_provider(config)
    try:
        return callback(provider)
    finally:
        provider.close()


def _sqlbot_dashboard_json(dashboard):
    return {
        'id': dashboard.id,
        'name': dashboard.name,
        'embed_url': dashboard.embed_url,
        'oid': dashboard.oid,
        'sort_order': dashboard.sort_order,
    }


def _sqlbot_session_json(session):
    return {
        'session_id': session.id,
        'chat_id': session.chat_id,
        'title': session.title,
        'datasource_id': session.datasource_id,
        'oid': session.oid,
        'last_active_at': session.last_active_at.strftime('%Y-%m-%d %H:%M:%S'),
    }


def _sqlbot_message_json(message):
    answer = {}
    if message.answer_json:
        try:
            answer = json.loads(message.answer_json)
        except (TypeError, ValueError):
            answer = {}
    return {
        'id': message.id,
        'role': message.role,
        'content': message.content,
        'answer': answer,
        'error': message.error,
        'created_at': message.created_at.strftime('%Y-%m-%d %H:%M:%S'),
    }


def _sync_sqlbot_dashboards(config):
    if config.assistant_type != 'sqlbot':
        SQLBotDashboard.objects.filter(assistant=config).delete()
        return
    try:
        items = json.loads(getattr(config, 'dashboard_config', '') or '[]')
    except (TypeError, ValueError):
        items = []
    if not isinstance(items, list):
        items = []
    names = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or '').strip()
        embed_url = str(item.get('embed_url') or '').strip()
        if not name or not embed_url:
            continue
        names.add(name)
        try:
            sort_order = int(item.get('sort_order') or 0)
        except (TypeError, ValueError):
            sort_order = 0
        SQLBotDashboard.objects.update_or_create(
            assistant=config,
            name=name,
            defaults={
                'embed_url': embed_url,
                'oid': str(item.get('oid') or '').strip(),
                'sort_order': sort_order,
                'enabled': item.get('enabled', True) not in (False, 0, '0', 'false', 'False'),
            },
        )
    SQLBotDashboard.objects.filter(assistant=config).exclude(name__in=names).delete()


def _visible_sqlbot_assistant(request, assistant_id):
    return _visible_assistants(request).filter(id=assistant_id, assistant_type='sqlbot').first()


def _recent_chat_reference(request, config):
    session = SQLBotChatSession.objects.filter(
        owner=request.user, assistant=config, enabled=True,
    ).order_by('-last_active_at').first()
    return session.chat_id if session else ''
