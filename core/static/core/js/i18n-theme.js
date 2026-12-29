/*
 * 维护界面多语言文案与主题状态，提供语言读取、文案查找和 data-i18n 文本批量应用能力。
 * 负责主题切换、本地持久化，并通过 storage 事件与父窗口和 iframe 同步主题。
 */

  const savedTheme = localStorage.getItem('ipms-theme');
  if (savedTheme) document.documentElement.dataset.theme = savedTheme;
  const UI_TEXTS = {
    'zh-hans': {
      'account.center': '账户中心', 'account.profile': '用户信息', 'account.password': '密码修改',
      'account.settings': '用户设置', 'account.language': '语言', 'account.about': '关于', 'account.help': '帮助',
      'account.defaultLlm': '默认大模型', 'account.defaultLlm.label': 'AI 对话默认调用',
      'account.defaultLlm.none': '不设置（使用系统默认）',
      'account.defaultLlm.tip': '设置后，主对话面板将优先调用该大模型；未设置或该模型不可用时，将使用系统默认助手。独立的 SQLBot 问数功能不受影响。',
      'account.defaultLlm.saved': '默认大模型已更新',
      'account.logout': '退出登录', 'account.login': '返回登录',
      'account.field.username': '登录账号', 'account.field.name': '姓名', 'account.field.role': '角色',
      'account.field.email': '邮箱', 'account.field.status': '账号状态', 'account.field.language': '界面语言',
      'account.field.joined': '创建时间', 'account.field.lastLogin': '最后登录',
      'account.password.current': '当前密码', 'account.password.new': '新密码',
      'account.password.confirm': '确认新密码', 'account.password.submit': '保存新密码',
      'account.password.tip': '密码需满足平台安全策略：长度不少于 8 位，避免与用户名过于相似或连续使用弱口令。修改成功后当前登录状态会保持。',
      'about.product': '平台名称', 'about.version': '当前版本', 'about.modules': '功能模块',
      'about.arch': '技术架构', 'about.deploy': '部署说明', 'about.audit': '操作日志与权限',
      'about.auditText': '平台统一鉴权，按角色控制菜单与操作按钮；业务操作与系统事件全量写入操作日志。',
      'help.nav': '导航与页面', 'help.navText': '左侧为一级导航，顶部显示当前位置、刷新、智能助手与账户入口。页面标签可通过顶部标签区识别当前业务页。',
      'help.list': '列表操作', 'help.listSearch': '使用搜索框进行关键字检索，使用筛选菜单按条件缩小范围。',
      'help.listColumns': '列设置可以控制字段显示；拖拽表头边缘可调整列宽；点击字段名可升序或降序排序。',
      'help.listPage': '分页支持每页 15、30、50 条，排序与筛选条件会随页面切换保留。',
      'help.account': '账户与语言', 'help.accountText': '点击右上角头像可进入用户设置（查看资料、修改密码、切换界面语言），或打开关于与帮助页面。语言偏好会保存到当前账号。',
      'help.theme': '主题与滚动', 'help.themeText': '顶部圆形图标可切换深浅主题。页面底部横向滚动条可滚动宽表格，无需先拖到表格底部。',
      'help.security': '安全建议', 'help.securityText': '请定期修改密码；密码修改不会影响当前登录状态。关键操作会写入操作日志，请勿共享账号。',
      'common.cancel': '取消', 'common.save': '保存', 'language.title': '语言设置', 'language.label': '界面语言',
      'language.saved': '界面语言已更新', 'password.mismatch': '两次输入的新密码不一致', 'password.saved': '密码修改成功',
    },
    en: {
      'account.center': 'Account Center', 'account.profile': 'Profile', 'account.password': 'Change Password',
      'account.settings': 'User Settings', 'account.language': 'Language', 'account.about': 'About', 'account.help': 'Help',
      'account.defaultLlm': 'Default LLM', 'account.defaultLlm.label': 'Default model for AI chat',
      'account.defaultLlm.none': 'Not set (use system default)',
      'account.defaultLlm.tip': 'Once set, the main chat panel will call this model first; if unset or unavailable, the system default assistant is used. Standalone SQLBot query features are unaffected.',
      'account.defaultLlm.saved': 'Default LLM updated',
      'account.logout': 'Sign Out', 'account.login': 'Back to Login',
      'account.field.username': 'Username', 'account.field.name': 'Full Name', 'account.field.role': 'Role',
      'account.field.email': 'Email', 'account.field.status': 'Account Status', 'account.field.language': 'Interface Language',
      'account.field.joined': 'Created At', 'account.field.lastLogin': 'Last Login',
      'account.password.current': 'Current Password', 'account.password.new': 'New Password',
      'account.password.confirm': 'Confirm New Password', 'account.password.submit': 'Save Password',
      'account.password.tip': 'Passwords must meet the platform policy: at least 8 characters, not too similar to the username, and not a common weak password. Your current session stays active.',
      'about.product': 'Product', 'about.version': 'Version', 'about.modules': 'Modules',
      'about.arch': 'Architecture', 'about.deploy': 'Deployment', 'about.audit': 'Operation Logs & Permissions',
      'about.auditText': 'Authentication is centralized and menu/action access is role-based. Business operations and system events are fully logged.',
      'help.nav': 'Navigation', 'help.navText': 'The left sidebar is the primary navigation. The top bar shows the current location, refresh, assistant and account entry.',
      'help.list': 'List Operations', 'help.listSearch': 'Use the search box for keyword queries and the filter menu to narrow results.',
      'help.listColumns': 'Column settings control field visibility. Drag a header edge to resize; click a field name to sort ascending or descending.',
      'help.listPage': 'Pagination supports 15, 30 and 50 rows per page. Sorting and filters are preserved while paging.',
      'help.account': 'Account & Language', 'help.accountText': 'Click the avatar to open User Settings (view profile, change password, switch interface language), or open About and Help. Language preference is saved to your account.',
      'help.theme': 'Theme & Scrolling', 'help.themeText': 'The top circular icon toggles light and dark themes. The page-level horizontal scrollbar moves wide tables without scrolling to the bottom first.',
      'help.security': 'Security Tips', 'help.securityText': 'Change your password regularly. Password changes keep you signed in. Key operations are recorded in operation logs; do not share accounts.',
      'common.cancel': 'Cancel', 'common.save': 'Save', 'language.title': 'Language Settings', 'language.label': 'Interface Language',
      'language.saved': 'Interface language updated', 'password.mismatch': 'The new passwords do not match', 'password.saved': 'Password changed successfully',
    },
  };

  /**
   * 从根元素的 language 数据集读取当前界面语言，未设置时回退为简体中文。
   * @returns {string} 当前界面语言标识。
   */
  export function uiLanguage() {
    return document.documentElement.dataset.language || 'zh-hans';
  }

  /**
   * 按文案键从当前语言字典中查找界面文本，缺失时依次回退到简体中文和键名本身。
   * @param {string} key - 多语言文案键。
   * @returns {string} 匹配的界面文本。
   */
  export function uiText(key) {
    const dictionary = UI_TEXTS[uiLanguage()] || UI_TEXTS['zh-hans'];
    return dictionary[key] || UI_TEXTS['zh-hans'][key] || key;
  }

  /**
   * 遍历所有带 data-i18n 属性的元素，并根据对应文案键更新其文本内容。
   * @returns {void} 无返回值。
   */
  export function applyUiLanguage() {
    document.querySelectorAll('[data-i18n]').forEach((element) => {
      const value = uiText(element.dataset.i18n);
      if (value) element.textContent = value;
    });
  }
  applyUiLanguage();
  /**
   * 切换根元素上的主题标识；需要持久化时写入本地存储，并同步父窗口和子 iframe 的主题。
   * @param {string} next - 要应用的主题名称。
   * @param {boolean} persist - 是否持久化并同步主题。
   * @returns {void} 无返回值。
   */
  export function applyTheme(next, persist) {
    document.documentElement.dataset.theme = next;
    if (persist) {
      try { localStorage.setItem('ipms-theme', next); } catch (e) { /* ignore */ }
      try {
        if (window.parent && window.parent !== window && window.parent.IPMS_syncTheme) window.parent.IPMS_syncTheme(next);
        Array.from(window.frames || []).forEach((frame) => {
          try { if (frame.IPMS_syncTheme) frame.IPMS_syncTheme(next); } catch (e) { /* cross-origin */ }
        });
      } catch (e) { /* ignore */ }
    }
  }
  window.IPMS_syncTheme = (next) => applyTheme(next, false);
  window.addEventListener('storage', (event) => {
    if (event.key === 'ipms-theme' && event.newValue) applyTheme(event.newValue, false);
  });
