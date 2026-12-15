  const csrf = document.cookie.split('; ').find((row) => row.startsWith('csrftoken='))?.split('=')[1] || '';
  export function toast(message, kind = 'success') {
    const dialog = document.getElementById('formDialog');
    const modalStack = dialog && dialog.open ? document.getElementById('modalToastStack') : null;
    const stack = modalStack || document.getElementById('toastStack');
    if (!stack) return;
    const item = document.createElement('div');
    item.className = 'toast ' + kind;
    item.textContent = message;
    stack.appendChild(item);
    const duration = 5000;
    let remaining = duration;
    let startedAt = 0;
    let timer = null;
    function schedule() {
      startedAt = Date.now();
      timer = setTimeout(() => item.remove(), remaining);
    }
    function pause() {
      if (!timer) return;
      clearTimeout(timer);
      timer = null;
      remaining = Math.max(0, remaining - (Date.now() - startedAt));
    }
    function resume() {
      if (timer || remaining <= 0) return;
      schedule();
    }
    item.addEventListener('mouseenter', pause);
    item.addEventListener('mouseleave', resume);
    schedule();
  }

  export function handleSessionExpired(response, data) {
    if (response.status !== 401 || !data || data.code !== 'idle_timeout') return false;
    toast(data.detail || '登录已超时，请重新登录', 'error');
    setTimeout(() => {
      window.location.href = '/login/?next=' + encodeURIComponent(window.location.pathname + window.location.search);
    }, 800);
    return true;
  }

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
  export async function option(kind) {
    const response = await fetch(`/api/options/?kind=${encodeURIComponent(kind)}`);
    const data = await response.json();
    if (handleSessionExpired(response, data)) throw new Error(data.detail || '登录已超时');
    if (!response.ok) throw new Error(data.detail || '选项加载失败');
    return data.results;
  }

  export function selectOptions(items, labelKey, valueKey) {
    return items.map((item) => `<option value="${item[valueKey]}">${item[labelKey]}</option>`).join('');
  }

  export async function getJson(url) {
    const response = await fetch(url, {headers: {'X-CSRFToken': csrf}});
    const data = await response.json();
    if (handleSessionExpired(response, data)) throw new Error(data.detail || '登录已超时');
    if (!response.ok) throw new Error(data.detail || '加载失败');
    return data;
  }

  export function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[char]);
  }
