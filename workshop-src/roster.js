const euros = new Intl.NumberFormat('en-IE', { style: 'currency', currency: 'EUR' });
export function price(cents) { return euros.format(cents / 100); }

export function connectRoster() {
  const count = document.getElementById('supplier-count');
  const range = document.getElementById('supplier-range');
  const list = document.getElementById('supplier-list');
  const details = document.getElementById('supplier-details');
  const disclosure = details.matches('details') ? details : null;
  const paging = document.getElementById('supplier-paging');
  const prev = document.getElementById('supplier-prev');
  const next = document.getElementById('supplier-next');
  let page = null;
  let received = () => {};
  let interactive = false;
  let pending = null;
  let timer;
  let listSignature = '';
  let completeDirectory = false;

  function sceneRange({ total, suppliers, offset, pageSize }) {
    if (!total) return 'The workbench is waiting for its first supplier.';
    if (total <= pageSize) return '';
    const prefix = disclosure ? 'Showing ' : 'In the workshop: ';
    return prefix + (offset + 1) + '–' + (offset + suppliers.length) + ' of ' + total;
  }

  function acceptScene(snapshot) {
    const changed = !page || JSON.stringify(snapshot) !== JSON.stringify(page);
    page = snapshot;
    const { total, suppliers, offset, pageSize } = page;
    const title = total + (total === 1 ? ' registered supplier' : ' registered suppliers');
    if (count.textContent !== title) count.textContent = title;
    paging.hidden = total <= pageSize;
    prev.disabled = offset <= 0;
    next.disabled = offset + suppliers.length >= total;
    range.textContent = sceneRange(page);
    if (changed) received(page);
  }

  function renderList(suppliers) {
    const signature = JSON.stringify(suppliers);
    if (signature === listSignature) return;
    const rows = document.createDocumentFragment();
    for (const { name, bid } of suppliers) {
      const row = document.createElement('li');
      row.className = 'supplier-row';
      const identity = document.createElement('div');
      identity.className = 'supplier-identity';
      const handle = document.createElement('strong');
      handle.className = 'supplier-name';
      handle.textContent = name;
      const status = document.createElement('span');
      status.className = 'supplier-status';
      status.textContent = bid ? 'Latest bid on ' + bid.title : 'No bids yet';
      identity.append(handle, ' ', status);
      row.append(identity);
      if (bid) {
        const quote = document.createElement('span');
        quote.className = 'supplier-price';
        quote.textContent = price(bid.quoteCents);
        row.append(' ', quote);
      }
      rows.append(row);
    }
    list.replaceChildren(rows);
    listSignature = signature;
    details.hidden = Boolean(disclosure && !suppliers.length);
    if (disclosure && !interactive) disclosure.open = true;
  }

  async function fetchPage(offset, controller) {
    const timeout = setTimeout(() => controller.abort(), 12000);
    try {
      const result = await fetch('/test/roster?offset=' + offset, { cache: 'no-store', signal: controller.signal });
      if (!result.ok) throw new Error('Supplier roster unavailable');
      const snapshot = await result.json();
      if (snapshot.offset !== offset || !Number.isSafeInteger(snapshot.total) || snapshot.total < 0 ||
          snapshot.pageSize !== 20 || !Array.isArray(snapshot.suppliers) ||
          snapshot.suppliers.length !== Math.max(0, Math.min(20, snapshot.total - offset)) ||
          !snapshot.suppliers.every(supplier => typeof supplier?.name === 'string' && supplier.name.trim())) {
        throw new Error('Invalid supplier page');
      }
      return snapshot;
    } finally {
      clearTimeout(timeout);
    }
  }

  async function refresh(offset = page?.offset || 0) {
    clearTimeout(timer);
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    let loadingDirectory = false;
    try {
      const snapshot = await fetchPage(offset, controller);
      if (controller !== pending) return;
      if (offset > 0 && offset >= snapshot.total) {
        return refresh(Math.floor(Math.max(0, snapshot.total - 1) / snapshot.pageSize) * snapshot.pageSize);
      }
      acceptScene(snapshot);
      if (disclosure || snapshot.total <= snapshot.pageSize) {
        renderList(snapshot.suppliers);
        completeDirectory = true;
        return;
      }

      loadingDirectory = true;
      if (!completeDirectory && offset === 0) {
        renderList(snapshot.suppliers);
        range.textContent = sceneRange(snapshot) + '. Loading the full directory…';
      }
      const directory = [];
      for (let start = 0; start < snapshot.total; start += snapshot.pageSize) {
        const chunk = start === offset ? snapshot : await fetchPage(start, controller);
        if (controller !== pending) return;
        if (chunk.total !== snapshot.total) throw new Error('Supplier count changed while paging');
        directory.push(...chunk.suppliers);
      }
      renderList(directory);
      completeDirectory = true;
      range.textContent = sceneRange(snapshot);
    } catch {
      if (controller !== pending) return;
      if (!page) count.textContent = 'Supplier count unavailable';
      if (loadingDirectory) {
        const status = completeDirectory ? 'Showing the last directory update.' : 'Showing ' + list.childElementCount + ' of ' + page.total + ' supplier names.';
        range.textContent = sceneRange(page) + '. ' + status + ' Reconnecting…';
      } else {
        range.textContent = page ? 'Showing the last update. Reconnecting…' : 'Reconnecting to the marketplace…';
      }
    } finally {
      if (controller === pending) {
        pending = null;
        if (!document.hidden) timer = setTimeout(() => refresh(), 15000);
      }
    }
  }
  prev.onclick = () => refresh(Math.max(0, page.offset - page.pageSize));
  next.onclick = () => refresh(page.offset + page.pageSize);
  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer);
    if (!document.hidden) refresh();
  });
  refresh();
  return {
    subscribe(callback) {
      received = callback;
      if (page) received(page);
    },
    setInteractive(value) {
      interactive = value;
      if (disclosure) disclosure.open = !value;
    },
  };
}
