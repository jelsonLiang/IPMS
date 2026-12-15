# SQLBOT MCP 接入设计

## 1. 总体结论

建议采用 **“Django 后端做 SQLBot MCP 适配器 + 前端只调用本系统高层接口”** 的方案。

不要让浏览器直连 `127.0.0.1:8001/mcp`。凭据、Token、MCP 协议差异、审计、错误处理都应留在 Django 后端。前端只访问本系统新增的高层 HTTP 接口。

用户提供的 SQLBot 测试账号密码只应在后端配置中保存，前端不回显、接口不返回、日志不记录。

---

## 2. 地址与配置项设计

用户提供的信息：

- SQLBOT 服务：`127.0.0.1:8000`
- MCP URL：`127.0.0.1:8001/mcp`
- 测试账号：`test`
- 测试密码：仅在后端配置，不写入 Markdown、前端代码或日志

当前实现已简化配置：不再在智能助手中保存“接入协议”和“SQLBot 服务地址”。

SQLBot Web/API 地址改为系统级配置，默认 `http://127.0.0.1:8000`，通过环境变量 `SQLBOT_API_BASE_URL` 覆盖；REST MCP 调用继续使用 `/api/v1/mcp/*`：

```19:22:ipms/settings.py
SQLBOT_API_BASE_URL = os.environ.get('SQLBOT_API_BASE_URL', 'http://127.0.0.1:8000')
SQLBOT_MCP_URL = os.environ.get('SQLBOT_MCP_URL', 'http://127.0.0.1:8001/mcp')
```

最终保留在 `AssistantConfig` 中与 SQLBot 接入相关的字段：

| 字段 | 含义 | 初始值 |
|---|---|---|
| `mcp_url` | MCP Gateway 地址 | `http://127.0.0.1:8001/mcp` |
| `access_key` | SQLBot 登录用户名 | `test` |
| `secret_key` | SQLBot 登录密码 | 后端加密保存，不前端展示 |
| `default_datasource_id` | 默认数据源 ID | 空，测试连接成功后由下拉框选择 |
| `dashboard_config` | SQLBot 仪表板配置 | `[]` |

已删除字段：

- `provider`
- `api_base_url`
- `default_oid`

默认工作空间 OID 不再手工配置，改为按当前用户的近期对话 ID 自动推断。

协议不再由用户选择，而是由 `embed_mode` 自动推断：

- `embed_mode='mcp'`：使用 SSE MCP Gateway
- 其他模式：使用 REST MCP 接口

---

## 3. 后端核心模块设计

新增一个深模块：`SQLBotAssistantModule`。

它对前端只暴露少量高层接口，内部隐藏两种适配器：

```text
SQLBotAssistantModule
  ├── RestMcpAdapter      调用 8000/api/v1/mcp/*，当前项目已验证可用
  └── GatewayMcpAdapter   调用 8001/mcp，按标准 MCP 协议对接
```

统一接口建议：

```python
class SQLBotProvider:
    def list_datasources(self, oid=None): ...
    def create_chat(self, oid=None) -> chat_id: ...
    def ask(self, chat_id, question, datasource_id=None, lang='zh-CN') -> normalized_answer: ...
    def list_dashboards(self) -> list: ...
```

这样前端永远不需要知道底层使用的是 `8000/api/v1/mcp/*` 还是 `8001/mcp`。适配器由接入方式自动选择，不需要额外配置。

---

## 4. 数据模型设计

为了支持“对话选择”和“多轮对话”，不能只依赖前端临时变量，建议落库三张表。

### 4.1 `SQLBotChatSession`

| 字段 | 说明 |
|---|---|
| `owner` | IPMS 用户 |
| `assistant` | `AssistantConfig` |
| `chat_id` | SQLBot 返回的会话 ID |
| `title` | 会话标题，可用首问生成 |
| `datasource_id` | 当前会话绑定的数据源 |
| `oid` | 工作空间 ID，可选 |
| `last_active_at` | 最近使用时间 |
| `enabled` | 是否启用 |

建议约束：

```text
unique(assistant, chat_id)
index(owner, assistant, last_active_at)
```

### 4.2 `SQLBotChatMessage`

| 字段 | 说明 |
|---|---|
| `session` | 会话 |
| `role` | `user` / `assistant` |
| `question` | 用户问题 |
| `answer_json` | 结构化回答：SQL、字段、数据、图表 |
| `error` | 错误信息 |
| `created_at` | 时间 |

### 4.3 `SQLBotDashboard`

| 字段 | 说明 |
|---|---|
| `assistant` | 所属 SQLBot 助手 |
| `name` | 仪表板名称 |
| `embed_url` | 嵌入地址 |
| `oid` | 工作空间 |
| `sort_order` | 展示顺序 |
| `enabled` | 是否启用 |

