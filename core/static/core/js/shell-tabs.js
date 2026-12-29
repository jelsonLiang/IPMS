/*
 * 多标签（Tab）外壳模块，负责 iframe 标签的创建、激活、关闭与按用户隔离的本地持久化。
 * 同时处理主题、语言、侧栏折叠、嵌入页通信以及基于主机时间的顶栏时钟校准。
 */

import {toast, getJson, postJson} from './core-utils.js';
import {uiLanguage, uiText, applyUiLanguage, applyTheme} from './i18n-theme.js';

  window.toggleUserMenu = function () {
    const menu = document.getElementById('userMenu');
    const chip = document.querySelector('.user-chip');
    if (!menu) return;
    menu.hidden = !menu.hidden;
    if (chip) chip.setAttribute('aria-expanded', menu.hidden ? 'false' : 'true');
  };

  document.addEventListener('click', (event) => {
    const menu = document.getElementById('userMenu');
    const wrap = document.querySelector('.user-menu-wrap');
    if (!menu || !wrap || wrap.contains(event.target)) return;
    menu.hidden = true;
    document.querySelector('.user-chip')?.setAttribute('aria-expanded', 'false');
  });

  window.openLanguageDialog = function () {
    const current = uiLanguage();
    window.openFormDialog(uiText('language.title'), `
      <div class="form-grid">
        <label><span>${uiText('language.label')}</span>
          <select name="language">
            <option value="zh-hans" ${current === 'zh-hans' ? 'selected' : ''}>简体中文</option>
            <option value="en" ${current === 'en' ? 'selected' : ''}>English</option>
          </select>
        </label>
      </div>`, async () => {
      const data = window.formDataFromDialog();
      await postJson('/api/account/language/', data);
      document.documentElement.dataset.language = data.language;
      document.documentElement.lang = data.language === 'en' ? 'en' : 'zh-CN';
      applyUiLanguage();
      toast(uiText('language.saved'));
    });
    document.getElementById('formDialog').classList.add('compact-dialog');
  };

  window.submitChangePassword = async function () {
    const form = document.getElementById('changePasswordForm');
    if (!form) return;
    const data = Object.fromEntries(new FormData(form).entries());
    if (data.new_password !== data.confirm_password) {
      toast(uiText('password.mismatch'), 'error');
      return;
    }
    try {
      await postJson('/api/account/change-password/', data);
      form.reset();
      toast(uiText('password.saved'));
    } catch (error) {
      toast(error.message, 'error');
    }
  };
  window.submitSettingsDefaultLlm = async function () {
    const form = document.getElementById('settingsDefaultLlmForm');
    if (!form) return;
    const data = Object.fromEntries(new FormData(form).entries());
    try {
      await postJson('/api/account/default-llm/', data);
      toast(uiText('account.defaultLlm.saved'));
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  window.submitSettingsLanguage = async function () {
    const form = document.getElementById('settingsLanguageForm');
    if (!form) return;
    const data = Object.fromEntries(new FormData(form).entries());
    try {
      await postJson('/api/account/language/', data);
      const language = data.language;
      try {
        if (window.parent && window.parent !== window && window.parent.IPMS_applyLanguage) {
          window.parent.IPMS_applyLanguage(language);
        } else {
          window.IPMS_applyLanguage(language);
        }
      } catch (e) {
        window.IPMS_applyLanguage(language);
      }
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  window.IPMS_applyLanguage = function (language, silent) {
    document.documentElement.dataset.language = language;
    document.documentElement.lang = language === 'en' ? 'en' : 'zh-CN';
    applyUiLanguage();
    Array.from(window.frames || []).forEach((frame) => {
      try { if (frame.IPMS_applyLanguage) frame.IPMS_applyLanguage(language, true); } catch (e) { /* cross-origin */ }
    });
    if (!silent) toast(uiText('language.saved'));
  };

  window.IPMS_setDashboardView = function (view, dashboardId) {
    const url = new URL(window.location.href);
    url.searchParams.set('view', view || 'overview');
    if (dashboardId) url.searchParams.set('dashboard_id', dashboardId);
    else url.searchParams.delete('dashboard_id');
    const target = url.pathname + url.search;
    try {
      if (window.parent && window.parent !== window && window.parent.IPMS_openTab) {
        window.parent.IPMS_openTab(target);
        return;
      }
    } catch (e) { /* ignore */ }
    window.location.href = target;
  };

  window.IPMS_changeSqlbotDashboard = function (dashboardId) {
    const frame = window.assistantElement?.('sqlbotDashboardFrame');
    const option = dashboardId
      ? document.querySelector(`#sqlbotDashboardSelect option[value="${CSS.escape(String(dashboardId))}"]`)
      : null;
    if (option && frame) frame.src = option.dataset.embedUrl || option.value;
    window.IPMS_setDashboardView('sqlbot', dashboardId);
  };
  window.showToast = toast;
  const themeButton = document.querySelector('[data-theme-toggle]');
  if (themeButton) {
    themeButton.addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      applyTheme(next, true);
      toast(next === 'dark' ? '已切换深色主题' : '已切换浅色主题');
    });
  }

  /* 侧栏折叠 */
  const sidebarCollapse = document.getElementById('sidebarCollapse');
  if (sidebarCollapse) {
    /**
     * 应用侧栏折叠状态，更新页面样式、无障碍属性、提示文本及本地存储。
     * @param {boolean} collapsed - 是否折叠侧栏。
     * @returns {void} 无返回值。
     */
    const applyCollapsed = (collapsed) => {
      document.documentElement.classList.toggle('sidebar-collapsed', collapsed);
      sidebarCollapse.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
      sidebarCollapse.setAttribute('aria-label', collapsed ? '展开导航' : '折叠导航');
      sidebarCollapse.setAttribute('data-tooltip', collapsed ? '展开导航' : '折叠导航');
      try { localStorage.setItem('ipms-sidebar-collapsed', collapsed ? '1' : '0'); } catch (e) { /* ignore */ }
    };
    try { applyCollapsed(localStorage.getItem('ipms-sidebar-collapsed') === '1'); } catch (e) { /* ignore */ }
    sidebarCollapse.addEventListener('click', () => {
      applyCollapsed(!document.documentElement.classList.contains('sidebar-collapsed'));
    });
  }
  document.querySelectorAll('[data-product-toggle], [data-contract-toggle]').forEach((input) => {
    input.addEventListener('change', async () => {
      const productId = input.dataset.productToggle;
      const contractId = input.dataset.contractToggle;
      const url = productId
        ? `/api/toggle/product/${encodeURIComponent(productId)}/`
        : `/api/toggle/contract/${encodeURIComponent(contractId)}/`;
      try {
        await postJson(url, {value: input.checked});
        toast(input.checked ? '已生效并保存' : '已停用并保存');
      } catch (error) {
        input.checked = !input.checked;
        toast(error.message, 'error');
      }
    });
  });
  document.querySelectorAll('.bar').forEach((bar) => {
    bar.addEventListener('click', () => toast('已下钻到销售订单明细'));
  });
  /* ---------- 多 Tab 外壳（仅父窗口） ---------- */
  const isEmbed = document.documentElement.dataset.embed === '1';
  const tabFrames = document.getElementById('tabFrames');
  const tabsBar = document.getElementById('tabsBar');

  /**
   * 从带 data-nav-href 的导航元素构建地址到标签文本和图标名的映射。
   * @returns {Object} 以 href 为键的导航元数据映射。
   */
  function navMetaMap() {
    const map = {};
    document.querySelectorAll('[data-nav-href]').forEach((element) => {
      const href = element.getAttribute('href');
      if (!href || href === '#') return;
      const iconUse = element.querySelector('use[href]');
      const icon = iconUse ? iconUse.getAttribute('href').replace('#i-', '') : '';
      const label = (element.querySelector('.nav-label') || element.querySelector('[data-i18n]') || element).textContent.trim();
      map[href] = {label, icon};
    });
    return map;
  }

  /**
   * 将页面地址解析为站内相对地址，并确保 iframe 请求带有 embed 参数。
   * @param {string} url - 原始页面地址。
   * @returns {string} 可供 iframe 使用的地址。
   */
  function iframeSrc(url) {
    try {
      const target = new URL(url, location.origin);
      if (!target.searchParams.has('embed')) target.searchParams.set('embed', '1');
      return target.pathname + target.search;
    } catch (e) { return url; }
  }

  if (!isEmbed && tabFrames && tabsBar) {
    const NAV_MAP = navMetaMap();
    const isAuthenticated = document.documentElement.dataset.authenticated === '1';
    const userKey = document.documentElement.dataset.userKey || (isAuthenticated ? 'user' : 'guest');
    // tab 按用户隔离存储：切换账号后不会看到上一个用户遗留的 tab
    const STORAGE_KEY = 'ipms-tabs:' + userKey;
    const ACTIVE_KEY = 'ipms-tabs-active:' + userKey;
    const OWNER_KEY = 'ipms-tabs-owner';
    // 游客模式仅允许数据看板；其他页面不恢复为 tab，避免跳登录把父窗踢走
    const GUEST_ALLOWED = ['/dashboard/'];
    let tabs = [];
    let activeUrl = '';

    try {
      // 若当前存储属于其他账号（或上次会话标识不一致），清空所有 tab
      const owner = localStorage.getItem(OWNER_KEY);
      if (owner && owner !== userKey) {
        ['ipms-tabs', 'ipms-tabs-active'].forEach((key) => localStorage.removeItem(key));
        Object.keys(localStorage).filter((key) => key.startsWith('ipms-tabs:') || key.startsWith('ipms-tabs-active:'))
          .forEach((key) => localStorage.removeItem(key));
        localStorage.removeItem(ACTIVE_KEY);
        localStorage.removeItem(STORAGE_KEY);
      }
      localStorage.setItem(OWNER_KEY, userKey);
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
      if (Array.isArray(saved)) {
        tabs = saved.filter((t) => {
          if (!t || !t.url) return false;
          if (isAuthenticated) return true;
          return GUEST_ALLOWED.some((allowed) => t.url.split('?')[0] === allowed);
        });
      }
      activeUrl = localStorage.getItem(ACTIVE_KEY) || '';
    } catch (e) { tabs = []; }
    if (!isAuthenticated && !GUEST_ALLOWED.some((allowed) => activeUrl.split('?')[0] === allowed)) {
      activeUrl = '';
    }

    /**
     * 将当前标签列表与激活地址写入按用户隔离的本地存储。
     * @returns {void} 无返回值。
     */
    function persist() {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(tabs));
        localStorage.setItem(ACTIVE_KEY, activeUrl);
      } catch (e) { /* ignore */ }
    }

    /**
     * 根据完整地址或去掉查询参数后的路径查找标签标题与图标，找不到时按路径末段生成。
     * @param {string} url - 标签地址。
     * @returns {Object} 包含 label 与 icon 的标签元数据。
     */
    function metaFor(url) {
      const plain = url.split('?')[0];
      if (NAV_MAP[url]) return NAV_MAP[url];
      if (NAV_MAP[plain]) return NAV_MAP[plain];
      return {label: plain.split('/').filter(Boolean).pop() || '首页', icon: 'file'};
    }

    /**
     * 按 data-tab-url 查找已创建的标签 iframe。
     * @param {string} url - 标签地址。
     * @returns {HTMLIFrameElement|null} 对应的 iframe，未找到时返回 null。
     */
    function frameFor(url) {
      return tabFrames.querySelector('iframe[data-tab-url="' + CSS.escape(url) + '"]');
    }

    /**
     * 重建标签栏 DOM，渲染图标、标题、关闭按钮并绑定点击、中键关闭和键盘关闭交互。
     * @returns {void} 无返回值。
     */
    function renderTabs() {
      tabsBar.innerHTML = '';
      tabs.forEach((tab) => {
        const el = document.createElement('div');
        el.className = 'tab' + (tab.url === activeUrl ? ' active' : '');
        el.draggable = true;
        el.setAttribute('role', 'tab');
        el.dataset.tabUrl = tab.url;
        el.setAttribute('aria-selected', tab.url === activeUrl ? 'true' : 'false');
        const icon = tab.icon || metaFor(tab.url).icon || 'file';
        el.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-' + icon + '"></use></svg>' +
          '<span class="tab-label"></span>' +
          '<span class="tab-close" role="button" tabindex="0" aria-label="关闭标签"><svg class="icon" aria-hidden="true"><use href="#i-close"></use></svg></span>';
        el.querySelector('.tab-label').textContent = tab.label || metaFor(tab.url).label;
        el.addEventListener('click', (event) => {
          if (event.target.closest('.tab-close')) { event.stopPropagation(); closeTab(tab.url); return; }
          activateTab(tab.url);
        });
        el.addEventListener('auxclick', (event) => {
          if (event.button === 1) { event.preventDefault(); closeTab(tab.url); }
        });
        const close = el.querySelector('.tab-close');
        close.addEventListener('keydown', (event) => {
          if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); closeTab(tab.url); }
        });
        tabsBar.appendChild(el);
      });
    }

    /**
     * 确保标签拥有对应 iframe，必要时创建并绑定登录跳转和主题同步的加载处理。
     * @param {Object} tab - 标签对象，至少包含 url 与 label。
     * @returns {HTMLIFrameElement} 标签对应的 iframe 元素。
     */
    function ensureFrame(tab) {
      let frame = frameFor(tab.url);
      if (!frame) {
        frame = document.createElement('iframe');
        frame.className = 'tab-frame';
        frame.dataset.tabUrl = tab.url;
        frame.setAttribute('title', tab.label || metaFor(tab.url).label);
        frame.src = iframeSrc(tab.url);
        frame.addEventListener('load', () => {
          try {
            const href = frame.contentWindow.location.href;
            if (href.indexOf('/login/') !== -1) {
              if (isAuthenticated) {
                window.top.location.href = href;
              } else {
                // 游客访问到需要登录的页面：移除该 tab 并回到看板，不把父窗踢到登录页
                const url = frame.dataset.tabUrl;
                const idx = tabs.findIndex((t) => t.url === url);
                if (idx !== -1) tabs.splice(idx, 1);
                if (frame.parentNode) frame.parentNode.removeChild(frame);
                if (activeUrl === url) activeUrl = tabs.length ? tabs[0].url : '';
                renderTabs();
                if (activeUrl) activateTab(activeUrl);
                else openTab('/dashboard/');
                persist();
                if (window.showToast) window.showToast('该页面需要登录，已返回看板', 'error');
              }
              return;
            }
            if (window.IPMS_syncTheme) {
              try { frame.contentWindow.IPMS_syncTheme && frame.contentWindow.IPMS_syncTheme(document.documentElement.dataset.theme); } catch (e) { /* ignore */ }
            }
          } catch (e) { /* ignore */ }
        });
        tabFrames.appendChild(frame);
      }
      return frame;
    }

    /**
     * 根据当前地址同步左侧导航项的高亮状态与 aria-current 属性。
     * @param {string} url - 当前标签地址。
     * @returns {void} 无返回值。
     */
    function syncNavHighlight(url) {
      const plain = (url || '').split('?')[0];
      document.querySelectorAll('.nav-item').forEach((link) => {
        const href = link.getAttribute('href');
        const on = href === plain || href === url;
        link.classList.toggle('active', on);
        if (on) link.setAttribute('aria-current', 'page');
        else link.removeAttribute('aria-current');
      });
    }

    /**
     * 激活指定标签，显示对应 iframe，更新标签栏、页面标题、面包屑并持久化状态。
     * @param {string} url - 待激活标签的地址。
     * @returns {void} 无返回值。
     */
    function activateTab(url) {
      const tab = tabs.find((t) => t.url === url);
      if (!tab) return;
      activeUrl = url;
      renderTabs();
      tabs.forEach((t) => {
        const frame = frameFor(t.url);
        if (frame) frame.hidden = t.url !== url;
      });
      if (!frameFor(url)) ensureFrame(tab);
      else frameFor(url).hidden = false;
      document.querySelectorAll('.tab').forEach((el) => {
        const on = el.dataset.tabUrl === url;
        el.classList.toggle('active', on);
        el.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      syncNavHighlight(url);
      const label = tab.label || metaFor(url).label;
      document.title = label + ' - 创新产品管理平台';
      const crumb = document.querySelector('.breadcrumb strong');
      if (crumb) crumb.textContent = label;
      persist();
    }

    /**
     * 规范化地址后打开或复用标签，创建 iframe 并激活该标签。
     * @param {string} rawUrl - 原始页面地址，为空时打开数据看板。
     * @returns {void} 无返回值。
     */
    function openTab(rawUrl) {
      let url = rawUrl || '/dashboard/';
      try {
        const target = new URL(url, location.origin);
        url = target.pathname + target.search;
      } catch (e) { /* ignore */ }
      let tab = tabs.find((t) => t.url === url);
      if (!tab) {
        const meta = metaFor(url);
        tab = {url, label: meta.label, icon: meta.icon};
        tabs.push(tab);
      }
      ensureFrame(tab);
      activateTab(url);
    }
    window.IPMS_openTab = openTab;

    /**
     * 关闭指定标签并移除 iframe，若关闭的是当前标签则激活相邻标签或回到看板。
     * @param {string} url - 待关闭标签的地址。
     * @returns {void} 无返回值。
     */
    function closeTab(url) {
      const index = tabs.findIndex((t) => t.url === url);
      if (index === -1) return;
      tabs.splice(index, 1);
      const frame = frameFor(url);
      if (frame) frame.remove();
      if (activeUrl === url) {
        const next = tabs[Math.min(index, tabs.length - 1)];
        if (next) activateTab(next.url);
        else openTab('/dashboard/');
      }
      renderTabs();
      persist();
    }
    window.IPMS_closeTab = closeTab;

    // 关闭除数据看板外的所有 tab
    window.IPMS_closeAllTabs = function () {
      const dashboardUrl = '/dashboard/';
      tabs = tabs.filter((t) => t.url.split('?')[0] === dashboardUrl);
      Array.from(tabFrames.querySelectorAll('iframe')).forEach((frame) => {
        if ((frame.dataset.tabUrl || '').split('?')[0] !== dashboardUrl) frame.remove();
      });
      if (!tabs.some((t) => t.url.split('?')[0] === dashboardUrl)) {
        openTab(dashboardUrl);
        return;
      }
      activateTab(tabs[0].url);
      if (window.showToast) window.showToast('已关闭其他所有页面', 'success');
    };

    window.IPMS_reloadTab = function () {
      const frame = frameFor(activeUrl);
      if (frame) frame.contentWindow.location.reload();
    };

    window.IPMS_setTabMeta = function (url, title) {
      const tab = tabs.find((t) => t.url === (url || '').split('?')[0] || t.url === url);
      if (tab && title) { tab.label = title; renderTabs(); persist(); }
    };

    document.querySelectorAll('[data-nav-href]').forEach((link) => {
      link.addEventListener('click', (event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
        const href = link.getAttribute('href');
        if (!href || href === '#') return;
        event.preventDefault();
        openTab(href);
      });
    });

    const initialUrl = location.pathname + (location.search ? location.search : '');
    if (!tabs.some((t) => t.url === initialUrl)) {
      const meta = metaFor(initialUrl);
      tabs.unshift({url: initialUrl, label: meta.label, icon: meta.icon});
    }
    const activeExists = tabs.some((t) => t.url === activeUrl);
    if (!activeExists) activeUrl = initialUrl;
    renderTabs();
    tabs.forEach(ensureFrame);
    activateTab(activeUrl);

    // tab 拖动排序（横向，使用 HTML5 拖放；从关闭按钮拖动不触发排序）
    let draggedTab = null;
    tabsBar.addEventListener('dragstart', (event) => {
      const tab = event.target.closest && event.target.closest('.tab');
      if (!tab || tab.parentNode !== tabsBar) return;
      if (event.target.closest('.tab-close')) { event.preventDefault(); return; }
      draggedTab = tab;
      tab.classList.add('tab-drag-ghost');
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', '');
      }
    });
    tabsBar.addEventListener('dragover', (event) => {
      if (!draggedTab) return;
      event.preventDefault();
      const target = event.target.closest && event.target.closest('.tab');
      if (!target || target === draggedTab || target.parentNode !== tabsBar) return;
      const rect = target.getBoundingClientRect();
      tabsBar.insertBefore(draggedTab, event.clientX < rect.left + rect.width / 2 ? target : target.nextSibling);
    });
    tabsBar.addEventListener('drop', (event) => {
      if (!draggedTab) return;
      event.preventDefault();
      draggedTab.classList.remove('tab-drag-ghost');
      draggedTab = null;
      const order = Array.from(tabsBar.querySelectorAll('.tab')).map((el) => el.dataset.tabUrl);
      tabs.sort((a, b) => order.indexOf(a.url) - order.indexOf(b.url));
      renderTabs();
      persist();
    });
    tabsBar.addEventListener('dragend', () => {
      if (draggedTab) draggedTab.classList.remove('tab-drag-ghost');
      draggedTab = null;
    });
  }

  /* iframe 子页：站内链接交给父窗口开 Tab */
  if (isEmbed && window.parent && window.parent !== window) {
    document.addEventListener('click', (event) => {
      const link = event.target.closest('a[href]');
      if (!link) return;
      const href = link.getAttribute('href');
      if (!href || href === '#' || href.startsWith('javascript:') || link.hasAttribute('download')) return;
      if (link.hasAttribute('data-self-navigate')) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
      if (window.parent.IPMS_openTab) {
        event.preventDefault();
        window.parent.IPMS_openTab(href);
      }
    });
    try {
      const titleSource = document.getElementById('pageTitleSource');
      if (titleSource && window.parent.IPMS_setTabMeta) {
        window.parent.IPMS_setTabMeta(location.pathname + location.search, titleSource.textContent.trim());
      }
    } catch (e) { /* ignore */ }
  }
  /* 顶栏主机时间：以主机时钟为准，客户端按偏移量走动并定期校准 */
  (function initHostClock() {
    const clockEl = document.getElementById('hostClockText');
    if (!clockEl) return;
    let offsetMs = 0;
    let hostTz = '';
    let formatter = null;
    /**
     * 创建中文日期时间格式化器，时区无效或构造失败时回退为本地时区格式。
     * @param {string} tz - 主机时区标识。
     * @returns {Intl.DateTimeFormat} 日期时间格式化器。
     */
    const buildFormatter = (tz) => {
      try {
        return new Intl.DateTimeFormat('zh-CN', {
          timeZone: tz || undefined, year: 'numeric', month: '2-digit', day: '2-digit',
          hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
        });
      } catch (e) {
        return new Intl.DateTimeFormat('zh-CN', {
          year: 'numeric', month: '2-digit', day: '2-digit',
          hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
        });
      }
    };
    /**
     * 按客户端时间与主机时间偏移量刷新顶栏主机时钟文本。
     * @returns {void} 无返回值。
     */
    const render = () => {
      const hostNow = new Date(Date.now() + offsetMs);
      if (formatter) {
        clockEl.textContent = formatter.format(hostNow).replace(/\//g, '-');
      } else {
        /**
         * 将数字补零为两位字符串，用于时钟字段拼接。
         * @param {number} n - 需要补零的数字。
         * @returns {string} 两位数字字符串。
         */
        const p = (n) => String(n).padStart(2, '0');
        clockEl.textContent = hostNow.getFullYear() + '-' + p(hostNow.getMonth() + 1) + '-' + p(hostNow.getDate())
          + ' ' + p(hostNow.getHours()) + ':' + p(hostNow.getMinutes()) + ':' + p(hostNow.getSeconds());
      }
    };
    /**
     * 请求系统时间接口，处理会话过期并更新时钟偏移与时区后重新渲染。
     * @returns {void} 无返回值。
     */
    const sync = async () => {
      try {
        const data = await getJson('/api/system/time/');
        if (typeof data.epoch_ms === 'number') {
          offsetMs = data.epoch_ms - Date.now();
          if (data.timezone && data.timezone !== hostTz) {
            hostTz = data.timezone;
            formatter = buildFormatter(hostTz);
          }
          render();
        }
      } catch (e) { /* 网络异常时沿用上次偏移 */ }
    };
    formatter = buildFormatter(hostTz);
    render();
    sync();
    setInterval(render, 1000);
    setInterval(sync, 60000);
  })();
