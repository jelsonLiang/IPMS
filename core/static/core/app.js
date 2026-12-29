/*
 * 负责页面级通用交互初始化：导入核心工具、国际化主题、表格与助手模块，初始化列表工具栏、筛选、分页、导出和表单入口。
 * 同时管理智能助手卡片拖拽排序，并在 iframe 内补齐智能助手入口为空函数，以兼容 base.html 的内联实现。
 */

import {toast, handleSessionExpired, postJson, option, getJson, escapeHtml} from './js/core-utils.js';
import {uiLanguage, uiText, applyUiLanguage, applyTheme} from './js/i18n-theme.js';
import {initListToolbar, initPageHScroll, initStickyListToolbar} from './js/table-list.js';
import './js/assistant-panel.js';
import './js/forms-dialogs.js';
import './js/shell-tabs.js';
import {syncAssistantShortcutOrderAcrossFrames, initAssistantShortcuts, syncAssistantOrderOnLoad} from './js/top-shortcuts.js';
(function () {
  const selectionKey = () => {
    const pageKey = document.getElementById('listToolbar')?.dataset.pageKey;
    return pageKey ? `ipms:selection:${pageKey}` : '';
  };
  /**
   * 读取当前页面保存在会话中的选中行 ID 列表。
   * @returns {string[]} 选中行 ID 列表。
   */
  const readSelection = () => {
    const key = selectionKey();
    if (!key) return [];
    try {
      const parsed = JSON.parse(sessionStorage.getItem(key) || '[]');
      return Array.isArray(parsed) ? parsed.map(String) : [];
    } catch (error) {
      return [];
    }
  };
  /**
   * 将选中行 ID 列表写入当前页面的会话存储。
   * @param {string[]} ids - 选中行 ID 列表。
   * @returns {void} 无返回值。
   */
  const writeSelection = (ids) => {
    const key = selectionKey();
    if (key) sessionStorage.setItem(key, JSON.stringify(ids));
  };
  window.getSelectedIds = readSelection;
  window.clearSelectedIds = () => {
    const key = selectionKey();
    if (key) sessionStorage.removeItem(key);
    refreshSelectionUI();
  };
  /**
   * 根据持久化的选中 ID 刷新行复选框、表头全选框与删除按钮计数。
   * @returns {void} 无返回值。
   */
  function refreshSelectionUI() {
    const ids = new Set(readSelection());
    const boxes = Array.from(document.querySelectorAll('.row-select'))
      .filter((input) => !input.closest('tr')?.classList.contains('empty-row'));
    boxes.forEach((input) => { input.checked = ids.has(String(input.dataset.id || '')); });
    const allChecked = boxes.length > 0 && boxes.every((input) => input.checked);
    document.querySelectorAll('.select-all').forEach((selectAll) => {
      selectAll.checked = allChecked;
      selectAll.indeterminate = !allChecked && ids.size > 0;
    });
    const button = document.getElementById('deleteSelectedBtn');
    const count = button?.querySelector('.delete-count');
    if (count) {
      count.textContent = ids.size ? ` (${ids.size})` : '';
      count.hidden = !ids.size;
    }
  }
  window.refreshSelectionUI = refreshSelectionUI;
  /**
   * 全选或清空当前页记录，同时保留其他页已选中的记录。
   * @param {boolean} checked - 是否全选当前页。
   * @returns {void} 无返回值。
   */
  window.toggleSelectAll = function (checked) {
    const ids = new Set(readSelection());
    document.querySelectorAll('.row-select').forEach((input) => {
      if (input.closest('tr')?.classList.contains('empty-row')) return;
      input.checked = checked;
      const id = String(input.dataset.id || '');
      if (!id) return;
      if (checked) ids.add(id);
      else ids.delete(id);
    });
    writeSelection([...ids]);
    refreshSelectionUI();
  };
  /**
   * 绑定行复选框变化事件并初始化选择状态显示。
   * @returns {void} 无返回值。
   */
  function initSelection() {
    document.querySelectorAll('.row-select').forEach((input) => {
      input.addEventListener('change', () => {
        const ids = new Set(readSelection());
        const id = String(input.dataset.id || '');
        if (input.checked) ids.add(id);
        else ids.delete(id);
        writeSelection([...ids]);
        refreshSelectionUI();
      });
    });
    refreshSelectionUI();
  }



  /* 智能助手入口: base.html 内联函数优先, 这里补充 iframe 内为 no-op */
  if (window.self !== window.top && typeof window.toggleAssistant !== 'function') {
    window.toggleAssistant ||= function () {};
  }



  /**
   * 初始化列表表格交互，注册搜索输入过滤、筛选菜单、列显隐、CSV 导出及基于页面标题的表单创建或编辑入口。
   * @returns {void} 无返回值。
   */
  function initTable() {
    const table = document.querySelector('.table-wrap table');
    if (!table) return;
    const tbody = table.tBodies[0];
    if (!tbody) return;

    const search = document.querySelector('.search-box input');
    if (search) {
      search.addEventListener('input', apply);
    }

    /**
     * 返回表格中排除空行后的行元素，供后续筛选逻辑逐行匹配使用。
     * @returns {HTMLTableRowElement[]} 非空表格行元素数组。
     */
    function visibleRows() {
      return Array.from(tbody.querySelectorAll('tr')).filter((row) => !row.classList.contains('empty-row'));
    }

    /**
     * 根据搜索关键字和状态筛选文本显示或隐藏表格行，并更新分页区域中的结果条数。
     * @returns {void} 无返回值。
     */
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



    window.exportVisibleRows = function () {
      const csvCell = (value) => `"${String(value).replace(/"/g, '""')}"`;
      const data = [];
      table.querySelectorAll('tr').forEach((row) => {
        if (!row.hidden) data.push(Array.from(row.cells).map((cell) => csvCell(cell.textContent.trim())).join(','));
      });
      const blob = new Blob(['\ufeff' + data.join('\n')], {type: 'text/csv;charset=utf-8'});
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = `${document.getElementById('listToolbar')?.dataset.pageKey || '业务数据'}.csv`;
      link.click();
      URL.revokeObjectURL(link.href);
    };

    window.openSimpleCreate = function (title, record, mode, kind, id) {
      let body = '';
      if (title === '产品管理') {
        body = `<div class="form-grid product-form-grid">
          <label class="p-col-5">产品编号<input name="id" required></label><label class="p-col-10">产品名称<input name="name" required></label>
          <label class="p-col-5">上架批次<input name="loading_batch"></label><label class="p-col-10">型号<input name="product_model"></label>
          <label class="p-col-6">销售价格<input name="price" type="number" min="0" step="0.01"></label><label class="p-col-3">单位<select name="unit"><option value="套">套</option><option value="个">个</option><option value="件">件</option><option value="台">台</option><option value="只">只</option><option value="支">支</option><option value="本">本</option><option value="米">米</option><option value="公斤">公斤</option><option value="箱">箱</option><option value="组">组</option><option value="批">批</option><option value="项">项</option><option value="份">份</option><option value="平方米">平方米</option><option value="桶">桶</option></select></label>
          <label class="p-col-3">是否自研<select name="is_self_developed"><option value="0">否</option><option value="1">是</option></select></label>
          <label class="p-col-3">是否在架<select name="is_on_the_shelf"><option value="1">在架</option><option value="0">下架</option></select></label>
          <label class="p-col-full">说明<textarea name="description" rows="3" placeholder="填写产品相关说明，如用途、规格或备注"></textarea></label>
        </div>`;
      } else if (title === '供应商管理') {
        body = `<div class="form-grid supplier-form-grid">
          <label>银行收款账号<input name="bank_account" required></label><label>开户行<input name="opening_bank"></label>
          <label class="s-col-full">供应商名称<input name="name" required></label>
          <label class="s-col-full">地址<textarea name="address" rows="2" placeholder="填写供应商详细地址" maxlength="255" required></textarea></label>
          <label>联系人<input name="person"></label><label>联系电话<input name="number"></label>
        </div>`;
      } else if (title === '合同管理') {
        body = `<div class="form-grid contract-head">
          <label>合同编号<input name="id" required></label><label>合同批次<input name="contract_batch"></label>
          <label class="contract-head-full">合同名称<input name="contract_name" required></label>
          <label>标的规模<input name="scale" type="number" min="0" step="0.01" required></label><label>中标费率<input name="rate" type="number" min="0" max="1" step="0.0001"></label>
          <label>签订日期<input name="signing_day" type="date" required></label><label>到期日期<input name="deadline" type="date"></label>
          <label class="contract-head-full">生效状态<select name="is_active"><option value="1">生效</option><option value="0">未生效</option></select></label>
        </div>`;
      } else if (title === '仓库档案' || title === '仓库管理') {
        body = `<div class="form-grid warehouse-form-grid">
          <label class="w-col-full">仓库名称<input name="name" maxlength="60" required></label>
          <label>仓库管理员<input name="administrator" maxlength="60" required></label>
          <label>联系电话<input name="number" maxlength="32" required></label>
          <label class="w-col-full">仓库地址<textarea name="address" rows="2" maxlength="255" placeholder="填写仓库详细地址" required></textarea></label>
        </div>`;
      } else if (title === '客户管理') {
        body = window.customerFormHtml();
      }
      const suffix = mode === 'view' ? '（查看）' : mode === 'edit' ? '（编辑）' : '';
      if (!record && window.withFormExtraction) body = window.withFormExtraction(body);
      window.openFormDialog(title + suffix, body, async () => {
        const data = formDataFromDialog();
        data.kind = title === '仓库档案' ? '仓库管理' : title;
        await postJson('/api/master/create/', data);
        toast('档案已保存');
      });
      if (record) {
        window.fillDialogFields(record);
        window.configureRecordDialog(mode, kind, id);
      }
      if (title === '客户管理') window.bindRegionSelects?.(document.getElementById('dialogBody'));
    };
  }



  (function initAssistantCards() {
    const host = document.querySelector('.assistant-cards');
    if (!host) return;
    host.addEventListener('change', (event) => {
      const input = event.target.closest('[data-assistant-toggle]');
      if (input) toggleAssistantEnabled(Number(input.dataset.assistantToggle), input);
    });
    host.addEventListener('click', (event) => {
      const chatButton = event.target.closest('[data-assistant-chat]');
      if (chatButton && window.openLlmConsole) {
        window.openLlmConsole(Number(chatButton.dataset.assistantChat), chatButton.dataset.assistantName || '大模型助手');
        return;
      }
      const editButton = event.target.closest('[data-assistant-edit]');
      if (editButton) {
        window.openAssistantEdit(Number(editButton.dataset.assistantEdit));
        return;
      }
      const deleteButton = event.target.closest('[data-assistant-delete]');
      if (deleteButton) {
        window.confirmAssistantDelete(Number(deleteButton.dataset.assistantDelete), deleteButton.dataset.assistantName || '');
      }
    });

    let draggedCard = null;
    /**
     * 清除智能助手卡片在拖拽过程中添加的拖拽中和拖拽目标样式。
     * @returns {void} 无返回值。
     */
    const clearDragStyles = () => {
      host.querySelectorAll('.assistant-card-dragging, .assistant-card-drag-over').forEach((card) => {
        card.classList.remove('assistant-card-dragging', 'assistant-card-drag-over');
      });
    };
    host.addEventListener('dragstart', (event) => {
      const card = event.target.closest('article[data-assistant-id]');
      if (!card || card.getAttribute('draggable') !== 'true' || event.target.closest('button, input, label, a')) {
        event.preventDefault();
        return;
      }
      draggedCard = card;
      card.classList.add('assistant-card-dragging');
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', card.dataset.assistantId || '');
      }
    });
    host.addEventListener('dragover', (event) => {
      if (!draggedCard) return;
      const target = event.target.closest('article[data-assistant-id]');
      if (!target || target === draggedCard) return;
      event.preventDefault();
      host.querySelectorAll('.assistant-card-drag-over').forEach((card) => card.classList.remove('assistant-card-drag-over'));
      target.classList.add('assistant-card-drag-over');
      const rect = target.getBoundingClientRect();
      const insertAfter = event.clientX > rect.left + rect.width / 2;
      host.insertBefore(draggedCard, insertAfter ? target.nextSibling : target);
    });
    host.addEventListener('drop', (event) => {
      if (draggedCard) event.preventDefault();
    });
    host.addEventListener('dragend', async () => {
      const moved = Boolean(draggedCard);
      draggedCard = null;
      clearDragStyles();
      if (!moved) return;
      const ids = Array.from(host.querySelectorAll('article[data-assistant-id]'))
        .map((card) => Number(card.dataset.assistantId))
        .filter(Boolean);
      syncAssistantShortcutOrderAcrossFrames(ids);
      try {
        await postJson('/api/assistants/reorder/', {ids}, {keepalive: true});
        toast('智能助手顺序已保存');
      } catch (error) {
        toast(error.message || '排序保存失败', 'error');
      }
    });
  })();


  initTable();
  initSelection();

  document.getElementById('listToolbar') && initListToolbar();
  initAssistantShortcuts();
  syncAssistantOrderOnLoad();
  initPageHScroll();
  initStickyListToolbar();
})();
