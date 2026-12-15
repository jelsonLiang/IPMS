import {toast, handleSessionExpired, postJson, option, getJson, escapeHtml} from './js/core-utils.js';
import {uiLanguage, uiText, applyUiLanguage, applyTheme} from './js/i18n-theme.js';
import {initListToolbar, initPageHScroll, initStickyListToolbar} from './js/table-list.js';
import './js/assistant-panel.js';
import './js/forms-dialogs.js';
import './js/shell-tabs.js';
import {syncAssistantShortcutOrderAcrossFrames, initAssistantShortcuts, syncAssistantOrderOnLoad} from './js/top-shortcuts.js';
(function () {










  window.toggleSelectAll = function (checked) {
    document.querySelectorAll('.row-select').forEach((input) => {
      if (!input.closest('tr')?.classList.contains('empty-row')) input.checked = checked;
    });
  };



  /* 智能助手入口: base.html 内联函数优先, 这里补充 iframe 内为 no-op */
  if (window.self !== window.top && typeof window.toggleAssistant !== 'function') {
    window.toggleAssistant ||= function () {};
  }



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
      window.openFormDialog(title + suffix, body, async () => {
        const data = formDataFromDialog();
        data.kind = title;
        await postJson('/api/master/create/', data);
        toast('档案已保存');
      });
      if (record) {
        window.fillDialogFields(record);
        window.configureRecordDialog(mode, kind, id);
      }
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






  document.getElementById('listToolbar') && initListToolbar();
  initAssistantShortcuts();
  syncAssistantOrderOnLoad();
  initPageHScroll();
  initStickyListToolbar();
})();
