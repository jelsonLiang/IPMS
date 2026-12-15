# SQLBot API 中文说明文档

> 生成日期：2026-12-14
> 分析对象：本地 SQLBot 服务 `http://127.0.0.1:8000/docs#/`
> 资料来源：本地 OpenAPI 解析结果、SQLBot 官方文档站、GitHub 社区《SQLBot OpenAPI 接口文档 v1.0.0》、LobeHub SQLBot MCP 工具清单，以及本项目实际对接代码。
>
> 说明：本地 `/docs` 页面只是 Swagger UI 外壳，真实接口定义在 `/openapi.json?lang=en`。该地址需要登录态（`X-SQLBOT-TOKEN` 请求头），直接访问返回 401。因此下文对本地接口的描述，基于此前从 `/docs` 页面导出的 OpenAPI 响应内容，并经本项目实际调用验证；网络资料部分用于补充本地版本未暴露或尚未封装的能力。

---

## 一、SQLBot API 体系概览

SQLBot 提供三类对外集成方式，适用于不同场景：

| 体系 | 典型路径 | 适用场景 | 认证方式 |
|---|---|---|---|
| **MCP 接口** | `/api/v1/mcp/*` | AI 应用 / 智能体平台（Dify、MaxKB、n8n、Coze）通过 MCP 调用 | 用户名/密码换取 Token，后续请求携带 Token |
| **OpenAPI 接口** | `/openapi/*` | 业务系统直接集成，获得完整对话、分析、预测能力 | Bearer Token + `X-Sqlbot-Token` 双请求头（v1.0.0 文档）；v1.5+ 支持 AK/SK 生成 JWT |
| **嵌入式 Web 应用** | `/chat`、`/embed/*` 等前端页面 | 通过 iframe 嵌入第三方业务系统 | 依赖登录态或高级应用凭证 |

本项目 IPMS 使用的是 **MCP 接口**（`/api/v1/mcp/*`），以“智能助手”模块承载 SQLBot 问数能力。

---

## 二、认证机制

### 2.1 本地 MCP 认证流程（当前项目采用）

```
用户名 + 密码
    │  POST /api/v1/mcp/access_token
    ▼
  Token
    │  作为 token 参数传入后续 MCP 接口
    ▼
mcp_ds_list / mcp_start / mcp_question
```

特点：
- 凭据只保存在 IPMS 后端，前端不接触 Token；
- Token 不回显、不写入审计日志；
- 编辑智能助手时密码留空表示沿用已保存密码。

### 2.2 官方 API 认证的版本差异

| 版本 | 认证方式 |
|---|---|
| v1.4.0 及之前 | RSA 非对称加密：用户名/密码用 RSA 公钥加密后传输，密钥对存于 PostgreSQL `rsa` 表；Token 从登录请求中获取 |
| v1.5.0 起 | 支持 API Key：在 API Key 页面获取 Access Key / Secret Key，生成 JWT Token，请求头使用 `x-sqlbot-ask-token: sk <token>` |
| OpenAPI v1.0.0 文档 | `POST /openapi/getToken` 获取 Token，后续请求携带 `Authorization: Bearer <token>` 和 `X-Sqlbot-Token: <token>` |

> 提示：本地服务以实际 `/docs` 为准。此前配置的 SQLBot AK/SK 走 `/api/v1/mcp/access_token` 返回 “Incorrect account or password”，说明该本地版本此接口实际接受的是**登录用户名和密码**，而非 AK/SK。

---

## 三、本地 MCP 接口详解（`/api/v1/mcp/*`）

以下接口经本项目实际调用验证可用。

### 3.1 `POST /api/v1/mcp/access_token`

获取访问令牌。

| 参数 | 类型 | 说明 |
|---|---|---|
| `username` | string | SQLBot 登录用户名 |
| `password` | string | SQLBot 登录密码 |

返回：`token` 或 `access_token`（可能在 `data` 节点下）。

用途：所有后续 MCP 调用的凭据入口。

---

### 3.2 `POST /api/v1/mcp/mcp_ds_list`

获取当前用户可见的数据源列表。

| 参数 | 类型 | 说明 |
|---|---|---|
| `token` | string | access_token 返回的 Token |
| `oid` | string | 可选，工作空间 ID（新版支持） |

返回：数据源数组，包含 `id`、`name`、`type` / `type_name`、状态、表数量等。

用途：
- 连接测试时验证凭据有效性并统计数据源数量；
- 问数前让用户选择数据源，或由 SQLBot 自动选择。

---

### 3.3 `POST /api/v1/mcp/mcp_start`

创建 MCP 会话。

| 参数 | 类型 | 说明 |
|---|---|---|
| `token` | string | Token |
| `oid` | string | 可选，1.10.0+ 用于绑定工作空间 |

返回：`chat_id`，用于后续多轮问答。

---

### 3.4 `POST /api/v1/mcp/mcp_question`

自然语言问数（核心接口）。

