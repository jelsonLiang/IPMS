  const savedTheme = localStorage.getItem('ipms-theme');
  if (savedTheme) document.documentElement.dataset.theme = savedTheme;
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
      'about.arch': '技术架构', 'about.deploy': '部署说明', 'about.audit': '操作日志与权限',
      'about.auditText': '平台统一鉴权，按角色控制菜单与操作按钮；业务操作与系统事件全量写入操作日志。',
      'help.nav': '导航与页面', 'help.navText': '左侧为一级导航，顶部显示当前位置、刷新、智能助手与账户入口。页面标签可通过顶部标签区识别当前业务页。',
      'help.list': '列表操作', 'help.listSearch': '使用搜索框进行关键字检索，使用筛选菜单按条件缩小范围。',
      'help.listColumns': '列设置可以控制字段显示；拖拽表头边缘可调整列宽；点击字段名可升序或降序排序。',
      'help.listPage': '分页支持每页 15、30、50 条，排序与筛选条件会随页面切换保留。',
      'help.account': '账户与语言', 'help.accountText': '点击右上角头像可查看用户信息、修改密码、切换界面语言，或打开关于与帮助页面。语言偏好会保存到当前账号。',
      'help.theme': '主题与滚动', 'help.themeText': '顶部圆形图标可切换深浅主题。页面底部横向滚动条可滚动宽表格，无需先拖到表格底部。',
      'help.security': '安全建议', 'help.securityText': '请定期修改密码；密码修改不会影响当前登录状态。关键操作会写入操作日志，请勿共享账号。',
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
      'about.arch': 'Architecture', 'about.deploy': 'Deployment', 'about.audit': 'Operation Logs & Permissions',
      'about.auditText': 'Authentication is centralized and menu/action access is role-based. Business operations and system events are fully logged.',
      'help.nav': 'Navigation', 'help.navText': 'The left sidebar is the primary navigation. The top bar shows the current location, refresh, assistant and account entry.',
      'help.list': 'List Operations', 'help.listSearch': 'Use the search box for keyword queries and the filter menu to narrow results.',
      'help.listColumns': 'Column settings control field visibility. Drag a header edge to resize; click a field name to sort ascending or descending.',
      'help.listPage': 'Pagination supports 15, 30 and 50 rows per page. Sorting and filters are preserved while paging.',
      'help.account': 'Account & Language', 'help.accountText': 'Click the avatar to view your profile, change the password, switch the interface language, or open About and Help. Language preference is saved to your account.',
      'help.theme': 'Theme & Scrolling', 'help.themeText': 'The top circular icon toggles light and dark themes. The page-level horizontal scrollbar moves wide tables without scrolling to the bottom first.',
      'help.security': 'Security Tips', 'help.securityText': 'Change your password regularly. Password changes keep you signed in. Key operations are recorded in operation logs; do not share accounts.',
      'common.cancel': 'Cancel', 'language.title': 'Language Settings', 'language.label': 'Interface Language',
      'language.saved': 'Interface language updated', 'password.mismatch': 'The new passwords do not match', 'password.saved': 'Password changed successfully',
    },
  };

  export function uiLanguage() {
    return document.documentElement.dataset.language || 'zh-hans';
  }

  export function uiText(key) {
    const dictionary = UI_TEXTS[uiLanguage()] || UI_TEXTS['zh-hans'];
    return dictionary[key] || UI_TEXTS['zh-hans'][key] || key;
  }

  export function applyUiLanguage() {
    document.querySelectorAll('[data-i18n]').forEach((element) => {
      const value = uiText(element.dataset.i18n);
      if (value) element.textContent = value;
    });
  }
  applyUiLanguage();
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
