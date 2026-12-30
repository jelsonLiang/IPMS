"""提供智能助手的服务层逻辑，支持通用/MaxKB 风格助手接入配置校验与 SQLBot REST/MCP 集成。后者包括令牌获取、数据源查询、会话创建、问数调用和回答规范化，并同步仪表板、会话与消息数据。"""

import base64
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models import Q
import hashlib
import json
import urllib.error
import urllib.request

from cryptography.fernet import Fernet, InvalidToken

from .models import AssistantConfig, SQLBotChatMessage, SQLBotChatSession, SQLBotDashboard
from accounts.models import AuditLog
from core.constants import (
    ASSISTANT_EMBED_MODE_LABELS, ASSISTANT_SCOPE_LABELS, ASSISTANT_TYPE_LABELS,
    DEFAULT_SQLBOT_API_BASE_URL,
)
from core.services import _audit, _can_configure_shared_assistants, _can_manage_assistants, _role_for_request


def _fernet_cipher():
    """基于 Django SECRET_KEY 派生 Fernet 密钥，用于加解密助手凭据。"""
    digest = hashlib.sha256(str(settings.SECRET_KEY).encode('utf-8')).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value):
    """加密凭据字符串；空值原样返回。"""
    text = str(value or '')
    if not text:
        return ''
    return _fernet_cipher().encrypt(text.encode('utf-8')).decode('utf-8')


def decrypt_secret(value):
    """解密凭据字符串；空值原样返回，密文无效时返回空字符串。"""
    text = str(value or '')
    if not text:
        return ''
    try:
        return _fernet_cipher().decrypt(text.encode('utf-8')).decode('utf-8')
    except (InvalidToken, ValueError, TypeError):
        return ''


def normalize_llm_api_base(value):
    """规范化大模型 API 地址，自动补齐 /chat/completions 后缀。
    
    Args:
        value: 用户输入的 Base URL 或完整 Chat Completions URL。
    
    Returns:
        str: 以 /chat/completions 结尾的 URL；空值返回空字符串。
    
    Raises:
        ValueError: 地址格式非法。
    """
    text = _normalize_assistant_endpoint(value, 'API 地址')
    if not text:
        return ''
    suffix = '/chat/completions'
    if not text.lower().endswith(suffix):
        text = text.rstrip('/') + suffix
    return text


def llm_chat(config, question, timeout=60, max_tokens=None):
    """调用兼容 OpenAI Chat Completions 的大模型接口并返回回答文本。

    Args:
        config (AssistantConfig): 含 llm_api_base / llm_api_key / llm_model 的助手配置。
        question (str): 用户提问内容。
        timeout (int): 请求超时秒数。
        max_tokens (int | None): 最大输出 token；用于测试连接的最小请求。

    Returns:
        str: 模型回答文本。

    Raises:
        ValueError: 配置缺失、HTTP 错误、响应非法或内容为空。
    """
    api_base = str(getattr(config, 'llm_api_base', '') or '').strip()
    model = str(getattr(config, 'llm_model', '') or '').strip()
    api_key = decrypt_secret(getattr(config, 'llm_api_key', ''))
    if not api_base or not model or not api_key:
        raise ValueError('请先完善 API 地址、API Key 和模型名称')
    body = {
        'model': model,
        'messages': [{'role': 'user', 'content': question}],
    }
    if max_tokens is not None:
        body['max_tokens'] = max_tokens
    request_obj = urllib.request.Request(
        api_base,
        data=json.dumps(body).encode('utf-8'),
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(request_obj, timeout=timeout) as response:
            raw = response.read().decode('utf-8')
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf-8', 'ignore')[:300]
        raise ValueError(f'大模型 API 返回 HTTP {exc.code}：{detail}')
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, 'reason', exc)
        raise ValueError(f'无法连接大模型 API：{reason}')
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError('大模型 API 返回内容不是有效 JSON')
    if not isinstance(payload, dict):
        raise ValueError('大模型 API 响应格式无效')
    if 'error' in payload:
        raise ValueError(str(payload['error'].get('message') or payload['error']))
    choices = payload.get('choices')
    if not isinstance(choices, list) or not choices:
        raise ValueError('大模型 API 未返回回答内容')
    message = choices[0].get('message') or {}
    content = message.get('content')
    if content is None:
        content = choices[0].get('text') or ''
    return str(content).strip()


