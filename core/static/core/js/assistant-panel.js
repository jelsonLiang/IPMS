/*
 * 实现智能助手面板与 SQLBot 悬浮组件，加载助手、历史会话和消息并渲染问数结果与错误提示。
 * 提供问数提交、会话增删切换、组件脚本注入、布局修正、全局开关入口及悬浮按钮拖拽交互。
 */

import {escapeHtml, toast, getJson, postJson} from './core-utils.js';

  const assistantState = {
    loaded: false,
    loading: false,
    busy: false,
    assistantId: null,
    assistantType: 'sqlbot',
    chats: [],
    sessionId: null,
    messages: [],
    widgetChecked: false,
    widgetAppId: null,
    widgetBaseUrl: '',
  };

  /**
   * 根据元素 ID 获取智能助手面板中的 DOM 元素。
   * @param {string} id - 目标元素的 ID。
   * @returns {HTMLElement|null} 找到的页面元素，未找到时返回 null。
   */
  function assistantElement(id) {
    return document.getElementById(id);
  }

  /**
   * 将指定消息渲染为助手消息区的空状态提示，并转义消息内容。
   * @param {string} message - 要显示的状态提示文本。
   * @returns {void} 无返回值。
   */
  function assistantSetStatus(message) {
    const box = assistantElement('assistantMessages');
    if (!box) return;
    box.innerHTML = `<div class="assistant-empty"><span><svg class="icon" aria-hidden="true"><use href="#i-spark"></use></svg></span><p>${escapeHtml(message)}</p></div>`;
  }

  /**
   * 渲染历史对话下拉框和删除按钮状态；无会话时显示暂无历史对话，有会话时按当前会话 ID 回选。
   * @returns {void} 无返回值。
   */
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

  /**
   * 将问数回答对象转换为 HTML，包括摘要、SQL 代码块以及最多 20 行的数据表格，并转义动态内容。
   * @param {Object|null} answer - 包含 summary、sql、columns 和 rows 的回答数据。
   * @returns {string} 回答内容对应的 HTML 字符串。
   */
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

  /**
   * 渲染用户与助手消息列表；无消息时显示加载或开始问数提示，并在渲染后滚动到底部。
   * @returns {void} 无返回值。
   */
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

  /**
   * 加载可用的 SQLBot 助手列表，选中第一个助手并加载其会话；未配置助手时清空状态并给出提示。
   * @returns {Promise<void>} 无返回值。
   */
  async function assistantLoadAgents() {
    const panel = assistantElement('assistantPanel');
    if (!panel || assistantState.loading) return;
    assistantState.loading = true;
    assistantSetStatus('正在加载可用的 SQLBot 助手…');
    try {
      const result = await getJson('/api/assistants/sqlbot/assistants/');
      const assistants = Array.isArray(result.results) ? result.results : [];
      const defaultAssistant = assistants.find((item) => item.is_default);
      const selected = defaultAssistant || (assistants.length ? assistants[0] : null);
      assistantState.assistantId = selected ? selected.id : null;
      assistantState.assistantType = selected?.assistant_type || 'sqlbot';
      if (assistantState.assistantId && assistantState.assistantType === 'llm') {
        assistantState.chats = [];
        assistantState.sessionId = null;
        assistantState.messages = [];
        assistantRenderChats();
        assistantSetStatus('输入问题开始与大模型对话。');
      } else if (assistantState.assistantId) {
        await assistantLoadChats();
      } else {
        assistantState.chats = [];
        assistantState.sessionId = null;
        assistantState.messages = [];
        assistantRenderChats();
        assistantSetStatus('尚未配置启用的可对话助手，请先在智能助手管理中添加。');
      }
      assistantState.loaded = true;
    } catch (error) {
      assistantSetStatus(error.message || '加载助手失败');
    } finally {
      assistantState.loading = false;
    }
  }

  /**
   * 根据当前 SQLBot 应用 ID 查找对应的悬浮聊天按钮。
   * @returns {Element|null} 找到的聊天按钮元素，未就绪时返回 null。
   */
  function sqlbotWidgetButton() {
    if (!assistantState.widgetAppId) return null;
    const root = document.getElementById('sqlbot-assistant-root-' + assistantState.widgetAppId);
    return root?.querySelector('.sqlbot-assistant-chat-button') || null;
  }

  const PANEL_ANIM_MS = 500;

  let panelAnimating = false;
  let panelBusy = false;
  let desiredOpen = false;
  let widgetReady = false;
  let widgetError = '';
  let lastChatContainerVisible = false;
  let hookedContainer = null;
  let internalDisplaySet = false;

  /** 判断是否开启了系统的“减少动态效果”偏好。 */
  function panelPrefersReducedMotion() {
    return Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  /** 获取右下角悬浮按钮。 */
  function assistantFabElement() {
    return document.querySelector('.sqlbot-fab');
  }

  /** 获取 SQLBot 聊天容器。 */
  function chatContainer() {
    return document.getElementById('sqlbot-assistant-chat-container');
  }

  /** 容器是否真正可见且有尺寸；基于 computed style，兼容外部脚本任意显隐方式。 */
  function containerIsVisible(container) {
    if (!container || !container.isConnected) return false;
    const style = window.getComputedStyle(container);
    if (style.display === 'none' || style.visibility === 'hidden') return false;
    const rect = container.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  /** 同步悬浮按钮的打开态：切换图标、aria 与 morph 样式类。 */
  function updateAssistantFabState(open) {
    const fab = assistantFabElement();
    if (!fab) return;
    const use = fab.querySelector('use');
    if (use) use.setAttribute('href', open ? '#i-close' : '#i-spark');
    fab.classList.toggle('is-assistant-open', open);
    fab.setAttribute('aria-label', open ? '关闭 SQLBot 智能问数' : '打开 SQLBot 智能问数');
  }

  /** 清理动画态与位移，释放锁。 */
  function finishPanelAnimation(container) {
    if (!container) return;
    container.classList.remove('sqlbot-drawer-in', 'sqlbot-drawer-out');
    container.style.transform = '';
    container.style.removeProperty('--panel-dur');
    container.style.removeProperty('--panel-ease');
    panelAnimating = false;
  }

  /** 等待容器真正显示且有尺寸后回调，超时回传 false；规避外部脚本异步显示导致锚点错误。 */
  function waitForContainerVisible(container, callback, timeoutMs = 1000) {
    const deadline = Date.now() + timeoutMs;
    const check = () => {
      if (!container || !container.isConnected) {
        callback(false);
        return;
      }
      if (containerIsVisible(container)) {
        callback(true);
        return;
      }
      if (Date.now() >= deadline) {
        callback(false);
        return;
      }
      requestAnimationFrame(check);
    };
    check();
  }

  /** 用 CSS animation class 驱动抽屉动画，返回 Promise，动画结束或降级时兑现。 */
  function playDrawerAnimation(container, open) {
    return new Promise((resolve) => {
      finishPanelAnimation(container);
      if (panelPrefersReducedMotion()) {
        resolve();
        return;
      }
      const cls = open ? 'sqlbot-drawer-in' : 'sqlbot-drawer-out';
      let done = false;
      const complete = () => {
        if (done) return;
        done = true;
        container.removeEventListener('animationend', onEnd);
        resolve();
      };
      const onEnd = (event) => {
        if (event.target === container && (event.animationName === 'sqlbot-drawer-in' || event.animationName === 'sqlbot-drawer-out')) {
          clearTimeout(timer);
          complete();
        }
      };
      const timer = setTimeout(complete, PANEL_ANIM_MS + 200);
      container.addEventListener('animationend', onEnd);
      container.style.setProperty('--panel-dur', `${PANEL_ANIM_MS}ms`);
      container.classList.add(cls);
    });
  }

  /** 展开：抽屉式从右侧滑入（含展宽态）。 */
  function animateAssistantPanelOpen(container, onDone) {
    updateAssistantFabState(true);
    const finish = () => {
      finishPanelAnimation(container);
      if (typeof onDone === 'function') onDone();
    };
    if (panelPrefersReducedMotion()) {
      finish();
      return;
    }
    panelAnimating = true;
    playDrawerAnimation(container, true).then(finish);
  }

  /** 收起：抽屉式滑出到右侧，结束后回调以让外部脚本隐藏容器（含展宽态）。 */
  function animateAssistantPanelClose(container, done) {
    updateAssistantFabState(false);
    const finish = () => {
      finishPanelAnimation(container);
      if (typeof done === 'function') done();
    };
    if (panelPrefersReducedMotion()) {
      finish();
      return;
    }
    panelAnimating = true;
    playDrawerAnimation(container, false).then(finish);
  }

  /** 确保组件就绪，就绪后回调。 */
  function ensureWidgetReady(callback) {
    if (widgetReady) {
      callback(true);
      return;
    }
    const ready = assistantState.widgetChecked
      ? (assistantState.widgetAppId ? waitForSqlbotWidget(4000) : Promise.resolve(false))
      : assistantLoadWidgetConfig();
    ready.then((isReady) => {
      widgetReady = isReady;
      callback(isReady);
    });
  }

  /**
   * 让实际状态追赶到 desiredOpen。动画期间不打断；动画结束后再调用本函数收敛到最新目标。
   * 这样连续点击只改变目标，不会中断进行中的动画，也不会出现 transform 跳变闪烁。
   */
  function reconcilePanel() {
    if (panelBusy || panelAnimating) return;
    const container = chatContainer();
    if (!container) return;
    const visible = widgetChatIsOpen();
    if (visible === desiredOpen) return;

    panelBusy = true;
    const settle = () => {
      panelBusy = false;
      reconcilePanel();
    };

    if (desiredOpen) {
      // 目标为打开：先让外部显示，待真正可见后播展开动画
      toggleSqlbotWidget();
      waitForContainerVisible(container, (ok) => {
        if (!ok || desiredOpen === false) {
          settle();
          return;
        }
        animateAssistantPanelOpen(container, settle);
      });
    } else {
      // 目标为关闭：播收起动画，结束后让外部隐藏
      animateAssistantPanelClose(container, () => {
        internalDisplaySet = true;
        try {
          toggleSqlbotWidget();
        } finally {
          internalDisplaySet = false;
        }
        settle();
      });
    }
  }

  /** 更新目标状态并驱动收敛；未就绪时先加载组件。 */
  function setPanelDesired(open) {
    desiredOpen = open;
    ensureWidgetReady((isReady) => {
      if (!isReady) {
        if (open) toast(widgetError || 'SQLBot 小助手未就绪，请检查助手配置或稍后重试', 'error');
        return;
      }
      reconcilePanel();
    });
  }

  /** 劫持容器 style.display，拦截外部脚本（含 iframe 内关闭按钮）的隐藏请求以补播收起动画。 */
  function installAssistantPanelHook(container) {
    if (!container || hookedContainer === container) return;
    const style = container.style;
    if (!Object.getOwnPropertyDescriptor(style, 'display')) return;
    hookedContainer = container;
    let current = String(style.display || '');
    Object.defineProperty(style, 'display', {
      configurable: true,
      get() { return current; },
      set(rawValue) {
        const value = String(rawValue);
        if (value === 'none' && current !== 'none' && !internalDisplaySet && !panelAnimating) {
          // 外部请求隐藏（如 iframe 内按钮）：同步目标，拦截并先播收起动画，结束后再真正隐藏
          desiredOpen = false;
          animateAssistantPanelClose(container, () => {
            internalDisplaySet = true;
            try {
              style.setProperty('display', 'none');
              current = 'none';
            } finally {
              internalDisplaySet = false;
            }
            reconcilePanel();
          });
          return;
        }
        style.setProperty('display', value);
        current = value;
      },
    });
  }

  /** 安装 display 劫持，并兜底监听外部隐藏以复位 FAB。 */
  function watchAssistantPanelContainer() {
    const handleChange = () => {
      const container = chatContainer();
      if (!container) {
        lastChatContainerVisible = false;
        hookedContainer = null;
        return;
      }
      if (container !== hookedContainer) installAssistantPanelHook(container);
      const visible = containerIsVisible(container);
      if (lastChatContainerVisible && !visible) updateAssistantFabState(false);
      lastChatContainerVisible = visible;
    };
    const observer = new MutationObserver(handleChange);
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['style', 'class'],
    });
    installAssistantPanelHook(chatContainer());
    lastChatContainerVisible = containerIsVisible(chatContainer());
  }

  /**
   * 点击 SQLBot 悬浮聊天按钮以切换组件显示状态。
   * @returns {boolean} 是否找到并点击了聊天按钮。
   */
  function toggleSqlbotWidget() {
    if (panelAnimating) return false;
    const button = sqlbotWidgetButton();
    if (!button) return false;
    button.click();
    return true;
  }

  /**
   * 注入固定定位样式以修正 SQLBot 聊天容器、放大态和 iframe 的位置、尺寸与层级。
   * @returns {void} 无返回值。
   */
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

  /**
   * 在指定超时时间内每 100 毫秒轮询 SQLBot 悬浮聊天按钮是否出现。
   * @param {number} timeoutMs - 最长等待时间，单位为毫秒。
   * @returns {Promise<boolean>} 按钮是否在超时前就绪。
   */
  function waitForSqlbotWidget(timeoutMs = 8000) {
    return new Promise((resolve) => {
      const deadline = Date.now() + timeoutMs;
      /**
       * 检查 SQLBot 聊天按钮是否就绪，就绪时完成 Promise，超时则解析为 false，否则继续延时检查。
       * @returns {void} 无返回值。
       */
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

  /**
   * 加载 SQLBot 悬浮组件配置，按需注入 assistant.js，等待聊天按钮就绪后应用布局修正。
   * @returns {Promise<boolean>} 悬浮组件是否就绪。
   */
  async function assistantLoadWidgetConfig() {
    if (assistantState.widgetChecked) return Boolean(sqlbotWidgetButton());
    assistantState.widgetChecked = true;
    widgetError = '';
    try {
      const result = await getJson('/api/assistants/sqlbot/widget/');
      const config = result.data;
      if (!config || !config.app_id) {
        widgetError = '尚未配置启用的 SQLBot 浮窗助手，请先在智能助手管理中添加';
        assistantState.widgetChecked = false;
        return false;
      }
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
        return true;
      }
      widgetError = `无法加载 SQLBot 助手组件（${assistantState.widgetBaseUrl}/assistant.js），请检查地址、网络及 SQLBot 跨域白名单`;
      assistantState.widgetChecked = false;
      return false;
    } catch (error) {
      assistantState.widgetAppId = null;
      widgetError = error.message || '加载 SQLBot 助手配置失败';
      assistantState.widgetChecked = false;
      return false;
    }
  }

  /**
   * 加载当前助手的历史会话列表，优先选中指定会话或当前会话，并在存在会话时加载其消息记录。
   * @param {string|null} preferSessionId - 优先选中的会话 ID。
   * @returns {Promise<void>} 无返回值。
   */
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

  /**
   * 切换当前历史会话，更新下拉框状态并加载该会话的消息记录。
   * @param {string} sessionId - 要加载的会话 ID。
   * @returns {Promise<void>} 无返回值。
   */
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

  /**
   * 为当前 SQLBot 助手创建新会话，刷新会话列表并将焦点移动到问题输入框。
   * @returns {Promise<void>} 无返回值。
   */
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

  /**
   * 在用户确认后删除当前 SQLBot 会话及其记录，刷新会话列表并显示删除结果提示。
   * @returns {Promise<void>} 无返回值。
   */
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

  /**
   * 提交用户输入的问题进行问数：阻止默认提交，追加用户消息，必要时创建会话，调用问数接口并追加回答或错误提示。
   * @param {Event|undefined} event - 可选事件对象，传入时调用 preventDefault。
   * @returns {Promise<void>} 无返回值。
   */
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
      if (assistantState.assistantType === 'llm') {
        const result = await postJson(`/api/assistants/${assistantState.assistantId}/llm/ask/`, {question});
        assistantState.messages.push({role: 'assistant', content: result.answer || '（无回答内容）'});
      } else {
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
      }
      assistantRenderMessages();
    } catch (error) {
      assistantState.messages.push({role: 'assistant', content: '', error: error.message || '调用失败', answer: {summary: error.message || '调用失败'}});
      assistantRenderMessages();
      toast(error.message || '调用失败', 'error');
    } finally {
      assistantState.busy = false;
      if (button) button.disabled = false;
    }
  }

  /**
   * 判断 SQLBot 悬浮聊天容器当前是否处于显示状态。
   * @returns {boolean} 聊天窗口是否已打开。
   */
  function widgetChatIsOpen() {
    return containerIsVisible(chatContainer());
  }

  window.IPMSAssistant = {
    /**
     * 翻转目标状态并驱动收敛；连续点击只更新目标，动画期间不打断。
     * @returns {void} 无返回值。
     */
    toggle() {
      setPanelDesired(!desiredOpen);
    },
    /**
     * 以动画方式打开窗口。
     * @returns {void} 无返回值。
     */
    open() {
      setPanelDesired(true);
    },
    /**
     * 以动画方式关闭窗口。
     * @returns {void} 无返回值。
     */
    close() {
      setPanelDesired(false);
    },
    /**
     * 重置 SQLBot 组件的检查状态和应用 ID，使下次切换时重新加载配置。
     * @returns {void} 无返回值。
     */
    reload() {
      assistantState.widgetChecked = false;
      assistantState.widgetAppId = null;
      widgetReady = false;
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

  watchAssistantPanelContainer();

  window.assistantElement = assistantElement;