| 参数 | 类型 | 说明 |
|---|---|---|
| `question` | string | 用户自然语言问题 |
| `chat_id` | integer | 会话 ID，由 `mcp_start` 返回 |
| `token` | string | Token |
| `datasource_id` | integer/string | 可选，指定数据源；不传则自动匹配 |
| `stream` | boolean | 是否流式输出，本项目使用 `false` |
| `lang` | string | 语言，如 `zh-CN`、`zh-TW`、`en` |
| `return_img` | boolean | 是否返回图表图片；`false` 时仅返回 SQL、数据与图表配置 |
| `oid` | string | 1.8.x/1.9.x 用于指定工作空间；1.10.0+ 已移到 `mcp_start`，此处传参不再生效 |
| `custom_model` | string | 1.10.1+ 指定问数模型 ID |

返回内容包含：
- 标题
- 生成的 SQL
- 查询字段（columns）
- 查询结果数据
- 图表配置 / 图片
- 记录 ID（`chat_record_id`）等

特殊命令：
- `/analysis`：基于最近一条问数记录做数据分析
- `/predict`：基于最近一条问数记录做数据预测
- 需要先完成一次正常问数并生成图表，且在同一 `chat_id` 下调用。

---

### 3.5 `/api/v1/mcp/mcp_assistant`

OpenAPI 文档中存在，与助手/智能体相关。本项目尚未封装调用，具体参数以本地 `/docs` 展开为准。

### 3.6 其他 MCP 工具（官方文档描述，本地版本未必全部具备）

| 工具 | 版本 | 功能 |
|---|---|---|
| `access_token` | — | 获取 Token |
| `mcp_ws_list` | 1.8.0+ | 获取当前用户可访问的工作空间列表（返回 `oid`） |
| `mcp_datasource_list` | 1.6.0+ | 获取数据源列表及 ID；1.10.0+ 支持按 `oid` 查询 |
| `mcp_model_list` | 1.10.1+ | 获取可用 AI 模型列表，配合 `custom_model` 指定模型 |

---

## 四、官方 OpenAPI 接口清单（`/openapi/*`）

来源：GitHub 社区整理的《SQLBot OpenAPI 接口文档 v1.0.0》（2025-10-30 更新）。该套接口与本地 `/api/v1/mcp/*` 不是同一套前缀，是否可用取决于本地版本。

统一约定：
- 前缀：`/openapi`
- 格式：`application/json`，流式接口为 `text/event-stream`
- 除 `getToken` 外，请求头：`Authorization: Bearer <access_token>` + `X-Sqlbot-Token: <access_token>`

| 接口 | 方法 | 功能 |
|---|---|---|
| `/openapi/getToken` | POST | 获取访问令牌，可选创建首个聊天。参数：`username`、`password`、`create_chat` |
| `/openapi/getDataSourceList` | GET | 获取当前用户工作空间内可访问的数据源列表 |
| `/openapi/getDataSourceByIdOrName` | POST | 按 ID 或名称查询数据源，至少提供其一 |
| `/openapi/createRecordAndBindDb` | POST | 创建聊天记录并绑定数据源。参数：`title`、`db_id`、`origin` |
| `/openapi/chat` | POST | 执行对话，SSE 返回推理、SQL、图表与总结。支持 `question`、`chat_id`、`db_id`、`my_sql`、`my_promote`、`my_schema`、`intent`、`analysis`、`predict`、`recommend`、`no_reasoning`、`history_open` 等 |
| `/openapi/getData` | POST | 获取聊天生成的图表数据。参数：`chat_record_id` |
| `/openapi/getRecommend` | POST | SSE 生成推荐问题。参数：`chat_record_id`、`chat_id` |
| `/openapi/deleteChats` | POST | 批量或全部清理聊天记录。参数：`chat_ids`，为空表示清理全部 |
| `/openapi/analysis` | POST | SSE 基于聊天记录做分析。参数含 `chat_record_id`、`chat_id`、`question` 等 |
| `/openapi/predict` | POST | SSE 基于聊天记录做预测，参数同分析接口 |

`/openapi/chat` 的 SSE 事件类型包括：`id`、`brief`、`datasource`、`datasource-result`、`sql-result`、`chart-result`、`chart-data`、`data-finish`、`analysis-result`、`predict-result`、`recommended_question`、`warning`、`error`、`finish` 等。

典型调用顺序：

```
getToken → getDataSourceList / getDataSourceByIdOrName
        → createRecordAndBindDb（可选）
        → chat
        → getData / getRecommend / analysis / predict（按需）
        → deleteChats（清理）
```

---

## 五、MCP 生态工具能力（第三方封装参考）

来源：LobeHub `wenRou21/sqlbot-mcp` 0.1.0。该封装将 SQLBot Agent API 暴露为 9 个工具，可据此了解 SQLBot 对外能力的完整边界：

| 工具 | 类别 | 功能 |
|---|---|---|
| `sqlbot_health` | 健康检查 | 连通性检查 |
| `sqlbot_list_datasources` | 数据源 | 列出可用数据源 |
| `sqlbot_list_tables` | 元数据 | 列出数据表 |
| `sqlbot_describe_table` | 元数据 | 描述表结构 |
| `sqlbot_ask_data` | 数据问答 | 自然语言问数 |
| `sqlbot_generate_report` | 报告 | 生成报告，支持 SVG 输出 |
| `sqlbot_list_alert_rules` | 告警 | 列出告警规则 |
| `sqlbot_run_alert_rule` | 告警 | 运行指定告警规则 |
| `sqlbot_list_alert_events` | 告警 | 列出告警事件 |