class SQLBotRestProvider:
    """封装 SQLBot MCP REST 接口访问逻辑，使用助手配置中的地址、账号和密码完成令牌缓存、数据源查询、会话创建和自然语言问数。还提供工具元数据与统一调用入口，便于按工具名执行 SQLBot 操作。"""
    def __init__(self, config):
        """初始化 SQLBot REST 提供器并缓存助手配置。

        Args:
            config (AssistantConfig): 包含 SQLBot 地址、用户名和密码的助手配置。
        """
        self.config = config
        self._token = None

    def close(self):
        """释放提供器持有的资源；当前 REST 实现无需关闭连接。"""
        return None

    def _get_token(self):
        """获取并缓存可用于 SQLBot MCP 接口的访问 Token。

        Returns:
            str: 缓存或新获取的 SQLBot 访问 Token。
        """
        if not self._token:
            self._token = _sqlbot_access_token(self.config)
        return self._token

    def _oid(self, oid=None):
        """规范化组织标识，未传入时返回空字符串。

        Args:
            oid (str | None): 组织标识。

        Returns:
            str: 规范化后的组织标识。
        """
        return oid or ''

    def list_datasources(self, oid=None):
        """调用 SQLBot 的 /api/v1/mcp/mcp_ds_list 接口查询可用数据源。

        Args:
            oid (str | None): 可选组织标识，传入时加入请求体。

        Returns:
            list: SQLBot 返回的数据源条目列表。
        """
        body = {'token': self._get_token()}
        selected_oid = self._oid(oid)
        if selected_oid:
            body['oid'] = selected_oid
        payload = _sqlbot_post_json(self.config, '/api/v1/mcp/mcp_ds_list', body)
        return _sqlbot_items(payload)

    def create_chat(self, oid=None):
        """调用 SQLBot 的 /api/v1/mcp/mcp_start 接口创建新会话并提取会话 ID。

        Args:
            oid (str | None): 可选组织标识，传入时加入请求体。

        Returns:
            int | str: SQLBot 返回的新会话 ID。

        Raises:
            ValueError: SQLBot 未返回有效会话 ID。
        """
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
        """调用 SQLBot 的 /api/v1/mcp/mcp_question 接口进行自然语言问数并返回原始响应。

        Args:
            chat_id (str | int | None): 会话 ID，为空时自动创建新会话。
            question (str): 用户自然语言问题。
            datasource_id (str | None): 指定问数使用的数据源 ID。
            lang (str): 问数语言，默认 zh-CN。
            oid (str | None): 可选组织标识。
            return_img (bool): 是否要求返回图片。

        Returns:
            tuple[dict, int | str]: SQLBot 问数响应载荷和实际使用的会话 ID。
        """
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
        """返回 SQLBot 提供器支持的工具元数据列表。

        Returns:
            list: 包含数据源查询、创建会话和自然语言问数工具描述的列表。
        """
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
        """按工具名分派调用 SQLBot 的数据源查询、会话创建或问数能力。

        Args:
            tool (str): 工具名称。
            arguments (dict | None): 工具参数字典。

        Returns:
            dict: 工具执行结果，问数结果包含 chat_id 和 data。

        Raises:
            ValueError: 传入不支持的 SQLBot 工具名。
        """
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
    """将仪表板配置规范化为校验通过的 JSON 数组字符串。

    Args:
        value (str | list | None): 原始仪表板配置，可为 JSON 字符串或列表。

    Returns:
        str: 规范化后的仪表板配置 JSON 数组字符串。

    Raises:
        ValueError: 配置不是合法 JSON 数组，或仪表板地址无效。
    """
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
    """规范化并校验助手服务地址，补全 http 协议并去除尾部斜杠。

    Args:
        value (str | None): 原始地址。
        label (str): 用于错误提示的字段名称。

    Returns:
        str: 规范化后的地址；输入为空时返回空字符串。

    Raises:
        ValueError: 地址不是合法的 http 或 https URL。
    """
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
    """校验并整理助手创建或更新数据，生成可直接写入 AssistantConfig 的字段字典。

    Args:
        data (dict): 请求中的助手配置数据。
        request (HttpRequest): 当前请求，用于权限判断。
        existing (AssistantConfig | None): 已有助手配置，更新时用于回退未提交字段。

    Returns:
        dict: 规范化后的助手模型字段字典。

    Raises:
        ValueError: 权限不足，或名称、简介、模板、接入方式、地址、凭据、仪表板配置等字段无效。
    """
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

    llm_api_base = ''
    llm_api_key = ''
    llm_model = ''
    if assistant_type == 'general':
        embed_mode = 'link'
        entry_url = _normalize_assistant_endpoint(data.get('entry_url'), 'URL')
        if not entry_url:
            raise ValueError('URL不能为空')
        widget_base_url = ''
        widget_app_id = ''
        access_key = ''
        secret_key = ''
    elif assistant_type == 'llm':
        embed_mode = 'api'
        entry_url = ''
        widget_base_url = ''
        widget_app_id = ''
        access_key = ''
        secret_key = ''
        llm_api_base = normalize_llm_api_base(data.get('llm_api_base'))
        if not llm_api_base:
            raise ValueError('API 地址不能为空')
        llm_model = str(data.get('llm_model') or '').strip()
        if not llm_model:
            raise ValueError('模型名称不能为空')
        submitted_key = str(data.get('llm_api_key') or '').strip()
        if submitted_key:
            llm_api_key = encrypt_secret(submitted_key)
        elif existing and getattr(existing, 'llm_api_key', ''):
            llm_api_key = existing.llm_api_key
        else:
            raise ValueError('API Key 不能为空')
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
        'llm_api_base': llm_api_base,
        'llm_api_key': llm_api_key,
        'llm_model': llm_model,
        'enabled': data.get('enabled', getattr(existing, 'enabled', False)) in (True, 1, '1', 'true', 'True'),
    }


