import {toast, postJson, getJson, option, escapeHtml, selectOptions} from './core-utils.js';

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
      dialog.addEventListener('close', () => {
        if (!dialog.open) unfreezePageScroll();
        const modalStack = document.getElementById('modalToastStack');
        const globalStack = document.getElementById('toastStack');
        if (modalStack && globalStack) {
          while (modalStack.firstChild) globalStack.appendChild(modalStack.firstChild);
        }
      });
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
    document.getElementById('dialogSubmit').disabled = false;
    document.getElementById('dialogSubmit').textContent = '保存并提交';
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
        window.openSimpleCreate(title, result.data, mode, kind, id);
      } else {
        openRelationForm(title, result.data, mode, kind, id);
      }
    } catch (error) {
      toast(error.message, 'error');
    }
  };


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
  const USER_ROLE_LABEL_FALLBACK = {superadmin: '超级管理员', admin: '管理员', user: '一般用户'};

  function userManagementConfig() {
    const node = document.getElementById('userManagementConfig');
    const fallback = {role_options: [{code: 'user', name: '一般用户'}], current_username: '', can_edit_role: false};
    if (!node) return fallback;
    try {
      return JSON.parse(node.textContent) || fallback;
    } catch (error) {
      return fallback;
    }
  }

  window.openUserCreate = function (record, mode, kind, id) {
    const config = userManagementConfig();
    const roleOptions = Array.isArray(config.role_options) && config.role_options.length
      ? config.role_options
      : [{code: 'user', name: '一般用户'}];
    const roleSelectDisabled = Boolean(record && !config.can_edit_role);
    const currentRoleCode = record ? record.role : '';
    const hasCurrentRole = roleOptions.some((option) => option.code === currentRoleCode);
    const currentRoleOption = roleSelectDisabled && currentRoleCode && !hasCurrentRole
      ? `<option value="${escapeHtml(currentRoleCode)}" selected>${escapeHtml(USER_ROLE_LABEL_FALLBACK[currentRoleCode] || currentRoleCode)}</option>`
      : '';
    const roleHtml = roleOptions.map((option) => {
      const selected = record && option.code === currentRoleCode ? ' selected' : '';
      return `<option value="${escapeHtml(option.code)}"${selected}>${escapeHtml(option.name || option.code)}</option>`;
    }).join('') + currentRoleOption;
    const roleHidden = roleSelectDisabled
      ? `<input type="hidden" name="role" value="${escapeHtml(currentRoleCode)}">`
      : '';
    const suffix = mode === 'view' ? '（查看）' : mode === 'edit' ? '（编辑）' : '';
    openFormDialog('新增平台用户' + suffix, `
      <div class="form-grid">
        <label>用户名<input name="username" required></label>
        <label>姓名<input name="last_name"></label>
        <label>邮箱<input name="email" type="email"></label>
        <label>${record ? '新密码（可选）' : '初始密码'}<input name="password" type="password" ${record ? '' : 'required'}></label>
        <label>角色<select name="role" required${roleSelectDisabled ? ' disabled' : ''}>${roleHtml}</select>${roleHidden}</label>
        <label>账号无操作登出时间（小时）<input name="idle_timeout_hours" type="number" min="1" max="720" step="1" required value="1"></label>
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

  function assistantManagementConfig() {
    const node = document.getElementById('assistantManagementConfig');
    const fallback = {can_create_shared: false};
    if (!node) return fallback;
    try {
      return JSON.parse(node.textContent) || fallback;
    } catch (error) {
      return fallback;
    }
  }

  function openAssistantIntro(record) {
    openFormDialog('助手介绍', `
      <div class="assistant-intro">
        <div class="detail-row"><span>助手名称</span><strong>${escapeHtml(record.name || '')}</strong></div>
        <div class="detail-row"><span>助手类型</span><strong>${escapeHtml(record.scope_label || '')}</strong></div>
        <div class="detail-row"><span>应用模板</span><strong>${escapeHtml(record.assistant_type_label || record.assistant_type || '')}</strong></div>
        <div class="detail-row"><span>接入方式</span><strong>${escapeHtml(record.embed_mode_label || record.embed_mode || '')}</strong></div>
        <div class="detail-row"><span>状态</span><strong>${Number(record.enabled) ? '已启用' : '未启用'}</strong></div>
        <div class="assistant-intro-text">${escapeHtml(record.description || '暂无介绍')}</div>
      </div>
    `, () => {});
    document.getElementById('dialogSubmit').hidden = true;
  }

  function normalizeAssistantEndpoint(value) {
    const text = String(value || '').trim().replace(/\/+$/, '');
    if (!text) return '';
    return /^[a-zA-Z][a-zA-Z\d+.-]*:\/\//.test(text) ? text : 'http://' + text.replace(/^\/+/, '');
  }

  function openAssistantForm(record, mode, id, limited) {
    if (limited) {
      openAssistantIntro(record);
      return;
    }
    const config = assistantManagementConfig();
    const editing = Boolean(record);
    const scopeOptions = config.can_create_shared
      ? '<option value="personal">个人助手</option><option value="shared">全局助手</option>'
      : '<option value="personal">个人助手</option>';
    openFormDialog(editing ? '编辑智能助手' : '新增智能助手', `
      <div class="form-grid">
        <label>应用模板<select name="assistant_type" required>
          <option value="general" selected>通用</option>
          <option value="sqlbot">SQLBot 智能问数</option>
        </select></label>
        <label>助手类型<select name="scope" required>${scopeOptions}</select></label>
        <label>助手名称<input name="name" required maxlength="16" placeholder="最多 16 个字"></label>
        <label class="assistant-description-field">助手简介<textarea name="description" rows="2" maxlength="60" placeholder="简要介绍该助手的用途，最多 60 个字"></textarea></label>
      </div>
      <div class="assistant-form-divider"></div>
      <div id="assistantGeneralFields" class="form-grid assistant-general-grid">
        <label>URL<input name="entry_url" type="text" required data-required="true" placeholder="https://example.com"></label>
      </div>
      <div id="assistantSqlbotFields" class="form-grid assistant-sqlbot-grid" hidden>
        <label>接入方式<select name="embed_mode" required>
          <option value="widget">浮窗与侧边栏</option>
          <option value="api">API 接入</option>
        </select></label>
        <label>IP:端口<input name="widget_base_url" type="text" required data-required="true" placeholder="127.0.0.1:8000 或 http://127.0.0.1:8000"></label>
        <label>用户名<input name="access_key" type="text" required data-required="true" autocomplete="off"></label>
        <label>密码<input name="secret_key" type="password" required data-required="true" autocomplete="new-password"></label>
      </div>
    `, async () => {
      const dialog = document.getElementById('formDialog');
      const value = (name) => String(dialog.querySelector(`[name="${name}"]`)?.value || '').trim();
      const assistantType = value('assistant_type');
      const description = value('description');
      if (value('name').length > 16) throw new Error('助手名称不能超过 16 个字');
      if (description.length > 60) throw new Error('助手简介不能超过 60 个字');
      const payload = formDataFromDialog();
      payload.description = description;
      if (assistantType === 'general') {
        payload.entry_url = normalizeAssistantEndpoint(value('entry_url'));
        if (!payload.entry_url) throw new Error('请填写 URL');
        payload.embed_mode = 'link';
        delete payload.widget_base_url;
        delete payload.access_key;
        delete payload.secret_key;
      } else {
        payload.widget_base_url = normalizeAssistantEndpoint(value('widget_base_url'));
        if (!payload.widget_base_url) throw new Error('请填写 IP:端口');
        if (!value('access_key') || !value('secret_key')) throw new Error('请填写用户名和密码');
        delete payload.entry_url;
      }
      if (editing) {
        await postJson(`/api/assistants/${id}/update/`, payload);
        toast('智能助手配置已更新');
      } else {
        await postJson('/api/assistants/create/', payload);
        toast('智能助手配置已创建');
      }
      setTimeout(() => location.reload(), 600);
    });
    const dialog = document.getElementById('formDialog');
    dialog._assistantRecord = record || null;
    const typeSelect = dialog.querySelector('[name="assistant_type"]');
    const modeSelect = dialog.querySelector('[name="embed_mode"]');
    const generalPanel = dialog.querySelector('#assistantGeneralFields');
    const sqlbotPanel = dialog.querySelector('#assistantSqlbotFields');
    const extra = document.getElementById('dialogExtraActions');
    let testButton = null;
    if (extra) {
      testButton = document.createElement('button');
      testButton.type = 'button';
      testButton.className = 'secondary-button';
      testButton.textContent = '测试连接';
      testButton.addEventListener('click', () => testAssistantConnection(editing ? id : null));
      extra.appendChild(testButton);
    }
    if (record) {
      fillDialogFields(record);
      if (typeSelect && !Array.from(typeSelect.options).some((option) => option.value === typeSelect.value)) {
        typeSelect.value = 'general';
      }
      if (modeSelect && !Array.from(modeSelect.options).some((option) => option.value === modeSelect.value)) {
        modeSelect.value = 'widget';
      }
      const secretField = dialog.querySelector('[name="secret_key"]');
      if (secretField && record.secret_key_configured) secretField.placeholder = '已配置，留空保持不变';
    }
    let activeType = typeSelect?.value || 'general';
    const clearPanel = (panel) => {
      if (!panel) return;
      panel.querySelectorAll('input, select').forEach((field) => {
        field.value = field.tagName === 'SELECT' ? (field.querySelector('option')?.value || '') : '';
      });
    };
    const applyType = (clear) => {
      const assistantType = typeSelect?.value || 'general';
      const isGeneral = assistantType === 'general';
      if (generalPanel) generalPanel.hidden = !isGeneral;
      if (sqlbotPanel) sqlbotPanel.hidden = isGeneral;
      if (testButton) testButton.hidden = isGeneral;
      if (clear && assistantType !== activeType) {
        clearPanel(isGeneral ? sqlbotPanel : generalPanel);
      }
      activeType = assistantType;
    };
    typeSelect?.addEventListener('change', () => applyType(true));
    applyType(false);
  }

  window.openAssistantCreate = function () {
    openAssistantForm(null, 'create');
  };

  window.openAssistantEdit = async function (assistantId) {
    try {
      const result = await getJson(`/api/assistants/${assistantId}/detail/`);
      openAssistantForm(result.data, 'edit', assistantId, result.data.limited);
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  window.confirmAssistantDelete = async function (assistantId, name) {
    if (!window.confirm(`确定删除智能助手「${name}」吗？此操作不可恢复。`)) return;
    try {
      await postJson(`/api/assistants/${assistantId}/delete/`, {});
      toast('智能助手已删除');
      setTimeout(() => location.reload(), 600);
    } catch (error) {
      toast(error.message, 'error');
    }
  };

  window.toggleAssistantEnabled = async function (assistantId, input) {
    const enabled = input.checked;
    input.disabled = true;
    try {
      const result = await postJson(`/api/assistants/${assistantId}/toggle/`, {enabled});
      const card = input.closest('article');
      if (card) {
        card.classList.toggle('assistant-card-enabled', result.enabled);
        card.classList.toggle('assistant-card-disabled', !result.enabled);
        const status = card.querySelector('.assistant-status');
        if (status) status.classList.toggle('muted', !result.enabled);
        const label = card.querySelector('.assistant-enabled-label');
        if (label) {
          label.textContent = result.enabled ? '已启用' : '已停用';
          label.classList.toggle('muted', !result.enabled);
        }
      }
      input.title = result.enabled ? '点击停用' : '点击启用';
      toast(enabled ? '智能助手已启用' : '智能助手已停用');
    } catch (error) {
      input.checked = !enabled;
      toast(error.message, 'error');
    } finally {
      input.disabled = false;
    }
  };
  function assistantCredentialPayload(assistantId) {
    const dialog = document.getElementById('formDialog');
    const payload = {
      embed_mode: dialog.querySelector('[name="embed_mode"]')?.value || 'widget',
      widget_base_url: normalizeAssistantEndpoint(dialog.querySelector('[name="widget_base_url"]')?.value),
      access_key: dialog.querySelector('[name="access_key"]')?.value || '',
      secret_key: dialog.querySelector('[name="secret_key"]')?.value || '',
    };
    if (assistantId) payload.assistant_id = assistantId;
    return payload;
  }

  function connectionErrorMessage(error) {
    return `连接错误，错误内容：${error.message}`;
  }

  window.testAssistantConnection = async function (assistantId) {
    try {
      const result = await postJson('/api/assistants/test-credentials/', assistantCredentialPayload(assistantId));
      const datasources = Array.isArray(result.results) ? result.results : [];
      toast(`连接成功，可用数据源 ${datasources.length} 个`);
    } catch (error) {
      toast(connectionErrorMessage(error), 'error');
    }
  };

  window.openSqlbotConsole = async function (assistantId, name) {
    openFormDialog(`${name} · SQLBot 问数`, `
      <div class="form-grid">
        <label>数据源<select name="datasource_id"><option value="">自动选择</option></select></label>
        <label>语言<select name="lang"><option value="zh-CN">简体中文</option><option value="zh-TW">繁体中文</option><option value="en">English</option></select></label>
      </div>
      <label>提问<textarea name="question" rows="4" placeholder="例如：统计每个数据源的表数量" required></textarea></label>
      <pre id="sqlbotResult" class="sqlbot-result">请先输入问题，然后点击“提问”。</pre>
    `, async () => {
      const dialog = document.getElementById('formDialog');
      const question = dialog.querySelector('[name="question"]').value.trim();
      if (!question) throw new Error('请输入提问内容');
      const resultEl = dialog.querySelector('#sqlbotResult');
      resultEl.textContent = '正在查询，请稍候…';
      const result = await postJson(`/api/assistants/${assistantId}/sqlbot/ask/`, {
        question,
        datasource_id: dialog.querySelector('[name="datasource_id"]').value,
        lang: dialog.querySelector('[name="lang"]').value,
        chat_id: dialog._sqlbotChatId,
      });
      dialog._sqlbotChatId = result.chat_id;
      resultEl.textContent = JSON.stringify(result.data, null, 2);
      toast('查询完成');
    });
    const dialog = document.getElementById('formDialog');
    dialog._manualSubmit = true;
    dialog._sqlbotChatId = null;
    document.getElementById('dialogSubmit').textContent = '提问';
    try {
      const result = await postJson(`/api/assistants/${assistantId}/sqlbot/datasources/`, {});
      const select = dialog.querySelector('[name="datasource_id"]');
      (result.results || []).forEach((item) => {
        const option = document.createElement('option');
        option.value = item.id;
        option.textContent = `${item.name}（${item.type_name || item.type || '数据源'}）`;
        select.appendChild(option);
      });
    } catch (error) {
      toast(error.message, 'error');
    }
  };
  async function saveDashboardTemplate() {
    const dialog = document.getElementById('formDialog');
    const layout = {
      range: dialog.querySelector('[name="range"]')?.value,
      metrics: Array.from(dialog.querySelectorAll('[name="metric"]:checked')).map((item) => item.value),
    };
    await postJson('/api/dashboard/template/', {name:'我的看板', layout});
    localStorage.setItem('ipms-dashboard-layout', JSON.stringify(layout));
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

  window.openFormDialog = openFormDialog;
  window.formDataFromDialog = formDataFromDialog;
  window.fillDialogFields = fillDialogFields;
  window.configureRecordDialog = configureRecordDialog;