---

## 5. 后端接口设计

建议在 `core/urls.py` 增加以下接口。

### 5.1 创建会话

```http
POST /api/assistants/<assistant_id>/sqlbot/chats/
```

请求：

```json
{
  "datasource_id": 1,
  "oid": ""
}
```

响应：

```json
{
  "session_id": 12,
  "chat_id": 987,
  "title": "新会话"
}
```

### 5.2 会话列表

```http
GET /api/assistants/<assistant_id>/sqlbot/chats/
```

响应：

```json
{
  "results": [
    {
      "session_id": 12,
      "chat_id": 987,
      "title": "销售趋势分析",
      "last_active_at": "2026-12-14 10:00:00"
    }
  ]
}
```

### 5.3 消息列表

```http
GET /api/assistants/<assistant_id>/sqlbot/chats/<session_id>/messages/
```

响应：

```json
{
  "results": [
    {
      "role": "user",
      "content": "统计本月销售额"
    },
    {
      "role": "assistant",
      "answer": {
        "sql": "SELECT ...",
        "columns": ["month", "amount"],
        "rows": [],
        "chart": {}
      }
    }
  ]
}
```

### 5.4 多轮问数

扩展现有 `/api/assistants/<assistant_id>/sqlbot/ask/`。

```http
POST /api/assistants/<assistant_id>/sqlbot/ask/
```

请求：

```json
{
  "session_id": 12,
  "chat_id": 987,
  "question": "按产品再拆一下",
  "datasource_id": 1,
  "lang": "zh-CN"
}
```

响应：

```json
{
  "message_id": 88,
  "chat_id": 987,
  "answer": {
    "title": "本月销售额按产品统计",
    "sql": "SELECT ...",
    "columns": ["product", "amount"],
    "rows": [],
    "chart": {},
    "summary": ""
  }
}
```

核心规则：

1. 前端必须传 `chat_id`，保证多轮对话；
2. 后端校验 `chat_id` 是否属于当前用户和当前助手；
3. 若 Token 过期，后端自动刷新一次并重试；
4. 不向前端返回 SQLBot Token、密码、内部错误堆栈；
5. 审计记录只保存助手 ID、会话 ID、数据源 ID、问题摘要，不保存凭据。

### 5.5 数据源

```http
POST /api/assistants/<assistant_id>/sqlbot/datasources/
```

现有接口已具备基础能力，可保留：

```2923:2923:core/views.py
return JsonResponse({'results': _sqlbot_items(payload)})
```

### 5.6 仪表板列表

```http
GET /api/assistants/<assistant_id>/sqlbot/dashboards/
```

响应：

```json
{
  "results": [
    {
      "id": 3,
      "name": "销售经营看板",
      "embed_url": "/sqlbot/embed/dashboard/3/",
      "oid": ""
    }
  ]
}
```

如果当前 SQLBot 版本没有仪表板列表接口，一期由 `SQLBotDashboard` 表配置，禁止前端传任意 URL。

---

## 6. 浮窗问答页面设计

当前 `base.html` 已经有全局浮窗和面板，但面板内容还是空占位：

```107:124:core/templates/core/base.html
<aside class="assistant-panel" id="assistantPanel" ...>
  ...
  <div class="assistant-body">
    <div class="assistant-empty">
      ...
      <strong>助手入口尚未配置</strong>
    </div>
  </div>
</aside>
<button class="sqlbot-fab" ... onclick="toggleAssistant()">
```

目前仅做 class 切换：

```152:159:core/templates/core/base.html
function toggleAssistant() {
  const panel = document.getElementById('assistantPanel');
  if (!panel) return;
  const open = panel.classList.toggle('open');
  panel.setAttribute('aria-hidden', open ? 'false' : 'true');
}
```

建议替换为前端模块 `window.IPMSAssistant`：

```js
window.IPMSAssistant = {
  open(),
  close(),
  toggle(),
  loadChats(),
  selectChat(sessionId),
  createChat(),
  ask(question)
}
```

浮窗最终 UI 结构：

```text
智能助手
├─ 历史对话选择：[销售分析 ▼] [删除对话] [新对话]
├─ 对话区：用户问题 / SQL / 数据表格 / 图表（占满窗口宽度）
└─ 输入区：输入框 + 发送按钮（占满窗口宽度）
```

助手自动选取第一个启用的 SQLBot 助手，不再显示助手选择框；数据源由助手配置中的“默认数据源”决定，浮窗不再显示数据源选择框。

交互流程：