def _sqlbot_admin_token(base_url, username, password, timeout=20):
    """调用 SQLBot 管理端 /api/v1/mcp/access_token 接口获取管理员 Token。

    Args:
        base_url (str | None): SQLBot 服务基础地址，为空时使用默认地址。
        username (str): 管理员用户名。
        password (str): 管理员密码。
        timeout (int): 请求超时秒数。

    Returns:
        str: SQLBot 管理端访问 Token。

    Raises:
        ValueError: 登录 HTTP 失败、无法连接 SQLBot，或响应未返回有效 Token。
    """
    url = (base_url or DEFAULT_SQLBOT_API_BASE_URL).rstrip('/') + '/api/v1/mcp/access_token'
    body = json.dumps({'username': username, 'password': password}).encode()
    request_obj = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request_obj, timeout=timeout) as response:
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


def _sqlbot_admin_json(base_url, token, path, method='GET', payload=None, timeout=20):
    """携带 Bearer Token 调用 SQLBot 管理端 JSON 接口并返回业务数据。

    Args:
        base_url (str): SQLBot 服务基础地址。
        token (str): SQLBot 管理端访问 Token。
        path (str): 接口路径。
        method (str): HTTP 方法。
        payload (dict | None): 请求体数据。
        timeout (int): 请求超时秒数。

    Returns:
        dict | list | None: 响应的 data 字段；无 data 字段时返回原始响应载荷。

    Raises:
        ValueError: 接口 HTTP 失败、无法连接 SQLBot，或响应 code 表示调用失败。
    """
    url = base_url.rstrip('/') + path
    body = json.dumps(payload).encode() if payload is not None else None
    request_obj = urllib.request.Request(
        url,
        data=body,
        headers={'X-SQLBOT-TOKEN': 'Bearer ' + token, 'Content-Type': 'application/json'},
        method=method,
    )
    try:
        with urllib.request.urlopen(request_obj, timeout=timeout) as response:
            payload = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf-8', 'ignore')[:200]
        raise ValueError(f'SQLBot 接口调用失败：HTTP {exc.code} {detail}')
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError(f'无法连接 SQLBot：{exc}')
    if isinstance(payload, dict) and payload.get('code') not in (None, 0, '0', 200, '200'):
        raise ValueError(str(payload.get('msg') or payload.get('message') or 'SQLBot 接口调用失败'))
    return payload.get('data') if isinstance(payload, dict) else payload


