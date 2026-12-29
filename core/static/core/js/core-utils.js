/*
 * 封装前端通用工具，包括 toast 提示、登录超时跳转、带 CSRF 的 JSON 请求、选项数据加载、下拉选项生成和 HTML 转义。
 */

  const csrf = document.cookie.split('; ').find((row) => row.startsWith('csrftoken='))?.split('=')[1] || '';
  const TOAST_DURATION = 3000;
  /**
   * 在页面 toast 容器中显示提示信息；若表单弹窗打开则优先使用弹窗内的提示容器，并在悬停时暂停自动消失。
   * @param {string} message - 要显示的提示文本。
   * @param {string} kind - 提示类型，如 success 或 error。
   * @returns {void} 无返回值。
   */
  export function toast(message, kind = 'success') {
    const dialog = document.getElementById('formDialog');
    const modalStack = dialog && dialog.open ? document.getElementById('modalToastStack') : null;
    const stack = modalStack || document.getElementById('toastStack');
    if (!stack) return;
    const item = document.createElement('div');
    item.className = 'toast ' + kind;
    item.textContent = message;
    stack.appendChild(item);
    let remaining = TOAST_DURATION;
    let startedAt = 0;
    let timer = null;
    /**
     * 按当前剩余时长安排 toast 的自动移除计时器，并记录开始时间供暂停时扣减。
     * @returns {void} 无返回值。
     */
    function schedule() {
      startedAt = Date.now();
      timer = setTimeout(() => item.remove(), remaining);
    }
    /**
     * 暂停 toast 的自动移除倒计时，并按已持续时间更新剩余展示时间。
     * @returns {void} 无返回值。
     */
    function pause() {
      if (!timer) return;
      clearTimeout(timer);
      timer = null;
      remaining = Math.max(0, remaining - (Date.now() - startedAt));
    }
    /**
     * 在 toast 仍有剩余展示时间且计时器未运行时恢复自动移除倒计时。
     * @returns {void} 无返回值。
     */
    function resume() {
      if (timer || remaining <= 0) return;
      schedule();
    }
    item.addEventListener('mouseenter', pause);
    item.addEventListener('mouseleave', resume);
    schedule();
  }

  /**
   * 判断响应是否为空闲登录超时，若是则显示错误提示并在短暂延迟后跳转到带 next 参数的登录页。
   * @param {Response} response - fetch 返回的响应对象。
   * @param {Object} data - 响应解析后的 JSON 数据。
   * @returns {boolean} 是否已按登录超时处理。
   */
  export function handleSessionExpired(response, data) {
    if (response.status !== 401 || !data || data.code !== 'idle_timeout') return false;
    toast(data.detail || '登录已超时，请重新登录', 'error');
    setTimeout(() => {
      window.location.href = '/login/?next=' + encodeURIComponent(window.location.pathname + window.location.search);
    }, 800);
    return true;
  }

  /**
   * 使用 POST 提交 JSON 数据，自动附带 CSRF 头，可选启用 keepalive，并统一处理登录超时和请求失败。
   * @param {string} url - 请求地址。
   * @param {Object} payload - 要序列化为 JSON 的请求负载。
   * @param {Object} options - 可选请求配置，目前支持 keepalive。
   * @returns {Promise<Object>} 解析后的响应 JSON 数据。
   */
  export async function postJson(url, payload, options = {}) {
    const response = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
      body: JSON.stringify(payload),
      ...(options.keepalive ? {keepalive: true} : {}),
    });
    const data = await response.json();
    if (handleSessionExpired(response, data)) throw new Error(data.detail || '登录已超时');
    if (!response.ok) throw new Error(data.detail || '提交失败');
    return data;
  }

  /**
   * 使用 POST 提交 FormData（含文件），自动附带 CSRF 头并统一处理登录超时与请求失败。
   * @param {string} url - 请求地址。
   * @param {FormData} formData - 表单数据。
   * @returns {Promise<Object>} 解析后的响应 JSON 数据。
   */
  export async function postFormData(url, formData) {
    const response = await fetch(url, {
      method: 'POST',
      headers: {'X-CSRFToken': csrf},
      body: formData,
    });
    const data = await response.json();
    if (handleSessionExpired(response, data)) throw new Error(data.detail || '登录已超时');
    if (!response.ok) throw new Error(data.detail || '提交失败');
    return data;
  }

  /**
   * 按指定类型请求选项接口，处理登录超时或请求错误后返回选项结果数组。
   * @param {string} kind - 选项类型标识。
   * @returns {Promise<Array<Object>>} 选项结果数组。
   */
  export async function option(kind) {
    const response = await fetch(`/api/options/?kind=${encodeURIComponent(kind)}`);
    const data = await response.json();
    if (handleSessionExpired(response, data)) throw new Error(data.detail || '登录已超时');
    if (!response.ok) throw new Error(data.detail || '选项加载失败');
    return data.results;
  }

  /**
   * 根据数据项、显示字段和值字段生成可拼接进下拉框的 option HTML 字符串。
   * @param {Array<Object>} items - 用于生成选项的数据项数组。
   * @param {string} labelKey - 作为显示文本的字段名。
   * @param {string} valueKey - 作为选项值的字段名。
   * @returns {string} option 元素组成的 HTML 字符串。
   */
  export function selectOptions(items, labelKey, valueKey) {
    return items.map((item) => `<option value="${item[valueKey]}">${item[labelKey]}</option>`).join('');
  }

  /**
   * 使用 GET 请求获取 JSON 数据，自动附带 CSRF 头，并统一处理登录超时和加载失败。
   * @param {string} url - 请求地址。
   * @returns {Promise<Object>} 解析后的响应 JSON 数据。
   */
  export async function getJson(url) {
    const response = await fetch(url, {headers: {'X-CSRFToken': csrf}});
    const data = await response.json();
    if (handleSessionExpired(response, data)) throw new Error(data.detail || '登录已超时');
    if (!response.ok) throw new Error(data.detail || '加载失败');
    return data;
  }

  /**
   * 将原始值转换为字符串并转义 HTML 特殊字符，避免文本被当作标记解析。
   * @param {*} value - 需要转义并作为文本输出的值。
   * @returns {string} 转义后的 HTML 安全文本。
   */
  export function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[char]);
  }

  let cellTooltip = null;
  let tooltipShowTimer = null;
  let tooltipHideTimer = null;
  let activeCell = null;
  /**
   * 读取单元格用于展示与复制的纯文本内容。
   * @param {HTMLTableCellElement} cell - 目标单元格。
   * @returns {string} 去除首尾空白后的文本内容。
   */
  function cellText(cell) {
    return (cell.innerText || cell.textContent || '').trim();
  }
  /**
   * 隐藏单元格内容气泡并清除当前关联单元格。
   * @returns {void} 无返回值。
   */
  function hideCellTooltip() {
    if (!cellTooltip) return;
    cellTooltip.hidden = true;
    activeCell = null;
  }
  /**
   * 在单元格下方定位并显示完整内容气泡。
   * @param {HTMLTableCellElement} cell - 目标单元格。
   * @returns {void} 无返回值。
   */
  function showCellTooltip(cell) {
    const text = cellText(cell);
    if (!text) return;
    cellTooltip.textContent = text;
    cellTooltip.hidden = false;
    const rect = cell.getBoundingClientRect();
    const viewportWidth = document.documentElement.clientWidth;
    const viewportHeight = document.documentElement.clientHeight;
    const width = Math.min(320, viewportWidth - 16);
    const tooltipHeight = cellTooltip.offsetHeight || 120;
    // 气泡有 8px 透明上边框作为命中缓冲，可见上沿比 top 低 8px
    const below = rect.bottom - 8;
    // 下方空间不足时翻到单元格上方，两处都与单元格 0px 贴合
    const top = viewportHeight - below >= tooltipHeight + 8
      ? below
      : Math.max(8, rect.top - tooltipHeight);
    cellTooltip.style.left = `${Math.max(8, Math.min(rect.left, viewportWidth - width - 8))}px`;
    cellTooltip.style.top = `${top}px`;
    activeCell = cell;
  }
  /**
   * 将文本写入剪贴板，优先使用 Clipboard API，失败时回退到临时 textarea。
   * @param {string} text - 待复制的文本。
   * @returns {Promise<boolean>} 是否复制成功。
   */
  async function copyText(text) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (error) { /* 回退到传统复制方式 */ }
    try {
      const area = document.createElement('textarea');
      area.value = text;
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand('copy');
      area.remove();
      return ok;
    } catch (error) {
      return false;
    }
  }
  /**
   * 初始化所有数据表格单元格的悬浮气泡与右键复制交互，只需执行一次。
   * @returns {void} 无返回值。
   */
  export function initCellInteractions() {
    if (cellTooltip) return;
    cellTooltip = document.createElement('div');
    cellTooltip.id = 'cellTooltip';
    cellTooltip.hidden = true;
    document.body.appendChild(cellTooltip);
    cellTooltip.addEventListener('mouseenter', () => clearTimeout(tooltipHideTimer));
    cellTooltip.addEventListener('mouseleave', hideCellTooltip);
    const cellSelector = '.table-wrap td, .assistant-table-wrap td';
    document.addEventListener('mouseover', (event) => {
      const cell = event.target.closest?.(cellSelector);
      if (!cell || cell === activeCell) return;
      clearTimeout(tooltipShowTimer);
      clearTimeout(tooltipHideTimer);
      hideCellTooltip();
      const target = cell;
      tooltipShowTimer = setTimeout(() => {
        if (target.scrollWidth <= target.clientWidth + 1) return;
        showCellTooltip(target);
      }, 1000);
    });
    document.addEventListener('mouseout', (event) => {
      const cell = event.target.closest?.(cellSelector);
      if (!cell || cell.contains(event.relatedTarget) || cellTooltip.contains(event.relatedTarget)) return;
      clearTimeout(tooltipShowTimer);
      tooltipHideTimer = setTimeout(hideCellTooltip, 300);
    });
    window.addEventListener('wheel', (event) => {
      if (cellTooltip.hidden || event.target.closest?.('#cellTooltip')) return;
      clearTimeout(tooltipShowTimer);
      clearTimeout(tooltipHideTimer);
      hideCellTooltip();
    }, {passive: true});
    document.addEventListener('contextmenu', (event) => {
      const cell = event.target.closest?.(cellSelector);
      if (!cell) return;
      event.preventDefault();
      const text = cellText(cell);
      if (!text) return;
      copyText(text).then((ok) => {
        if (ok) toast('内容已复制');
        else toast('复制失败，请手动选择', 'error');
      });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initCellInteractions);
  else initCellInteractions();