1. 用户点击顶栏 Spark 按钮或右下浮窗；
2. 调用 `IPMSAssistant.toggle()` 打开 `assistantPanel`；
3. 首次打开时加载启用助手、会话列表、数据源；
4. 用户选择会话或新建会话；
5. 输入问题后调用 `ask`；
6. 后端用同一个 `chat_id` 调 SQLBot，实现多轮；
7. 返回后写入消息区并落库。

---

## 7. 数据看板中的 SQLBot 仪表板子页

当前数据看板是独立页面：

```721:784:core/views.py
def dashboard(request):
    context = base_context(request, 'dashboard')
    ...
    return render(request, 'core/dashboard.html', context)
```

建议在 `dashboard.html` 中增加二级子页签：

```text
数据看板
├─ 经营概览       现有指标卡和图表
└─ SQLBot 仪表板   iframe + 仪表板切换下拉
```

路由建议使用 query 参数保存状态，兼容现有多 Tab 机制：

```text
/dashboard/?view=overview
/dashboard/?view=sqlbot&dashboard_id=3
```

现有多 Tab 外壳会保留 query 参数，并自动给 iframe 加 `embed=1`：

```2141:2146:core/static/core/app.js
function iframeSrc(url) {
  try {
    const target = new URL(url, location.origin);
    if (!target.searchParams.has('embed')) target.searchParams.set('embed', 1);
    return target.pathname + target.search;
  } catch (e) { return url; }
}
```

仪表板切换逻辑：

1. 后端返回当前用户可用的 SQLBot 仪表板列表；
2. 前端下拉切换 `dashboard_id`；
3. 后端校验该仪表板属于当前助手；
4. iframe 地址必须由后端生成或校验，不允许前端直接传任意 URL。

需要注意，当前系统限制同源 iframe：

```175:176:ipms/settings.py
# 允许多 Tab 外壳以同源 iframe 嵌套业务页面
X_FRAME_OPTIONS = 'SAMEORIGIN'
```

SQLBot 仪表板要能被 iframe 嵌入，需要 SQLBot 侧允许 `frame-ancestors`。如果 SQLBot 不允许嵌套，建议增加 Django 反向代理包装页，让前端访问同源地址，由后端转发到 `127.0.0.1:8000`。

---

## 8. 标准 MCP Gateway 接入方式

对于 `http://127.0.0.1:8001/mcp`，建议后端按标准 MCP 客户端封装，而不是把协议细节散落在业务视图中。

### 8.1 工具列表接口

```http
POST /api/assistants/<assistant_id>/sqlbot/mcp/tools/
```

响应：

```json
{
  "tools": [
    {
      "name": "sqlbot_ask_data",
      "description": "自然语言问数",
      "inputSchema": {}
    }
  ]
}
```

### 8.2 工具调用接口

```http
POST /api/assistants/<assistant_id>/sqlbot/mcp/call/
```

请求：

```json
{
  "tool": "sqlbot_ask_data",
  "arguments": {
    "question": "统计本月销售额",
    "chat_id": 987
  }
}
```

后端负责：

1. 初始化 MCP session；
2. 调用 `tools/list` / `tools/call`；
3. 处理 SSE 或 Streamable HTTP；
4. 将 SQLBot 返回结构标准化；
5. 屏蔽 Token 和协议细节。

---

## 9. 落地顺序

1. 给 `AssistantConfig` 增加 `mcp_url`、`default_datasource_id`、`dashboard_config` 字段并执行迁移；
2. 把现有 `_sqlbot_post_json`、`_sqlbot_access_token` 重构成 `RestMcpAdapter`；
3. 新增 `GatewayMcpAdapter` 对接 `8001/mcp`；
4. 新增会话、消息、仪表板三张表；
5. 新增高层 Django 接口；
6. 用 `window.IPMSAssistant` 替换当前空面板；
7. 在 `dashboard.html` 增加 “SQLBot 仪表板” 子页和切换器；
8. 补充权限、审计和异常提示。

---

## 10. 协议确认与落地状态

`127.0.0.1:8001/mcp` 已确认是 **SSE 类型 MCP**。

当前实现已按 SSE 传输落地：

1. 优先通过 `GET /mcp` 建立 `text/event-stream` 事件流；
2. 解析服务端 `endpoint` 事件，取得 JSON-RPC 回传地址；
3. 通过 `tools/list` 完成工具发现；
4. 通过 `tools/call` 完成数据源查询、会话创建和问数；
5. JSON-RPC 响应从 SSE `message` 事件中按 `id` 匹配；
6. 同时保留 Streamable HTTP 兼容路径，便于网关切换实现；
7. 请求结束后关闭 SSE 连接，避免连接泄漏。