def _sqlbot_widget_datasource_ids(base_url, token, timeout=20):
    """使用 Widget Token 调用 /api/v1/mcp/mcp_ds_list 接口提取数据源 ID 列表。

    Args:
        base_url (str): SQLBot 服务基础地址。
        token (str): Widget 或 MCP 访问 Token。
        timeout (int): 请求超时秒数。

    Returns:
        list: 数据源 ID 列表；请求失败或响应无法识别时返回空列表。
    """
    url = base_url.rstrip('/') + '/api/v1/mcp/mcp_ds_list'
    request_obj = urllib.request.Request(
        url,
        data=json.dumps({'token': token}).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(request_obj, timeout=timeout) as response:
            payload = json.loads(response.read().decode('utf-8'))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, ValueError):
        return []
    items = payload.get('data') if isinstance(payload, dict) else payload
    if isinstance(items, dict):
        items = next((items[key] for key in ('data_sources', 'datasources', 'list', 'items') if isinstance(items.get(key), list)), [])
    return [item['id'] for item in items if isinstance(item, dict) and item.get('id') not in (None, '')] if isinstance(items, list) else []


def _sqlbot_ensure_widget_app(base_url, username, password, host_origin, timeout=20):
    """确保 SQLBot 管理端存在适用于当前站点域名的 Widget 应用并配置数据源。

    Args:
        base_url (str): SQLBot 服务基础地址。
        username (str): 管理员用户名。
        password (str): 管理员密码。
        host_origin (str): 当前站点源地址，用于配置允许域名。
        timeout (int): 请求超时秒数。

    Returns:
        str: SQLBot Widget 应用 ID；未取得时为空字符串。
    """
    token = _sqlbot_admin_token(base_url, username, password, timeout=timeout)
    base_url = base_url.rstrip('/')
    apps = _sqlbot_admin_json(base_url, token, '/api/v1/system/assistant', timeout=timeout)
    apps = apps if isinstance(apps, list) else []
    origin = str(host_origin or '').strip().rstrip('/')
    basics = [app for app in apps if str(app.get('type')) in ('0', '0.0')]
    datasource_ids = _sqlbot_widget_datasource_ids(base_url, token, timeout=timeout)

    def allows_origin(app):
        """判断 SQLBot 应用允许的域名是否包含当前站点来源。

        Args:
            app (dict): SQLBot 应用配置字典。

        Returns:
            bool: 域名匹配时返回 True。
        """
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
        }, timeout=timeout)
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
        _sqlbot_admin_json(base_url, token, '/api/v1/system/assistant', method='PUT', payload=app, timeout=timeout)
    return str(app.get('id') or '')


