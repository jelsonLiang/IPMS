/*
 * 管理顶栏智能助手快捷入口：按可用宽度在可见区与“更多”菜单之间分配链接，并支持跨 iframe 同步助手排序。
 */

  /**
   * 在当前窗口与父窗口中同步助手快捷入口的排序，便于多 Tab 外壳保持一致。
   * @param {number[]} ids - 按目标顺序排列的助手 ID 列表。
   * @returns {void} 无返回值。
   */
  export function syncAssistantShortcutOrderAcrossFrames(ids) {
    window.syncAssistantShortcutOrder?.(ids);
    window.parent?.postMessage({type: 'ipms-assistant-order', ids}, window.location.origin);
  }
  /**
   * 初始化顶栏助手快捷入口，绑定展开菜单、外部点击关闭、跨窗口排序消息和窗口尺寸变化事件。
   * @returns {void} 无返回值。
   */
  export function initAssistantShortcuts() {
    const wrap = document.getElementById('assistantShortcuts');
    if (!wrap) return;
    const visible = document.getElementById('assistantShortcutVisible');
    const more = wrap.querySelector('.assistant-shortcut-more');
    const toggle = wrap.querySelector('.assistant-shortcut-more-button');
    const menu = document.getElementById('assistantShortcutMenu');
    if (!visible || !more || !toggle || !menu) return;
    const links = Array.from(visible.querySelectorAll('.assistant-shortcut-link'));
    if (!links.length) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;

    /**
     * 根据顶栏可用宽度重新分配可见与折叠的助手入口，并更新“更多助手”按钮文案。
     * @returns {void} 无返回值。
     */
    const normalize = () => {
      const ordered = [
        ...visible.querySelectorAll('.assistant-shortcut-link'),
        ...menu.querySelectorAll('.assistant-shortcut-link'),
      ];
      ordered.forEach((link) => visible.appendChild(link));
      more.hidden = true;
      menu.hidden = true;
      toggle.setAttribute('aria-expanded', 'false');

      const topbar = wrap.closest('.topbar');
      const breadcrumb = wrap.closest('.breadcrumb');
      const topActions = topbar?.querySelector('.top-actions');
      const otherBreadcrumbWidth = Array.from(breadcrumb?.children || []).reduce((total, element) => (
        element === wrap ? total : total + element.getBoundingClientRect().width + 8
      ), 0);
      const available = Math.max(
        160,
        (topbar?.clientWidth || window.innerWidth) - 48 - otherBreadcrumbWidth
          - (topActions?.getBoundingClientRect().width || 0) - 40 - 16,
      );
      wrap.style.maxWidth = `${available}px`;

      const widths = ordered.map((link) => Math.ceil(link.getBoundingClientRect().width) || 120);
      more.hidden = false;
      const moreWidth = more.getBoundingClientRect().width || 100;
      const gap = 8;
      let used = 0;
      let visibleCount = 0;
      widths.forEach((width, index) => {
        const next = used + (index ? gap : 0) + width;
        const hasMore = index < widths.length - 1;
        if (next + (hasMore ? gap + moreWidth : 0) > available && visibleCount) return;
        used = next;
        visibleCount += 1;
      });
      ordered.slice(visibleCount).forEach((link) => menu.appendChild(link));
      more.hidden = visibleCount >= ordered.length;
      if (visible.scrollWidth > visible.clientWidth + 1) {
        more.hidden = false;
        while (visible.children.length > 1 && visible.scrollWidth > visible.clientWidth + 1) {
          menu.insertBefore(visible.lastElementChild, menu.firstChild);
          visibleCount -= 1;
        }
      }
      toggle.textContent = `更多助手（${ordered.length - visibleCount}）`;
    };
    window.syncAssistantShortcutOrder = (ids) => {
      if (!Array.isArray(ids)) return;
      const remaining = new Map();
      wrap.querySelectorAll('.assistant-shortcut-link').forEach((link) => {
        remaining.set(Number(link.dataset.shortcutId), link);
      });
      const fragment = document.createDocumentFragment();
      ids.forEach((id) => {
        const link = remaining.get(Number(id));
        if (!link) return;
        fragment.appendChild(link);
        remaining.delete(Number(id));
      });
      remaining.forEach((link) => fragment.appendChild(link));
      visible.appendChild(fragment);
      normalize();
    };

    toggle.addEventListener('click', (event) => {
      event.stopPropagation();
      menu.hidden = !menu.hidden;
      toggle.setAttribute('aria-expanded', String(!menu.hidden));
    });
    document.addEventListener('click', (event) => {
      if (wrap.contains(event.target)) return;
      menu.hidden = true;
      toggle.setAttribute('aria-expanded', 'false');
    });
    window.addEventListener('message', (event) => {
      if (event.origin !== window.location.origin) return;
      if (event.data?.type !== 'ipms-assistant-order' || !Array.isArray(event.data.ids)) return;
      window.syncAssistantShortcutOrder(event.data.ids);
    });
    normalize();
    let resizeTimer = null;
    window.addEventListener('resize', () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(normalize, 120);
    });
  }
  /**
   * 页面加载时读取助手管理配置中的排序，并广播到当前窗口与父窗口。
   * @returns {void} 无返回值。
   */
  export function syncAssistantOrderOnLoad() {
    const configElement = document.getElementById('assistantManagementConfig');
    if (!configElement) return;
    try {
      const config = JSON.parse(configElement.textContent || '{}');
      if (Array.isArray(config.ordered_ids)) {
        syncAssistantShortcutOrderAcrossFrames(config.ordered_ids);
      }
    } catch (error) {
      return;
    }
  }
