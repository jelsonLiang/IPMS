/*
 * 列表页表格与工具栏模块，负责列宽测量、按比例分配、拖拽调宽及列设置持久化。
 * 同时实现分页、筛选、排序、冻结列偏移、单元格提示和横向滚动与粘性工具栏同步。
 */

import {toast, postJson, escapeHtml, getJson} from './core-utils.js';

  let suppressHeaderSortUntil = 0;

  const STICKY_LOCK_KEY = 'ipms:list-sticky-lock';
  const STICKY_STATE_KEY = 'ipms:list-sticky-state';
  let stickySession = null;
  let fragmentAbort = null;
  let fragmentSeq = 0;

  /**
   * 读取当前粘性锁定会话，格式 {page, expected}，与当前列表路径不符时视为无效。
   * @returns {Object|null} 有效锁定会话或 null。
   */
  function readStickySession() {
    if (stickySession) return stickySession;
    let lock = null;
    try { lock = JSON.parse(sessionStorage.getItem(STICKY_LOCK_KEY) || 'null'); } catch (error) { lock = null; }
    if (!lock || lock.page !== location.pathname) return null;
    stickySession = lock;
    return stickySession;
  }

  /**
   * 写入粘性锁定会话。
   * @param {boolean} expected - 是否为预期重载。
   * @param {number} scrollY - 记录时的滚动位置。
   * @returns {void} 无返回值。
   */
  function writeStickySession(expected, scrollY) {
    stickySession = {page: location.pathname, expected: !!expected, scrollY: Math.max(0, scrollY || 0)};
    try { sessionStorage.setItem(STICKY_LOCK_KEY, JSON.stringify(stickySession)); } catch (error) { /* 忽略存储受限 */ }
  }

  /**
   * 清除粘性锁定会话。
   * @returns {void} 无返回值。
   */
  function clearStickySession() {
    stickySession = null;
    try { sessionStorage.removeItem(STICKY_LOCK_KEY); } catch (error) { /* 忽略存储受限 */ }
    try { sessionStorage.removeItem(STICKY_STATE_KEY); } catch (error) { /* 忽略存储受限 */ }
  }

  /**
   * 标记本次整页重载为预期重载，供新页面恢复粘性锁定与滚动位置。
   * @returns {void} 无返回值。
   */
  window.markListStickyReload = function () {
    writeStickySession(true, window.scrollY || document.scrollingElement?.scrollTop || 0);
  };
  /**
   * 计算表头列的最小宽度，选择列与冻结列使用固定值，其余列按文本和排序标记测量。
   * @param {HTMLElement} cell - 表头单元格元素。
   * @returns {number} 该列允许的最小像素宽度。
   */
  function getHeaderMinWidth(cell) {
    if (cell.dataset.columnKey === '__select') return 40;
    if (cell.dataset.columnKey === '__action') return 96;
    if (cell.classList.contains('frozen-status')) return 90;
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
  /**
   * 按原始宽度比例把总宽度分配到各列，并保证每列不低于各自最小宽度。
   * @param {Object[]} items - 包含 min 与 orig 的列宽描述数组。
   * @param {number} total - 待分配的总宽度。
   * @returns {number[]} 各列分配后的宽度数组。
   */
  function allocateProportional(items, total) {
    const n = items.length;
    if (!n) return [];
    const minSum = items.reduce((sum, item) => sum + item.min, 0);
    if (total < minSum) total = minSum;
    const result = new Array(n).fill(0);
    let active = items.map((_, index) => index);
    let remaining = total;
    // 按原始宽度比例分配；低于最小宽度的列固定为最小值，剩余宽度进入下一轮迭代。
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
            // 最后一列吸收四舍五入误差，保证分配总和精确等于 total。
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

  /**
   * 判断表头列是否为固定宽度列（选择列、操作列、状态列），该类列不参与两列零和调整。
   * @param {HTMLElement} cell - 表头单元格元素。
   * @returns {boolean} 固定宽度列返回 true。
   */
  function isFixedWidthColumn(cell) {
    if (!cell) return true;
    const key = cell.dataset.columnKey;
    return key === '__select' || key === '__action'
      || cell.classList.contains('frozen-status') || cell.classList.contains('frozen-action');
  }

  /**
   * 判断表头列当前是否可见（列设置通过 hidden 属性隐藏单元格与 col）。
   * @param {HTMLElement} cell - 表头单元格元素。
   * @returns {boolean} 可见返回 true。
   */
  function isColumnVisible(cell) {
    return !!cell && !cell.hidden;
  }

  /**
   * 按可见列计算某列的右邻配对列：跳过隐藏列，且要求右邻为可参与零和的两列之一。
   * @param {HTMLElement[]} headers - 表头单元格数组。
   * @param {number} index - 当前列索引。
   * @param {HTMLElement[]} [visibleCells] - 真实表格的表头数组，用于核对隐藏状态。
   * @returns {number} 可配对的右邻列索引，不存在时返回 -1。
   */
  function findPairNeighbor(headers, index, visibleCells) {
    for (let i = index + 1; i < headers.length; i += 1) {
      const sourceCell = visibleCells?.[i] || headers[i];
      if (!isColumnVisible(sourceCell)) continue;
      if (isFixedWidthColumn(sourceCell)) return -1;
      return i;
    }
    return -1;
  }

  /**
   * 渲染拖拽手柄：仅当某可见列与其右邻可见列都能参与两列零和时显示手柄。
   * 固定宽度列、末列、右邻为固定宽度列的列均不渲染手柄。
   * @param {HTMLElement} toolbar - 列表工具栏元素。
   * @returns {void} 无返回值。
   */
  function renderColumnResizers(toolbar) {
    const table = listTable();
    if (!table) return;
    const sourceHeaders = Array.from(table.querySelectorAll('thead th[data-column-key]'));
    const tables = [table, document.querySelector('.table-header-overlay table')].filter(Boolean);
    tables.forEach((tbl) => {
      const headers = Array.from(tbl.querySelectorAll('thead th[data-column-key]'));
      headers.forEach((cell, index) => {
        const handle = cell.querySelector('.column-resizer');
        if (!handle) return;
        const sourceCell = tbl === table ? cell : sourceHeaders[index];
        const neighborIndex = findPairNeighbor(headers, index, sourceHeaders);
        const eligible = isColumnVisible(sourceCell) && !isFixedWidthColumn(sourceCell) && neighborIndex >= 0;
        handle.style.display = eligible ? '' : 'none';
        handle.title = toolbar.dataset.columnWidthLocked === 'true' ? '列宽已锁定' : '拖动调整列宽';
      });
    });
  }

  /**
   * 将本列宽度的最终值写入真实表格与粘性浮层的表头、colgroup 及持久化映射。
   * @param {HTMLElement} toolbar - 列表工具栏元素。
   * @param {number} index - 列索引。
   * @param {number} width - 最终像素宽度。
   * @param {number} minWidth - 该列最小像素宽度。
   * @param {string} key - 列键。
   * @returns {void} 无返回值。
   */
  function writeColumnWidth(toolbar, index, width, minWidth, key) {
    [listTable(), document.querySelector('.table-header-overlay table')].filter(Boolean).forEach((tbl) => {
      const th = tbl.querySelectorAll('thead th[data-column-key]')[index];
      if (th) {
        th.style.width = `${width}px`;
        th.style.minWidth = `${minWidth}px`;
      }
      const col = tbl.querySelector('colgroup')?.children[index];
      if (col) col.style.width = `${width}px`;
      if (tbl === listTable() && key) toolbar._columnWidths[key] = width;
    });
  }

  /**
   * 为表头拖拽手柄绑定 Pointer Events，以两列零和方式调整列宽并保存列宽偏好。
   * 拖动某列手柄只影响该列与其右邻可见列，其余列不变，两列之和保持恒定。
   * 真实表头与粘性表头浮层都会绑定，保证滚动后仍可拖拽且两处列宽一致。
   * @param {HTMLElement} toolbar - 列表工具栏元素。
   * @param {HTMLTableElement} [table] - 需要绑定拖拽的表格，默认取当前列表表格。
   * @returns {void} 无返回值。
   */
  function initColumnResizing(toolbar, table) {
    const targetTable = table || listTable();
    if (!targetTable) return;
    renderColumnResizers(toolbar);
    targetTable.querySelectorAll('thead th[data-column-key]').forEach((cell) => {
      const handle = cell.querySelector('.column-resizer');
      if (!handle) return;
      handle.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        suppressHeaderSortUntil = Date.now() + 500;
      });
      handle.addEventListener('pointerdown', (event) => {
        if (event.button !== 0) return;
        if (toolbar.dataset.columnWidthLocked === 'true') return;
        const headerCells = Array.from(cell.parentElement.children);
        const index = headerCells.indexOf(cell);
        const sourceTable = listTable();
        const sourceHeaders = Array.from(sourceTable?.querySelectorAll('thead th[data-column-key]') || []);
        const sourceColgroup = sourceTable?.querySelector('colgroup');
        const neighborIndex = findPairNeighbor(headerCells, index, sourceHeaders);
        if (neighborIndex < 0) return;
        const sourceCell = sourceHeaders[index] || cell;
        const neighborSourceCell = sourceHeaders[neighborIndex] || headerCells[neighborIndex];
        if (!isColumnVisible(sourceCell) || isFixedWidthColumn(sourceCell)) return;
        event.preventDefault();
        event.stopPropagation();
        suppressHeaderSortUntil = Date.now() + 1000;
        const startX = event.clientX;
        const readWidth = (i, th) => Math.round((sourceColgroup?.children[i] && parseFloat(sourceColgroup.children[i].style.width)) || th.getBoundingClientRect().width);
        const startWidth = readWidth(index, sourceCell);
        const neighborStartWidth = readWidth(neighborIndex, neighborSourceCell);
        const minWidth = getHeaderMinWidth(sourceCell);
        const neighborMinWidth = getHeaderMinWidth(neighborSourceCell);
        const pairTotal = startWidth + neighborStartWidth;
        if (pairTotal < minWidth + neighborMinWidth) return;
        const key = sourceCell.dataset.columnKey;
        const neighborKey = neighborSourceCell.dataset.columnKey;
        let moved = false;
        /**
         * 处理列宽拖拽过程：两列零和调整，任一列触及最小宽度即停止。
         * @param {PointerEvent} moveEvent - 指针移动事件。
         * @returns {void} 无返回值。
         */
        function onMove(moveEvent) {
          if (!moved && Math.abs(moveEvent.clientX - startX) < 3) return;
          if (!moved) {
            moved = true;
            suppressHeaderSortUntil = Date.now() + 1000;
          }
          const requested = Math.round(startWidth + moveEvent.clientX - startX);
          // 本列可占范围：[minWidth, pairTotal - neighborMinWidth]，右邻吸收等量反向变化
          const finalWidth = Math.max(minWidth, Math.min(requested, pairTotal - neighborMinWidth));
          const neighborFinalWidth = pairTotal - finalWidth;
          writeColumnWidth(toolbar, index, finalWidth, minWidth, key);
          writeColumnWidth(toolbar, neighborIndex, neighborFinalWidth, neighborMinWidth, neighborKey);
          updateFrozenOffsets();
          window.dispatchEvent(new Event('ipms-column-resize'));
          window.syncPageHScroll?.();
        }
        /**
         * 结束列宽拖拽，移除监听并在发生拖拽时保存列宽设置。
         * @param {PointerEvent} upEvent - 指针抬起或取消事件。
         * @returns {void} 无返回值。
         */
        function onUp(upEvent) {
          document.removeEventListener('pointermove', onMove);
          document.removeEventListener('pointerup', onUp);
          document.removeEventListener('pointercancel', onUp);
          if (upEvent?.pointerId !== undefined) {
            try { handle.releasePointerCapture(upEvent.pointerId); } catch (error) { /* 忽略已释放的捕获 */ }
          }
          if (!moved) return;
          saveColumnPreference(toolbar, false);
          suppressHeaderSortUntil = Math.max(suppressHeaderSortUntil, Date.now() + 300);
        }
        try { handle.setPointerCapture(event.pointerId); } catch (error) { /* 忽略不支持捕获的环境 */ }
        document.addEventListener('pointermove', onMove);
        document.addEventListener('pointerup', onUp);
        document.addEventListener('pointercancel', onUp);
      });
    });
  }

  /**
   * 根据请求宽度与容器宽度构建 colgroup，固定冻结列并按比例铺满其余列。
   * @param {HTMLElement} toolbar - 列表工具栏元素。
   * @param {Object} widths - 各列键到请求宽度的映射，会被更新为计算后的宽度。
   * @returns {void} 无返回值。
   */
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
    // 多选列与操作列在所有列表页固定；状态列仅在产品/合同页固定
    const defaults = {'__select': 40, '__action': 96};
    let fixedWidths = {'__select': 40, '__action': 96};
    if (toolbar.dataset.pageKey === 'products') fixedWidths = {is_on_the_shelf: 90, __select: 40, __action: 96};
    if (toolbar.dataset.pageKey === 'contracts') fixedWidths = {is_active: 90, __select: 40, __action: 96};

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
  /**
   * 监听表格容器宽度变化，在标签激活、侧栏折叠或窗口缩放后按比例重新铺满列宽。
   * @param {HTMLElement} toolbar - 列表工具栏元素。
   * @returns {void} 无返回值。
   */
  function observeTableFill(toolbar) {
    if (typeof ResizeObserver === 'undefined') return;
    const wrap = document.querySelector('.table-wrap');
    const table = listTable();
    if (!wrap || !table) return;
    if (!observeTableFill.observer) {
      observeTableFill.observer = new ResizeObserver(() => {
        const currentToolbar = document.getElementById('listToolbar');
        const currentWrap = document.querySelector('.table-wrap');
        if (!currentToolbar || !currentWrap || !listTable()) return;
        const width = Math.round(currentWrap.getBoundingClientRect().width);
        if (!width || width === observeTableFill.lastWidth) return;
        observeTableFill.lastWidth = width;
        applyColumnWidths(currentToolbar, currentToolbar._columnWidths || {});
        updateFrozenOffsets();
        window.dispatchEvent(new Event('ipms-column-resize'));
        window.syncPageHScroll?.();
      });
    }
    observeTableFill.lastWidth = Math.round(wrap.getBoundingClientRect().width);
    observeTableFill.observer.disconnect();
    observeTableFill.observer.observe(wrap);
  }
  /**
   * 读取当前页面地址查询字符串并返回可操作的 URLSearchParams。
   * @returns {URLSearchParams} 当前查询参数对象。
   */
  function listParams() {
    return new URLSearchParams(location.search);
  }

  /**
   * 按给定值更新列表查询参数并保留 embed 参数，随后跳转到新地址。
   * @param {Object} values - 参数名到值的映射，空值表示删除对应参数。
   * @returns {void} 无返回值。
   */
  /**
   * 根据当前工具栏节点构造粘性状态控制器，供就地更新与滚动判定共用。
   * @returns {Object|null} 控制器或 null。
   */
  function stickyControl() {
    return window.__listStickyControl || null;
  }

  /**
   * 构造带 fragment 标记的目标 URL，并保留 embed 参数。
   * @param {Object} values - 查询参数更新映射。
   * @returns {string} 目标 URL。
   */
  function buildListUrl(values) {
    const params = listParams();
    Object.keys(values).forEach((key) => {
      const value = values[key];
      if (value === '' || value === null || value === undefined) params.delete(key);
      else params.set(key, String(value));
    });
    const embed = new URLSearchParams(location.search).get('embed');
    if (embed) params.set('embed', embed);
    params.delete('fragment');
    return location.pathname + '?' + params.toString();
  }

  /**
   * 请求列表片段并就地应用，失败时回退到整页跳转且保留粘性锁定。
   * @param {string} url - 不含 fragment 标记的目标地址。
   * @param {Object} options - 选项：trigger 触发元素、history 历史模式（push/replace/none）。
   * @returns {Promise<void>} 无返回值。
   */
  async function requestListFragment(url, options = {}) {
    const toolbar = document.getElementById('listToolbar');
    if (!toolbar) return;
    const trigger = options.trigger || document.activeElement;
    let triggerSelector = '';
    let caret = null;
    if (trigger?.dataset?.role === 'search' && typeof trigger.selectionStart === 'number') {
      caret = {start: trigger.selectionStart, end: trigger.selectionEnd ?? trigger.selectionStart};
    }
    if (trigger && toolbar.contains(trigger)) {
      if (trigger.dataset?.role) triggerSelector = `[data-role="${trigger.dataset.role}"]`;
      else if (trigger.id) triggerSelector = `#${trigger.id}`;
      else {
        const onclick = trigger.getAttribute('onclick');
        if (onclick) triggerSelector = `[onclick="${onclick.replace(/"/g, '\\"')}"]`;
      }
    }
    const token = ++fragmentSeq;
    if (fragmentAbort) fragmentAbort.abort();
    fragmentAbort = new AbortController();
    const controller = fragmentAbort;
    toolbar.classList.add('is-updating');
    try {
      const fragmentUrl = url + (url.includes('?') ? '&' : '?') + 'fragment=1';
      const data = await getJson(fragmentUrl, {
        headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'},
        signal: controller.signal,
      });
      if (token !== fragmentSeq) return;
      applyListFragment(data, {history: options.history || 'push', url});
      stickyControl()?.lock();
      if (triggerSelector) {
        const restored = toolbar.querySelector(triggerSelector);
        restored?.focus({preventScroll: true});
        if (caret && restored && typeof restored.setSelectionRange === 'function') {
          const length = restored.value.length;
          restored.setSelectionRange(Math.min(caret.start, length), Math.min(caret.end, length));
        }
      }
    } catch (error) {
      if (error.name === 'AbortError' || token !== fragmentSeq) return;
      window.markListStickyReload();
      if (options.history === 'none') location.reload();
      else location.href = url;
    } finally {
      if (fragmentAbort === controller) {
        fragmentAbort = null;
        toolbar.classList.remove('is-updating');
      }
    }
  }

  /**
   * 将片段响应应用到当前页面：保留工具栏节点、替换表格并重跑初始化。
   * @param {Object} data - 片段响应数据。
   * @param {Object} options - 选项：history 历史模式。
   * @returns {void} 无返回值。
   */
  function applyListFragment(data, options = {}) {
    const toolbar = document.getElementById('listToolbar');
    const wrap = document.querySelector('.table-wrap');
    if (!toolbar || !wrap || typeof data.table_html !== 'string') return;
    const parsed = new DOMParser().parseFromString(data.table_html, 'text/html');
    const newWrap = parsed.body.querySelector('.table-wrap');
    if (!newWrap) return;
    Object.keys(data.toolbar_data || {}).forEach((key) => {
      toolbar.dataset[key] = String(data.toolbar_data[key]);
    });
    wrap.replaceWith(newWrap);
    const historyMode = options.history || 'push';
    const nextUrl = options.url || (location.pathname + location.search);
    if (historyMode === 'push') history.pushState({listFragment: true}, '', nextUrl);
    else if (historyMode === 'replace') history.replaceState({listFragment: true}, '', nextUrl);
    initListToolbar();
    stickyControl()?.refreshOverlay();
    window.syncPageHScroll?.();
    window.refreshSelectionUI?.();
  }

  /**
   * 构造目标 URL 后以就地片段方式更新列表。
   * @param {Object} values - 查询参数更新映射。
   * @param {Object} [options] - 传递给片段请求的选项。
   * @returns {void} 无返回值。
   */
  function navigateList(values, options = {}) {
    requestListFragment(buildListUrl(values), options);
  }

  window.addEventListener('popstate', (event) => {
    if (!document.getElementById('listToolbar')) return;
    if (event.state && event.state.listFragment !== true) return;
    requestListFragment(location.pathname + location.search, {history: 'none'});
  });

  window.changeListPage = function (page) {
    navigateList({page: page});
  };

  window.changeListPageSize = function (size) {
    navigateList({page_size: size, page: 1});
  };

  window.applyListQuery = function (trigger) {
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
    }, {trigger: trigger || toolbar.querySelector('[data-role="filter"]')});
  };

  window.clearListQuery = function (trigger) {
    const toolbar = document.getElementById('listToolbar');
    if (!toolbar) return;
    toolbar.querySelector('[data-role="search"]') && (toolbar.querySelector('[data-role="search"]').value = '');
    toolbar.querySelector('[data-role="filter"]') && (toolbar.querySelector('[data-role="filter"]').value = '');
    toolbar.querySelector('[data-role="date-from"]') && (toolbar.querySelector('[data-role="date-from"]').value = '');
    toolbar.querySelector('[data-role="date-to"]') && (toolbar.querySelector('[data-role="date-to"]').value = '');
    const filterMenu = document.getElementById('listFilterMenu');
    if (filterMenu) filterMenu.hidden = true;
    navigateList({q: '', filter: '', date_from: '', date_to: '', page: 1}, {trigger});
  };

  /**
   * 切换指定菜单的显示状态，并隐藏另一个菜单。
   * @param {string} menuId - 要切换的菜单元素编号。
   * @param {string} otherMenuId - 需要隐藏的另一个菜单编号。
   * @returns {void} 无返回值。
   */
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

  /**
   * 收集固定列以及列设置中已勾选且未禁用的列键。
   * @param {HTMLElement} toolbar - 列表工具栏元素。
   * @returns {string[]} 当前可见列的键名数组。
   */
  function currentColumnKeys(toolbar) {
    const fixedKeys = (toolbar.dataset.fixedColumns || '').split(',').filter(Boolean);
    return fixedKeys.concat(Array.from(toolbar.querySelectorAll('[data-column-key]'))
      .filter((input) => input.checked && !input.disabled)
      .map((input) => input.dataset.columnKey));
  }

  /**
   * 获取 .table-wrap 内的列表表格元素。
   * @returns {HTMLTableElement|null} 表格元素，未找到时返回 null。
   */
  function listTable() {
    return document.querySelector('.table-wrap table.list-table') || document.querySelector('.table-wrap table');
  }

  /**
   * 根据冻结操作列的实际宽度更新冻结状态列的右侧偏移量。
   * @returns {void} 无返回值。
   */
  function updateFrozenOffsets() {
    const table = Array.from(document.querySelectorAll('.table-wrap table.list-table'))
      .find((item) => item.querySelector('.frozen-action'));
    if (!table) return;
    const action = table.querySelector('th.frozen-action');
    const width = action ? Math.round(action.getBoundingClientRect().width) : 96;
    table.querySelectorAll('.frozen-status').forEach((cell) => { cell.style.right = `${width}px`; });
  }
  window.addEventListener('resize', updateFrozenOffsets);

  /**
   * 提交当前页面键、可见列、列宽与锁定状态到列设置接口，并按需重新加载第一页。
   * @param {HTMLElement} toolbar - 列表工具栏元素。
   * @param {boolean} reload - 保存后是否刷新列表。
   * @returns {void} 无返回值。
   */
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

  /**
   * 根据查询参数设置排序标记，并为指定表格的可排序表头绑定点击和键盘交互。
   * @param {HTMLTableElement} [table] - 需要绑定排序的表格，默认取当前列表表格。
   * @returns {void} 无返回值。
   */
  function initHeaderSorting(table) {
    const targetTable = table || listTable();
    if (!targetTable) return;
    targetTable.addEventListener('click', (event) => {
      if (Date.now() >= suppressHeaderSortUntil) return;
      if (event.target.closest('.column-resizer, .column-label')) {
        event.preventDefault();
        event.stopPropagation();
      }
    }, true);
    const params = listParams();
    const urlSort = params.get('sort') || '';
    const toolbar = document.getElementById('listToolbar');
    const activeKey = urlSort || toolbar?.dataset.defaultSortKey || '';
    const activeOrder = urlSort
      ? (params.get('order') || 'asc').toLowerCase()
      : (toolbar?.dataset.defaultSortOrder || 'asc').toLowerCase();
    targetTable.querySelectorAll('.column-label[data-sort-key]').forEach((label) => {
      const indicator = label.querySelector('.sort-indicator');
      const active = label.dataset.sortKey === activeKey;
      if (indicator) indicator.textContent = active ? (activeOrder === 'desc' ? '▼' : '▲') : '';
      label.classList.toggle('sorted', active);
      /**
       * 根据当前排序状态切换升序或降序，并跳转到对应的排序查询地址。
       * @returns {void} 无返回值。
       */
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

  /**
   * 根据分页信息渲染总条数、页码按钮、上下页及每页条数选择器。
   * @param {HTMLElement} container - 分页容器元素。
   * @param {string} pagination - 分页信息 JSON 字符串，为空时读取容器 data 属性。
   * @returns {void} 无返回值。
   */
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

  /**
   * 设置列宽锁定状态，更新拖拽手柄样式与提示文本并按需保存偏好。
   * @param {HTMLElement} toolbar - 列表工具栏元素。
   * @param {boolean} locked - 是否锁定列宽。
   * @param {boolean} persist - 是否持久化该设置。
   * @returns {void} 无返回值。
   */
  function setColumnWidthLocked(toolbar, locked, persist = true) {
    toolbar.dataset.columnWidthLocked = locked ? 'true' : 'false';
    listTable()?.querySelectorAll('.column-resizer').forEach((handle) => {
      handle.classList.toggle('locked', locked);
      handle.title = locked ? '列宽已锁定' : '拖动调整列宽';
    });
    if (persist) saveColumnPreference(toolbar, false);
  }
  window.setColumnWidthLocked = setColumnWidthLocked;

  /**
   * 初始化列表工具栏，渲染搜索、筛选、列设置与分页区，并完成列宽、排序和提示初始化。
   * @returns {void} 无返回值。
   */
  export function initListToolbar() {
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
    html += `<button class="primary-button compact" type="button" onclick="saveColumnPreference(document.getElementById('listToolbar'), true)">保存列设置</button></div></div>`;
    html += `<div class="list-pager" id="listPager"></div>`;
    toolbar.innerHTML = html;
    toolbar.querySelector('[data-role="search"]').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') applyListQuery(event.currentTarget);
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
        // 列显隐改变了可见列相邻关系，重新判定手柄；隐藏列宽度保持不变（豁免零和）
        renderColumnResizers(toolbar);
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
    initHeaderSorting();
  }

  /**
   * 初始化页面底部横向滚动条，使其与表格容器的横向滚动保持同步。
   * @returns {void} 无返回值。
   */
  export function initPageHScroll() {
    const bar = document.getElementById('pageHScroll');
    if (!bar) return;
    const inner = bar.querySelector('.page-hscroll-inner');
    /**
     * 同步横向滚动条内部宽度与滚动位置到当前表格容器。
     * @returns {void} 无返回值。
     */
    function sync() {
      const wrap = document.querySelector('.table-wrap');
      if (!wrap) return;
      inner.style.width = `${wrap.scrollWidth}px`;
      bar.scrollLeft = wrap.scrollLeft;
    }
    document.addEventListener('scroll', (event) => {
      if (event.target?.classList?.contains('table-wrap')) {
        bar.scrollLeft = event.target.scrollLeft;
      }
    }, true);
    bar.addEventListener('scroll', () => {
      const wrap = document.querySelector('.table-wrap');
      if (wrap) wrap.scrollLeft = bar.scrollLeft;
    });
    window.addEventListener('resize', sync);
    window.syncPageHScroll = sync;
    sync();
  }
  /**
   * 实现列表工具栏的粘性紧凑模式，滚动时移动工具栏、生成表头浮层并同步相关高度与位置。
   * @returns {void} 无返回值。
   */
  export function initStickyListToolbar() {
    const toolbar = document.getElementById('listToolbar');
    const heading = toolbar?.closest('.page-panel')?.querySelector('.page-heading');
    if (!toolbar || !heading) return;
    const root = document.documentElement;
    let wrap = document.querySelector('.table-wrap');
    const baseHeight = parseFloat(getComputedStyle(root).getPropertyValue('--sticky-head-height')) || 64;
    const slot = document.createElement('div');
    slot.className = 'sticky-toolbar-slot';
    heading.insertBefore(slot, heading.querySelector('.page-actions') || null);
    let compact = false;
    let locked = false;
    let placeholder = null;
    let rafPending = false;
    let animating = false;
    let lastGestureY = null;

    /**
     * 设置页面根元素上的粘性头部高度变量。
     * @param {number} height - 头部像素高度。
     * @returns {void} 无返回值。
     */
    const setHeaderHeight = (height) => {
      root.style.setProperty('--sticky-head-height', `${Math.ceil(height)}px`);
    };
    /**
     * 临时取消固定高度以测量页面标题栏的自然高度。
     * @returns {number} 标题栏的自然像素高度。
     */
    const measureHeaderHeight = () => {
      heading.style.height = 'auto';
      const height = Math.ceil(heading.getBoundingClientRect().height);
      heading.style.height = '';
      return height;
    };
    let headerOverlay = null;
    let headerHeight = 0;
    /**
     * 同步粘性表头浮层的位置、宽度、横向滚动偏移及冻结列定位。
     * @returns {void} 无返回值。
     */
    const syncHeaderOverlay = () => {
      if (!headerOverlay || !wrap) return;
      const table = wrap.querySelector('table');
      if (!table?.tHead) return;
      const rect = wrap.getBoundingClientRect();
      headerOverlay.style.left = `${rect.left}px`;
      headerOverlay.style.width = `${rect.width}px`;
      const clone = headerOverlay.querySelector('table');
      if (!clone) return;
      // 把真实表格的最新列宽同步到浮层，拖拽或容器变化后两处保持一致
      const sourceColgroup = table.querySelector('colgroup');
      const cloneColgroup = clone.querySelector('colgroup');
      if (sourceColgroup && cloneColgroup) cloneColgroup.innerHTML = sourceColgroup.innerHTML;
      const sourceHeaders = Array.from(table.querySelectorAll('thead th'));
      const cloneHeaders = Array.from(clone.querySelectorAll('thead th'));
      sourceHeaders.forEach((th, index) => {
        const target = cloneHeaders[index];
        if (!target) return;
        target.style.width = th.style.width;
        target.style.minWidth = th.style.minWidth;
      });
      // 同步当前排序字段与指示箭头，让浮层表头的状态与真实表头一致
      const sourceLabels = Array.from(table.querySelectorAll('.column-label[data-sort-key]'));
      const cloneLabels = Array.from(clone.querySelectorAll('.column-label[data-sort-key]'));
      sourceLabels.forEach((label, index) => {
        const target = cloneLabels[index];
        if (!target) return;
        target.classList.toggle('sorted', label.classList.contains('sorted'));
        const indicator = target.querySelector('.sort-indicator');
        if (indicator) indicator.textContent = label.querySelector('.sort-indicator')?.textContent || '';
      });
      clone.style.width = `${table.getBoundingClientRect().width}px`;
      clone.style.marginLeft = `${-wrap.scrollLeft}px`;
      // 真实表头已被折叠，浮层高度以克隆表头为准
      headerOverlay.style.height = `${Math.round(clone.tHead?.getBoundingClientRect().height || headerHeight)}px`;
      ['action', 'status'].forEach((kind) => {
        const source = wrap.querySelector(`th.frozen-${kind}`);
        const target = clone.querySelector(`th.frozen-${kind}`);
        if (source && target) target.style.right = getComputedStyle(source).right;
      });
    };
    /**
     * 克隆 colgroup 与 thead 生成粘性表头浮层，并隐藏原表头单元格。
     * @returns {void} 无返回值。
     */
    const showHeaderOverlay = () => {
      const table = wrap?.querySelector('table');
      if (headerOverlay || !table?.tHead) return;
      headerOverlay = document.createElement('div');
      headerOverlay.className = 'table-header-overlay is-visible';
      const clone = table.cloneNode(false);
      const colgroup = table.querySelector('colgroup');
      if (colgroup) clone.appendChild(colgroup.cloneNode(true));
      clone.appendChild(table.tHead.cloneNode(true));
      headerOverlay.appendChild(clone);
      document.body.appendChild(headerOverlay);
      headerHeight = table.tHead.getBoundingClientRect().height;
      table.classList.add('header-overlay-active');
      initColumnResizing(toolbar, clone);
      clone.querySelectorAll('.select-all').forEach((input) => {
        input.removeAttribute('onchange');
        input.addEventListener('change', () => window.toggleSelectAll?.(input.checked));
      });
      initHeaderSorting(clone);
      syncHeaderOverlay();
      window.refreshSelectionUI?.();
    };
    /**
     * 移除粘性表头浮层并恢复原表头单元格的可见性。
     * @returns {void} 无返回值。
     */
    const hideHeaderOverlay = () => {
      if (!headerOverlay) return;
      headerOverlay.remove();
      headerOverlay = null;
      wrap?.querySelector('table')?.classList.remove('header-overlay-active');
    };
    /**
     * 执行工具栏 DOM 变更并用 FLIP 动画平滑过渡其位置，结束后更新页面状态。
     * @param {Function} action - 实际修改工具栏位置的回调。
     * @returns {void} 无返回值。
     */
    const animateMove = (action) => {
      const first = toolbar.getBoundingClientRect();
      const focused = document.activeElement && toolbar.contains(document.activeElement)
        ? document.activeElement
        : null;
      action();
      if (focused) focused.focus({preventScroll: true});
      const last = toolbar.getBoundingClientRect();
      const dx = first.left - last.left;
      const dy = first.top - last.top;
      animating = true;
      toolbar.style.transition = 'none';
      toolbar.style.transform = `translate(${dx}px, ${dy}px)`;
      toolbar.style.opacity = '0.6';
      toolbar.getBoundingClientRect();
      requestAnimationFrame(() => {
        toolbar.style.transition = 'transform 180ms var(--ease), opacity 180ms var(--ease)';
        toolbar.style.transform = '';
        toolbar.style.opacity = '';
      });
      setTimeout(() => {
        toolbar.style.transition = '';
        animating = false;
        update();
      }, 200);
    };
    /**
     * 将工具栏移入粘性占位容器并压缩标题区，进入紧凑模式。
     * @returns {void} 无返回值。
     */
    const enter = () => {
      if (compact || animating) return;
      const height = toolbar.getBoundingClientRect().height;
      animateMove(() => {
        placeholder = document.createElement('div');
        placeholder.className = 'list-toolbar-placeholder';
        placeholder.style.height = `${height}px`;
        toolbar.parentNode.insertBefore(placeholder, toolbar);
        slot.appendChild(toolbar);
        heading.classList.add('is-sticky-compact');
        setHeaderHeight(measureHeaderHeight());
        compact = true;
        showHeaderOverlay();
        window.syncPageHScroll?.();
      });
    };
    /**
     * 将工具栏恢复到原位置并退出紧凑模式，隐藏表头浮层。
     * @returns {void} 无返回值。
     */
    const exit = () => {
      if (!compact || animating) return;
      animateMove(() => {
        hideHeaderOverlay();
        if (placeholder?.parentNode) placeholder.parentNode.insertBefore(toolbar, placeholder);
        placeholder?.remove();
        placeholder = null;
        heading.classList.remove('is-sticky-compact');
        setHeaderHeight(baseHeight);
        compact = false;
        window.syncPageHScroll?.();
      });
    };
    /**
     * 锁定粘性工具栏：仅当工具栏已处于紧凑态（用户主动滚动激活粘性）时才锁定，
     * 避免在页面顶部的普通态操作后误锁定，导致后续滚回顶部时工具栏无法自然退出。
     * @returns {void} 无返回值。
     */
    const lock = () => {
      if (compact) locked = true;
    };
    /**
     * 解锁粘性工具栏：解除锁定并允许按滚动位置自然退出。
     * @returns {void} 无返回值。
     */
    const unlock = () => {
      locked = false;
      clearStickySession();
      if (compact) exit();
    };
    /**
     * 重建表头浮层，用于表格内容就地替换后保持浮层与真实表格一致。
     * @returns {void} 无返回值。
     */
    const refreshOverlay = () => {
      const nextWrap = document.querySelector('.table-wrap');
      if (nextWrap && nextWrap !== wrap) {
        wrap?.removeEventListener('scroll', syncHeaderOverlay);
        wrap = nextWrap;
        wrap.addEventListener('scroll', syncHeaderOverlay, {passive: true});
      }
      // 表格内容已替换：移除旧浮层，交由 update 按新的可滚动状态重建或退出紧凑态
      if (headerOverlay) hideHeaderOverlay();
      update();
    };
    /**
     * 判断页面在“工具栏处于普通位置”时是否有足够内容可纵向滚动。
     * 扣除占位高度以避免紧凑态进出时反复抖动。
     * @returns {boolean} 是否可滚动。
     */
    const canStick = () => {
      const el = document.scrollingElement || document.documentElement;
      const placeholderHeight = placeholder?.offsetHeight || 0;
      return el.scrollHeight - placeholderHeight > el.clientHeight + 8;
    };
    /**
     * 根据当前滚动位置、可滚动状态与紧凑状态决定进入或退出粘性工具栏模式。
     * 进入紧凑态只由实际滚动位置决定（页面顶部不进入），避免在顶部时占位下推表格、表头浮层遮挡数据；
     * 锁定态仅用于阻止已处于紧凑态时被动退出，用户主动手势滚回顶部仍可解锁。
     * @returns {void} 无返回值。
     */
    function update() {
      const el = document.scrollingElement || document.documentElement;
      if (!canStick()) {
        if (compact) exit();
        return;
      }
      const y = window.scrollY || el.scrollTop || 0;
      if (!compact && y > 8) enter();
      else if (compact && !locked && y <= 4) exit();
      if (compact && !headerOverlay && wrap?.querySelector('table')?.tHead) showHeaderOverlay();
    }
    window.addEventListener('scroll', () => {
      if (rafPending) return;
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        const y = window.scrollY || document.scrollingElement?.scrollTop || 0;
        if (locked && lastGestureY !== null && lastGestureY > 4 && y <= 4) unlock();
        if (y <= 4) lastGestureY = null;
        update();
      });
    }, {passive: true});
    // 用户主动手势（滚轮/触摸/按键）到达顶部时记录手势起点，用于区分程序性滚动，避免误解锁。
    const recordGestureStart = () => {
      const y = window.scrollY || document.scrollingElement?.scrollTop || 0;
      if (y > 4 && lastGestureY === null) lastGestureY = y;
    };
    window.addEventListener('wheel', (event) => {
      if (event.deltaY < 0) recordGestureStart();
    }, {passive: true});
    let touchStartY = null;
    window.addEventListener('touchstart', (event) => {
      touchStartY = event.touches[0]?.clientY ?? null;
    }, {passive: true});
    window.addEventListener('touchmove', (event) => {
      const currentY = event.touches[0]?.clientY ?? null;
      if (touchStartY !== null && currentY !== null && currentY > touchStartY) recordGestureStart();
    }, {passive: true});
    window.addEventListener('keydown', (event) => {
      if (['ArrowUp', 'PageUp', 'Home'].includes(event.key)) recordGestureStart();
    });
    wrap?.addEventListener('scroll', syncHeaderOverlay, {passive: true});
    window.addEventListener('ipms-column-resize', syncHeaderOverlay);
    window.addEventListener('resize', () => {
      if (compact) {
        setHeaderHeight(measureHeaderHeight());
        syncHeaderOverlay();
      }
    });

    window.__listStickyControl = {lock, unlock, refreshOverlay, isLocked: () => locked};

    // 预期重载恢复：还原滚动位置后按位置决定是否进入紧凑态，一次性消费标记。
    const session = readStickySession();
    if (session?.expected) {
      clearStickySession();
      const targetY = session.scrollY || 0;
      requestAnimationFrame(() => {
        window.scrollTo(0, targetY);
        requestAnimationFrame(() => {
          update();
          locked = compact;
          syncHeaderOverlay();
        });
      });
    } else {
      update();
    }
  }
