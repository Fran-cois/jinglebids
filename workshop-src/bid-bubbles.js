import { Vector3 } from 'three';
import { price } from './roster.js';

// Every speaker owns its bubble. Project its animated head into the canvas so
// the tail stays with the character when visitors orbit, zoom or ring the bell.
export function makeBidBubbles(layer) {
  const point = new Vector3();
  let labels = [];
  let lastWidth = 0;
  let measure = true;

  function setSuppliers(suppliers, cast) {
    layer.replaceChildren();
    labels = suppliers.map(({bid}, index) => {
      const {kind, anchor} = cast[index];
      const element = document.createElement('div');
      element.className = 'bid-bubble';
      element.dataset.kind = kind;
      const line = document.createElement('span');
      line.className = 'bid-line';
      line.textContent = bid ? (kind === 'rabbit' ? 'Bwaaah! I bid' : 'My bid!') : (kind === 'rabbit' ? 'Any jobs?' : 'Ready to bid!');
      element.append(line);
      if (bid) {
        const amount = document.createElement('strong');
        amount.className = 'bid-price';
        amount.textContent = price(bid.quoteCents);
        element.classList.toggle('long-price', amount.textContent.length > 7);
        element.append(amount);
      }
      layer.append(element);
      return {element, anchor, width: 0, height: 0};
    });
    measure = true;
  }

  function draw(camera, time, width, height) {
    if (layer.hidden || !labels.length) return;
    if (measure || lastWidth !== width) {
      for (const {element} of labels) element.hidden = false;
      for (const label of labels) {
        label.width = label.element.offsetWidth;
        label.height = label.element.offsetHeight;
      }
      measure = false;
      lastWidth = width;
    }

    const limit = width < 550 ? 2 : 3;
    const start = labels.length <= limit ? 0 : (Math.floor(time / 4) * limit) % labels.length;
    const placed = [];
    for (let i = 0; i < labels.length; i++) {
      const {element, anchor, width: w, height: h} = labels[(start + i) % labels.length];
      if (placed.length === limit) { element.hidden = true; continue; }
      anchor.getWorldPosition(point).project(camera);
      const x = (1 + point.x) * width / 2;
      const y = (1 - point.y) * height / 2;
      const top = y - h - 9;
      let shown = false;
      if (x >= 4 && x <= width - 4 && top >= 3 && y <= height && Math.abs(point.z) <= 1) {
        for (const alignment of [.5, .82, .18]) {
          const left = Math.max(4, Math.min(width - w - 4, x - w * alignment));
          if (placed.some(r => left < r.right + 4 && left + w > r.left - 4 &&
              top < r.bottom + 5 && top + h + 8 > r.top - 5)) continue;
          element.style.transform = 'translate(' + Math.round(left) + 'px,' + Math.round(top) + 'px)';
          element.style.setProperty('--tail-x', Math.round(x - left) + 'px');
          placed.push({left, top, right: left + w, bottom: top + h + 8});
          shown = true;
          break;
        }
      }
      element.hidden = !shown;
    }
  }
  return {setSuppliers, draw};
}
