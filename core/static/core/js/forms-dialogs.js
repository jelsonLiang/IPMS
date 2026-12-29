/*
 * 表单与对话框交互模块。集中管理表单对话框的打开、字段填充、记录保存与删除验证流程。
 * 同时实现合同头与明细、分页选择器、助手配置等弹窗逻辑。
 */

import {toast, postJson, postFormData, getJson, option, escapeHtml, selectOptions} from './core-utils.js';

  const DELETE_LABELS = {
    products: '产品', suppliers: '供应商', contracts: '合同', production: '生产订单',
    inbound: '入库单', outbound: '出库单', sales: '销售订单', warehouses: '仓库',
    customers: '客户',
  };

  window.openDeleteDialog = function (kind) {
    const ids = (window.getSelectedIds?.() || Array.from(document.querySelectorAll('.row-select:checked'))
      .map((input) => input.dataset.id)
      .filter(Boolean)).map(String);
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
        window.clearSelectedIds?.();
        toast(`${ids.join('、')} ${label}已成功删除`);
        window.markListStickyReload?.(); setTimeout(() => location.reload(), 900);
      } catch (error) {
        toast(error.message, 'error');
      }
    });
    document.getElementById('formDialog')._manualSubmit = true;
    document.getElementById('formDialog').classList.add('compact-dialog');
  };
  /**
   * 为标签或明细表头追加必填星号标记，避免重复添加。
   * @param {HTMLElement} element - 需要添加必填标记的标签或表头单元格。
   * @returns {void} 无返回值。
   */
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

  /**
   * 扫描范围内的必填控件，为对应标签和明细表头添加必填标记。
   * @param {HTMLElement} root - 查询范围，通常为对话框体或对话框元素。
   * @returns {void} 无返回值。
   */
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

  /**
   * 锁定对话框打开时的页面滚动，拦截对话框外的滚轮、触摸和翻页按键并固定滚动位置。
   * @param {HTMLDialogElement} dialog - 当前打开的表单对话框。
   * @returns {void} 无返回值。
   */
  function freezePageScroll(dialog) {
    unfreezePageScroll();
    const scroller = document.scrollingElement || document.documentElement;
    const lockedX = window.scrollX || scroller.scrollLeft || 0;
    const lockedY = window.scrollY || scroller.scrollTop || 0;
    /**
     * 判断事件目标是否位于表单对话框内部。
     * @param {EventTarget} target - 待判断的事件目标。
     * @returns {boolean} 位于对话框内返回 true，否则返回 false。
     */
    const inDialog = (target) => !!(target && target.closest && target.closest('#formDialog'));
    /**
     * 对话框外的滚轮事件处理，阻止默认滚动行为。
     * @param {WheelEvent} event - 滚轮事件对象。
     * @returns {void} 无返回值。
     */
    const onWheel = (event) => { if (!inDialog(event.target)) event.preventDefault(); };
    /**
     * 对话框外的触摸移动事件处理，阻止页面跟随手指滚动。
     * @param {TouchEvent} event - 触摸移动事件对象。
     * @returns {void} 无返回值。
     */
    const onTouch = (event) => { if (!inDialog(event.target)) event.preventDefault(); };
    /**
     * 拦截对话框外且非输入控件上的方向键、翻页键和空格键，避免页面滚动。
     * @param {KeyboardEvent} event - 键盘事件对象。
     * @returns {void} 无返回值。
     */
    const onKey = (event) => {
      if (inDialog(event.target) || event.target.matches && event.target.matches('input, textarea, select')) return;
      if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)) event.preventDefault();
    };
    /**
     * 检测到窗口滚动位置偏移时，将页面恢复至锁定时的坐标。
     * @returns {void} 无返回值。
     */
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

  /**
   * 移除对话框上保存的滚动锁定事件监听，恢复页面正常滚动。
   * @returns {void} 无返回值。
   */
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

  /**
   * 初始化并显示表单对话框，设置标题与内容、重置提交状态、标记必填项并锁定页面滚动。
   * @param {string} title - 对话框标题。
   * @param {string} body - 对话框主体的 HTML 字符串。
   * @param {Function} submit - 保存时执行的回调，存储为 dialog._submit。
   * @returns {void} 无返回值。
   */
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
    setupFormExtraction();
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
    customers: '客户管理', inventory: '库存管理', users: '用户与权限',
  };
  const RECORD_LABEL_KEYS = {
    product_id: 'product_name', supplier_bank_account: 'supplier_name',
    customer_id: 'customer_name', contract_id: 'contract_name', warehouses_id: 'warehouse_name',
  };
  const RECORD_DETAIL_FIELDS = {
    production: ['product_id', 'amount'], inbound: ['product_id', 'inbound_num'],
    sales: ['product_id', 'product_amount'],
    outbound: ['product_id', 'outbound_num'],
  };

  /**
   * 使用记录数据填充对话框字段，支持普通控件与分页选择器的值和标签回填。
   * @param {Object} data - 字段名到值的映射，details 字段会被跳过。
   * @param {HTMLElement} [scope] - 可选查询范围，默认使用整个表单对话框。
   * @returns {void} 无返回值。
   */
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
      const regionHost = Array.from(root.querySelectorAll(`[data-region-select][data-name="${name}"]`))
        .find((item) => !item.closest('[data-quick-add-panel]'));
      if (regionHost) {
        const text = value || '';
        regionHost.dataset.value = text;
        regionHost.dataset.label = text;
        const hidden = regionHost.querySelector('.ps-value');
        const search = regionHost.querySelector('.ps-search');
        if (hidden) hidden.value = text;
        if (search) search.value = text;
        return;
      }
      const field = Array.from(root.querySelectorAll(`[name="${name}"]`))
        .find((item) => !item.closest('[data-quick-add-panel]'));
      if (field && !field.disabled) field.value = value ?? '';
    });
  }

  /**
   * 配置记录查看或编辑模式，写入 dialog._record 并显示删除/修改或禁用表单控件。
   * @param {string} mode - 记录操作模式，如 edit 或 view。
   * @param {string} kind - 业务记录类型。
   * @param {string} id - 当前记录编号。
   * @returns {void} 无返回值。
   */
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
      document.querySelectorAll('#dialogBody input, #dialogBody select, #dialogBody textarea').forEach((field) => { field.disabled = true; });
    }
  }

  /**
   * 收集当前对话框的表单数据；合同类型额外汇总供应关系与合同约束明细及原始数据。
   * @param {string} kind - 业务记录类型。
   * @returns {Object} 待提交的记录数据对象。
   */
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

  /**
   * 打开紧凑型密码验证对话框，校验当前账号密码后调用验证成功回调。
   * @param {string} title - 对话框标题。
   * @param {string} note - 显示在对话框中的操作说明。
   * @param {Function} onVerified - 验证通过后接收密码的回调。
   * @returns {void} 无返回值。
   */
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
          window.markListStickyReload?.(); setTimeout(() => location.reload(), 900);
        } catch (error) {
          toast(error.message, 'error');
        }
      });
  };

  window.confirmRecordUpdate = function () {
    const dialog = document.getElementById('formDialog');
    if (!validatePagedSelects(dialog)) return;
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
          window.markListStickyReload?.(); setTimeout(() => location.reload(), 900);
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
      /**
       * 将展示值转义为 HTML，空值显示为破折号。
       * @param item - 待展示的原始值。
       * @returns {string} 转义后的展示文本。
       */
      const value = (item) => escapeHtml(item === undefined || item === null || item === '' ? '—' : item);
      /**
       * 将数量格式化为最多四位小数的本地化文本，无效值回退为展示值。
       * @param item - 待格式化的原始数量。
       * @returns {string} 按 zh-CN 最多四位小数的格式化结果。
       */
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
      } else if (['products', 'suppliers', 'warehouses', 'customers'].includes(kind)) {
        window.openSimpleCreate(title, result.data, mode, kind, id);
      } else {
        openRelationForm(title, result.data, mode, kind, id);
      }
    } catch (error) {
      toast(error.message, 'error');
    }
  };


  /**
   * 初始化范围内的分页选择器，绑定搜索、翻页、跳转与选项点击事件，并派发选择变更。
   * @param {HTMLElement} scope - 包含 data-paged-select 节点的查询范围。
   * @returns {void} 无返回值。
   */
  function bindPagedSelects(scope) {
    const dialog = document.getElementById('formDialog');
    scope.querySelectorAll('[data-paged-select]:not([data-bound])').forEach((host) => {
      host.dataset.bound = 'true';
      const kind = host.dataset.kind;
      const name = host.dataset.name;
      const [valueField, labelField] = {
        products: ['id', 'name'],
        suppliers: ['bank_account', 'name'],
        contracts: ['id', 'contract_name'],
        production: ['id', 'id'],
        warehouses: ['id', 'name'],
        sales: ['id', 'id'],
        customers: ['id', 'customer_name'],
      }[kind] || ['id', 'name'];
      const selectedValue = host.dataset.value || '';
      const selectedLabel = host.dataset.label || '';
      const placeholder = host.dataset.placeholder || '搜索并选择';
      const required = host.dataset.required === 'true';
      const dependsOn = host.dataset.dependsOn || '';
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
      let seq = 0;
      const pageSize = 10;

      /**
       * 读取当前分页选择器所依赖字段的值，用于按合同过滤联动选项。
       * @returns {string} 依赖字段的当前值。
       */
      function getDependencyValue() {
        if (!dependsOn) return '';
        const depHost = dialog.querySelector(`[data-paged-select][data-name="${dependsOn}"]`);
        const depHidden = depHost?.querySelector('.ps-value');
        if (depHidden) return depHidden.value || '';
        return dialog.querySelector(`[name="${dependsOn}"]`)?.value || '';
      }

      /**
       * 根据当前页和总页数渲染分页按钮窗口，并同步上一页、下一页与页码跳转控件。
       * @returns {void} 无返回值。
       */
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

      /**
       * 渲染分页选择器的选项列表，并为选项绑定选中后回填隐藏值和显示文本的交互。
       * @param {Object[]} rows - 接口返回的可选项数组。
       * @returns {void} 无返回值。
       */
      function renderResults(rows) {
        if (!rows.length) {
          results.innerHTML = '<div class="ps-empty">没有匹配的记录</div>';
          return;
        }
        results.innerHTML = rows.map((row) => `
          <button type="button" class="ps-option" data-id="${escapeHtml(row[valueField])}" data-label="${escapeHtml(row[labelField])}">
            <span>${escapeHtml(row[labelField])}</span><small>${escapeHtml(row[valueField])}${row.product_model ? ' · ' + escapeHtml(row.product_model) : ''}</small>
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

      /**
       * 按当前关键词与页码请求选项接口，更新结果列表和分页信息，失败时展示错误文本。
       * @returns {void} 无返回值。
       */
      async function load() {
        const depValue = dependsOn ? getDependencyValue() : '';
        if (dependsOn && !depValue) {
          total = 0;
          results.innerHTML = '<div class="ps-empty">请先选择合同</div>';
          renderPages();
          return;
        }
        const depParam = dependsOn ? `&contract_id=${encodeURIComponent(depValue)}` : '';
        const url = `/api/options/${kind}/?q=${encodeURIComponent(q)}&page=${page}&page_size=${pageSize}${depParam}`;
        const requestSeq = ++seq;
        try {
          const data = await getJson(url);
          if (requestSeq !== seq) return;
          total = data.total;
          page = data.page;
          renderResults(data.results);
          renderPages();
        } catch (error) {
          if (requestSeq !== seq) return;
          results.innerHTML = `<div class="ps-empty error">${escapeHtml(error.message)}</div>`;
        }
      }

      /**
       * 同步依赖联动状态：依赖为空时清空并禁用，依赖就绪时启用并按需刷新候选。
       * @param {boolean} [clearSelection=false] - 是否清空已选值（用户主动切换依赖时为 true）。
       * @returns {void} 无返回值。
       */
      function syncDependency(clearSelection = false) {
        if (!dependsOn) return;
        const depValue = getDependencyValue();
        if (clearSelection) {
          valueInput.value = '';
          searchInput.value = '';
          q = '';
          page = 1;
          total = 0;
        }
        clearTimeout(timer);
        seq += 1;
        results.dataset.loaded = '';
        menu.hidden = true;
        if (!depValue) {
          searchInput.disabled = true;
          results.innerHTML = '<div class="ps-empty">请先选择合同</div>';
          renderPages();
          return;
        }
        searchInput.disabled = false;
        results.dataset.loaded = 'true';
        load();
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
        refreshDependents(dialog, name, true);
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
      if (dialog._paged) dialog._paged.push({load, syncDependency, dependsOn});
      if (dependsOn) syncDependency(false);
    });
    if (!dialog._dependencyBound) {
      dialog._dependencyBound = true;
      dialog.addEventListener('pagedchange', (event) => {
        refreshDependents(dialog, event.target?.dataset?.name, true);
      });
    }
  }

  /**
   * 按来源字段刷新依赖它的分页选择器，切换合同时清空已选值、未选合同时清空并禁用。
   * @param {HTMLElement} dialog - 表单对话框元素。
   * @param {string} sourceName - 触发变化的字段名。
   * @param {boolean} clearSelection - 是否清空已选值。
   * @returns {void} 无返回值。
   */
  function refreshDependents(dialog, sourceName, clearSelection) {
    if (!sourceName || !dialog._paged) return;
    dialog._paged.forEach((entry) => {
      if (entry.dependsOn === sourceName) entry.syncDependency(clearSelection);
    });
  }

  /**
   * 校验范围内必填分页选择器是否已从结果中选中，未选中时提示并聚焦搜索框。
   * @param {HTMLElement} [scope] - 查询范围，默认使用整个表单对话框。
   * @returns {boolean} 全部有效返回 true，否则返回 false。
   */
  function validatePagedSelects(scope) {
    const root = scope || document.getElementById('formDialog');
    const hosts = Array.from(root.querySelectorAll(
      '[data-paged-select][data-required="true"], [data-region-select][data-required="true"]'
    )).filter((host) => !host.closest('[data-quick-add-panel]'));
    const invalid = hosts.find((host) => {
      if (host.querySelector('.ps-value')?.value) return false;
      if (host.hasAttribute('data-region-select')) return true;
      return !host.querySelector('.ps-search')?.disabled;
    });
    if (!invalid) return true;
    const label = invalid.dataset.label || '';
    const regionLabel = invalid.hasAttribute('data-region-select')
      ? ({'省': '省份', '市': '城市'}[label] || label)
      : label;
    toast(regionLabel ? `请先从搜索结果中选择${regionLabel}` : '请先从搜索结果中选择一项', 'error');
    invalid.querySelector('.ps-search')?.focus();
    return false;
  }

  const REGION_FIELD_PLACEHOLDERS = {
    address_province: '搜索并选择省',
    address_city: '搜索并选择市',
    address_district: '搜索并选择区/县',
  };
  const REGION_PARENTS = {address_city: 'address_province', address_district: 'address_city'};
  const REGION_PARENT_HINTS = {address_city: '请先选择省份', address_district: '请先选择城市'};
  const REGION_PAGE_SIZE = 10;

  /**
   * 生成单个省市区级联分页选择器字段 HTML。
   * @param {string} name - 字段名，可选 address_province、address_city、address_district。
   * @param {string} label - 字段展示标签。
   * @returns {string} 包含标签、隐藏值、搜索框与分页下拉的 HTML 字符串。
   */
  function regionFieldHtml(name, label) {
    const placeholder = REGION_FIELD_PLACEHOLDERS[name];
    return `<label>${label}<span data-region-select data-name="${name}" data-label="${label}" data-required="true" data-placeholder="${placeholder}">
      <div class="paged-select">
        <input type="hidden" name="${name}" class="ps-value" value="">
        <input type="text" class="ps-search" value="" placeholder="${placeholder}" autocomplete="off" data-required="true">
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
      </div>
    </span></label>`;
  }

  /**
   * 生成客户新增/编辑表单字段 HTML，供客户管理弹窗与销售订单弹窗内快捷新增共用。
   * @returns {string} 客户表单字段 HTML 字符串。
   */
  function customerFormHtml() {
    return `<div class="form-grid customer-form-grid">
      <label class="c-col-full">客户名称<input name="customer_name" maxlength="60" required></label>
      ${regionFieldHtml('address_province', '省')}
      ${regionFieldHtml('address_city', '市')}
      ${regionFieldHtml('address_district', '区/县')}
      <label class="c-col-full">详细地址<textarea name="address_details" rows="2" maxlength="255" placeholder="填写客户详细地址" required></textarea></label>
      <label>联系人<input name="customer_person" maxlength="60" required></label>
      <label>联系电话<input name="number" maxlength="32" required></label>
    </div>`;
  }
  window.customerFormHtml = customerFormHtml;

  /**
   * 绑定作用域内的省市区三级联动分页选择器：支持关键词搜索、分页翻页、上下级联动与旧值回显。
   * @param {HTMLElement} scope - 包含三个地区选择器的对话框体或快捷新增面板。
   * @returns {void} 无返回值。
   */
  window.bindRegionSelects = function (scope) {
    if (!scope) return;
    const fields = ['address_province', 'address_city', 'address_district'];
    const ui = {};
    fields.forEach((field) => {
      const host = scope.querySelector(`[data-region-select][data-name="${field}"]`);
      if (!host) return;
      ui[field] = {
        field,
        host,
        hidden: host.querySelector('.ps-value'),
        search: host.querySelector('.ps-search'),
        menu: host.querySelector('.ps-menu'),
        results: host.querySelector('.ps-results'),
        pages: host.querySelector('.ps-pages'),
        prev: host.querySelector('.ps-prev'),
        next: host.querySelector('.ps-next'),
        jump: host.querySelector('.ps-jump'),
        go: host.querySelector('.ps-go'),
        q: '',
        page: 1,
        total: 0,
        timer: null,
        seq: 0,
        loaded: false,
        readonly: Boolean(host.querySelector('.ps-search')?.disabled),
      };
    });
    if (!ui.address_province || ui.address_province.host.dataset.regionBound) return;
    fields.forEach((field) => { if (ui[field]) ui[field].host.dataset.regionBound = 'true'; });

    const positionMenu = (item) => {
      if (!item.menu || item.menu.hidden) return;
      const container = item.host.closest('.dialog-body');
      const hostRect = item.host.getBoundingClientRect();
      const bounds = container
        ? container.getBoundingClientRect()
        : {top: 0, bottom: window.innerHeight};
      const spaceBelow = bounds.bottom - hostRect.bottom - 10;
      const spaceAbove = hostRect.top - bounds.top - 10;
      const openUp = spaceBelow < 220 && spaceAbove > spaceBelow;
      item.menu.classList.toggle('ps-menu-up', openUp);
      const available = Math.max(80, openUp ? spaceAbove : spaceBelow);
      item.results.style.maxHeight = `${Math.max(70, Math.min(190, available - 46))}px`;
    };

    const renderPages = (item) => {
      const totalPages = Math.max(1, Math.ceil(item.total / REGION_PAGE_SIZE));
      if (item.page > totalPages) item.page = totalPages;
      let start = Math.max(1, item.page - 2);
      let end = Math.min(totalPages, start + 4);
      start = Math.max(1, end - 4);
      item.pages.innerHTML = '';
      for (let number = start; number <= end; number += 1) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'ps-page' + (number === item.page ? ' current' : '');
        button.textContent = number;
        button.addEventListener('mousedown', (event) => {
          event.preventDefault();
          item.page = number;
          load(item.field);
        });
        item.pages.appendChild(button);
      }
      item.prev.disabled = item.page <= 1;
      item.next.disabled = item.page >= totalPages;
      item.jump.value = item.page;
      item.jump.max = totalPages;
    };

    async function resolveRegionId(field) {
      const item = ui[field];
      if (!item) return '';
      const value = item.hidden?.value || '';
      if (!value) return '';
      if (item.host.dataset.regionId) return item.host.dataset.regionId;
      const parentField = REGION_PARENTS[field] || '';
      let pid = '';
      if (parentField) {
        pid = await resolveRegionId(parentField);
        if (!pid) return '';
      }
      try {
        const url = `/api/options/regions/?q=${encodeURIComponent(value)}&page=1&page_size=50`
          + (pid ? `&pid=${encodeURIComponent(pid)}` : '');
        const data = await getJson(url);
        const match = (data.results || []).find((row) => row.name === value);
        if (match) item.host.dataset.regionId = String(match.id);
      } catch (error) {
        return '';
      }
      return item.host.dataset.regionId || '';
    }

    function renderResults(item, rows) {
      if (!rows.length) {
        item.results.innerHTML = '<div class="ps-empty">没有匹配的记录</div>';
        positionMenu(item);
        return;
      }
      item.results.innerHTML = rows.map((row) => `
        <button type="button" class="ps-option" data-id="${escapeHtml(row.id)}" data-label="${escapeHtml(row.name)}">
          <span>${escapeHtml(row.name)}</span>
        </button>`).join('');
      item.results.querySelectorAll('.ps-option').forEach((button) => {
        button.addEventListener('mousedown', (event) => {
          event.preventDefault();
          selectRegion(item.field, button.dataset.id, button.dataset.label);
        });
      });
      positionMenu(item);
    }

    async function load(field) {
      const item = ui[field];
      if (!item) return;
      const requestSeq = ++item.seq;
      let pid = '';
      const parentField = REGION_PARENTS[field] || '';
      if (parentField) {
        const parentValue = ui[parentField]?.hidden?.value || '';
        if (!parentValue) {
          item.total = 0;
          item.results.innerHTML = `<div class="ps-empty">${REGION_PARENT_HINTS[field]}</div>`;
          renderPages(item);
          positionMenu(item);
          return;
        }
        pid = await resolveRegionId(parentField);
        if (requestSeq !== item.seq) return;
        if (!pid) {
          item.total = 0;
          item.results.innerHTML = '<div class="ps-empty">未匹配到上级地区，请重新选择</div>';
          renderPages(item);
          positionMenu(item);
          return;
        }
      }
      const pidParam = pid ? `&pid=${encodeURIComponent(pid)}` : '';
      const url = `/api/options/regions/?q=${encodeURIComponent(item.q)}&page=${item.page}`
        + `&page_size=${REGION_PAGE_SIZE}${pidParam}`;
      try {
        const data = await getJson(url);
        if (requestSeq !== item.seq) return;
        item.total = Number(data.total) || 0;
        item.page = Number(data.page) || 1;
        renderResults(item, data.results || []);
        renderPages(item);
      } catch (error) {
        if (requestSeq !== item.seq) return;
        item.results.innerHTML = `<div class="ps-empty error">${escapeHtml(error.message)}</div>`;
        positionMenu(item);
      }
    }

    function clearField(field) {
      const item = ui[field];
      if (!item || item.readonly) return;
      clearTimeout(item.timer);
      item.hidden.value = '';
      item.search.value = '';
      delete item.host.dataset.regionId;
      item.q = '';
      item.page = 1;
      item.total = 0;
      item.loaded = false;
      item.seq += 1;
      item.menu.hidden = true;
      item.menu.classList.remove('ps-menu-up');
      item.results.style.maxHeight = '';
      item.results.innerHTML = '<div class="ps-empty">输入关键词搜索，或翻页浏览</div>';
      renderPages(item);
    }

    function syncFieldState(field) {
      const item = ui[field];
      if (!item || item.readonly) return;
      const parentField = REGION_PARENTS[field];
      if (!parentField) return;
      const parentValue = ui[parentField]?.hidden?.value || '';
      if (parentValue) {
        item.search.disabled = false;
        item.search.placeholder = REGION_FIELD_PLACEHOLDERS[field];
        if (!item.results.querySelector('.ps-option')) {
          item.results.innerHTML = '<div class="ps-empty">输入关键词搜索，或翻页浏览</div>';
        }
      } else {
        item.search.disabled = true;
        item.search.placeholder = REGION_PARENT_HINTS[field];
        item.menu.hidden = true;
        item.loaded = false;
        item.total = 0;
        item.seq += 1;
        item.results.innerHTML = `<div class="ps-empty">${REGION_PARENT_HINTS[field]}</div>`;
        renderPages(item);
      }
    }

    function clearDescendants(field) {
      fields.forEach((child) => {
        if ((REGION_PARENTS[child] || '') !== field) return;
        clearField(child);
        clearDescendants(child);
        syncFieldState(child);
      });
    }

    function selectRegion(field, id, label) {
      const item = ui[field];
      if (!item || item.readonly) return;
      item.hidden.value = label;
      item.search.value = label;
      item.host.dataset.regionId = String(id ?? '');
      item.q = '';
      item.page = 1;
      item.loaded = false;
      item.menu.hidden = true;
      clearDescendants(field);
    }

    fields.forEach((field) => {
      const item = ui[field];
      if (!item || item.readonly) return;
      const parentField = REGION_PARENTS[field];
      if (parentField && !(ui[parentField]?.hidden?.value || '')) {
        item.search.disabled = true;
        item.search.placeholder = REGION_PARENT_HINTS[field];
        item.results.innerHTML = `<div class="ps-empty">${REGION_PARENT_HINTS[field]}</div>`;
      }
      item.search.addEventListener('focus', () => {
        if (item.search.disabled) return;
        item.menu.hidden = false;
        positionMenu(item);
        if (!item.loaded) {
          item.loaded = true;
          load(field);
        }
      });
      item.search.addEventListener('click', () => {
        if (item.search.disabled || !item.menu.hidden) return;
        item.menu.hidden = false;
        positionMenu(item);
        if (!item.loaded) {
          item.loaded = true;
          load(field);
        }
      });
      item.search.addEventListener('input', () => {
        if (item.readonly) return;
        item.hidden.value = '';
        delete item.host.dataset.regionId;
        clearDescendants(field);
        item.menu.hidden = false;
        clearTimeout(item.timer);
        item.timer = setTimeout(() => {
          item.q = item.search.value.trim();
          item.page = 1;
          item.loaded = true;
          positionMenu(item);
          load(field);
        }, 300);
      });
      item.search.addEventListener('blur', () => setTimeout(() => { item.menu.hidden = true; }, 180));
      item.prev.addEventListener('mousedown', (event) => {
        event.preventDefault();
        if (item.page > 1) { item.page -= 1; load(field); }
      });
      item.next.addEventListener('mousedown', (event) => {
        event.preventDefault();
        if (item.page * REGION_PAGE_SIZE < item.total) { item.page += 1; load(field); }
      });
      item.go.addEventListener('mousedown', (event) => {
        event.preventDefault();
        const totalPages = Math.max(1, Math.ceil(item.total / REGION_PAGE_SIZE));
        item.page = Math.max(1, Math.min(Number(item.jump.value) || 1, totalPages));
        load(field);
      });
      renderPages(item);
    });

    scope._regionApi = {
      reset() {
        fields.forEach((field) => {
          clearField(field);
          const item = ui[field];
          if (!item || item.readonly) return;
          item.search.disabled = false;
          item.search.placeholder = REGION_FIELD_PLACEHOLDERS[field];
        });
        syncFieldState('address_city');
        syncFieldState('address_district');
      },
    };
  };

  /**
   * 在销售订单弹窗内绑定客户快捷新增：展开表单、提交创建接口并自动选中新客户。
   * @param {HTMLElement} dialog - 表单对话框元素。
   * @returns {void} 无返回值。
   */
  function bindCustomerQuickAdd(dialog) {
    const trigger = dialog.querySelector('[data-customer-quick-add]');
    const panel = dialog.querySelector('[data-customer-quick-add-panel]');
    if (!trigger || !panel || panel.dataset.bound) return;
    panel.dataset.bound = 'true';
    if (dialog._record?.mode === 'view') {
      trigger.hidden = true;
      panel.hidden = true;
      return;
    }
    const customerHost = dialog.querySelector('[data-paged-select][data-name="customer_id"]');
    window.bindRegionSelects(panel);
    const resetPanel = () => {
      panel.querySelectorAll('input, textarea').forEach((field) => { field.value = ''; });
      panel._regionApi?.reset();
    };
    const togglePanel = (show) => {
      panel.hidden = !show;
    };
    trigger.addEventListener('click', () => {
      const show = panel.hidden;
      if (!show) resetPanel();
      togglePanel(show);
      if (show) panel.querySelector('[name="customer_name"]')?.focus();
    });
    panel.querySelector('[data-customer-quick-add-cancel]')?.addEventListener('click', () => {
      resetPanel();
      togglePanel(false);
    });
    const saveButton = panel.querySelector('[data-customer-quick-add-save]');
    saveButton?.addEventListener('click', async () => {
      const payload = {kind: '客户管理'};
      for (const [name, label] of [
        ['customer_name', '客户名称'], ['address_province', '省'], ['address_city', '市'],
        ['address_district', '区/县'], ['address_details', '详细地址'], ['customer_person', '联系人'],
        ['number', '联系电话'],
      ]) {
        const field = panel.querySelector(`[name="${name}"]`);
        const value = (field?.value || '').trim();
        if (!value) {
          toast(`请填写${label}`, 'error');
          (field?.classList.contains('ps-value')
            ? field.closest('[data-region-select]')?.querySelector('.ps-search')
            : field)?.focus();
          return;
        }
        payload[name] = value;
      }
      saveButton.disabled = true;
      try {
        const result = await postJson('/api/master/create/', payload);
        if (customerHost) {
          customerHost.dataset.value = String(result.id ?? '');
          customerHost.dataset.label = result.customer_name || '';
          const hidden = customerHost.querySelector('.ps-value');
          const search = customerHost.querySelector('.ps-search');
          if (hidden) hidden.value = String(result.id ?? '');
          if (search) search.value = result.customer_name || '';
          customerHost.dispatchEvent(new CustomEvent('pagedchange', {
            detail: {id: result.id, label: result.customer_name}, bubbles: true,
          }));
        }
        resetPanel();
        panel.hidden = true;
        toast(`客户「${result.customer_name}」已新增并选中`);
      } catch (error) {
        toast(error.message, 'error');
      } finally {
        saveButton.disabled = false;
      }
    });
  }

  /**
   * 展开销售订单内的新增客户区域，并按识别到的客户资料整体回填字段。
   * @param {HTMLElement} panel - 新增客户区域面板元素。
   * @param {Object} profile - 识别出的客户资料字段映射。
   * @returns {void} 无返回值。
   */
  function fillCustomerQuickAdd(panel, profile) {
    if (!panel || !profile) return;
    panel.querySelectorAll('input, textarea').forEach((field) => { field.value = ''; });
    panel._regionApi?.reset();
    fillDialogFields(profile, panel);
    panel.querySelectorAll('[data-region-select] .ps-search').forEach((input) => {
      input.disabled = false;
    });
    panel.hidden = false;
    panel.querySelector('[name="customer_name"]')?.focus();
  }

  /**
   * 根据字段标签生成可添加明细行的明细表格 HTML。
   * @param {Object[]} fields - 明细字段数组，每项包含 label。
   * @returns {string} 明细表格的 HTML 字符串。
   */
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

  /**
   * 删除按钮所在的那一行明细记录。
   * @param {HTMLElement} button - 位于明细行内的删除按钮。
   * @returns {void} 无返回值。
   */
  window.removeDetail = function (button) {
    button.closest('.detail-row')?.remove();
  };

  /**
   * 打开表单对话框并绑定其中的分页选择器。
   * @param {string} title - 对话框标题。
   * @param {string} body - 对话框主体的 HTML 字符串。
   * @param {Function} submit - 保存时执行的回调。
   * @returns {void} 无返回值。
   */
  function openRelationDialog(title, body, submit) {
    openFormDialog(title, body, submit);
    bindPagedSelects(document.getElementById('formDialog'));
  }

  const productCell = '<span data-paged-select data-kind="products" data-name="product_id" data-required="true" data-placeholder="搜索产品"></span>';
  const supplierCell = '<span data-paged-select data-kind="suppliers" data-name="supplier_bank_account" data-required="true" data-placeholder="搜索供应商"></span>';
  const contractCell = '<span data-paged-select data-kind="contracts" data-name="contract_id" data-required="true" data-placeholder="搜索合同"></span>';
  const productionSupplierCell = '<span data-paged-select data-kind="suppliers" data-name="supplier_bank_account" data-depends-on="contract_id" data-required="true" data-placeholder="搜索供应商"></span>';
  const productionProductCell = '<span data-paged-select data-kind="products" data-name="product_id" data-depends-on="contract_id" data-required="true" data-placeholder="搜索产品"></span>';
  const inboundProductionCell = '<span data-paged-select data-kind="production" data-name="production_order_id" data-required="true" data-placeholder="搜索生产订单"></span>';
  const inboundWarehouseCell = '<span data-paged-select data-kind="warehouses" data-name="warehouses_id" data-required="true" data-placeholder="搜索仓库"></span>';
  const outboundSalesCell = '<span data-paged-select data-kind="sales" data-name="sale_order_id" data-required="true" data-placeholder="搜索销售订单"></span>';
  const customerCell = '<span data-paged-select data-kind="customers" data-name="customer_id" data-required="true" data-placeholder="搜索客户"></span>';

  /**
   * 新增入库单时，选中生产订单后自动带出该订单的产品明细。
   * @param {HTMLElement} dialog - 表单对话框元素。
   * @returns {void} 无返回值。
   */
  function bindInboundProductionDetails(dialog) {
    const host = dialog.querySelector('[data-paged-select][data-name="production_order_id"]');
    const bodyHost = dialog.querySelector('.detail-body[data-template]');
    if (!host || !bodyHost) return;
    let seq = 0;
    const clearDetails = () => { bodyHost.innerHTML = ''; };
    host.addEventListener('pagedchange', async (event) => {
      const productionId = event.detail?.id || '';
      const current = ++seq;
      clearDetails();
      if (!productionId) return;
      bodyHost.innerHTML = '<div class="dialog-note">加载中…</div>';
      try {
        const result = await getJson(`/api/records/production/${encodeURIComponent(productionId)}/`);
        if (current !== seq) return;
        const details = result?.data?.details || [];
        clearDetails();
        if (!details.length) {
          toast('该生产订单暂无产品明细', 'error');
          return;
        }
        details.forEach((detail) => {
          const row = document.createElement('div');
          row.className = 'detail-row';
          row.draggable = true;
          row.innerHTML = bodyHost.dataset.template;
          bodyHost.appendChild(row);
          bindPagedSelects(row);
          fillDialogFields({
            product_id: detail.product_id,
            product_name: detail.product_name,
            inbound_num: detail.amount,
          }, row);
        });
      } catch (error) {
        if (current !== seq) return;
        clearDetails();
        toast(error.message, 'error');
      }
    });
    host.querySelector('.ps-search')?.addEventListener('input', () => {
      seq += 1;
      clearDetails();
    });
  }

  /**
   * 新增出库单时，选中销售订单后自动带出该订单的产品明细。
   * @param {HTMLElement} dialog - 表单对话框元素。
   * @returns {void} 无返回值。
   */
  function bindSalesOutboundDetails(dialog) {
    const host = dialog.querySelector('[data-paged-select][data-name="sale_order_id"]');
    const bodyHost = dialog.querySelector('.detail-body[data-template]');
    if (!host || !bodyHost) return;
    let seq = 0;
    const clearDetails = () => { bodyHost.innerHTML = ''; };
    host.addEventListener('pagedchange', async (event) => {
      const salesId = event.detail?.id || '';
      const current = ++seq;
      clearDetails();
      if (!salesId) return;
      bodyHost.innerHTML = '<div class="dialog-note">加载中…</div>';
      try {
        const result = await getJson(`/api/records/sales/${encodeURIComponent(salesId)}/`);
        if (current !== seq) return;
        const details = result?.data?.details || [];
        clearDetails();
        if (!details.length) {
          toast('该销售订单暂无产品明细', 'error');
          return;
        }
        details.forEach((detail) => {
          const row = document.createElement('div');
          row.className = 'detail-row';
          row.draggable = true;
          row.innerHTML = bodyHost.dataset.template;
          bodyHost.appendChild(row);
          bindPagedSelects(row);
          fillDialogFields({
            product_id: detail.product_id,
            product_name: detail.product_name,
            outbound_num: detail.product_amount,
          }, row);
        });
      } catch (error) {
        if (current !== seq) return;
        clearDetails();
        toast(error.message, 'error');
      }
    });
    host.querySelector('.ps-search')?.addEventListener('input', () => {
      seq += 1;
      clearDetails();
    });
  }

  window.openRelationForm = async function (title, record, mode, kind, id) {
    try {
      const suffix = mode === 'view' ? '（查看）' : mode === 'edit' ? '（编辑）' : '';
      /**
       * 打开带查看或编辑后缀的关系型表单，回填主记录与明细并配置记录操作按钮。
       * @param {string} dialogTitle - 基础对话框标题。
       * @param {string} body - 对话框主体的 HTML 字符串。
       * @param {Function} submit - 保存时执行的回调。
       * @returns {void} 无返回值。
       */
      const showRelation = (dialogTitle, body, submit) => {
        openRelationDialog(dialogTitle + suffix, !record ? withFormExtraction(body) : body, submit);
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
        refreshDependents(document.getElementById('formDialog'), 'contract_id', false);
        configureRecordDialog(mode, kind, id);
      };
      if (title.includes('生产')) {
        showRelation('新增生产订单', `
          <div class="form-grid production-form-grid">
            <label>生产订单编号<input name="id" required></label>
            <label>合同${contractCell}</label>
            <label>供应商${productionSupplierCell}</label>
            <label>签发时间<input type="date" name="sign_date" required></label>
            <label>协定交付时间<input type="date" name="agreement_delivery_time" required></label>
            <label>交付地点<input name="delivery_point"></label>
            <label>生产签发人<input name="consignor"></label>
            <label>复核人<input name="reviewer"></label>
            <label>受托人<input name="consignee"></label>
          </div>
          <div class="detail-table">
            <div class="detail-head"><span>产品</span><span>生产数量</span><span></span></div>
            <div class="detail-body" data-template='${productionProductCell}<input name="amount" type="number" min="0.0001" step="0.0001" required><button type="button" class="remove-detail" onclick="removeDetail(this)">删除</button>'></div>
            <button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button>
          </div>
        `, submitProduction);
      } else if (title.includes('入库')) {
        showRelation('新增入库单', `
          <div class="form-grid inbound-form-grid">
            <label>生产订单${inboundProductionCell}</label>
            <label>入库时间<input type="date" name="inbound_time" required></label>
            <label>仓库${inboundWarehouseCell}</label>
            <label>送货人<input name="delivery_person"></label>
            <label>送货人联系方式<input name="delivery_person_number"></label>
            <label>收货人<input name="consignee"></label>
            <label>收货复核人<input name="reviewer"></label>
          </div>
          <div class="detail-table"><div class="detail-head"><span>产品</span><span>入库数量</span><span></span></div>
            <div class="detail-body" data-template='${productCell}<input name="inbound_num" type="number" min="0.0001" step="0.0001" required><button type="button" class="remove-detail" onclick="removeDetail(this)">删除</button>'></div>
            <button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button>
          </div>
        `, submitInbound);
        if (!record) bindInboundProductionDetails(document.getElementById('formDialog'));
      } else if (title.includes('销售')) {
        showRelation('新增销售订单', `
          <div class="form-grid sales-form-grid">
            <label>销售订单编号<input name="id" required></label>
            <label>客户<div class="customer-pick">${customerCell}<button type="button" class="secondary-button customer-quick-add" data-customer-quick-add>＋新增客户</button></div></label>
            <label>下单时间<input type="date" name="sales_date" required></label>
            <label>开票时间<input type="date" name="invoice_date"></label>
            <label>完成时间<input type="date" name="done_date"></label>
          </div>
          <div class="quick-add-panel" data-quick-add-panel data-customer-quick-add-panel hidden>
            <div class="quick-add-title">新增客户</div>
            ${customerFormHtml()}
            <div class="quick-add-actions">
              <button type="button" class="secondary-button" data-customer-quick-add-cancel>取消</button>
              <button type="button" class="primary-button" data-customer-quick-add-save>保存并选中</button>
            </div>
          </div>
          <div class="detail-table"><div class="detail-head"><span>产品</span><span>销售数量</span><span></span></div>
            <div class="detail-body" data-template='${productCell}<input name="product_amount" type="number" min="0.0001" step="0.0001" required><button type="button" class="remove-detail" onclick="removeDetail(this)">删除</button>'></div>
            <button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button>
          </div>
        `, submitSales);
        bindCustomerQuickAdd(document.getElementById('formDialog'));
      } else if (title.includes('出库')) {
        showRelation('新增出库单', `
          <div class="form-grid outbound-form-grid">
            <label>销售订单${outboundSalesCell}</label>
            <label>出库时间<input type="date" name="outbound_time" required></label>
            <label>收货人<input name="consignee"></label>
            <label>收货人电话<input name="consignee_number"></label>
            <label>发货人<input name="consigner"></label>
            <label>发货复核人<input name="reviewer"></label>
          </div>
          <div class="detail-table"><div class="detail-head"><span>产品</span><span>数量</span><span></span></div>
            <div class="detail-body" data-template='${productCell}<input name="outbound_num" type="number" min="0.0001" step="0.0001" required><button type="button" class="remove-detail" onclick="removeDetail(this)">删除</button>'></div>
            <button type="button" class="add-detail" onclick="addDetailRow(this)">＋ 添加明细</button>
          </div>
        `, submitOutbound);
        if (!record) bindSalesOutboundDetails(document.getElementById('formDialog'));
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

  /**
   * 收集对话框中不在明细行内的具名输入与下拉框值。
   * @returns {Object} 字段名到输入值的映射。
   */
  function formDataFromDialog() {
    const dialog = document.getElementById('formDialog');
    const data = {};
    dialog.querySelectorAll('input[name], select[name], textarea[name]').forEach((field) => {
      if (!field.closest('.detail-row') && !field.closest('[data-quick-add-panel]')) data[field.name] = field.value;
    });
    return data;
  }

  /**
   * 收集生产订单表单及产品数量明细并提交创建接口。
   * @returns {void} 无返回值。
   */
  async function submitProduction() {
    const data = formDataFromDialog();
    data.details = detailPayload(['product_id','amount']);
    await postJson('/api/production/create/', data);
    toast('生产订单已保存');
  }
  /**
   * 收集入库单表单及产品入库数量明细并提交创建接口。
   * @returns {void} 无返回值。
   */
  async function submitInbound() {
    const data = formDataFromDialog();
    data.details = detailPayload(['product_id','inbound_num']);
    await postJson('/api/inbound/create/', data);
    toast('入库单已保存');
  }
  /**
   * 收集销售订单表单及产品销售数量明细并提交创建接口。
   * @returns {void} 无返回值。
   */
  async function submitSales() {
    const data = formDataFromDialog();
    data.details = detailPayload(['product_id','product_amount']);
    await postJson('/api/sales/create/', data);
    toast('销售订单已保存');
  }
  /**
   * 收集出库单表单及产品和数量明细并提交创建接口。
   * @returns {void} 无返回值。
   */
  async function submitOutbound() {
    const data = formDataFromDialog();
    data.details = detailPayload(['product_id','outbound_num']);
    await postJson('/api/outbound/create/', data);
    toast('出库单已保存');
  }
  /**
   * 收集库存表单并通过记录保存接口创建库存记录。
   * @returns {void} 无返回值。
   */
  async function submitInventory() {
    const data = formDataFromDialog();
    await postJson('/api/records/save/', {kind: 'inventory', id: '', create: true, data, password: ''});
    toast('库存记录已保存');
  }

  /**
   * 从每个明细行中提取指定字段的值，生成明细提交数组。
   * @param {string[]} names - 需要提取的字段名列表。
   * @returns {Object[]} 由明细行数据组成的对象数组。
   */
  function detailPayload(names) {
    return Array.from(document.querySelectorAll('#formDialog .detail-row')).map((row) => {
      const result = {};
      names.forEach((name) => result[name] = row.querySelector(`[name="${name}"]`)?.value);
      return result;
    });
  }

  window.submitBusinessForm = async function () {
    const dialog = document.getElementById('formDialog');
    if (!validatePagedSelects(dialog)) return;
    try {
      if (dialog._submit) await dialog._submit();
      if (dialog._manualSubmit) return;
      dialog.close();
      window.markListStickyReload?.(); setTimeout(() => location.reload(), 300);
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

  /**
   * 读取用户管理配置节点并解析角色选项与权限，解析失败时返回默认配置。
   * @returns {Object} 用户管理配置对象。
   */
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

  /**
   * 读取助手管理配置节点并解析是否允许创建全局助手，解析失败时返回默认配置。
   * @returns {Object} 助手管理配置对象。
   */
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

  /**
   * 以只读形式展示助手名称、类型、模板、接入方式、状态和简介。
   * @param {Object} record - 助手记录数据。
   * @returns {void} 无返回值。
   */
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

  /**
   * 清理助手地址的尾部斜杠，并在缺少协议时补全为 http 前缀。
   * @param {string} value - 原始地址或主机端口字符串。
   * @returns {string} 规范化后的地址，空值返回空字符串。
   */
  function normalizeAssistantEndpoint(value) {
    const text = String(value || '').trim().replace(/\/+$/, '');
    if (!text) return '';
    return /^[a-zA-Z][a-zA-Z\d+.-]*:\/\//.test(text) ? text : 'http://' + text.replace(/^\/+/, '');
  }

  /**
   * 打开智能助手新增或编辑表单，按模板切换字段面板、校验输入并提交创建或更新接口。
   * @param {Object} record - 已有助手数据，新增时传 null。
   * @param {string} mode - 表单模式。
   * @param {string} id - 编辑时的助手编号。
   * @param {boolean} limited - 是否仅展示助手介绍。
   * @returns {void} 无返回值。
   */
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
          <option value="llm">大模型</option>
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
      <div id="assistantLlmFields" class="form-grid assistant-llm-grid" hidden>
        <label>API 地址<input name="llm_api_base" type="text" required data-required="true" placeholder="https://api.deepseek.com/v1"></label>
        <label>API Key<input name="llm_api_key" type="password" autocomplete="new-password" placeholder="已配置，留空表示不修改"></label>
        <label>模型名称<input name="llm_model" type="text" required data-required="true" placeholder="deepseek-chat"></label>
      </div>
    `, async () => {
      const dialog = document.getElementById('formDialog');
      /**
       * 按字段名读取对话框控件的去空白值，控件不存在时返回空字符串。
       * @param {string} name - 控件 name 属性。
       * @returns {string} 控件当前值。
       */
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
        delete payload.llm_api_base;
        delete payload.llm_api_key;
        delete payload.llm_model;
      } else if (assistantType === 'llm') {
        payload.embed_mode = 'api';
        payload.llm_api_base = normalizeAssistantEndpoint(value('llm_api_base'));
        if (!payload.llm_api_base) throw new Error('请填写 API 地址');
        if (!value('llm_model')) throw new Error('请填写模型名称');
        if (!editing && !value('llm_api_key')) throw new Error('请填写 API Key');
        delete payload.entry_url;
        delete payload.widget_base_url;
        delete payload.access_key;
        delete payload.secret_key;
      } else {
        payload.widget_base_url = normalizeAssistantEndpoint(value('widget_base_url'));
        if (!payload.widget_base_url) throw new Error('请填写 IP:端口');
        if (!value('access_key') || !value('secret_key')) throw new Error('请填写用户名和密码');
        delete payload.entry_url;
        delete payload.llm_api_base;
        delete payload.llm_api_key;
        delete payload.llm_model;
      }
      if (editing) {
        await postJson(`/api/assistants/${id}/update/`, payload);
        toast('智能助手配置已更新');
      } else {
        await postJson('/api/assistants/create/', payload);
        toast('智能助手配置已创建');
      }
      document.getElementById('formDialog')._manualSubmit = true;
      window.markListStickyReload?.(); setTimeout(() => location.reload(), 600);
    });
    const dialog = document.getElementById('formDialog');
    dialog._assistantRecord = record || null;
    const typeSelect = dialog.querySelector('[name="assistant_type"]');
    const modeSelect = dialog.querySelector('[name="embed_mode"]');
    const generalPanel = dialog.querySelector('#assistantGeneralFields');
    const sqlbotPanel = dialog.querySelector('#assistantSqlbotFields');
    const llmPanel = dialog.querySelector('#assistantLlmFields');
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
      const llmKeyField = dialog.querySelector('[name="llm_api_key"]');
      if (llmKeyField && record.llm_api_key_configured) {
        llmKeyField.placeholder = '已配置，留空表示不修改';
        llmKeyField.required = false;
        llmKeyField.removeAttribute('data-required');
      }
    }
    let activeType = typeSelect?.value || 'general';
    /**
     * 清空面板内所有输入与下拉控件，下拉框恢复为首个选项。
     * @param {HTMLElement} panel - 需要清空的字段面板。
     * @returns {void} 无返回值。
     */
    const clearPanel = (panel) => {
      if (!panel) return;
      panel.querySelectorAll('input, select').forEach((field) => {
        field.value = field.tagName === 'SELECT' ? (field.querySelector('option')?.value || '') : '';
      });
    };
    /**
     * 根据助手模板显示通用或 SQLBot 字段面板，并在切换时按需清空非当前面板。
     * @param {boolean} clear - 类型变化后是否清空非当前面板。
     * @returns {void} 无返回值。
     */
    const applyType = (clear) => {
      const assistantType = typeSelect?.value || 'general';
      const isGeneral = assistantType === 'general';
      const isLlm = assistantType === 'llm';
      if (generalPanel) generalPanel.hidden = !isGeneral;
      if (sqlbotPanel) sqlbotPanel.hidden = isGeneral || isLlm;
      if (llmPanel) llmPanel.hidden = !isLlm;
      if (testButton) testButton.hidden = isGeneral;
      if (clear && assistantType !== activeType) {
        const panels = assistantType === 'general'
          ? [sqlbotPanel, llmPanel]
          : isLlm ? [generalPanel, sqlbotPanel] : [generalPanel, llmPanel];
        panels.forEach((panel) => clearPanel(panel));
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
      window.markListStickyReload?.(); setTimeout(() => location.reload(), 600);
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
  /**
   * 从对话框读取助手连接配置并生成测试连接所需的提交数据。
   * @param {string} assistantId - 已存在助手编号，新增时为空。
   * @returns {Object} 包含接入方式、地址、账号、密码和可选编号的载荷。
   */
  function assistantCredentialPayload(assistantId) {
    const dialog = document.getElementById('formDialog');
    const assistantType = dialog.querySelector('[name="assistant_type"]')?.value || 'sqlbot';
    const payload = {assistant_type: assistantType};
    if (assistantType === 'llm') {
      payload.llm_api_base = normalizeAssistantEndpoint(dialog.querySelector('[name="llm_api_base"]')?.value);
      payload.llm_api_key = dialog.querySelector('[name="llm_api_key"]')?.value || '';
      payload.llm_model = dialog.querySelector('[name="llm_model"]')?.value || '';
    } else {
      payload.embed_mode = dialog.querySelector('[name="embed_mode"]')?.value || 'widget';
      payload.widget_base_url = normalizeAssistantEndpoint(dialog.querySelector('[name="widget_base_url"]')?.value);
      payload.access_key = dialog.querySelector('[name="access_key"]')?.value || '';
      payload.secret_key = dialog.querySelector('[name="secret_key"]')?.value || '';
    }
    if (assistantId) payload.assistant_id = assistantId;
    return payload;
  }

  /**
   * 将连接异常封装为带错误内容的提示文本。
   * @param {Error} error - 捕获到的异常对象。
   * @returns {string} 连接错误提示文本。
   */
  function connectionErrorMessage(error) {
    return `连接错误，错误内容：${error.message}`;
  }

  window.testAssistantConnection = async function (assistantId) {
    try {
      const result = await postJson('/api/assistants/test-credentials/', assistantCredentialPayload(assistantId));
      if (result.llm_model) {
        toast(`连接成功，模型 ${result.llm_model} 已响应`);
      } else {
        const datasources = Array.isArray(result.results) ? result.results : [];
        toast(`连接成功，可用数据源 ${datasources.length} 个`);
      }
    } catch (error) {
      toast(connectionErrorMessage(error), 'error');
    }
  };

  window.openLlmConsole = function (assistantId, name) {
    openFormDialog(`${name} · 大模型对话`, `
      <label>提问<textarea name="question" rows="4" placeholder="输入问题后点击发送" required></textarea></label>
      <pre id="llmResult" class="sqlbot-result">请先输入问题，然后点击发送。</pre>
    `, async () => {
      const dialog = document.getElementById('formDialog');
      const question = dialog.querySelector('[name="question"]').value.trim();
      if (!question) throw new Error('请输入提问内容');
      const resultEl = dialog.querySelector('#llmResult');
      resultEl.textContent = '正在生成回答，请稍候…';
      try {
        const result = await postJson(`/api/assistants/${assistantId}/llm/ask/`, {question});
        resultEl.textContent = result.answer || '（无回答内容）';
        toast('回答已生成');
      } catch (error) {
        resultEl.textContent = connectionErrorMessage(error);
        toast(error.message, 'error');
      }
    });
    document.getElementById('formDialog')._manualSubmit = true;
    document.getElementById('dialogSubmit').textContent = '发送';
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
  /**
   * 保存看板统计月份与选中指标到接口及本地存储，并给出保存提示。
   * @returns {void} 无返回值。
   */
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

  /**
   * 生成合同供应关系明细行，包含供应商分页选择器和复制、删除、拖拽控件。
   * @param {string} value - 供应商账号值。
   * @param {string} label - 供应商显示名称。
   * @returns {string} 明细行的 HTML 字符串。
   */
  function contractSupplierRow(value, label) {
    return `<span data-paged-select data-kind="suppliers" data-name="bank_account" data-value="${escapeHtml(value)}" data-label="${escapeHtml(label)}" data-required="true" data-placeholder="搜索供应商"></span>
      <div class="row-actions">
        <button type="button" class="row-action" onclick="copyContractRow(this,'suppliers')">复制</button>
        <button type="button" class="row-action" onclick="this.closest('.detail-row')?.remove()">删除</button>
        <span class="drag-handle" title="拖拽调整顺序">⠿</span>
      </div>`;
  }

  /**
   * 生成合同约束明细行，包含产品选择器、最高限价、成本提示和操作控件。
   * @param {string} productId - 产品编号。
   * @param {string} label - 产品名称。
   * @param {string} price - 最高限价值。
   * @returns {string} 明细行的 HTML 字符串。
   */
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

  /**
   * 依据 HTML 字符串创建可拖拽的合同明细行元素。
   * @param {string} html - 明细行内部的 HTML 字符串。
   * @returns {HTMLElement} 创建的明细行元素。
   */
  function makeContractRow(html) {
    const row = document.createElement('div');
    row.className = 'detail-row';
    row.draggable = true;
    row.innerHTML = html;
    return row;
  }

  /**
   * 按合同中标费率与最高限价重算各约束行的成本单价提示。
   * @returns {void} 无返回值。
   */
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

  /**
   * 收集指定合同明细容器中的行数据，校验首字段非空并拒绝重复项。
   * @param {HTMLElement} dialog - 表单对话框元素。
   * @param {string} bodyId - 明细容器元素编号。
   * @param {string[]} fields - 每行需要提取的字段名。
   * @returns {Object[]} 校验通过的明细行数据数组。
   */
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

  /**
   * 汇总合同头、供应关系、合同约束及原始数据，提交合同保存接口。
   * @returns {void} 无返回值。
   */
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
            <label>合同批次<input name="contract_batch" value="${escapeHtml(contract.contract_batch || '')}" ${readOnly ? 'disabled' : ''}></label>
            <label class="contract-head-full">合同名称<input name="contract_name" required value="${escapeHtml(contract.contract_name || '')}" ${readOnly ? 'disabled' : ''}></label>
            <label>标的规模<input name="scale" type="number" min="0" step="0.01" required value="${escapeHtml(contract.scale ?? 0)}" ${readOnly ? 'disabled' : ''}></label>
            <label>中标费率<input name="rate" type="number" min="0" max="1" step="0.0001" required value="${escapeHtml(contract.rate ?? 1)}" ${readOnly ? 'disabled' : ''}></label>
            <label>签订日期<input name="signing_day" type="date" required value="${escapeHtml(contract.signing_day || '')}" ${readOnly ? 'disabled' : ''}></label>
            <label>到期日期<input name="deadline" type="date" value="${escapeHtml(contract.deadline || '')}" ${readOnly ? 'disabled' : ''}></label>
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
      openFormDialog(create ? '新增合同' : '编辑合同',
        create ? withFormExtraction(body) : body, submitContractForm);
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

  /**
   * 把新增表单体包装为“左表单 / 右材料识别”两栏结构。
   * 右侧支持文字输入、图片粘贴、文件拖入/选择，识别后自动回填主表与明细字段。
   * @param {string} formBody - 原有左侧表单 HTML。
   * @returns {string} 两栏布局 HTML。
   */
  function withFormExtraction(formBody) {
    return `
      <div class="form-extract-layout">
        <div class="form-extract-left">${formBody}</div>
        <div class="form-extract-right">
          <div class="form-extract-heading">材料识别</div>
          <textarea class="form-extract-text" data-form-extract-text placeholder="粘贴文字段落，或粘贴截图 / 拖入附件"></textarea>
          <div class="form-extract-drop" data-form-extract-drop>拖入图片、PDF、Word 文件，或点击选择附件
            <input type="file" data-form-extract-file multiple accept=".png,.jpg,.jpeg,.gif,.webp,.pdf,.docx" hidden>
          </div>
          <div class="form-extract-files" data-form-extract-files></div>
          <p class="form-extract-hint">临时预览，关闭后不可恢复；悬停查看，点击在浏览器中打开。</p>
          <div class="form-extract-status" data-form-extract-status></div>
          <button type="button" class="primary-button compact form-extract-button" data-form-extract-run>识别并填充</button>
          <div class="form-extract-result" data-form-extract-result hidden></div>
        </div>
      </div>
    `;
  }

  const CUSTOMER_PROFILE_LABELS = {
    customer_name: '客户名称',
    customer_person: '联系人',
    number: '联系电话',
    address_province: '省',
    address_city: '市',
    address_district: '区/县',
    address_details: '详细地址',
  };

  function extractFieldLabelKey(field) {
    return field?.kind && field.name ? field.name.replace(/_id$/, '_name') : '';
  }

  function extractFieldDisplay(record, field) {
    const raw = record[field.name];
    const hasRaw = raw !== undefined && raw !== null && String(raw).trim() !== '';
    if (!field.kind) return hasRaw ? String(raw) : '';
    const labelKey = extractFieldLabelKey(field);
    const display = record[labelKey] || record[`${field.name}_name`] || (hasRaw ? String(raw) : '');
    if (!hasRaw) return display ? `${display}（未匹配）` : '（未匹配）';
    return display || String(raw);
  }

  function renderExtractResult(dialog, result, mainFields, detailFields) {
    const host = dialog.querySelector('[data-form-extract-result]');
    if (!host) return;
    if (!result) {
      host.hidden = true;
      host.innerHTML = '';
      return;
    }
    const main = result.main && typeof result.main === 'object' ? result.main : {};
    const mainRows = [];
    const knownKeys = new Set();
    (mainFields || []).forEach((field) => {
      knownKeys.add(field.name);
      const labelKey = extractFieldLabelKey(field);
      if (labelKey) {
        knownKeys.add(labelKey);
        knownKeys.add(`${field.name}_name`);
      }
      const provided = Object.prototype.hasOwnProperty.call(main, field.name)
        || (labelKey && Object.prototype.hasOwnProperty.call(main, labelKey));
      if (!provided) return;
      mainRows.push({
        label: field.label || field.name,
        value: extractFieldDisplay(main, field),
        warning: Boolean(field.kind) && !String(main[field.name] ?? '').trim(),
      });
    });
    Object.entries(main).forEach(([name, value]) => {
      if (knownKeys.has(name) || name === 'details') return;
      const text = value === undefined || value === null ? '' : String(value).trim();
      if (text) mainRows.push({label: name, value: text, warning: false});
    });
    const details = Array.isArray(result.details) ? result.details : [];
    const detailRows = details.map((detail, index) => {
      if (!detail || typeof detail !== 'object') return '';
      const cells = [];
      (detailFields || []).forEach((field) => {
        const labelKey = extractFieldLabelKey(field);
        const provided = Object.prototype.hasOwnProperty.call(detail, field.name)
          || (labelKey && Object.prototype.hasOwnProperty.call(detail, labelKey));
        if (!provided) return;
        const value = extractFieldDisplay(detail, field);
        if (!value) return;
        cells.push({
          label: field.label || field.name,
          value,
          warning: Boolean(field.kind) && !String(detail[field.name] ?? '').trim(),
        });
      });
      if (!cells.length) return '';
      return `<div class="form-extract-detail-row"><span class="form-extract-detail-index">明细 ${index + 1}</span>`
        + cells.map((cell) => `<span class="${cell.warning ? 'is-warning' : ''}">${escapeHtml(cell.label)}：${escapeHtml(cell.value)}</span>`).join('')
        + '</div>';
    }).filter(Boolean);
    const profile = result.customer_profile && typeof result.customer_profile === 'object'
      ? result.customer_profile : null;
    const profileRows = profile
      ? Object.keys(CUSTOMER_PROFILE_LABELS).map((key) => ({
          label: CUSTOMER_PROFILE_LABELS[key],
          value: String(profile[key] ?? '').trim() || '—',
        }))
      : [];
    const notes = [result.notice, ...(Array.isArray(result.warnings) ? result.warnings : [])].filter(Boolean);
    const jsonText = JSON.stringify(result, null, 2);
    const mainHtml = mainRows.length
      ? `<div class="form-extract-section"><div class="form-extract-section-title">主表字段</div>`
        + mainRows.map((row) => `<div class="form-extract-kv${row.warning ? ' is-warning' : ''}"><span>${escapeHtml(row.label)}</span><strong>${escapeHtml(row.value)}</strong></div>`).join('')
        + '</div>'
      : '';
    const detailHtml = detailRows.length
      ? `<div class="form-extract-section"><div class="form-extract-section-title">明细（${detailRows.length} 行）</div><div class="form-extract-detail-list">${detailRows.join('')}</div></div>`
      : '';
    const profileHtml = profileRows.length
      ? `<div class="form-extract-section"><div class="form-extract-section-title">新增客户资料</div>`
        + profileRows.map((row) => `<div class="form-extract-kv"><span>${escapeHtml(row.label)}</span><strong>${escapeHtml(row.value)}</strong></div>`).join('')
        + '</div>'
      : '';
    const notesHtml = notes.length
      ? `<div class="form-extract-section"><div class="form-extract-section-title">提示信息</div>`
        + notes.map((note) => `<div class="form-extract-warning">${escapeHtml(note)}</div>`).join('')
        + '</div>'
      : '';
    host.innerHTML = `
      <div class="form-extract-result-head">
        <span class="form-extract-section-title">识别结果</span>
        <button type="button" class="secondary-button compact" data-form-extract-copy>复制 JSON</button>
      </div>
      ${mainHtml}${detailHtml}${profileHtml}${notesHtml}
      <details class="form-extract-json"><summary>查看 JSON</summary><pre>${escapeHtml(jsonText)}</pre></details>
    `;
    host.hidden = false;
    host.querySelector('[data-form-extract-copy]')?.addEventListener('click', async () => {
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(jsonText);
        } else {
          const area = document.createElement('textarea');
          area.value = jsonText;
          document.body.appendChild(area);
          area.select();
          document.execCommand('copy');
          area.remove();
        }
        toast('已复制 JSON');
      } catch (error) {
        toast('复制失败，请手动查看 JSON', 'error');
      }
    });
  }

  function fieldLabel(element, fallback) {
    const label = element?.closest('label');
    if (!label) return fallback;
    const textNode = Array.from(label.childNodes)
      .find((node) => node.nodeType === Node.TEXT_NODE && node.textContent.trim());
    const text = (textNode?.textContent || '').replace(/\s+/g, ' ').trim();
    return text ? text.slice(0, 40) : fallback;
  }

  function selectOptionsOf(field) {
    if (field.tagName !== 'SELECT') return [];
    return Array.from(field.querySelectorAll('option')).map((option) => ({
      value: option.value, label: option.textContent.trim(),
    })).filter((option) => option.value);
  }

  function pagedSelectSchema(host, label) {
    return {
      name: host.dataset.name,
      label: label || host.dataset.placeholder || host.dataset.name,
      type: 'text',
      options: [],
      required: host.dataset.required === 'true',
      kind: host.dataset.kind || '',
    };
  }

  function collectDetailTemplateSchema(host) {
    const holder = document.createElement('div');
    holder.innerHTML = host.dataset.template || '';
    const head = host.closest('.detail-table')?.querySelector('.detail-head');
    const labels = head ? Array.from(head.children).map((cell) => cell.textContent.trim()) : [];
    const result = [];
    Array.from(holder.children).forEach((child, index) => {
      const columnLabel = labels[index] || '';
      const paged = child.matches('[data-paged-select][data-name]')
        ? child
        : child.querySelector('[data-paged-select][data-name]');
      if (paged) {
        result.push(pagedSelectSchema(paged, columnLabel));
        return;
      }
      const fields = child.matches('[name]') ? [child] : Array.from(child.querySelectorAll('[name]'));
      fields.forEach((field) => {
        if (field.type === 'file' || field.name === 'details') return;
        result.push({
          name: field.name,
          label: fieldLabel(field, columnLabel || field.name),
          type: field.type || 'text',
          options: selectOptionsOf(field),
          required: Boolean(field.required || field.dataset.required === 'true'),
        });
      });
    });
    return result;
  }

  function collectFieldSchema(root, detail) {
    const result = [];
    if (detail) {
      const host = root.querySelector('.detail-body[data-template]');
      return host ? collectDetailTemplateSchema(host) : result;
    }
    const left = root.querySelector('.form-extract-left') || root;
    left.querySelectorAll('[data-paged-select][data-name]').forEach((host) => {
      if (host.closest('[data-quick-add-panel]') || host.closest('.detail-table')) return;
      result.push(pagedSelectSchema(host, fieldLabel(host, host.dataset.placeholder || host.dataset.name)));
    });
    left.querySelectorAll('[name]').forEach((field) => {
      if (field.type === 'file' || field.name === 'details') return;
      if (field.closest('[data-quick-add-panel]') || field.closest('[data-paged-select]')) return;
      if (field.closest('.detail-table')) return;
      result.push({
        name: field.name,
        label: fieldLabel(field, field.name),
        type: field.type || 'text',
        options: selectOptionsOf(field),
        required: Boolean(field.required || field.dataset.required === 'true'),
      });
    });
    return result;
  }

  function formatExtractFileSize(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function ensureExtractPreviewUrl(file) {
    if (file && !file._previewUrl) file._previewUrl = URL.createObjectURL(file);
    return file?._previewUrl;
  }

  function revokeExtractPreviewUrl(file) {
    if (!file?._previewUrl) return;
    URL.revokeObjectURL(file._previewUrl);
    delete file._previewUrl;
  }

  function extractPreviewKind(file) {
    const name = (file.name || '').toLowerCase();
    const type = (file.type || '').toLowerCase();
    if (type.startsWith('image/') || /\.(png|jpe?g|gif|webp)$/i.test(name)) return 'image';
    if (type === 'application/pdf' || name.endsWith('.pdf')) return 'pdf';
    return 'info';
  }

  let extractShowTimer = null;
  let extractHideTimer = null;

  function hideExtractPreview() {
    clearTimeout(extractShowTimer);
    clearTimeout(extractHideTimer);
    const layer = document.querySelector('#formDialog .material-preview');
    if (!layer) return;
    layer.hidden = true;
    layer.innerHTML = '';
  }

  function getExtractPreviewLayer() {
    const dialog = document.getElementById('formDialog');
    if (!dialog) return null;
    let layer = dialog.querySelector('.material-preview');
    if (!layer) {
      layer = document.createElement('div');
      layer.className = 'material-preview';
      layer.hidden = true;
      layer.addEventListener('mouseenter', () => clearTimeout(extractHideTimer));
      layer.addEventListener('mouseleave', () => { extractHideTimer = setTimeout(hideExtractPreview, 200); });
      dialog.appendChild(layer);
      const body = dialog.querySelector('.dialog-body');
      if (body && !body._previewScrollBound) {
        body.addEventListener('scroll', hideExtractPreview, {passive: true});
        body._previewScrollBound = true;
      }
    }
    return layer;
  }

  function showExtractPreview(file, chip) {
    const layer = getExtractPreviewLayer();
    if (!layer || !chip) return;
    const url = ensureExtractPreviewUrl(file);
    const kind = extractPreviewKind(file);
    const name = escapeHtml(file.name || '未命名文件');
    const meta = `${escapeHtml(formatExtractFileSize(file.size))} · ${escapeHtml(file.type || '未知类型')}`;
    let content = '<div class="material-preview-icon">W</div>';
    if (kind === 'image') {
      content = `<img class="material-preview-image" src="${url}" alt="${name}">`;
    } else if (kind === 'pdf') {
      content = `<iframe class="material-preview-frame" src="${url}" title="${name}"></iframe>`;
    }
    layer.innerHTML = `
      <div class="material-preview-body">${content}</div>
      <div class="material-preview-meta"><span class="material-preview-name">${name}</span><span>${meta}</span></div>
      ${kind === 'info' ? '<div class="material-preview-note">此格式暂不支持浏览器内预览，点击可打开或下载原文件</div>' : ''}
    `;
    layer.hidden = false;
    const rect = chip.getBoundingClientRect();
    const layerWidth = layer.offsetWidth || 320;
    const layerHeight = layer.offsetHeight || 240;
    const viewportWidth = document.documentElement.clientWidth;
    const viewportHeight = document.documentElement.clientHeight;
    const left = Math.max(8, Math.min(rect.left, viewportWidth - layerWidth - 8));
    const below = rect.bottom + 8;
    const top = viewportHeight - below >= layerHeight + 8
      ? below
      : Math.max(8, rect.top - layerHeight - 8);
    layer.style.left = `${left}px`;
    layer.style.top = `${top}px`;
  }

  function addExtractFiles(files, state) {
    Array.from(files || []).forEach((file) => {
      if (state.length >= 5) return;
      ensureExtractPreviewUrl(file);
      state.push(file);
    });
    renderExtractFiles(state);
  }

  function renderExtractFiles(state) {
    const host = document.querySelector('[data-form-extract-files]');
    if (!host) return;
    host.innerHTML = state.map((file, index) => {
      const name = escapeHtml(file.name || '未命名文件');
      const size = escapeHtml(formatExtractFileSize(file.size));
      return `<span class="form-extract-file" data-form-extract-index="${index}" title="悬停预览，点击在浏览器中打开">`
        + `<span class="form-extract-file-index">${index + 1}</span>`
        + `<span class="form-extract-file-name">${name}</span>`
        + `<span class="form-extract-file-size">${size}</span>`
        + `<button type="button" class="form-extract-file-remove" data-form-extract-remove="${index}" aria-label="移除 ${name}">×</button>`
        + `</span>`;
    }).join('');
  }

  function setupFormExtraction() {
    const dialog = document.getElementById('formDialog');
    const root = dialog.querySelector('.form-extract-right');
    if (!root) return;
    (dialog._extractFiles || []).forEach(revokeExtractPreviewUrl);
    dialog._extractFiles = null;
    hideExtractPreview();
    if (!dialog._previewCloseBound) {
      dialog.addEventListener('close', () => {
        hideExtractPreview();
        (dialog._extractFiles || []).forEach(revokeExtractPreviewUrl);
        dialog._extractFiles = [];
      });
      dialog._previewCloseBound = true;
    }
    const textArea = root.querySelector('[data-form-extract-text]');
    const dropZone = root.querySelector('[data-form-extract-drop]');
    const fileInput = root.querySelector('[data-form-extract-file]');
    const filesHost = root.querySelector('[data-form-extract-files]');
    const status = root.querySelector('[data-form-extract-status]');
    const runButton = root.querySelector('[data-form-extract-run]');
    const files = [];

    dialog._extractFiles = files;
    dropZone.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', () => {
      addExtractFiles(fileInput.files, files);
      fileInput.value = '';
    });
    dropZone.addEventListener('dragover', (event) => { event.preventDefault(); dropZone.classList.add('dragover'); });
    dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
    dropZone.addEventListener('drop', (event) => {
      event.preventDefault();
      dropZone.classList.remove('dragover');
      addExtractFiles(event.dataTransfer?.files, files);
    });
    textArea.addEventListener('paste', (event) => {
      const items = Array.from(event.clipboardData?.items || []);
      const imageFiles = items
        .filter((item) => item.type.startsWith('image/'))
        .map((item) => item.getAsFile())
        .filter(Boolean);
      if (imageFiles.length) {
        event.preventDefault();
        addExtractFiles(imageFiles, files);
      }
    });
    filesHost.addEventListener('click', (event) => {
      const button = event.target.closest('[data-form-extract-remove]');
      if (button) {
        const index = Number(button.dataset.formExtractRemove);
        revokeExtractPreviewUrl(files[index]);
        files.splice(index, 1);
        renderExtractFiles(files);
        hideExtractPreview();
        return;
      }
      const chip = event.target.closest('.form-extract-file');
      if (!chip) return;
      const file = files[Number(chip.dataset.formExtractIndex)];
      if (!file) return;
      hideExtractPreview();
      window.open(ensureExtractPreviewUrl(file), '_blank', 'noopener');
    });
    filesHost.addEventListener('mouseover', (event) => {
      const chip = event.target.closest('.form-extract-file');
      if (!chip || chip.contains(event.relatedTarget)) return;
      clearTimeout(extractShowTimer);
      clearTimeout(extractHideTimer);
      const file = files[Number(chip.dataset.formExtractIndex)];
      if (!file) return;
      extractShowTimer = setTimeout(() => showExtractPreview(file, chip), 300);
    });
    filesHost.addEventListener('mouseout', (event) => {
      const chip = event.target.closest('.form-extract-file');
      if (!chip || chip.contains(event.relatedTarget)) return;
      const layer = dialog.querySelector('.material-preview');
      if (layer && layer.contains(event.relatedTarget)) return;
      clearTimeout(extractShowTimer);
      extractHideTimer = setTimeout(hideExtractPreview, 200);
    });

    runButton.addEventListener('click', async () => {
      const mainFields = collectFieldSchema(dialog, false);
      const detailFields = collectFieldSchema(dialog, true);
      const formData = new FormData();
      formData.append('text', textArea.value || '');
      formData.append('fields', JSON.stringify(mainFields));
      formData.append('detail_fields', JSON.stringify(detailFields));
      files.forEach((file) => formData.append('files', file));
      status.textContent = '正在识别材料（扫描件需逐页 OCR，可能需要十几秒）…';
      status.className = 'form-extract-status working';
      renderExtractResult(dialog, null);
      runButton.disabled = true;
      try {
        const result = await postFormData('/api/form/extract/', formData);
        fillDialogFields(result.main || {}, dialog);
        const detailHosts = Array.from(dialog.querySelectorAll('.detail-body[data-template]'));
        if (detailHosts.length && Array.isArray(result.details)) {
          detailHosts.forEach((host) => {
            const templateNames = Array.from(host.dataset.template.matchAll(/name="([^"]+)"/g)).map((m) => m[1]);
            const rows = result.details.filter((detail) => templateNames.some((name) => detail[name] !== undefined));
            host.innerHTML = '';
            rows.forEach((detail) => {
              const row = document.createElement('div');
              row.className = 'detail-row';
              row.innerHTML = host.dataset.template;
              host.appendChild(row);
              bindPagedSelects(row);
              fillDialogFields(detail, row);
            });
          });
        }
        if (result.customer_profile && typeof result.customer_profile === 'object') {
          fillCustomerQuickAdd(dialog.querySelector('[data-customer-quick-add-panel]'), result.customer_profile);
        }
        const warnings = Array.isArray(result.warnings) ? [...result.warnings] : [];
        if (detailFields.length && !(result.details || []).length) {
          warnings.unshift('未识别出产品明细，请检查材料内容或手动添加明细');
        }
        const extraNotes = [result.notice, ...warnings].filter(Boolean);
        const notice = extraNotes.length ? `；${extraNotes.join('；')}` : '';
        status.textContent = `已填充 ${Object.keys(result.main || {}).length} 个字段，${(result.details || []).length} 行明细。${notice}`;
        status.className = warnings.length ? 'form-extract-status error' : 'form-extract-status success';
        renderExtractResult(dialog, result, mainFields, detailFields);
      } catch (error) {
        renderExtractResult(dialog, null);
        status.textContent = error.message || '识别失败';
        status.className = 'form-extract-status error';
      } finally {
        runButton.disabled = false;
      }
    });
  }

  window.withFormExtraction = withFormExtraction;
  window.setupFormExtraction = setupFormExtraction;
  window.openFormDialog = openFormDialog;
  window.formDataFromDialog = formDataFromDialog;
  window.fillDialogFields = fillDialogFields;
  window.configureRecordDialog = configureRecordDialog;