该封装要求 `SQLBOT_URL`、`SQLBOT_ACCESS_KEY`、`SQLBOT_SECRET_KEY`，说明部分版本/部署形态下 AK/SK 用于 Agent API 而非 MCP 登录接口。

---

## 六、SQLBot API 可以实现哪些功能

综合本地接口与官方文档，API 可支撑以下能力：

### 6.1 已在本项目落地

1. **身份认证**：用户名/密码换取 Token，凭据由后端保管，前端不可见。
2. **连接测试**：验证 API 地址、用户名、密码是否正确，并统计数据源数量。
3. **数据源查询**：列出可见数据源及名称、类型、状态、表数量。
4. **自然语言问数**：中文提问，自动生成 SQL 并执行，返回结构化结果。
5. **指定数据源**：可传 `datasource_id`；不传则由 SQLBot 依据问题、数据源描述自动匹配。
6. **多轮会话**：通过 `chat_id` 保持同一会话连续提问。
7. **结果展示**：返回 SQL、字段、数据、图表配置等，项目以 JSON 方式展示。
8. **权限隔离**：每个账号仅能使用自己的个人助手或全局助手；未启用助手不可调用。
9. **安全审计**：问数操作写入系统日志，密码与 Token 不明文记录、不回显。

### 6.2 文档中存在但本项目尚未封装

1. **表结构与字段明细浏览**（`sqlbot_list_tables`、`sqlbot_describe_table`）
2. **数据分析 `/analysis` 与数据预测 `/predict`**
3. **报告生成**（`sqlbot_generate_report`，含图表/SVG）
4. **告警规则与告警事件管理**
5. **工作空间管理**（`mcp_ws_list`，`oid` 隔离）
6. **模型选择与切换**（`mcp_model_list`、`custom_model`）
7. **流式输出（SSE）展示**
8. **推荐问题** `/openapi/getRecommend`
9. **聊天记录清理** `/openapi/deleteChats`
10. **自定义 SQL、自定义提示词、自定义 Schema**（OpenAPI `chat` 接口参数）

---

## 七、版本差异速查

| 版本 | 关键变化 |
|---|---|
| 1.5.0 之前 | MCP 不支持指定数据源，由 SQLBot 自动匹配 |
| 1.6.0+ | 新增 `mcp_datasource_list`，可在问数时指定 `datasource_id` |
| 1.8.0+ | 新增 `mcp_ws_list` 支持工作空间；`return_img=false` 可关闭图表渲染 |
| 1.10.0+ | 工作空间参数从 `mcp_question` 移到 `mcp_start`（`oid` + `token`）；`mcp_question` 传 `oid` 失效 |
| 1.10.1+ | 新增 `mcp_model_list`，支持通过 `custom_model` 指定问数模型 |
| 认证 v1.5.0+ | AK/SK 生成 JWT，请求头 `x-sqlbot-ask-token: sk <token>` |

---

## 八、对 IPMS 智能助手模块的后续建议

1. **数据源与表结构浏览**：接入 `mcp_datasource_list` 之外的元数据接口，让用户在提问前了解可查的表和字段，降低自然语言提问门槛。
2. **会话管理**：提供历史会话列表、重命名、清理，复用 `chat_id` 做连续分析。
3. **分析与预测**：封装 `/analysis`、`/predict` 快捷命令，对已生成图表的结果做二次分析。
4. **报告导出**：对接报告生成工具，把 SQL、图表、结论导出为文档或 SVG。
5. **工作空间隔离**：若本地版本 ≥ 1.8.0，可接入 `mcp_ws_list`，按 `oid` 隔离不同部门的数据边界。
6. **流式体验**：对耗时问数启用 SSE，前端逐段展示推理、SQL 与结果。
7. **告警能力**：若业务需要数据监控，可接入告警规则与事件接口。

---

## 九、资料来源

1. 本地服务 `http://127.0.0.1:8000/docs#/`（Swagger UI）及其引用的 `/openapi.json?lang=en`（需登录态）
2. SQLBot 官方文档：MCP 常见问题 `https://dataease.cn/sqlbot/v1/faq/mcp/`
3. SQLBot 官方文档：其他问题（API 认证说明）`https://dataease.cn/sqlbot/v1/faq/other/`
4. GitHub：`huhuhuhr-1/SQLBot` Release v1.0.0《SQLBot OpenAPI 接口文档》
5. LobeHub：`wenRou21/sqlbot-mcp` 0.1.0 工具清单
6. 本项目 `core/views.py`、`core/tests.py` 的实际对接代码与验证结果

> 注：不同 SQLBot 版本的接口路径、参数与认证方式存在差异。实际接入前请以本地服务 `/docs` 展开的接口定义为准。
