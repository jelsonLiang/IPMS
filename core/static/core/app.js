(function () {
  const savedTheme = localStorage.getItem('ppsms-theme');
  if (savedTheme) document.documentElement.dataset.theme = savedTheme;
  const csrf = document.cookie.split('; ').find((row) => row.startsWith('csrftoken='))?.split('=')[1] || '';
  let suppressHeaderSortUntil = 0;

  const UI_TEXTS = {
    'zh-hans': {
      'account.center': '账户中心', 'account.profile': '用户信息', 'account.password': '密码修改',
      'account.language': '语言', 'account.about': '关于', 'account.help': '帮助',
      'account.logout': '退出登录', 'account.login': '返回登录',
      'account.field.username': '登录账号', 'account.field.name': '姓名', 'account.field.role': '角色',
      'account.field.email': '邮箱', 'account.field.status': '账号状态', 'account.field.language': '界面语言',
      'account.field.joined': '创建时间', 'account.field.lastLogin': '最后登录',
      'account.password.current': '当前密码', 'account.password.new': '新密码',
      'account.password.confirm': '确认新密码', 'account.password.submit': '保存新密码',
      'account.password.tip': '密码需满足平台安全策略：长度不少于 8 位，避免与用户名过于相似或连续使用弱口令。修改成功后当前登录状态会保持。',
      'about.product': '平台名称', 'about.version': '当前版本', 'about.modules': '功能模块',
      'about.arch': '技术架构', 'about.deploy': '部署说明', 'about.audit': '审计与权限',
      'about.auditText': '平台统一鉴权，按角色控制菜单与操作按钮；关键操作全量写入审计日志。',
      'help.nav': '导航与页面', 'help.navText': '左侧为一级导航，顶部显示当前位置、刷新、智能助手与账户入口。页面标签可通过顶部标签区识别当前业务页。',
      'help.list': '列表操作', 'help.listSearch': '使用搜索框进行关键字检索，使用筛选菜单按条件缩小范围。',
      'help.listColumns': '列设置可以控制字段显示；拖拽表头边缘可调整列宽；点击字段名可升序或降序排序。',
      'help.listPage': '分页支持每页 15、30、50 条，排序与筛选条件会随页面切换保留。',
      'help.account': '账户与语言', 'help.accountText': '点击右上角头像可查看用户信息、修改密码、切换界面语言，或打开关于与帮助页面。语言偏好会保存到当前账号。',
      'help.theme': '主题与滚动', 'help.themeText': '顶部圆形图标可切换深浅主题。页面底部横向滚动条可滚动宽表格，无需先拖到表格底部。',
      'help.security': '安全建议', 'help.securityText': '请定期修改密码；密码修改不会影响当前登录状态。关键操作会写入审计日志，请勿共享账号。',
      'common.cancel': '取消', 'language.title': '语言设置', 'language.label': '界面语言',
      'language.saved': '界面语言已更新', 'password.mismatch': '两次输入的新密码不一致', 'password.saved': '密码修改成功',
    },
    en: {
      'account.center': 'Account Center', 'account.profile': 'Profile', 'account.password': 'Change Password',
      'account.language': 'Language', 'account.about': 'About', 'account.help': 'Help',
      'account.logout': 'Sign Out', 'account.login': 'Back to Login',
      'account.field.username': 'Username', 'account.field.name': 'Full Name', 'account.field.role': 'Role',
      'account.field.email': 'Email', 'account.field.status': 'Account Status', 'account.field.language': 'Interface Language',
      'account.field.joined': 'Created At', 'account.field.lastLogin': 'Last Login',
      'account.password.current': 'Current Password', 'account.password.new': 'New Password',
      'account.password.confirm': 'Confirm New Password', 'account.password.submit': 'Save Password',
      'account.password.tip': 'Passwords must meet the platform policy: at least 8 characters, not too similar to the username, and not a common weak password. Your current session stays active.',
      'about.product': 'Product', 'about.version': 'Version', 'about.modules': 'Modules',
      'about.arch': 'Architecture', 'about.deploy': 'Deployment', 'about.audit': 'Audit & Permissions',
      'about.auditText': 'Authentication is centralized and menu/action access is role-based. Key operations are fully audited.',
      'help.nav': 'Navigation', 'help.navText': 'The left sidebar is the primary navigation. The top bar shows the current location, refresh, assistant and account entry.',
      'help.list': 'List Operations', 'help.listSearch': 'Use the search box for keyword queries and the filter menu to narrow results.',
      'help.listColumns': 'Column settings control field visibility. Drag a header edge to resize; click a field name to sort ascending or descending.',
      'help.listPage': 'Pagination supports 15, 30 and 50 rows per page. Sorting and filters are preserved while paging.',
      'help.account': 'Account & Language', 'help.accountText': 'Click the avatar to view your profile, change the password, switch the interface language, or open About and Help. Language preference is saved to your account.',
      'help.theme': 'Theme & Scrolling', 'help.themeText': 'The top circular icon toggles light and dark themes. The page-level horizontal scrollbar moves wide tables without scrolling to the bottom first.',
      'help.security': 'Security Tips', 'help.securityText': 'Change your password regularly. Password changes keep you signed in. Key operations are audited; do not share accounts.',
      'common.cancel': 'Cancel', 'language.title': 'Language Settings', 'language.label': 'Interface Language',
      'language.saved': 'Interface language updated', 'password.mismatch': 'The new passwords do not match', 'password.saved': 'Password changed successfully',
    },
  };

  function uiLanguage() {
    return document.documentElement.dataset.language || 'zh-hans';
  }

  function uiText(key) {
    const dictionary = UI_TEXTS[uiLanguage()] || UI_TEXTS['zh-hans'];
    return dictionary[key] || UI_TEXTS['zh-hans'][key] || key;
  }

  function applyUiLanguage() {
    document.querySelectorAll('[data-i18n]').forEach((element) => {
      const value = uiText(element.dataset.i18n);
      if (value) element.textContent = value;
    });
  }
  applyUiLanguage();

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
    openFormDialog(uiText('language.title'), `
      <div class="form-grid">
        <label><span>${uiText('language.label')}</span>
          <select name="language">
            <option value="zh-hans" ${current === 'zh-hans' ? 'selected' : ''}>简体中文</option>
            <option value="en" ${current === 'en' ? 'selected' : ''}>English</option>
          </select>
        </label>
      </div>`, async () => {
      const data = formDataFromDialog();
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

  function getHeaderMinWidth(cell) {
    if (cell.dataset.columnKey === '__select') return 44;
    if (cell.classList.contains('frozen-status') || cell.classList.contains('frozen-action')) {
      return cell.dataset.columnKey === '__action' ? 72 : 110;
    }
    const label = cell.querySelector('.column-label, .column-heading');
    if (!label) return 60;
    const indicator = label.querySelector('.sort-indicator');
    const text = label.textContent.replace(indicator?.textContent || '', '').trim();
    if (!text) return 60;
    const canvas = getHeaderMinWidth.canvas || (getHeaderMinWidth.canvas = document.createElement('canvas'));
    const context = canvas.getContext('2d');
    if (!context) return 60;
    const style = window.getComputedStyle(label);
    context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    const textWidth = Math.ceil(context.measureText(text).width);
    const indicatorWidth = indicator ? 14 : 0;
    const cellStyle = window.getComputedStyle(cell);
    const horizontalPadding = parseFloat(cellStyle.paddingLeft || '0') + parseFloat(cellStyle.paddingRight || '0');
    return Math.max(60, textWidth + indicatorWidth + horizontalPadding);
  }

  // 按原始宽度比例把 total 分配到各列，并保证每列不低于 min
  function allocateProportional(items, total) {
    const n = items.length;
    if (!n) return [];
    const minSum = items.reduce((sum, item) => sum + item.min, 0);
    if (total < minSum) total = minSum;
    const result = new Array(n).fill(0);
    let active = items.map((_, index) => index);
    let remaining = total;
    for (let pass = 0; pass < n && active.length; pass++) {
      const activeOrigSum = active.reduce((sum, i) => sum + (items[i].orig || 1), 0);
      const below = [];
      active.forEach((i) => {
        const share = remaining * (items[i].orig || 1) / activeOrigSum;
        if (share < items[i].min) {
          result[i] = items[i].min;
          remaining -= items[i].min;
          below.push(i);
        }
      });
      if (!below.length) {
        let assigned = 0;
        active.forEach((i, idx) => {
          if (idx === active.length - 1) {
            result[i] = Math.round(remaining - assigned);
          } else {
            const share = Math.round(remaining * (items[i].orig || 1) / activeOrigSum);
            result[i] = share;
            assigned += share;
          }
        });
        break;
      }
      active = active.filter((i) => result[i] === 0);
    }
    return result;
  }

  function initColumnResizing(toolbar) {
    const table = listTable();
    if (!table) return;
    table.querySelectorAll('thead th[data-column-key]').forEach((cell) => {
      if (cell.classList.contains('frozen-status') || cell.classList.contains('frozen-action')) return;
      const handle = cell.querySelector('.column-resizer');
      if (!handle) return;
      handle.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        suppressHeaderSortUntil = Date.now() + 500;
      });
      handle.addEventListener('mousedown', (event) => {
        if (event.button !== 0) return;
        if (toolbar.dataset.columnWidthLocked === 'true') return;
        event.preventDefault();
        event.stopPropagation();
        suppressHeaderSortUntil = Date.now() + 1000;
        const key = cell.dataset.columnKey;
        const headerCells = Array.from(cell.parentElement.children);
        const index = headerCells.indexOf(cell);
        const startX = event.clientX;
        const startWidth = cell.getBoundingClientRect().width;
        const minWidth = getHeaderMinWidth(cell);
        const colgroup = table.querySelector('colgroup');
        // 参与零和调整的列：非冻结、带 resizer 的列；总宽在这些列间恒定
        const adjustable = headerCells.map((th, i) => ({th, i})).filter(({th}) => {
          if (th.classList.contains('frozen-status') || th.classList.contains('frozen-action')) return false;
          return !!th.querySelector('.column-resizer');
        });
        let moved = false;
        function onMove(moveEvent) {
          if (!moved && Math.abs(moveEvent.clientX - startX) < 3) return;
          if (!moved) {
            moved = true;
            suppressHeaderSortUntil = Date.now() + 1000;
          }
          const requested = Math.round(startWidth + moveEvent.clientX - startX);
          const widths = adjustable.map(({th, i}) => ({
            i,
            key: th.dataset.columnKey,
            min: getHeaderMinWidth(th),
            orig: Math.round((colgroup?.children[i] && parseFloat(colgroup.children[i].style.width)) || th.getBoundingClientRect().width),
          }));
          const target = widths.find((w) => w.i === index);
          if (!target) return;
          const others = widths.filter((w) => w.i !== index);
          const total = widths.reduce((sum, w) => sum + w.orig, 0);
          // 被拖列可达到的最大宽度：总宽扣掉其余列的最小宽度之和
          const othersMin = others.reduce((sum, w) => sum + w.min, 0);
          const width = Math.max(target.min, Math.min(requested, total - othersMin));
          const remaining = total - width;
          const allocated = allocateProportional(others, remaining);
          const finalWidths = {};
          finalWidths[index] = width;
          others.forEach((w, pos) => { finalWidths[w.i] = allocated[pos]; });
          widths.forEach((w) => {
            const finalWidth = finalWidths[w.i];
            const th = adjustable.find((a) => a.i === w.i).th;
            th.style.width = `${finalWidth}px`;
            th.style.minWidth = `${w.min}px`;
            if (colgroup?.children[w.i]) colgroup.children[w.i].style.width = `${finalWidth}px`;
            if (w.key) toolbar._columnWidths[w.key] = finalWidth;
          });
          updateFrozenOffsets();
          window.syncPageHScroll?.();
        }
        function onUp() {
          document.removeEventListener('mousemove', onMove);
          if (!moved) return;
          saveColumnPreference(toolbar, false);
          suppressHeaderSortUntil = Math.max(suppressHeaderSortUntil, Date.now() + 300);
        }
        document.addEventListener('mousemove', onMove);
        document.addEventListener('mouseup', onUp, {once: true});
      });
    });
  }

  function applyColumnWidths(toolbar, widths) {
    const table = listTable();
    if (!table) return;
    const headerCells = Array.from(table.querySelectorAll('thead th'));
    const measured = headerCells.map((cell) => Math.round(cell.getBoundingClientRect().width));
    let colgroup = table.querySelector('colgroup');
    if (!colgroup) {
      colgroup = document.createElement('colgroup');
      table.insertBefore(colgroup, table.firstChild);
    }
    colgroup.innerHTML = '';
    const defaults = {'__select': 44, '__action': 72};
    let fixedWidths = {};
    if (toolbar.dataset.pageKey === 'products') fixedWidths = {is_on_the_shelf: 110, __action: 72};
    if (toolbar.dataset.pageKey === 'contracts') fixedWidths = {is_active: 110, __action: 72};

    const wrap = table.parentElement;
    const containerWidth = Math.max(wrap ? wrap.clientWidth : 0, 320);
    const columns = headerCells.map((cell, index) => {
      const key = cell.dataset.columnKey || (index === 0 ? '__select' : '__action');
      const minWidth = getHeaderMinWidth(cell);
      cell.style.minWidth = `${minWidth}px`;
      const frozen = cell.classList.contains('frozen-status') || cell.classList.contains('frozen-action');
      const requestedWidth = Number(widths[key] || defaults[key] || measured[index] || 120);
      return {
        index, key, minWidth, frozen,
        fixed: fixedWidths[key] || null,
        requested: Math.max(minWidth, Math.round(requestedWidth)),
      };
    });

    // 冻结列使用固定宽度；可调整列按请求宽度比例瓜分剩余空间，保证表格占满容器
    const fixedTotal = columns.filter((c) => c.fixed).reduce((sum, c) => sum + c.fixed, 0);
    const flexible = columns.filter((c) => !c.fixed);
    const flexibleBudget = Math.max(containerWidth - fixedTotal, flexible.reduce((sum, c) => sum + c.minWidth, 0));
    // allocateProportional 读取 min/orig，这里显式映射，避免属性名不一致导致列宽被平均分配
    const allocated = allocateProportional(
      flexible.map((c) => ({min: c.minWidth, orig: c.requested})),
      flexibleBudget
    );
    const computed = {};
    columns.forEach((c) => { computed[c.index] = c.fixed; });
    flexible.forEach((c, pos) => { computed[c.index] = allocated[pos]; });

    let computedTotal = 0;
    columns.forEach((c) => {
      const width = computed[c.index];
      widths[c.key] = width;
      computedTotal += width;
      const col = document.createElement('col');
      col.style.width = `${width}px`;
      colgroup.appendChild(col);
    });
    toolbar._columnWidths = widths;
    // computedTotal 不小于容器宽度：默认占满内容区；列宽零和调整时该值不变，表格总宽保持恒定
    table.style.width = `${computedTotal}px`;
  }

  // 容器宽度变化（tab 首次激活、侧栏折叠、窗口缩放）时，按当前列宽比例重新铺满
  function observeTableFill(toolbar) {
    const wrap = document.querySelector('.table-wrap');
    const table = listTable();
    if (!wrap || !table || typeof ResizeObserver === 'undefined') return;
    let lastWidth = Math.round(wrap.getBoundingClientRect().width);
    const observer = new ResizeObserver(() => {
      const width = Math.round(wrap.getBoundingClientRect().width);
      if (!width || width === lastWidth) return;
      lastWidth = width;
      applyColumnWidths(toolbar, {...(toolbar._columnWidths || {})});
      updateFrozenOffsets();
      window.syncPageHScroll?.();
    });
    observer.observe(wrap);
  }

  function toast(message, kind = 'success') {
    const stack = document.getElementById('toastStack');
    if (!stack) return;
    const item = document.createElement('div');
    item.className = 'toast ' + kind;
    item.textContent = message;
    stack.appendChild(item);
    const duration = 5000;
    let remaining = duration;
    let startedAt = 0;
    let timer = null;
    function schedule() {
      startedAt = Date.now();
      timer = setTimeout(() => item.remove(), remaining);
    }
    function pause() {
      if (!timer) return;
      clearTimeout(timer);
      timer = null;
      remaining = Math.max(0, remaining - (Date.now() - startedAt));
    }
    function resume() {
      if (timer || remaining <= 0) return;
      schedule();
    }
    item.addEventListener('mouseenter', pause);
    item.addEventListener('mouseleave', resume);
    schedule();
  }

  async function postJson(url, payload) {
    const response = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '提交失败');
    return data;
  }

  window.toggleAssistant = function () {
    const panel = document.getElementById('assistantPanel');
    if (!panel) return;
    const open = panel.classList.toggle('open');
    panel.setAttribute('aria-hidden', open ? 'false' : 'true');
  };

  window.showToast = toast;

  window.toggleSelectAll = function (checked) {
    document.querySelectorAll('.row-select').forEach((input) => {
      if (!input.closest('tr')?.classList.contains('empty-row')) input.checked = checked;
    });
  };

  const DELETE_LABELS = {
    products: '产品', suppliers: '供应商', contracts: '合同', production: '生产订单',
    inbound: '入库单', outbound: '出库单', sales: '销售订单', warehouses: '仓库',
  };

  window.openDeleteDialog = function (kind) {
    const ids = Array.from(document.querySelectorAll('.row-select:checked'))
      .map((input) => input.dataset.id)
      .filter(Boolean);
    if (!ids.length) {
      toast('请先选择要删除的条目', 'error');
      return;
    }
    const label = DELETE_LABELS[kind] || '条目';
    const note = kind === 'contracts'
      ? '合同仅联动删除其供应关系、合同约束与库存明细；若被其他表引用则不允许删除。'
      : '仅当这些条目未被其他表字段引用时可删除，系统不会联动删除关联数据。';
    const body = `
      <div class="delete-auth">
        <div class="form-grid">
          <label>当前登录账号密码
            <input name="password" type="password" required autocomplete="current-password">
            <span class="field-error" id="deletePasswordError" hidden>密码错误，请重新输入</span>
          </label>
        </div>
        <p class="dialog-note">本次将删除 ${ids.length} 条记录。${note}请输入当前登录账号的密码完成身份验证；删除失败原因会以轻提示呈现。</p>
      </div>`;
    openFormDialog('身份验证 - 删除确认', body, async () => {
      const dialog = document.getElementById('formDialog');
      const passwordInput = dialog.querySelector('[name="password"]');
      const errorBox = dialog.querySelector('#deletePasswordError');
      errorBox.hidden = true;
      passwordInput.classList.remove('input-error');
      try {
        await postJson('/api/account/verify-password/', {password: passwordInput.value});
      } catch (error) {
        if (error.message === '密码错误') {
          errorBox.hidden = false;
          passwordInput.classList.add('input-error');
          passwordInput.focus();
          return;
        }
        toast(error.message, 'error');
        return;
      }
      dialog.close();
      try {
        await postJson('/api/business/delete/', {kind, ids, password: passwordInput.value});
        toast(`${ids.join('、')} ${label}已成功删除`);
        setTimeout(() => location.reload(), 900);
      } catch (error) {
        toast(error.message, 'error');
      }
    });
    document.getElementById('formDialog')._manualSubmit = true;
    document.getElementById('formDialog').classList.add('compact-dialog');
  };

  const themeButton = document.querySelector('[data-theme-toggle]');
  function applyTheme(next, persist) {
    document.documentElement.dataset.theme = next;
    if (persist) {
      try { localStorage.setItem('ppsms-theme', next); } catch (e) { /* ignore */ }
      try {
        if (window.parent && window.parent !== window && window.parent.PPSMS_syncTheme) window.parent.PPSMS_syncTheme(next);
        Array.from(window.frames || []).forEach((frame) => {
          try { if (frame.PPSMS_syncTheme) frame.PPSMS_syncTheme(next); } catch (e) { /* cross-origin */ }
        });
      } catch (e) { /* ignore */ }
    }
  }
  window.PPSMS_syncTheme = (next) => applyTheme(next, false);
  window.addEventListener('storage', (event) => {
    if (event.key === 'ppsms-theme' && event.newValue) applyTheme(event.newValue, false);
  });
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
    const applyCollapsed = (collapsed) => {
      document.documentElement.classList.toggle('sidebar-collapsed', collapsed);
      sidebarCollapse.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
      sidebarCollapse.setAttribute('aria-label', collapsed ? '展开导航' : '折叠导航');
      sidebarCollapse.setAttribute('data-tooltip', collapsed ? '展开导航' : '折叠导航');
      try { localStorage.setItem('ppsms-sidebar-collapsed', collapsed ? '1' : '0'); } catch (e) { /* ignore */ }
    };
    try { applyCollapsed(localStorage.getItem('ppsms-sidebar-collapsed') === '1'); } catch (e) { /* ignore */ }
    sidebarCollapse.addEventListener('click', () => {
      applyCollapsed(!document.documentElement.classList.contains('sidebar-collapsed'));
    });
  }

  /* 智能助手入口: base.html 内联函数优先, 这里补充 iframe 内为 no-op */
  if (window.self !== window.top && typeof window.toggleAssistant !== 'function') {
    window.toggleAssistant = function () {};
  }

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

  function initTable() {
    const table = document.querySelector('.table-wrap table');
    if (!table) return;
    const tbody = table.tBodies[0];
    if (!tbody) return;
    let pageSize = 15;
    let page = 1;

    const search = document.querySelector('.search-box input');
    if (search) {
      search.addEventListener('input', apply);
    }

    function visibleRows() {
      return Array.from(tbody.querySelectorAll('tr')).filter((row) => !row.classList.contains('empty-row'));
    }

    function apply() {
      const term = (search?.value || '').toLowerCase();
      const status = document.getElementById('statusFilter')?.value || '';
      let shown = 0;
      visibleRows().forEach((row) => {
        const text = row.textContent.toLowerCase();
        const matchesText = !term || text.includes(term);
        const matchesStatus = !status || text.includes(status);
        row.hidden = !(matchesText && matchesStatus);
        if (!row.hidden) shown++;
      });
      const footer = document.querySelector('.pagination');
      if (footer) {
        const count = footer.querySelector('span');
        if (count) count.textContent = `共 ${shown} 条`;
      }
    }

    window.applyTableFilters = apply;

    window.toggleFilterMenu = function () {
      const menu = document.getElementById('filterMenu');
      if (menu) menu.hidden = !menu.hidden;
    };

    window.toggleColumnMenu = function () {
      const menu = document.getElementById('columnMenu');
      if (!menu) return;
      if (menu.children.length === 0) {
        table.querySelectorAll('thead th').forEach((th, index) => {
          if (index === 0 || th.classList.contains('actions-column')) return;
          const label = document.createElement('label');
          label.innerHTML = `<input type="checkbox" checked data-column="${index}"><span>${th.textContent}</span>`;
          menu.appendChild(label);
        });
        menu.querySelectorAll('input').forEach((input) => input.addEventListener('change', () => {
          const index = Number(input.dataset.column);
          table.querySelectorAll('tr').forEach((row) => {
            if (row.cells[index]) row.cells[index].hidden = !input.checked;
          });
        }));
      }
      menu.hidden = !menu.hidden;
    };

    window.exportVisibleRows = function () {
      const data = [];
      table.querySelectorAll('tr').forEach((row) => {
        if (!row.hidden) data.push(Array.from(row.cells).map((cell) => cell.textContent.trim()).join(','));
      });
      const blob = new Blob(['\ufeff' + data.join('\n')], {type: 'text/csv;charset=utf-8'});
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = '业务数据.csv';
      link.click();
      URL.revokeObjectURL(link.href);
    };

    window.openSimpleCreate = function (title, record, mode, kind, id) {
      let body = '';
      if (title === '产品管理') {
        body = `<div class="form-grid">
          <label>产品编号<input name="id" required></label><label>产品名称<input name="name" required></label>
          <label>型号<input name="product_model"></label><label>上架批次<input name="loading_batch"></label>
          <label>销售价格<input name="price" type="number" min="0" step="0.01"></label><label>单位<input name="unit" value="套"></label>
          <label>说明<input name="description"></label>
          <label>是否自研<select name="is_self_developed"><option value="0">否</option><option value="1">是</option></select></label>
          <label>是否在架<select name="is_on_the_shelf"><option value="1">在架</option><option value="0">下架</option></select></label>
        </div>`;
      } else if (title === '供应商管理') {
        body = `<div class="form-grid">
          <label>银行收款账号<input name="bank_account" required></label><label>供应商名称<input name="name" required></label>
          <label>开户行<input name="opening_bank"></label><label>地址<input name="address"></label>
          <label>联系人<input name="person"></label><label>联系电话<input name="number"></label>
        </div>`;
      } else if (title === '合同管理') {
        body = `<div class="form-grid">
          <label>合同编号<input name="id" required></label><label>合同名称<input name="contract_name" required></label>
          <label>签订时间<input name="signing_day" type="date" required></label><label>到期时间<input name="deadline" type="date"></label>
          <label>标的规模<input name="scale" type="number" min="0" step="0.01" required></label><label>中标费率<input name="rate" type="number" min="0" max="1" step="0.0001"></label>
          <label>合同批次<input name="contract_batch"></label><label>生效状态<select name="is_active"><option value="1">生效</option><option value="0">未生效</option></select></label>
        </div>`;
      } else if (title === '仓库管理') {
        body = `<div class="form-grid">
          <label>仓库ID<input name="id" required></label><label>仓库名称<input name="name" required></label>
          <label>仓库地址<input name="address"></label><label>仓库管理员<input name="administrator"></label>
          <label>联系电话<input name="number"></label>
        </div>`;
      }
      const suffix = mode === 'view' ? '（查看）' : mode === 'edit' ? '（编辑）' : '';
      openFormDialog(title + suffix, body, async () => {
        const data = formDataFromDialog();
        data.kind = title;
        await postJson('/api/master/create/', data);
        toast('档案已保存');
      });
      if (record) {
        fillDialogFields(record);
        configureRecordDialog(mode, kind, id);
      }
    };
  }

  function addRequiredMark(element) {
    if (!element || element.querySelector('.required-mark')) return;
    const mark = document.createElement('span');
    mark.className = 'required-mark';
    mark.textContent = '*';
    mark.setAttribute('aria-hidden', 'true');
    const first = element.firstChild;
    if (first?.nodeType === Node.TEXT_NODE) {
      const wrapper = document.createElement('span');
      wrapper.className = 'field-label-text';
      wrapper.appendChild(mark);
      wrapper.appendChild(document.createTextNode(first.textContent));
      element.replaceChild(wrapper, first);
    } else if (first?.nodeType === Node.ELEMENT_NODE && first.tagName === 'SPAN') {
      first.insertBefore(mark, first.firstChild);
    } else {
      const wrapper = document.createElement('span');
      wrapper.className = 'field-label-text';
      wrapper.appendChild(mark);
      element.insertBefore(wrapper, element.firstChild);
    }
  }

  function markRequiredFields(root) {
    if (!root) return;
    root.querySelectorAll('label').forEach((label) => {
      if (label.querySelector('[required], [data-required="true"]')) addRequiredMark(label);
    });
    root.querySelectorAll('.detail-table').forEach((table) => {
      const body = table.querySelector('.detail-body');
      const template = body?.dataset.template;
      if (!template) return;
      const probe = document.createElement('div');
      probe.innerHTML = template;
      const controls = Array.from(probe.children).filter((item) => !item.matches('button'));
      const headers = Array.from(table.querySelectorAll('.detail-head > span'));
      controls.forEach((control, index) => {
        const required = control.matches('[required], [data-required="true"]')
          || control.querySelector('[required], [data-required="true"]');
        if (required && headers[index]) addRequiredMark(headers[index]);
      });
    });
  }
  window.markRequiredFields = markRequiredFields;

  function freezePageScroll(dialog) {
    unfreezePageScroll();
    const scroller = document.scrollingElement || document.documentElement;
    const lockedX = window.scrollX || scroller.scrollLeft || 0;
    const lockedY = window.scrollY || scroller.scrollTop || 0;
    const inDialog = (target) => !!(target && target.closest && target.closest('#formDialog'));
    const onWheel = (event) => { if (!inDialog(event.target)) event.preventDefault(); };
    const onTouch = (event) => { if (!inDialog(event.target)) event.preventDefault(); };
    const onKey = (event) => {
      if (inDialog(event.target) || event.target.matches && event.target.matches('input, textarea, select')) return;
      if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)) event.preventDefault();
    };
    const onScroll = () => {
      const x = window.scrollX || scroller.scrollLeft || 0;
      const y = window.scrollY || scroller.scrollTop || 0;
      if (x !== lockedX || y !== lockedY) window.scrollTo(lockedX, lockedY);
    };
    window.addEventListener('wheel', onWheel, {passive: false});
    window.addEventListener('touchmove', onTouch, {passive: false});
    window.addEventListener('keydown', onKey);
    window.addEventListener('scroll', onScroll);
    dialog._scrollFreeze = {onWheel, onTouch, onKey, onScroll};
  }

  function unfreezePageScroll() {
    const dialog = document.getElementById('formDialog');
    const freeze = dialog && dialog._scrollFreeze;
    if (!freeze) return;
    window.removeEventListener('wheel', freeze.onWheel);
    window.removeEventListener('touchmove', freeze.onTouch);
    window.removeEventListener('keydown', freeze.onKey);
    window.removeEventListener('scroll', freeze.onScroll);
    dialog._scrollFreeze = null;
  }

  function openFormDialog(title, body, submit) {
    const dialog = document.getElementById('formDialog');
    if (!dialog._scrollLockBound) {
      dialog.addEventListener('close', () => { if (!dialog.open) unfreezePageScroll(); });
      dialog._scrollLockBound = true;
    }
    if (dialog._sortables) {
      dialog._sortables.forEach((item) => item.destroy());
    }
    dialog._sortables = [];
    dialog._paged = [];
    dialog._manualSubmit = false;
    dialog.classList.remove('compact-dialog');
    document.getElementById('dialogTitle').textContent = title;
    document.getElementById('dialogSubmit').hidden = false;
    document.getElementById('dialogBody').innerHTML = body;
    const extra = document.getElementById('dialogExtraActions');
    if (extra) extra.innerHTML = '';
    dialog._record = null;
    document.querySelectorAll('#dialogBody input, #dialogBody select').forEach((field) => { field.disabled = false; });
    markRequiredFields(document.getElementById('dialogBody'));
    dialog._submit = submit;
    freezePageScroll(dialog);
    dialog.showModal();
  }

  window.closeFormDialog = function () {
    document.getElementById('formDialog').close();
  };

  const RECORD_PAGE_TITLES = {
    products: '产品管理', suppliers: '供应商管理', contracts: '合同管理', warehouses: '仓库档案',
    production: '生产管理', inbound: '入库管理', outbound: '出库管理', sales: '销售订单',
    inventory: '库存管理', users: '用户与权限',
  };
  const RECORD_LABEL_KEYS = {
    product_id: 'product_name', supplier_bank_account: 'supplier_name',
    customer_id: 'customer_name', contract_id: 'contract_name', warehouses_id: 'warehouse_name',
  };
  const RECORD_DETAIL_FIELDS = {
    production: ['product_id', 'amount'], inbound: ['product_id', 'inbound_num'],
    sales: ['product_id', 'product_amount'],
    outbound: ['contract_id', 'product_id', 'warehouses_id', 'outbound_num'],
  };

  function fillDialogFields(data, scope) {
    if (!data) return;
    const root = scope || document.getElementById('formDialog');
    Object.entries(data).forEach(([name, value]) => {
      if (name === 'details') return;
      const host = root.querySelector(`[data-paged-select][data-name="${name}"]`);
      if (host) {
        const label = data[RECORD_LABEL_KEYS[name]] || value || '';
        host.dataset.value = value || '';
        host.dataset.label = label;
        const hidden = host.querySelector('.ps-value');
        const search = host.querySelector('.ps-search');
        if (hidden) hidden.value = value || '';
        if (search) search.value = label;
        return;
      }
      const field = root.querySelector(`[name="${name}"]`);
      if (field && !field.disabled) field.value = value ?? '';
    });
  }

  function configureRecordDialog(mode, kind, id) {
    const dialog = document.getElementById('formDialog');
    dialog._record = {mode, kind, id};
    document.getElementById('dialogSubmit').hidden = true;
    const extra = document.getElementById('dialogExtraActions');
    if (!extra) return;
    if (mode === 'edit') {
      extra.innerHTML = '<button type="button" class="secondary-button danger-button" onclick="confirmRecordDelete()">删除</button>'
        + '<button type="button" class="primary-button" onclick="confirmRecordUpdate()">修改</button>';
    } else {
      extra.innerHTML = '';
      document.querySelectorAll('#dialogBody input, #dialogBody select').forEach((field) => { field.disabled = true; });
    }
  }

  function collectRecordData(kind) {
    const dialog = document.getElementById('formDialog');
    if (kind === 'contracts') {
      const header = formDataFromDialog();
      const suppliers = Array.from(dialog.querySelectorAll('#supplierBody .detail-row')).map((row) => ({
        bank_account: row.querySelector('.ps-value[name="bank_account"]')?.value || '',
      }));
      const constraints = Array.from(dialog.querySelectorAll('#constraintBody .detail-row')).map((row) => ({
        product_id: row.querySelector('.ps-value[name="product_id"]')?.value || '',
        price_limit: row.querySelector('[name="price_limit"]')?.value || '',
      }));
      return {
        contract: header, suppliers, constraints,
        original_suppliers: JSON.parse(dialog._originalSuppliers || '[]'),
        original_constraints: JSON.parse(dialog._originalConstraints || '[]'),
      };
    }
    const data = formDataFromDialog();
    if (RECORD_DETAIL_FIELDS[kind]) data.details = detailPayload(RECORD_DETAIL_FIELDS[kind]);
    return data;
  }

  function openPasswordAuthDialog(title, note, onVerified) {
    const body = `
      <div class="delete-auth">
        <div class="form-grid">
          <label>当前登录账号密码
            <input name="password" type="password" required autocomplete="current-password">
            <span class="field-error" id="recordPasswordError" hidden>密码错误，请重新输入</span>
          </label>
        </div>
        <p class="dialog-note">${note}</p>
      </div>`;
    openFormDialog(title, body, async () => {
      const dialog = document.getElementById('formDialog');
      dialog._manualSubmit = true;
      const input = dialog.querySelector('[name="password"]');
      const errorBox = dialog.querySelector('#recordPasswordError');
      errorBox.hidden = true;
      input.classList.remove('input-error');
      try {
        await postJson('/api/account/verify-password/', {password: input.value});
      } catch (error) {
        if (error.message === '密码错误') {
          errorBox.hidden = false;
          input.classList.add('input-error');
          input.focus();
          return;
        }
        toast(error.message, 'error');
        return;
      }
      dialog.close();
      await onVerified(input.value);
    });
    document.getElementById('formDialog')._manualSubmit = true;
    document.getElementById('formDialog').classList.add('compact-dialog');
    document.querySelector('#formDialog [name="password"]')?.focus();
  }

  window.confirmRecordDelete = function () {
    const record = document.getElementById('formDialog')._record;
    if (!record) return;
    const label = RECORD_PAGE_TITLES[record.kind] || '记录';
    closeFormDialog();
    openPasswordAuthDialog('身份验证 - 删除确认',
      `本次将删除 ${label}「${record.id}」。请输入当前登录账号密码完成身份验证，确认后不可恢复。`,
      async (password) => {
        try {
          await postJson('/api/records/delete/', {kind: record.kind, id: record.id, password});
          toast(`${label}已删除`);
          setTimeout(() => location.reload(), 900);
        } catch (error) {
          toast(error.message, 'error');
        }
      });
  };

  window.confirmRecordUpdate = function () {
    const dialog = document.getElementById('formDialog');
    const record = dialog._record;
    if (!record) return;
    const payload = collectRecordData(record.kind);
    const label = RECORD_PAGE_TITLES[record.kind] || '记录';
    closeFormDialog();
    openPasswordAuthDialog('身份验证 - 修改确认',
      `本次将修改 ${label}「${record.id}」。请输入当前登录账号密码完成身份验证。`,
      async (password) => {
        try {
          if (record.kind === 'contracts') {
            await postJson('/api/contracts/save/', {...payload, create: false, password});
          } else {
            await postJson('/api/records/save/', {kind: record.kind, id: record.id, data: payload, password});
          }
          toast(`${label}已修改`);
          setTimeout(() => location.reload(), 900);
        } catch (error) {
          toast(error.message, 'error');
        }
      });
  };

  window.openInventoryDialog = async function (productId) {
    try {
      const result = await getJson(`/api/inventory/detail/${encodeURIComponent(productId)}/`);
      const data = result.data || {};
      const product = data.product || {};
      const value = (item) => escapeHtml(item === undefined || item === null || item === '' ? '—' : item);
      const amount = (item) => {
        const number = Number(item || 0);
        return Number.isFinite(number) ? number.toLocaleString('zh-CN', {maximumFractionDigits: 4}) : value(item);
      };
      const productInfo = [
        ['产品编号', product.id], ['产品名称', product.name], ['产品型号', product.product_model],
        ['上架批次', product.loading_batch], ['计量单位', product.unit],
        ['销售价格', product.price], ['在架状态', Number(product.is_on_the_shelf) === 1 ? '在架' : '下架'],
        ['产品说明', product.description],
      ];
      const warehouseRows = data.by_warehouse || [];
      const contractRows = data.by_contract || [];
      const body = `
        <div class="inventory-detail-view">
          <section>
            <h3>产品信息</h3>
            <div class="inventory-detail-grid">${productInfo.map(([label, item]) =>
              `<div><span>${value(label)}</span><strong>${value(item)}</strong></div>`).join('')}</div>
          </section>
          <section>
            <h3>按仓库库存</h3>
            <div class="inventory-detail-table">
              <div class="inventory-detail-row header"><span>仓库编号</span><span>仓库名称</span><span>库存数量</span></div>
              ${warehouseRows.length ? warehouseRows.map((row) =>
                `<div class="inventory-detail-row"><span>${value(row.warehouses_id)}</span><span>${value(row.warehouse_name)}</span><span>${amount(row.inventory_amount)}</span></div>`).join('')
                : '<div class="inventory-detail-empty">暂无库存记录</div>'}
            </div>
          </section>
          <section>
            <h3>按合同库存</h3>
            <div class="inventory-detail-table">
              <div class="inventory-detail-row header"><span>合同编号</span><span>合同名称</span><span>仓库</span><span>库存数量</span></div>
              ${contractRows.length ? contractRows.map((row) =>
                `<div class="inventory-detail-row"><span>${value(row.contract_id)}</span><span>${value(row.contract_name)}</span><span>${value(row.warehouse_name)}</span><span>${amount(row.amount)}</span></div>`).join('')
                : '<div class="inventory-detail-empty">暂无合同库存明细</div>'}
            </div>
          </section>
        </div>`;
      openFormDialog(`库存详情 - ${productId}`, body, () => {});
      document.getElementById('dialogSubmit').hidden = true;
      const extra = document.getElementById('dialogExtraActions');
      if (extra) extra.innerHTML = '';
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  window.openRecordDialog = async function (kind, id, mode) {
    try {
      const result = await getJson(`/api/records/${encodeURIComponent(kind)}/${encodeURIComponent(id)}/`);
      const title = RECORD_PAGE_TITLES[kind] || '记录';
      if (kind === 'contracts') {
        await openContractForm(id, result.data.is_active, mode, result.data);
      } else if (kind === 'users') {
        openUserCreate(result.data, mode, kind, id);
      } else if (['products', 'suppliers', 'warehouses'].includes(kind)) {
        openSimpleCreate(title, result.data, mode, kind, id);
      } else {
        openRelationForm(title, result.data, mode, kind, id);
      }
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  async function option(kind) {
    const response = await fetch(`/api/options/?kind=${encodeURIComponent(kind)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '选项加载失败');
    return data.results;
  }

  function selectOptions(items, labelKey, valueKey) {
    return items.map((item) => `<option value="${item[valueKey]}">${item[labelKey]}</option>`).join('');
  }

  async function getJson(url) {
    const response = await fetch(url, {headers: {'X-CSRFToken': csrf}});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '加载失败');
    return data;
  }

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[char]);
  }

  function bindPagedSelects(scope) {
    const dialog = document.getElementById('formDialog');
    scope.querySelectorAll('[data-paged-select]:not([data-bound])').forEach((host) => {
      host.dataset.bound = 'true';
      const kind = host.dataset.kind;
      const name = host.dataset.name;
      const valueField = kind === 'products' ? 'id' : 'bank_account';
      const selectedValue = host.dataset.value || '';
      const selectedLabel = host.dataset.label || '';
      const placeholder = host.dataset.placeholder || '搜索并选择';
      const required = host.dataset.required === 'true';
      host.innerHTML = `
        <div class="paged-select">
          <input type="hidden" name="${escapeHtml(name)}" class="ps-value" value="${escapeHtml(selectedValue)}">
          <input type="text" class="ps-search" value="${escapeHtml(selectedLabel)}" placeholder="${escapeHtml(placeholder)}" autocomplete="off" ${required ? 'data-required="true"' : ''}>
          <div class="ps-menu" hidden>
            <div class="ps-results"><div class="ps-empty">输入关键词搜索，或翻页浏览</div></div>
            <div class="ps-pager">
              <button type="button" class="ps-prev" aria-label="上一页">‹</button>
              <span class="ps-pages"></span>
              <button type="button" class="ps-next" aria-label="下一页">›</button>
              <input type="number" class="ps-jump" min="1" value="1" aria-label="页码">
              <button type="button" class="ps-go">跳转</button>
            </div>
          </div>
        </div>`;
      const valueInput = host.querySelector('.ps-value');
      const searchInput = host.querySelector('.ps-search');
      const menu = host.querySelector('.ps-menu');
      const results = host.querySelector('.ps-results');
      const pages = host.querySelector('.ps-pages');
      const prev = host.querySelector('.ps-prev');
      const next = host.querySelector('.ps-next');
      const jump = host.querySelector('.ps-jump');
      const go = host.querySelector('.ps-go');
      let q = '';
      let page = 1;
      let total = 0;
      let timer = null;
      const pageSize = 10;

      function renderPages() {
        const totalPages = Math.max(1, Math.ceil(total / pageSize));
        let start = Math.max(1, page - 2);
        let end = Math.min(totalPages, start + 4);
        start = Math.max(1, end - 4);
        pages.innerHTML = '';
        for (let number = start; number <= end; number += 1) {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'ps-page' + (number === page ? ' current' : '');
          button.textContent = number;
          button.addEventListener('mousedown', (event) => {
            event.preventDefault();
            page = number;
            load();
          });
          pages.appendChild(button);
        }
        prev.disabled = page <= 1;
        next.disabled = page >= totalPages;
        jump.value = page;
        jump.max = totalPages;
      }

      function renderResults(rows) {
        if (!rows.length) {
          results.innerHTML = '<div class="ps-empty">没有匹配的记录</div>';
          return;
        }
        results.innerHTML = rows.map((row) => `
          <button type="button" class="ps-option" data-id="${escapeHtml(row[valueField])}" data-label="${escapeHtml(row.name)}">
            <span>${escapeHtml(row.name)}</span><small>${escapeHtml(row[valueField])}${row.product_model ? ' · ' + escapeHtml(row.product_model) : ''}</small>
          </button>`).join('');
        results.querySelectorAll('.ps-option').forEach((button) => {
          button.addEventListener('mousedown', (event) => {
            event.preventDefault();
            valueInput.value = button.dataset.id;
            searchInput.value = button.dataset.label;
            menu.hidden = true;
            host.dispatchEvent(new CustomEvent('pagedchange', {detail: {id: button.dataset.id, label: button.dataset.label}, bubbles: true}));
          });
        });
      }

      async function load() {
        const url = `/api/options/${kind}/?q=${encodeURIComponent(q)}&page=${page}&page_size=${pageSize}`;
        try {
          const data = await getJson(url);
          total = data.total;
          page = data.page;
          renderResults(data.results);
          renderPages();
        } catch (error) {
          results.innerHTML = `<div class="ps-empty error">${escapeHtml(error.message)}</div>`;
        }
      }

      searchInput.addEventListener('focus', () => {
        menu.hidden = false;
        if (!results.dataset.loaded) {
          results.dataset.loaded = 'true';
          load();
        }
      });
      searchInput.addEventListener('input', () => {
        valueInput.value = '';
        clearTimeout(timer);
        timer = setTimeout(() => {
          q = searchInput.value.trim();
          page = 1;
          results.dataset.loaded = 'true';
          load();
        }, 300);
      });
      searchInput.addEventListener('blur', () => setTimeout(() => { menu.hidden = true; }, 180));
      prev.addEventListener('mousedown', (event) => { event.preventDefault(); if (page > 1) { page -= 1; load(); } });
      next.addEventListener('mousedown', (event) => { event.preventDefault(); if (page * pageSize < total) { page += 1; load(); } });
      go.addEventListener('mousedown', (event) => {
        event.preventDefault();
        const target = Math.max(1, Math.min(Number(jump.value) || 1, Math.max(1, Math.ceil(total / pageSize))));
        page = target;
        load();
      });
      if (dialog._paged) dialog._paged.push({load});
    });
  }

  function detailRows(fields) {
    return `<div class="detail-table"><div class="detail-head">${fields.map((field) => `<span>${field.label}</span>`).join('')}<span></span></div><div class="detail-body"></div><button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button></div>`;
  }

  window.addDetailRow = function (button) {
    const body = button.previousElementSibling;
    const template = body.dataset.template;
    const row = document.createElement('div');
    row.className = 'detail-row';
    row.draggable = true;
    row.innerHTML = template || '';
    body.appendChild(row);
    bindPagedSelects(row);
  };

  function removeDetail(button) {
    button.closest('.detail-row').remove();
  }

  function openRelationDialog(title, body, submit) {
    openFormDialog(title, body, submit);
    bindPagedSelects(document.getElementById('formDialog'));
  }

  const productCell = '<span data-paged-select data-kind="products" data-name="product_id" data-required="true" data-placeholder="搜索产品"></span>';
  const supplierCell = '<span data-paged-select data-kind="suppliers" data-name="supplier_bank_account" data-required="true" data-placeholder="搜索供应商"></span>';

  window.openRelationForm = async function (title, record, mode, kind, id) {
    try {
      const suffix = mode === 'view' ? '（查看）' : mode === 'edit' ? '（编辑）' : '';
      const showRelation = (dialogTitle, body, submit) => {
        openRelationDialog(dialogTitle + suffix, body, submit);
        if (!record) return;
        fillDialogFields(record);
        const bodyHost = document.querySelector('#formDialog .detail-body[data-template]');
        (record.details || []).forEach((detail) => {
          if (!bodyHost) return;
          const row = document.createElement('div');
          row.className = 'detail-row';
          row.innerHTML = bodyHost.dataset.template;
          bodyHost.appendChild(row);
          bindPagedSelects(row);
          fillDialogFields(detail, row);
        });
        configureRecordDialog(mode, kind, id);
      };
      if (title.includes('生产')) {
        const contracts = await option('contracts');
        showRelation('新增生产订单', `
          <div class="form-grid">
            <label>生产订单编号<input name="id" required></label>
            <label>合同<select name="contract_id" required><option value="">请选择合同</option>${selectOptions(contracts,'contract_name','id')}</select></label>
            <label>供应商${supplierCell}</label>
            <label>协定交付时间<input type="date" name="agreement_delivery_time" required></label>
            <label>签发时间<input type="date" name="sign_date"></label>
            <label>交付地点<input name="delivery_point"></label>
            <label>生产签发人<input name="consignor"></label>
            <label>复核人<input name="reviewer"></label>
            <label>受托人<input name="consignee"></label>
          </div>
          <div class="detail-table">
            <div class="detail-head"><span>产品</span><span>生产数量</span><span></span></div>
            <div class="detail-body" data-template='${productCell}<input name="amount" type="number" min="0.0001" step="0.0001" required><button type="button" class="remove-detail" onclick="this.closest(&quot;.detail-row&quot;)?.remove()">删除</button>'></div>
            <button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button>
          </div>
        `, submitProduction);
      } else if (title.includes('入库')) {
        const [production, warehouses] = await Promise.all([option('production'), option('warehouses')]);
        showRelation('新增入库单', `
          <div class="form-grid">
            <label>生产订单<select name="production_order_id" required><option value="">请选择生产订单</option>${selectOptions(production,'id','id')}</select></label>
            <label>仓库<select name="warehouses_id" required><option value="">请选择仓库</option>${selectOptions(warehouses,'name','id')}</select></label>
            <label>入库时间<input type="date" name="inbound_time" required></label>
            <label>送货人<input name="delivery_person"></label>
            <label>送货人联系方式<input name="delivery_person_number"></label>
            <label>收货人<input name="consignee"></label>
            <label>收货复核人<input name="reviewer"></label>
          </div>
          <div class="detail-table"><div class="detail-head"><span>产品</span><span>入库数量</span><span></span></div>
            <div class="detail-body" data-template='${productCell}<input name="inbound_num" type="number" min="0.0001" step="0.0001" required><button type="button" class="remove-detail" onclick="this.closest(&quot;.detail-row&quot;)?.remove()">删除</button>'></div>
            <button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button>
          </div>
        `, submitInbound);
      } else if (title.includes('销售')) {
        const customers = await option('customers');
        showRelation('新增销售订单', `
          <div class="form-grid">
            <label>销售订单编号<input name="id" required></label>
            <label>客户<select name="customer_id" required><option value="">请选择客户</option>${selectOptions(customers,'customer_name','id')}</select></label>
            <label>下单时间<input type="date" name="sales_date" required></label>
            <label>开票时间<input type="date" name="invoice_date"></label>
            <label>完成时间<input type="date" name="done_date"></label>
          </div>
          <div class="detail-table"><div class="detail-head"><span>产品</span><span>销售数量</span><span></span></div>
            <div class="detail-body" data-template='${productCell}<input name="product_amount" type="number" min="0.0001" step="0.0001" required><button type="button" class="remove-detail" onclick="this.closest(&quot;.detail-row&quot;)?.remove()">删除</button>'></div>
            <button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button>
          </div>
        `, submitSales);
      } else if (title.includes('出库')) {
        const [sales, contracts, warehouses] = await Promise.all([option('sales'), option('contracts'), option('warehouses')]);
        showRelation('新增出库单', `
          <div class="form-grid">
            <label>销售订单<select name="sale_order_id" required><option value="">请选择销售订单</option>${selectOptions(sales,'id','id')}</select></label>
            <label>出库时间<input type="date" name="outbound_time" required></label>
            <label>收货人<input name="consignee"></label>
            <label>收货人电话<input name="consignee_number"></label>
            <label>发货人<input name="consigner"></label>
            <label>发货复核人<input name="reviewer"></label>
          </div>
          <div class="detail-table"><div class="detail-head"><span>合同</span><span>产品</span><span>仓库</span><span>数量</span><span></span></div>
            <div class="detail-body" data-template='<select name="contract_id" required><option value="">合同</option>${selectOptions(contracts,'contract_name','id')}</select>${productCell}<select name="warehouses_id" required><option value="">仓库</option>${selectOptions(warehouses,'name','id')}</select><input name="outbound_num" type="number" min="0.0001" step="0.0001" required><button type="button" class="remove-detail" onclick="this.closest(&quot;.detail-row&quot;)?.remove()">删除</button>'></div>
            <button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button>
          </div>
        `, submitOutbound);
      } else if (title.includes('库存')) {
        const [products, warehouses] = await Promise.all([option('products'), option('warehouses')]);
        showRelation('新增库存记录', `
          <div class="form-grid">
            <label>产品<select name="product_id" required><option value="">请选择产品</option>${selectOptions(products,'name','id')}</select></label>
            <label>仓库<select name="warehouses_id" required><option value="">请选择仓库</option>${selectOptions(warehouses,'name','id')}</select></label>
            <label>库存数量<input name="inventory_amount" type="number" min="0" step="0.0001" required></label>
          </div>
        `, submitInventory);
      }
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  function formDataFromDialog() {
    const dialog = document.getElementById('formDialog');
    const data = {};
    dialog.querySelectorAll('input[name], select[name]').forEach((field) => {
      if (!field.closest('.detail-row')) data[field.name] = field.value;
    });
    return data;
  }

  async function submitProduction() {
    const data = formDataFromDialog();
    data.details = detailPayload(['product_id','amount']);
    await postJson('/api/production/create/', data);
    toast('生产订单已保存');
  }
  async function submitInbound() {
    const data = formDataFromDialog();
    data.details = detailPayload(['product_id','inbound_num']);
    await postJson('/api/inbound/create/', data);
    toast('入库单已保存');
  }
  async function submitSales() {
    const data = formDataFromDialog();
    data.details = detailPayload(['product_id','product_amount']);
    await postJson('/api/sales/create/', data);
    toast('销售订单已保存');
  }
  async function submitOutbound() {
    const data = formDataFromDialog();
    data.details = detailPayload(['contract_id','product_id','warehouses_id','outbound_num']);
    await postJson('/api/outbound/create/', data);
    toast('出库单已保存');
  }
  async function submitInventory() {
    const data = formDataFromDialog();
    await postJson('/api/records/save/', {kind: 'inventory', id: '', create: true, data, password: ''});
    toast('库存记录已保存');
  }

  function detailPayload(names) {
    return Array.from(document.querySelectorAll('#formDialog .detail-row')).map((row) => {
      const result = {};
      names.forEach((name) => result[name] = row.querySelector(`[name="${name}"]`)?.value);
      return result;
    });
  }

  window.submitBusinessForm = async function () {
    const dialog = document.getElementById('formDialog');
    try {
      if (dialog._submit) await dialog._submit();
      if (dialog._manualSubmit) return;
      dialog.close();
      setTimeout(() => location.reload(), 300);
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  window.openDashboardCustom = function () {
    openFormDialog('自定义看板', `
      <div class="dashboard-options">
        <label><input type="checkbox" name="metric" value="sales" checked>销售额与营收额</label>
        <label><input type="checkbox" name="metric" value="cost" checked>成本与利润</label>
        <label><input type="checkbox" name="metric" value="contract" checked>合同执行</label>
        <label><input type="checkbox" name="metric" value="inventory" checked>库存汇总</label>
        <label>统计月份<select name="range"><option value="12">近12个月</option><option value="6">近6个月</option><option value="3">近3个月</option></select></label>
      </div>
    `, saveDashboardTemplate);
  };

  window.openUserCreate = function (record, mode, kind, id) {
    const suffix = mode === 'view' ? '（查看）' : mode === 'edit' ? '（编辑）' : '';
    openFormDialog('新增平台用户' + suffix, `
      <div class="form-grid">
        <label>用户名<input name="username" required></label>
        <label>姓名<input name="last_name"></label>
        <label>邮箱<input name="email" type="email"></label>
        <label>${record ? '新密码（可选）' : '初始密码'}<input name="password" type="password" ${record ? '' : 'required'}></label>
        <label>角色<select name="role" required>
          <option value="superadmin">超级管理员</option><option value="admin">管理员</option>
          <option value="user">一般用户</option>
        </select></label>
      </div>
    `, async () => {
      if (record) {
        // 编辑/查看模式下，保存应走"修改"按钮（带密码验证），不调用创建接口
        if (mode === 'edit') confirmRecordUpdate();
        return;
      }
      await postJson('/api/users/create/', formDataFromDialog());
      toast('平台用户已创建');
    });
    if (record) {
      fillDialogFields(record);
      configureRecordDialog(mode, kind, id);
      const username = document.querySelector('#formDialog [name="username"]');
      if (username && mode === 'edit') username.disabled = true;
    }
  };

  window.openAssistantCreate = function () {
    openFormDialog('新增智能助手', `
      <div class="form-grid">
        <label>助手名称<input name="name" required></label>
        <label>助手类型<select name="assistant_type" required>
          <option value="sqlbot">SQLBot 智能问数</option>
          <option value="maxkb_extract">MaxKB 文档提取</option>
          <option value="maxkb_rag">MaxKB 知识问答</option>
        </select></label>
        <label>嵌入方式<select name="embed_mode"><option value="menu">菜单 iframe</option><option value="sidebar">侧边栏 iframe</option><option value="floating">右下角浮窗</option></select></label>
        <label>入口地址<input name="entry_url" type="url" placeholder="https://"></label>
        <label>域名白名单<input name="domain_allowlist"></label>
        <label>令牌映射<input name="token_mapping"></label>
        <label>启用状态<select name="enabled"><option value="0">未启用</option><option value="1">已启用</option></select></label>
      </div>
    `, async () => {
      await postJson('/api/assistants/create/', formDataFromDialog());
      toast('智能助手配置已保存');
    });
  };

  async function saveDashboardTemplate() {
    const dialog = document.getElementById('formDialog');
    const layout = {
      range: dialog.querySelector('[name="range"]')?.value,
      metrics: Array.from(dialog.querySelectorAll('[name="metric"]:checked')).map((item) => item.value),
    };
    await postJson('/api/dashboard/template/', {name:'我的看板', layout});
    localStorage.setItem('ppsms-dashboard-layout', JSON.stringify(layout));
    toast('看板模板已保存');
  }

  function contractSupplierRow(value, label) {
    return `<span data-paged-select data-kind="suppliers" data-name="bank_account" data-value="${escapeHtml(value)}" data-label="${escapeHtml(label)}" data-required="true" data-placeholder="搜索供应商"></span>
      <div class="row-actions">
        <button type="button" class="row-action" onclick="copyContractRow(this,'suppliers')">复制</button>
        <button type="button" class="row-action" onclick="this.closest('.detail-row')?.remove()">删除</button>
        <span class="drag-handle" title="拖拽调整顺序">⠿</span>
      </div>`;
  }

  function contractConstraintRow(productId, label, price) {
    return `<span data-paged-select data-kind="products" data-name="product_id" data-value="${escapeHtml(productId)}" data-label="${escapeHtml(label)}" data-required="true" data-placeholder="搜索产品"></span>
      <input name="price_limit" type="number" min="0" step="0.01" required value="${escapeHtml(price)}">
      <input class="cost-hint" readonly tabindex="-1" value="0.00" title="由合同中标费率自动计算">
      <div class="row-actions">
        <button type="button" class="row-action" onclick="copyContractRow(this,'constraints')">复制</button>
        <button type="button" class="row-action" onclick="this.closest('.detail-row')?.remove()">删除</button>
        <span class="drag-handle" title="拖拽调整顺序">⠿</span>
      </div>`;
  }

  function makeContractRow(html) {
    const row = document.createElement('div');
    row.className = 'detail-row';
    row.draggable = true;
    row.innerHTML = html;
    return row;
  }

  function updateCostHints() {
    const dialog = document.getElementById('formDialog');
    const rate = Number(dialog.querySelector('[name="rate"]')?.value || 0);
    dialog.querySelectorAll('#constraintBody .detail-row').forEach((row) => {
      const price = Number(row.querySelector('[name="price_limit"]')?.value || 0);
      const hint = row.querySelector('.cost-hint');
      if (hint) hint.value = (Math.round(rate * price * 100) / 100).toFixed(2);
    });
  }

  window.copyContractRow = function (button, type) {
    const row = button.closest('.detail-row');
    const body = row?.parentElement;
    if (!row || !body) return;
    const clone = row.cloneNode(true);
    clone.querySelectorAll('[data-paged-select]').forEach((host) => {
      host.removeAttribute('data-bound');
      host.removeAttribute('data-value');
      host.removeAttribute('data-label');
      host.innerHTML = '';
    });
    clone.querySelectorAll('.ps-value').forEach((input) => { input.value = ''; });
    clone.querySelectorAll('.ps-search').forEach((input) => { input.value = ''; });
    body.insertBefore(clone, row.nextSibling);
    bindPagedSelects(clone);
    updateCostHints();
  };

  function collectContractRows(dialog, bodyId, fields) {
    const rows = [];
    const seen = new Set();
    dialog.querySelectorAll(`#${bodyId} .detail-row`).forEach((row) => {
      const item = {};
      fields.forEach((field) => {
        item[field] = row.querySelector(`.ps-value[name="${field}"]`)?.value
          || row.querySelector(`[name="${field}"]`)?.value || '';
      });
      const key = fields.map((field) => item[field]).join('|');
      if (!item[fields[0]]) throw new Error(`请为复制的${bodyId === 'supplierBody' ? '供应商' : '产品'}行重新选择`);
      if (seen.has(key)) throw new Error(`${bodyId === 'supplierBody' ? '供应商' : '产品'}${item[fields[0]]}在明细中重复`);
      seen.add(key);
      rows.push(item);
    });
    return rows;
  }

  async function submitContractForm() {
    const dialog = document.getElementById('formDialog');
    const header = formDataFromDialog();
    const suppliers = collectContractRows(dialog, 'supplierBody', ['bank_account']);
    const constraints = collectContractRows(dialog, 'constraintBody', ['product_id', 'price_limit']);
    const payload = {
      create: dialog._create,
      contract: header,
      suppliers,
      constraints,
      original_suppliers: JSON.parse(dialog._originalSuppliers || '[]'),
      original_constraints: JSON.parse(dialog._originalConstraints || '[]'),
    };
    await postJson('/api/contracts/save/', payload);
    toast(dialog._create ? '合同及明细已创建' : '合同及明细已保存');
  }

  window.openContractForm = async function (contractId, isActive, mode, recordDetail) {
    try {
      const create = !contractId;
      const readOnly = Number(isActive) === 1;
      let detail = {contract: {}, suppliers: [], constraints: []};
      if (!create) {
        detail = await getJson(`/api/contracts/${encodeURIComponent(contractId)}/details/`);
      }
      const contract = detail.contract || {};
      const body = `
        <div class="contract-form">
          <div class="form-grid contract-head">
            <label>合同编号<input name="id" required value="${escapeHtml(contract.id || '')}" ${readOnly ? 'disabled' : ''}></label>
            <label>合同名称<input name="contract_name" required value="${escapeHtml(contract.contract_name || '')}" ${readOnly ? 'disabled' : ''}></label>
            <label>签订时间<input name="signing_day" type="date" required value="${escapeHtml(contract.signing_day || '')}" ${readOnly ? 'disabled' : ''}></label>
            <label>到期时间<input name="deadline" type="date" value="${escapeHtml(contract.deadline || '')}" ${readOnly ? 'disabled' : ''}></label>
            <label>标的规模<input name="scale" type="number" min="0" step="0.01" required value="${escapeHtml(contract.scale ?? 0)}" ${readOnly ? 'disabled' : ''}></label>
            <label>中标费率<input name="rate" type="number" min="0" max="1" step="0.0001" required value="${escapeHtml(contract.rate ?? 1)}" ${readOnly ? 'disabled' : ''}></label>
            <label>合同批次<input name="contract_batch" value="${escapeHtml(contract.contract_batch || '')}" ${readOnly ? 'disabled' : ''}></label>
            <div class="contract-note">${readOnly ? '合同已生效，头和明细均为只读；如需修改请先停用合同。' : '先录入合同头，再维护下方两类明细；拖拽行可临时调整顺序（仅当前页面有效）。'}</div>
          </div>
          <section class="contract-detail">
            <header><h3>供应关系明细</h3><span>供应商</span></header>
            <div class="detail-table">
              <div class="detail-head"><span>供应商</span><span>操作</span></div>
              <div class="detail-body" id="supplierBody"></div>
              <button type="button" class="add-detail" onclick="addDetailRow(this)" ${readOnly ? 'disabled' : ''}>＋ 添加供应商</button>
            </div>
          </section>
          <section class="contract-detail">
            <header><h3>合同约束明细</h3><span>产品与最高限价</span></header>
            <div class="detail-table">
              <div class="detail-head"><span>产品</span><span>最高限价</span><span>成本单价</span><span>操作</span></div>
              <div class="detail-body" id="constraintBody"></div>
              <button type="button" class="add-detail" onclick="addDetailRow(this)" ${readOnly ? 'disabled' : ''}>＋ 添加产品</button>
            </div>
          </section>
        </div>`;
      const suffix = mode === 'view' ? '（查看）' : mode === 'edit' ? '（编辑）' : '';
      openFormDialog((create ? '新增合同（头 + 明细）' : '编辑合同（头 + 明细）') + suffix, body, submitContractForm);
      const dialog = document.getElementById('formDialog');
      dialog._create = create;
      dialog._contractId = contractId || '';
      dialog._originalSuppliers = JSON.stringify((detail.suppliers || []).map((row) => row.bank_account));
      dialog._originalConstraints = JSON.stringify((detail.constraints || []).map((row) => ({
        product_id: row.product_id, price_limit: row.price_limit,
      })));
      const supplierBody = dialog.querySelector('#supplierBody');
      const constraintBody = dialog.querySelector('#constraintBody');
      supplierBody.dataset.template = contractSupplierRow('', '');
      constraintBody.dataset.template = contractConstraintRow('', '', '0');
      (detail.suppliers || []).forEach((row) => {
        supplierBody.appendChild(makeContractRow(contractSupplierRow(row.bank_account, row.name)));
      });
      (detail.constraints || []).forEach((row) => {
        constraintBody.appendChild(makeContractRow(contractConstraintRow(row.product_id, row.product_name, row.price_limit)));
      });
      bindPagedSelects(dialog);
      markRequiredFields(dialog);
      if (window.Sortable) {
        dialog._sortables.push(Sortable.create(supplierBody, {draggableClass: 'detail-row', handle: '.drag-handle', ghostClass: 'drag-ghost'}));
        dialog._sortables.push(Sortable.create(constraintBody, {draggableClass: 'detail-row', handle: '.drag-handle', ghostClass: 'drag-ghost'}));
      }
      dialog.querySelector('[name="rate"]')?.addEventListener('input', updateCostHints);
      constraintBody.addEventListener('input', (event) => {
        if (event.target?.name === 'price_limit') updateCostHints();
      });
      updateCostHints();
      document.getElementById('dialogSubmit').hidden = readOnly;
      if (readOnly) {
        dialog.querySelectorAll('#dialogBody input, #dialogBody select, #dialogBody button').forEach((element) => {
          element.disabled = true;
        });
      }
      if (!create && mode) configureRecordDialog(mode, 'contracts', contractId);
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  document.querySelectorAll('.bar').forEach((bar) => {
    bar.addEventListener('click', () => toast('已下钻到销售订单明细'));
  });

  initTable();

  function listParams() {
    return new URLSearchParams(location.search);
  }

  function navigateList(values) {
    const params = listParams();
    Object.keys(values).forEach((key) => {
      const value = values[key];
      if (value === '' || value === null || value === undefined) params.delete(key);
      else params.set(key, String(value));
    });
    const embed = new URLSearchParams(location.search).get('embed');
    if (embed) params.set('embed', embed);
    location.href = location.pathname + '?' + params.toString();
  }

  window.changeListPage = function (page) {
    navigateList({page: page});
  };

  window.changeListPageSize = function (size) {
    navigateList({page_size: size, page: 1});
  };

  window.applyListQuery = function () {
    const toolbar = document.getElementById('listToolbar');
    if (!toolbar) return;
    const filterMenu = document.getElementById('listFilterMenu');
    if (filterMenu) filterMenu.hidden = true;
    navigateList({
      q: toolbar.querySelector('[data-role="search"]')?.value.trim() || '',
      filter: toolbar.querySelector('[data-role="filter"]')?.value || '',
      date_from: toolbar.querySelector('[data-role="date-from"]')?.value || '',
      date_to: toolbar.querySelector('[data-role="date-to"]')?.value || '',
      page: 1,
    });
  };

  window.clearListQuery = function () {
    const toolbar = document.getElementById('listToolbar');
    if (!toolbar) return;
    toolbar.querySelector('[data-role="search"]') && (toolbar.querySelector('[data-role="search"]').value = '');
    toolbar.querySelector('[data-role="filter"]') && (toolbar.querySelector('[data-role="filter"]').value = '');
    toolbar.querySelector('[data-role="date-from"]') && (toolbar.querySelector('[data-role="date-from"]').value = '');
    toolbar.querySelector('[data-role="date-to"]') && (toolbar.querySelector('[data-role="date-to"]').value = '');
    const filterMenu = document.getElementById('listFilterMenu');
    if (filterMenu) filterMenu.hidden = true;
    navigateList({q: '', filter: '', date_from: '', date_to: '', page: 1});
  };

  function toggleListMenu(menuId, otherMenuId) {
    const menu = document.getElementById(menuId);
    if (!menu) return;
    const other = document.getElementById(otherMenuId);
    if (other) other.hidden = true;
    menu.hidden = !menu.hidden;
  }

  window.toggleFilterMenu = function () {
    toggleListMenu('listFilterMenu', 'listColumnMenu');
  };

  window.toggleColumnMenu = function () {
    toggleListMenu('listColumnMenu', 'listFilterMenu');
  };

  document.addEventListener('click', (event) => {
    [['listFilterMenu', 'listColumnMenu'], ['listColumnMenu', 'listFilterMenu']].forEach(([menuId]) => {
      const menu = document.getElementById(menuId);
      if (!menu || menu.hidden) return;
      if (event.target.closest(`#${menuId}, [onclick="toggleFilterMenu()"], [onclick="toggleColumnMenu()"]`)) return;
      menu.hidden = true;
    });
  });

  function currentColumnKeys(toolbar) {
    const fixedKeys = (toolbar.dataset.fixedColumns || '').split(',').filter(Boolean);
    return fixedKeys.concat(Array.from(toolbar.querySelectorAll('[data-column-key]'))
      .filter((input) => input.checked && !input.disabled)
      .map((input) => input.dataset.columnKey));
  }

  function listTable() {
    return document.querySelector('.table-wrap table.list-table') || document.querySelector('.table-wrap table');
  }

  function updateFrozenOffsets() {
    const table = Array.from(document.querySelectorAll('.table-wrap table.list-table'))
      .find((item) => item.querySelector('.frozen-action'));
    if (!table) return;
    const action = table.querySelector('th.frozen-action');
    const width = action ? Math.round(action.getBoundingClientRect().width) : 92;
    table.querySelectorAll('.frozen-status').forEach((cell) => { cell.style.right = `${width}px`; });
  }
  window.addEventListener('resize', updateFrozenOffsets);

  async function saveColumnPreference(toolbar, reload) {
    const menu = document.getElementById('listColumnMenu');
    if (menu) menu.hidden = true;
    try {
      await postJson('/api/list-columns/', {
        page_key: toolbar.dataset.pageKey,
        columns: currentColumnKeys(toolbar),
        widths: toolbar._columnWidths || {},
        width_locked: toolbar.dataset.columnWidthLocked === 'true',
      });
      if (reload) navigateList({page: 1});
    } catch (error) {
      toast(error.message, 'error');
    }
  }
  window.saveColumnPreference = saveColumnPreference;

  function initCellTooltips() {
    const table = listTable();
    if (!table || document.getElementById('cellTooltip')) return;
    const tooltip = document.createElement('div');
    tooltip.id = 'cellTooltip';
    tooltip.hidden = true;
    document.body.appendChild(tooltip);
    table.querySelectorAll('tbody td').forEach((cell) => {
      let timer = null;
      cell.addEventListener('mouseenter', () => {
        timer = setTimeout(() => {
          if (cell.scrollWidth <= cell.clientWidth + 1) return;
          const text = cell.textContent.trim();
          if (!text) return;
          tooltip.textContent = text;
          const rect = cell.getBoundingClientRect();
          tooltip.style.left = `${Math.max(8, Math.min(rect.left, document.documentElement.clientWidth - 340))}px`;
          tooltip.style.top = `${Math.max(8, Math.min(rect.bottom + 6, document.documentElement.clientHeight - 60))}px`;
          tooltip.hidden = false;
        }, 1000);
      });
      cell.addEventListener('mouseleave', () => {
        clearTimeout(timer);
        tooltip.hidden = true;
      });
    });
  }

  function initHeaderSorting() {
    const table = listTable();
    if (!table) return;
    table.addEventListener('click', (event) => {
      if (Date.now() >= suppressHeaderSortUntil) return;
      if (event.target.closest('.column-resizer, .column-label')) {
        event.preventDefault();
        event.stopPropagation();
      }
    }, true);
    const params = listParams();
    const activeKey = params.get('sort') || '';
    const activeOrder = (params.get('order') || 'asc').toLowerCase();
    table.querySelectorAll('.column-label[data-sort-key]').forEach((label) => {
      const indicator = label.querySelector('.sort-indicator');
      const active = label.dataset.sortKey === activeKey;
      if (indicator) indicator.textContent = active ? (activeOrder === 'desc' ? '▼' : '▲') : '';
      label.classList.toggle('sorted', active);
      const sort = () => {
        const key = label.dataset.sortKey;
        const nextOrder = activeKey === key && activeOrder === 'asc' ? 'desc' : 'asc';
        navigateList({sort: key, order: nextOrder, page: 1});
      };
      label.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        if (Date.now() < suppressHeaderSortUntil) return;
        sort();
      });
      label.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        if (Date.now() < suppressHeaderSortUntil) return;
        sort();
      });
    });
  }

  function renderPagination(container, pagination) {
    const info = JSON.parse(pagination || container.dataset.pagination || '{}');
    const totalPages = info.total_pages || 1;
    const current = info.page || 1;
    let start = Math.max(1, current - 2);
    let end = Math.min(totalPages, start + 4);
    start = Math.max(1, end - 4);
    let html = `<span>共 ${info.total || 0} 条</span><div class="page-buttons">`;
    html += `<button type="button" ${current <= 1 ? 'disabled' : ''} onclick="changeListPage(${current - 1})">‹</button>`;
    for (let number = start; number <= end; number += 1) {
      html += `<button type="button" class="${number === current ? 'current' : ''}" onclick="changeListPage(${number})">${number}</button>`;
    }
    html += `<button type="button" ${current >= totalPages ? 'disabled' : ''} onclick="changeListPage(${current + 1})">›</button></div>`;
    html += `<label class="page-size-label">每页 <select onchange="changeListPageSize(this.value)">`;
    [15, 30, 50].forEach((size) => {
      html += `<option value="${size}" ${size === (info.page_size || 15) ? 'selected' : ''}>${size}</option>`;
    });
    html += '</select> 条</label>';
    container.innerHTML = html;
  }

  function setColumnWidthLocked(toolbar, locked, persist = true) {
    toolbar.dataset.columnWidthLocked = locked ? 'true' : 'false';
    listTable()?.querySelectorAll('.column-resizer').forEach((handle) => {
      handle.classList.toggle('locked', locked);
      handle.title = locked ? '列宽已锁定' : '拖动调整列宽';
    });
    if (persist) saveColumnPreference(toolbar, false);
  }
  window.setColumnWidthLocked = setColumnWidthLocked;

  function initListToolbar() {
    const toolbar = document.getElementById('listToolbar');
    if (!toolbar) return;
    const columns = JSON.parse(toolbar.dataset.allColumns || '[]');
    const options = JSON.parse(toolbar.dataset.filterOptions || '[]');
    const visible = new Set((columns || []).map((item) => item[0]));
    let html = `
      <label class="search-box"><svg class="icon" aria-hidden="true"><use href="#i-search"></use></svg>
        <input type="search" data-role="search" value="${escapeHtml(toolbar.dataset.q || '')}" placeholder="搜索当前列表"></label>
      <div class="menu-anchor">
        <button class="filter-button" type="button" onclick="toggleFilterMenu()"><svg class="icon" aria-hidden="true"><use href="#i-filter"></use></svg>筛选</button>
        <div class="filter-menu" id="listFilterMenu" hidden>
          <label>筛选条件<select data-role="filter"><option value="">全部</option>`;
    options.forEach(([value, label]) => {
      html += `<option value="${escapeHtml(value)}" ${value === toolbar.dataset.filter ? 'selected' : ''}>${escapeHtml(label)}</option>`;
    });
    html += `</select></label>
          <label>开始日期<input type="date" data-role="date-from" value="${escapeHtml(toolbar.dataset.dateFrom || '')}"></label>
          <label>结束日期<input type="date" data-role="date-to" value="${escapeHtml(toolbar.dataset.dateTo || '')}"></label>
          <button class="primary-button compact" type="button" onclick="applyListQuery()">应用筛选</button>
        </div>
      </div>
      <button class="filter-button" type="button" onclick="clearListQuery()"><svg class="icon" aria-hidden="true"><use href="#i-clear"></use></svg>清空筛选</button>
      <div class="menu-anchor">
        <button class="filter-button" type="button" onclick="toggleColumnMenu()"><svg class="icon" aria-hidden="true"><use href="#i-columns"></use></svg>列设置</button>
        <div class="column-menu" id="listColumnMenu" hidden>`;
    const fixedKeys = new Set((toolbar.dataset.fixedColumns || '').split(',').filter(Boolean));
    columns.forEach(([key, label]) => {
      const checked = visible.size && toolbar.dataset.visibleColumns
        ? (toolbar.dataset.visibleColumns || '').split(',').includes(key)
        : true;
      const fixed = fixedKeys.has(key);
      html += `<label><input type="checkbox" data-column-key="${escapeHtml(key)}" ${checked || fixed ? 'checked' : ''} ${fixed ? 'disabled' : ''}><span>${escapeHtml(label)}${fixed ? '（固定）' : ''}</span></label>`;
    });
    html += `<label class="column-width-lock"><input type="checkbox" data-role="column-width-lock" ${toolbar.dataset.columnWidthLocked === 'true' ? 'checked' : ''}><span>锁定列宽</span></label>`;
    html += `<button class="primary-button compact" type="button" onclick="saveColumnPreference(document.getElementById('listToolbar'))">保存列设置</button></div></div>`;
    html += `<div class="list-pager" id="listPager"></div>`;
    toolbar.innerHTML = html;
    toolbar.querySelector('[data-role="search"]').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') applyListQuery();
    });
    toolbar.querySelectorAll('[data-column-key]').forEach((input) => {
      input.addEventListener('change', () => {
        const table = listTable();
        if (!table) return;
        const header = Array.from(table.querySelectorAll('thead th'))
          .find((cell) => cell.dataset.columnKey === input.dataset.columnKey);
        if (!header) return;
        const index = Array.from(header.parentElement.children).indexOf(header);
        table.querySelectorAll('tr').forEach((row) => {
          if (row.cells[index]) row.cells[index].hidden = !input.checked;
        });
        const col = table.querySelector('colgroup')?.children[index];
        if (col) col.hidden = !input.checked;
      });
    });
    const widthLock = toolbar.querySelector('[data-role="column-width-lock"]');
    if (widthLock) {
      widthLock.addEventListener('change', () => {
        setColumnWidthLocked(toolbar, widthLock.checked, true);
      });
    }
    renderPagination(toolbar.querySelector('#listPager'), toolbar.dataset.pagination);
    applyColumnWidths(toolbar, JSON.parse(toolbar.dataset.columnWidths || '{}'));
    observeTableFill(toolbar);
    setColumnWidthLocked(toolbar, toolbar.dataset.columnWidthLocked === 'true', false);
    initColumnResizing(toolbar);
    updateFrozenOffsets();
    initCellTooltips();
    initHeaderSorting();
  }

  function initPageHScroll() {
    const wrap = document.querySelector('.table-wrap');
    const bar = document.getElementById('pageHScroll');
    if (!wrap || !bar) return;
    const inner = bar.querySelector('.page-hscroll-inner');
    function sync() {
      inner.style.width = `${wrap.scrollWidth}px`;
      bar.scrollLeft = wrap.scrollLeft;
    }
    wrap.addEventListener('scroll', () => { bar.scrollLeft = wrap.scrollLeft; });
    bar.addEventListener('scroll', () => { wrap.scrollLeft = bar.scrollLeft; });
    window.addEventListener('resize', sync);
    window.syncPageHScroll = sync;
    sync();
  }

  /* ---------- 多 Tab 外壳（仅父窗口） ---------- */
  const isEmbed = document.documentElement.dataset.embed === '1';
  const tabFrames = document.getElementById('tabFrames');
  const tabsBar = document.getElementById('tabsBar');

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
    const STORAGE_KEY = 'ppsms-tabs:' + userKey;
    const ACTIVE_KEY = 'ppsms-tabs-active:' + userKey;
    const OWNER_KEY = 'ppsms-tabs-owner';
    // 游客模式仅允许数据看板；其他页面不恢复为 tab，避免跳登录把父窗踢走
    const GUEST_ALLOWED = ['/dashboard/'];
    let tabs = [];
    let activeUrl = '';

    try {
      // 若当前存储属于其他账号（或上次会话标识不一致），清空所有 tab
      const owner = localStorage.getItem(OWNER_KEY);
      if (owner && owner !== userKey) {
        ['ppsms-tabs', 'ppsms-tabs-active'].forEach((key) => localStorage.removeItem(key));
        Object.keys(localStorage).filter((key) => key.startsWith('ppsms-tabs:') || key.startsWith('ppsms-tabs-active:'))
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

    function persist() {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(tabs));
        localStorage.setItem(ACTIVE_KEY, activeUrl);
      } catch (e) { /* ignore */ }
    }

    function metaFor(url) {
      const plain = url.split('?')[0];
      if (NAV_MAP[url]) return NAV_MAP[url];
      if (NAV_MAP[plain]) return NAV_MAP[plain];
      return {label: plain.split('/').filter(Boolean).pop() || '首页', icon: 'file'};
    }

    function frameFor(url) {
      return tabFrames.querySelector('iframe[data-tab-url="' + CSS.escape(url) + '"]');
    }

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
            if (window.PPSMS_syncTheme) {
              try { frame.contentWindow.PPSMS_syncTheme && frame.contentWindow.PPSMS_syncTheme(document.documentElement.dataset.theme); } catch (e) { /* ignore */ }
            }
          } catch (e) { /* ignore */ }
        });
        tabFrames.appendChild(frame);
      }
      return frame;
    }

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
    window.PPSMS_openTab = openTab;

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
    window.PPSMS_closeTab = closeTab;

    // 关闭除数据看板外的所有 tab
    window.PPSMS_closeAllTabs = function () {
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

    window.PPSMS_reloadTab = function () {
      const frame = frameFor(activeUrl);
      if (frame) frame.contentWindow.location.reload();
    };

    window.PPSMS_setTabMeta = function (url, title) {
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
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
      if (window.parent.PPSMS_openTab) {
        event.preventDefault();
        window.parent.PPSMS_openTab(href);
      }
    });
    try {
      const titleSource = document.getElementById('pageTitleSource');
      if (titleSource && window.parent.PPSMS_setTabMeta) {
        window.parent.PPSMS_setTabMeta(location.pathname + location.search, titleSource.textContent.trim());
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
    const render = () => {
      const hostNow = new Date(Date.now() + offsetMs);
      if (formatter) {
        clockEl.textContent = formatter.format(hostNow).replace(/\//g, '-');
      } else {
        const p = (n) => String(n).padStart(2, '0');
        clockEl.textContent = hostNow.getFullYear() + '-' + p(hostNow.getMonth() + 1) + '-' + p(hostNow.getDate())
          + ' ' + p(hostNow.getHours()) + ':' + p(hostNow.getMinutes()) + ':' + p(hostNow.getSeconds());
      }
    };
    const sync = async () => {
      try {
        const response = await fetch('/api/system/time/', {headers: {'Accept': 'application/json'}});
        if (!response.ok) return;
        const data = await response.json();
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

  document.getElementById('listToolbar') && initListToolbar();
  initPageHScroll();
})();
