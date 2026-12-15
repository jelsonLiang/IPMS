import {escapeHtml, toast, getJson, postJson} from './core-utils.js';

  const assistantState = {
    loaded: false,
    loading: false,
    busy: false,
    assistantId: null,
    chats: [],
    sessionId: null,
    messages: [],
    widgetChecked: false,
    widgetAppId: null,
    widgetBaseUrl: '',
  };

  function assistantElement(id) {
    return document.getElementById(id);
  }

  function assistantSetStatus(message) {
    const box = assistantElement('assistantMessages');
    if (!box) return;
    box.innerHTML = `<div class="assistant-empty"><span><svg class="icon" aria-hidden="true"><use href="#i-spark"></use></svg></span><p>${escapeHtml(message)}</p></div>`;
  }

  function assistantRenderChats() {
    const select = assistantElement('assistantChatSelect');
    const deleteButton = assistantElement('assistantDeleteChat');
    if (deleteButton) deleteButton.disabled = !assistantState.sessionId;
    if (!select) return;
    if (!assistantState.chats.length) {
      select.innerHTML = '<option value="">暂无历史对话</option>';
      return;
    }
    select.innerHTML = assistantState.chats.map((item) => (
      `<option value="${item.session_id}">${escapeHtml(item.title || `对话 ${item.chat_id}`)}</option>`
    )).join('');
    if (assistantState.sessionId) select.value = String(assistantState.sessionId);
  }

  function assistantAnswerHtml(answer) {
    if (!answer || typeof answer !== 'object') return '';
    const parts = [];
    if (answer.summary) parts.push(`<p class="assistant-answer-summary">${escapeHtml(answer.summary)}</p>`);
    if (answer.sql) parts.push(`<pre class="assistant-sql">${escapeHtml(answer.sql)}</pre>`);
    const columns = Array.isArray(answer.columns) ? answer.columns : [];
    const rows = Array.isArray(answer.rows) ? answer.rows : [];
    if (columns.length || rows.length) {
      const headers = columns.length ? columns : (rows[0] && typeof rows[0] === 'object' ? Object.keys(rows[0]) : []);
      const head = headers.length ? `<tr>${headers.map((col) => `<th>${escapeHtml(col)}</th>`).join('')}</tr>` : '';
      const body = rows.slice(0, 20).map((row) => {
        const cells = headers.length
          ? headers.map((col) => `<td>${escapeHtml(row && typeof row === 'object' ? row[col] : row)}</td>`).join('')
          : `<td>${escapeHtml(typeof row === 'object' ? JSON.stringify(row) : row)}</td>`;
        return `<tr>${cells}</tr>`;
      }).join('');
      parts.push(`<div class="assistant-table-wrap"><table>${head}<tbody>${body}</tbody></table></div>`);
    }
    return parts.join('');
  }

  function assistantRenderMessages() {
    const box = assistantElement('assistantMessages');
    if (!box) return;
    if (!assistantState.messages.length) {
      assistantSetStatus(assistantState.loaded ? '输入问题开始问数，或选择一条历史对话。' : '正在加载可用的 SQLBot 助手…');
      return;
    }
    box.innerHTML = assistantState.messages.map((message) => {
      if (message.role === 'user') {
        return `<div class="assistant-message user"><div class="assistant-bubble">${escapeHtml(message.content)}</div></div>`;
      }
      const detail = assistantAnswerHtml(message.answer);
      const content = escapeHtml(message.content || (detail ? '' : '查询完成'));
      return `<div class="assistant-message bot"><div class="assistant-bubble">${content}${detail}</div></div>`;
    }).join('');
    box.scrollTop = box.scrollHeight;
  }

  async function assistantLoadAgents() {
    const panel = assistantElement('assistantPanel');
    if (!panel || assistantState.loading) return;
    assistantState.loading = true;
    assistantSetStatus('正在加载可用的 SQLBot 助手…');
    try {
      const result = await getJson('/api/assistants/sqlbot/assistants/');
      const assistants = Array.isArray(result.results) ? result.results : [];
      assistantState.assistantId = assistants.length ? assistants[0].id : null;
      if (assistantState.assistantId) {
        await assistantLoadChats();
      } else {
        assistantState.chats = [];
        assistantState.sessionId = null;
        assistantState.messages = [];
        assistantRenderChats();
        assistantSetStatus('尚未配置启用的 SQLBot 助手，请先在智能助手管理中添加。');
      }
      assistantState.loaded = true;
    } catch (error) {
      assistantSetStatus(error.message || '加载助手失败');
    } finally {
      assistantState.loading = false;
    }
  }

  function sqlbotWidgetButton() {
    if (!assistantState.widgetAppId) return null;
    const root = document.getElementById('sqlbot-assistant-root-' + assistantState.widgetAppId);
    return root?.querySelector('.sqlbot-assistant-chat-button') || null;
  }

  function toggleSqlbotWidget() {
    const button = sqlbotWidgetButton();
    if (!button) return false;
    button.click();
    return true;
  }

  function applySqlbotLayoutFix() {
    const styleId = 'sqlbot-layout-fix';
    document.getElementById(styleId)?.remove();
    const style = document.createElement('style');
    style.id = styleId;
    style.textContent = `
      #sqlbot-assistant-chat-container,
      #sqlbot-assistant-chat-container.sqlbot-assistant-enlarge {
        position: fixed !important;
        top: 50px !important;
        right: 0 !important;
        bottom: 0 !important;
        left: auto !important;
        width: 400px !important;
        height: calc(100vh - 50px) !important;
        max-height: calc(100vh - 50px) !important;
        z-index: 2147483000 !important;
        overflow: hidden !important;
      }
      #sqlbot-assistant-chat-container.sqlbot-assistant-enlarge { width: min(50vw, 720px) !important; }
      #sqlbot-assistant-chat-container iframe { width: 100% !important; height: 100% !important; display: block !important; }
    `;
    document.head.appendChild(style);
  }

  function waitForSqlbotWidget(timeoutMs = 8000) {
    return new Promise((resolve) => {
      const deadline = Date.now() + timeoutMs;
      const check = () => {
        if (sqlbotWidgetButton()) {
          resolve(true);
          return;
        }
        if (Date.now() >= deadline) {
          resolve(false);
          return;
        }
        setTimeout(check, 100);
      };
      check();
    });
  }

  async function assistantLoadWidgetConfig() {
    if (assistantState.widgetChecked) return Boolean(sqlbotWidgetButton());
    assistantState.widgetChecked = true;
    try {
      const result = await getJson('/api/assistants/sqlbot/widget/');
      const config = result.data;
      if (!config || !config.app_id) return false;
      assistantState.widgetAppId = String(config.app_id);
      assistantState.widgetBaseUrl = String(config.base_url || 'http://127.0.0.1:8000').replace(/\/$/, '');
      const scriptId = 'sqlbot-assistant-float-script-' + assistantState.widgetAppId;
      const hasHandler = Boolean(window.sqlbot_assistant_handler?.[assistantState.widgetAppId]);
      if (!document.getElementById(scriptId) && !hasHandler) {
        const script = document.createElement('script');
        script.id = scriptId;
        script.defer = true;
        script.async = true;
        const params = new URLSearchParams({
          id: assistantState.widgetAppId,
          online: 'true',
          userFlag: String(config.user_flag || document.documentElement.dataset.userId || 2),
          lang: 'zh-CN',
        });
        script.src = assistantState.widgetBaseUrl + '/assistant.js?' + params.toString();
        document.head.appendChild(script);
      }
      const ready = await waitForSqlbotWidget();
      if (ready) {
        applySqlbotLayoutFix();
        setTimeout(applySqlbotLayoutFix, 800);
      }
      return ready;
    } catch (error) {
      assistantState.widgetAppId = null;
      return false;
    }
  }

  async function assistantLoadChats(preferSessionId = null) {
    if (!assistantState.assistantId) return;
    try {
      const result = await getJson(`/api/assistants/${assistantState.assistantId}/sqlbot/chats/`);
      assistantState.chats = Array.isArray(result.results) ? result.results : [];
      const preferred = preferSessionId || assistantState.sessionId;
      const selected = assistantState.chats.some((item) => String(item.session_id) === String(preferred))
        ? preferred
        : (assistantState.chats[0] && assistantState.chats[0].session_id);
      assistantState.sessionId = selected || null;
      assistantRenderChats();
      if (assistantState.sessionId) await assistantSelectChat(assistantState.sessionId);
      else assistantRenderMessages();
    } catch (error) {
      toast(error.message || '加载对话失败', 'error');
    }
  }

  async function assistantSelectChat(sessionId) {
    if (!assistantState.assistantId || !sessionId) return;
    assistantState.sessionId = sessionId;
    assistantRenderChats();
    assistantSetStatus('正在加载对话记录…');
    try {
      const result = await getJson(`/api/assistants/${assistantState.assistantId}/sqlbot/chats/${sessionId}/messages/`);
      assistantState.messages = Array.isArray(result.results) ? result.results : [];
      assistantRenderMessages();
    } catch (error) {
      toast(error.message || '加载对话记录失败', 'error');
    }
  }

  async function assistantCreateChat() {
    if (!assistantState.assistantId) {
      toast('尚未配置可用的 SQLBot 助手', 'error');
      return;
    }
    try {
      const result = await postJson(`/api/assistants/${assistantState.assistantId}/sqlbot/chats/`, {});
      const session = result.session || {};
      await assistantLoadChats(session.session_id);
      const question = assistantElement('assistantQuestion');
      if (question) question.focus();
    } catch (error) {
      toast(error.message || '新建对话失败', 'error');
    }
  }

  async function assistantDeleteChat() {
    if (!assistantState.assistantId || !assistantState.sessionId) {
      toast('请先选择要删除的对话', 'error');
      return;
    }
    if (!window.confirm('确定删除当前对话吗？对话 ID 和对话记录将一并删除。')) return;
    try {
      await postJson(`/api/assistants/${assistantState.assistantId}/sqlbot/chats/${assistantState.sessionId}/delete/`, {});
      assistantState.sessionId = null;
      await assistantLoadChats();
      toast('对话已删除');
    } catch (error) {
      toast(error.message || '删除对话失败', 'error');
    }
  }

  async function assistantAsk(event) {
    if (event) event.preventDefault();
    if (assistantState.busy) return;
    if (!assistantState.assistantId) {
      toast('尚未配置可用的 SQLBot 助手', 'error');
      return;
    }
    const input = assistantElement('assistantQuestion');
    const button = assistantElement('assistantSendButton');
    const question = (input?.value || '').trim();
    if (!question) return;
    assistantState.busy = true;
    if (button) button.disabled = true;
    assistantState.messages.push({role: 'user', content: question});
    assistantRenderMessages();
    if (input) input.value = '';
    try {
      if (!assistantState.sessionId) await assistantCreateChat();
      const result = await postJson(`/api/assistants/${assistantState.assistantId}/sqlbot/ask/`, {
        session_id: assistantState.sessionId,
        question,
      });
      assistantState.messages.push({
        role: 'assistant',
        content: (result.answer && result.answer.summary) || '查询完成',
        answer: result.answer || {},
      });
      assistantRenderMessages();
    } catch (error) {
      assistantState.messages.push({role: 'assistant', content: '', error: error.message || '问数失败', answer: {summary: error.message || '问数失败'}});
      assistantRenderMessages();
      toast(error.message || '问数失败', 'error');
    } finally {
      assistantState.busy = false;
      if (button) button.disabled = false;
    }
  }

  function widgetChatIsOpen() {
    const container = document.getElementById('sqlbot-assistant-chat-container');
    return Boolean(container && container.style.display === 'block');
  }

  window.IPMSAssistant = {
    toggle() {
      const ready = assistantState.widgetChecked
        ? (assistantState.widgetAppId ? waitForSqlbotWidget(4000) : Promise.resolve(false))
        : assistantLoadWidgetConfig();
      ready.then((isReady) => {
        if (!isReady) {
          toast('SQLBot 小助手未就绪，请检查助手配置或稍后重试', 'error');
          return;
        }
        toggleSqlbotWidget();
      });
    },
    open() {
      if (!widgetChatIsOpen()) this.toggle();
    },
    close() {
      if (widgetChatIsOpen()) toggleSqlbotWidget();
    },
    reload() {
      assistantState.widgetChecked = false;
      assistantState.widgetAppId = null;
    },
  };
  window.toggleAssistant ||= function () {
    window.IPMSAssistant.toggle();
  };

  (function initAssistantPanel() {
    const chatSelect = assistantElement('assistantChatSelect');
    const input = assistantElement('assistantQuestion');
    if (chatSelect) {
      chatSelect.addEventListener('change', (event) => assistantSelectChat(event.target.value));
    }
    if (input) {
      input.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' && !event.shiftKey) {
          event.preventDefault();
          assistantAsk(event);
        }
      });
    }
  })();
  const sqlbot = document.querySelector('.sqlbot-fab');
  if (sqlbot) {
    let dragging = false;
    let startX = 0;
    let startY = 0;
    let originRight = 22;
    let originBottom = 22;
    sqlbot.addEventListener('pointerdown', (event) => {
      dragging = false;
      startX = event.clientX;
      startY = event.clientY;
      originRight = parseFloat(getComputedStyle(sqlbot).right) || 22;
      originBottom = parseFloat(getComputedStyle(sqlbot).bottom) || 22;
      sqlbot.setPointerCapture(event.pointerId);
    });
    sqlbot.addEventListener('pointermove', (event) => {
      if (!sqlbot.hasPointerCapture(event.pointerId)) return;
      const dx = event.clientX - startX;
      const dy = event.clientY - startY;
      if (Math.abs(dx) + Math.abs(dy) > 4) dragging = true;
      if (dragging) {
        sqlbot.style.right = `${Math.max(12, originRight - dx)}px`;
        sqlbot.style.bottom = `${Math.max(12, originBottom - dy)}px`;
      }
    });
    sqlbot.addEventListener('click', (event) => {
      if (dragging) event.stopImmediatePropagation();
    }, true);
  }

  window.assistantElement = assistantElement;