def _audit_assistant_values(values):
    """为审计日志准备助手配置值，移除明文凭据并记录是否已配置。

    Args:
        values (dict): 助手配置字段字典。

    Returns:
        dict: 可安全写入审计日志的字段字典。
    """
    data = {
        key: value for key, value in values.items()
        if key not in ('access_key', 'secret_key', 'llm_api_key')
    }
    data.update({
        'access_key_configured': bool(values.get('access_key')),
        'secret_key_configured': bool(values.get('secret_key')),
        'llm_api_key_configured': bool(values.get('llm_api_key')),
    })
    return data


def _assistant_json(config, request=None):
    """将助手配置序列化为前端所需的 JSON 字典，并按请求用户标记编辑权限。

    Args:
        config (AssistantConfig): 助手配置对象。
        request (HttpRequest | None): 当前请求，用于计算 can_edit；为 None 时默认可编辑。

    Returns:
        dict: 助手详情数据字典，包含标签、归属、启用状态及有权限时可见的敏感配置标记。
    """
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
            'llm_api_base': getattr(config, 'llm_api_base', ''),
            'llm_model': getattr(config, 'llm_model', ''),
            'llm_api_key_configured': bool(getattr(config, 'llm_api_key', '')),
        })
    return data


def _sqlbot_post_json(config, path, body, timeout=20):
    """向 SQLBot MCP REST 接口发送 JSON POST 请求并解析响应。

    Args:
        config (AssistantConfig): 助手配置，提供服务地址和凭据。
        path (str): 接口路径。
        body (dict): 请求体数据。
        timeout (int): 请求超时秒数。

    Returns:
        dict | list: SQLBot 接口返回的 JSON 载荷。

    Raises:
        ValueError: HTTP 错误、无法连接 SQLBot、响应不是有效 JSON，或响应 code 表示调用失败。
    """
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
    """使用助手配置中的用户名和密码调用 SQLBot token 接口获取访问 Token。

    Args:
        config (AssistantConfig): 包含 SQLBot 地址和凭据的助手配置。

    Returns:
        str: SQLBot 访问 Token。

    Raises:
        ValueError: 响应未返回 token 或 access_token。
    """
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
    """从 SQLBot 数据源响应中提取条目列表。

    Args:
        payload (dict | list): SQLBot 接口响应载荷。

    Returns:
        list: 数据源条目列表；无法识别时返回空列表。
    """
    items = payload.get('data') if isinstance(payload, dict) else payload
    if isinstance(items, dict):
        for key in ('data_sources', 'datasources', 'list', 'items'):
            if isinstance(items.get(key), list):
                return items[key]
    return items if isinstance(items, list) else []


def _extract_chat_id(payload):
    """从 SQLBot 响应载荷中提取会话 ID。

    Args:
        payload (dict): SQLBot 接口响应载荷。

    Returns:
        int | str | None: 找到的 chat_id；未找到时返回 None。
    """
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
    """逐层解包 SQLBot 响应中的 data、result 或 output，直到取得业务数据字典。

    Args:
        payload (dict): SQLBot 原始响应载荷。

    Returns:
        dict: 解包后的业务数据字典；非字典或无法识别时返回空字典。
    """
    current = payload
    # 不同 SQLBot 版本会把业务数据包在 data/result/output 中，最多解包三层。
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
    """将 SQLBot 问数响应规范化为前端统一的回答结构。

    Args:
        payload (dict): SQLBot 问数原始响应载荷。

    Returns:
        dict: 包含 title、sql、columns、rows、chart 和 summary 的标准化回答字典。
    """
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
    """查询当前用户可见的助手配置，包括本人助手和全局助手。

    Args:
        request (HttpRequest): 当前请求，用于读取 request.user。

    Returns:
        QuerySet: 当前用户可见的 AssistantConfig 查询集。
    """
    return AssistantConfig.objects.filter(Q(owner=request.user) | Q(scope='shared'))


def _visible_assistant(request, assistant_id):
    """按 ID 查询当前用户可见的助手配置。

    Args:
        request (HttpRequest): 当前请求，用于读取 request.user。
        assistant_id (int): 助手配置 ID。

    Returns:
        AssistantConfig | None: 可见的助手配置；不存在时返回 None。
    """
    return _visible_assistants(request).filter(id=assistant_id).first()


