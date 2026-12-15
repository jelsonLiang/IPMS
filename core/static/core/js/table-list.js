import {toast, postJson, escapeHtml} from './core-utils.js';

  let suppressHeaderSortUntil = 0;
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

  export function initPageHScroll() {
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
  export function initStickyListToolbar() {
    const toolbar = document.getElementById('listToolbar');
    const heading = toolbar?.closest('.page-panel')?.querySelector('.page-heading');
    if (!toolbar || !heading) return;
    const root = document.documentElement;
    const wrap = document.querySelector('.table-wrap');
    const baseHeight = parseFloat(getComputedStyle(root).getPropertyValue('--sticky-head-height')) || 64;
    const slot = document.createElement('div');
    slot.className = 'sticky-toolbar-slot';
    heading.insertBefore(slot, heading.querySelector('.page-actions') || null);
    let compact = false;
    let placeholder = null;
    let rafPending = false;
    let animating = false;

    const setHeaderHeight = (height) => {
      root.style.setProperty('--sticky-head-height', `${Math.ceil(height)}px`);
    };
    const measureHeaderHeight = () => {
      heading.style.height = 'auto';
      const height = Math.ceil(heading.getBoundingClientRect().height);
      heading.style.height = '';
      return height;
    };
    let headerOverlay = null;
    const syncHeaderOverlay = () => {
      if (!headerOverlay || !wrap) return;
      const table = wrap.querySelector('table');
      if (!table?.tHead) return;
      const rect = wrap.getBoundingClientRect();
      headerOverlay.style.left = `${rect.left}px`;
      headerOverlay.style.width = `${rect.width}px`;
      headerOverlay.style.height = `${table.tHead.getBoundingClientRect().height}px`;
      const clone = headerOverlay.querySelector('table');
      clone.style.width = `${table.getBoundingClientRect().width}px`;
      clone.style.marginLeft = `${-wrap.scrollLeft}px`;
      ['action', 'status'].forEach((kind) => {
        const source = wrap.querySelector(`th.frozen-${kind}`);
        const target = clone.querySelector(`th.frozen-${kind}`);
        if (source && target) target.style.right = getComputedStyle(source).right;
      });
    };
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
      table.tHead.querySelectorAll('th').forEach((cell) => { cell.style.visibility = 'hidden'; });
      syncHeaderOverlay();
    };
    const hideHeaderOverlay = () => {
      if (!headerOverlay) return;
      headerOverlay.remove();
      headerOverlay = null;
      wrap?.querySelectorAll('thead th').forEach((cell) => { cell.style.visibility = ''; });
    };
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
    function update() {
      const y = window.scrollY || document.scrollingElement?.scrollTop || 0;
      if (!compact && y > 8) enter();
      else if (compact && y <= 4) exit();
    }
    window.addEventListener('scroll', () => {
      if (rafPending) return;
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        update();
      });
    }, {passive: true});
    wrap?.addEventListener('scroll', syncHeaderOverlay, {passive: true});
    window.addEventListener('resize', () => {
      if (compact) {
        setHeaderHeight(measureHeaderHeight());
        syncHeaderOverlay();
      }
    });
    update();
  }
