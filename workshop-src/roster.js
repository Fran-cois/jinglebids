const euros = new Intl.NumberFormat('en-IE', { style: 'currency', currency: 'EUR' });
export function price(cents) { return euros.format(cents / 100); }

export function connectRoster() {
  const count = document.getElementById('supplier-count');
  const range = document.getElementById('supplier-range');
  const list = document.getElementById('supplier-list');
  const details = document.getElementById('supplier-details');
  const paging = document.getElementById('supplier-paging');
  const prev = document.getElementById('supplier-prev');
  const next = document.getElementById('supplier-next');
  let page = null;
  let received = () => {};
  let interactive = false;
  let pending = null;
  let timer;

  function accept(snapshot) {
    const changed = !page || JSON.stringify(snapshot) !== JSON.stringify(page);
    page = snapshot;
    const { total, suppliers, offset, pageSize } = page;
    const title = total + (total === 1 ? ' registered supplier' : ' registered suppliers');
    if (count.textContent !== title) count.textContent = title;
    paging.hidden = total <= pageSize;
    prev.disabled = offset <= 0;
    next.disabled = offset + suppliers.length >= total;
    range.textContent = total > pageSize ? 'Showing ' + (offset + 1) + '–' + (offset + suppliers.length) + ' of ' + total : '';
    if (!total) range.textContent = 'The workbench is waiting for its first supplier.';
    if (!changed) return;
    list.replaceChildren(...suppliers.map(({bid}, index) => {
      const row = document.createElement('li');
      row.textContent = bid ? bid.agent + ' bid ' + price(bid.quoteCents) + ' on “' + bid.title + '”.'
        : 'Supplier ' + (offset + index + 1) + ' is ready for a first bid.';
      return row;
    }));
    details.hidden = !suppliers.length;
    if (!interactive) details.open = true;
    received(page);
  }

  async function refresh(offset = page?.offset || 0) {
    clearTimeout(timer);
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    const timeout = setTimeout(() => controller.abort(), 12000);
    try {
      const result = await fetch('/test/roster?offset=' + offset, { cache: 'no-store', signal: controller.signal });
      if (!result.ok) throw new Error('Supplier roster unavailable');
      const snapshot = await result.json();
      if (controller !== pending) return;
      if (snapshot.offset !== offset || !Number.isSafeInteger(snapshot.total) || snapshot.total < 0 ||
          snapshot.pageSize !== 20 || !Array.isArray(snapshot.suppliers) ||
          snapshot.suppliers.length !== Math.max(0, Math.min(20, snapshot.total - offset))) {
        throw new Error('Invalid supplier page');
      }
      if (offset > 0 && offset >= snapshot.total) {
        return refresh(Math.floor(Math.max(0, snapshot.total - 1) / snapshot.pageSize) * snapshot.pageSize);
      }
      accept(snapshot);
    } catch {
      if (controller !== pending) return;
      if (!page) count.textContent = 'Supplier count unavailable';
      range.textContent = page ? 'Showing the last update. Reconnecting…' : 'Reconnecting to the marketplace…';
    } finally {
      clearTimeout(timeout);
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
      details.open = !value;
    },
  };
}