def _can_edit_assistant(request, config):
    """判断当前请求用户是否有权编辑指定助手配置。

    Args:
        request (HttpRequest): 当前请求，用于读取 request.user。
        config (AssistantConfig): 待判断的助手配置。

    Returns:
        bool: 有编辑权限返回 True，否则返回 False。
    """
    if config.scope == 'shared' or not config.owner_id:
        return _can_configure_shared_assistants(request)
    return config.owner_id == request.user.id


def _sqlbot_provider(config):
    """根据助手配置创建 SQLBot REST 提供器。

    Args:
        config (AssistantConfig): 包含 SQLBot 地址和凭据的助手配置。

    Returns:
        SQLBotRestProvider: 新建的 SQLBot REST 提供器。
    """
    return SQLBotRestProvider(config)


def _call_sqlbot_provider(config, callback):
    """创建 SQLBot 提供器、执行回调，并确保结束后关闭提供器。

    Args:
        config (AssistantConfig): 包含 SQLBot 地址和凭据的助手配置。
        callback (Callable): 接收 provider 并执行的回调函数。

    Returns:
        Any: 回调函数的返回值。
    """
    provider = _sqlbot_provider(config)
    try:
        return callback(provider)
    finally:
        provider.close()


def _sqlbot_dashboard_json(dashboard):
    """将 SQLBot 仪表板记录序列化为 JSON 字典。

    Args:
        dashboard (SQLBotDashboard): 仪表板记录。

    Returns:
        dict: 仪表板展示数据字典。
    """
    return {
        'id': dashboard.id,
        'name': dashboard.name,
        'embed_url': dashboard.embed_url,
        'oid': dashboard.oid,
        'sort_order': dashboard.sort_order,
    }


def _sqlbot_session_json(session):
    """将 SQLBot 会话记录序列化为 JSON 字典。

    Args:
        session (SQLBotChatSession): 会话记录。

    Returns:
        dict: 包含会话 ID、chat_id、标题、数据源、组织和最后活跃时间的字典。
    """
    return {
        'session_id': session.id,
        'chat_id': session.chat_id,
        'title': session.title,
        'datasource_id': session.datasource_id,
        'oid': session.oid,
        'last_active_at': session.last_active_at.strftime('%Y-%m-%d %H:%M:%S'),
    }


def _sqlbot_message_json(message):
    """将 SQLBot 聊天消息序列化为 JSON 字典并解析回答内容。

    Args:
        message (SQLBotChatMessage): 聊天消息记录。

    Returns:
        dict: 包含角色、内容、结构化回答、错误信息和创建时间的字典。
    """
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
    """根据助手配置中的 dashboard_config 同步 SQLBotDashboard 记录。

    Args:
        config (AssistantConfig): 助手配置对象。
    """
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
    """按 ID 查询当前用户可见且类型为 SQLBot 的助手配置。

    Args:
        request (HttpRequest): 当前请求，用于读取 request.user。
        assistant_id (int): 助手配置 ID。

    Returns:
        AssistantConfig | None: 可见的 SQLBot 助手配置；不存在时返回 None。
    """
    return _visible_assistants(request).filter(id=assistant_id, assistant_type='sqlbot').first()


def _recent_chat_reference(request, config):
    """获取指定助手最近一次启用的会话 ID，用作组织或会话上下文参考。

    Args:
        request (HttpRequest): 当前请求，用于读取 request.user。
        config (AssistantConfig): 当前 SQLBot 助手配置。

    Returns:
        str: 最近会话 chat_id；无会话时返回空字符串。
    """
    session = SQLBotChatSession.objects.filter(
        owner=request.user, assistant=config, enabled=True,
    ).order_by('-last_active_at').first()
    return session.chat_id if session else ''
