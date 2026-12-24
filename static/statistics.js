/* Self-contained SVG charts: no CDN, HTML injection, or external data requests. */
(() => {
  const source = document.getElementById('activation-chart-data');
  if (!source) return;
  const data = JSON.parse(source.textContent);
  const NS = 'http://www.w3.org/2000/svg';
  const blue = '#49bfee', yellow = '#ffda54', ink = '#e5e7eb', grid = '#30343d';
  const number = value => new Intl.NumberFormat(document.documentElement.lang, {maximumFractionDigits: 1}).format(value);
  function el(tag, attrs = {}, text) {
    const node = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function label(svg, x, y, text, attrs = {}) {
    svg.append(el('text', {x, y, fill: ink, 'font-size': 12, ...attrs}, text));
  }
  function line(svg, x1, y1, x2, y2, stroke = grid) {
    svg.append(el('line', {x1, y1, x2, y2, stroke, 'stroke-width': 1}));
  }
  function scale(maximum, integer = false) {
    const raw = Math.max(maximum, 1) / 4;
    const power = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].find(n => n * power >= raw) * power;
    const tick = integer ? Math.max(1, Math.ceil(step)) : step;
    return {max: Math.ceil(Math.max(maximum, 1) / tick) * tick, step: tick};
  }
  function hit(node, description, tooltip) {
    node.setAttribute('tabindex', '0');
    node.setAttribute('role', 'img');
    node.setAttribute('aria-label', description);
    node.append(el('title', {}, description));
    const show = () => { tooltip.textContent = description; tooltip.hidden = false; };
    const hide = () => { tooltip.hidden = true; };
    node.addEventListener('pointerenter', show);
    node.addEventListener('focus', show);
    node.addEventListener('click', show);
    node.addEventListener('pointerleave', hide);
    node.addEventListener('blur', hide);
    node.addEventListener('keydown', event => { if (event.key === 'Escape') hide(); });
    return node;
  }
  function svgFor(host, width, height, title) {
    const svg = el('svg', {viewBox: `0 0 ${width} ${height}`, width, height, 'aria-label': title});
    svg.append(el('title', {}, title));
    host.append(svg);
    return svg;
  }
  function vertical(host, width, tooltip, timeline) {
    const points = timeline ? data.dates : data.hours;
    const height = 330, left = 44, right = timeline ? 44 : 12, top = 48, bottom = 65;
    const pw = width - left - right, ph = height - top - bottom;
    const svg = svgFor(host, width, height, timeline ? window.qaTranslate('Horas y activaciones por fecha UTC') : window.qaTranslate('Activaciones por hora UTC'));
    const primary = scale(Math.max(...points.map(p => timeline ? p.hours : p.count), 0), !timeline);
    const secondary = scale(Math.max(...points.map(p => p.count), 0), true);
    const y = value => top + ph - value / primary.max * ph;
    for (let v = 0; v <= primary.max + primary.step / 2; v += primary.step) {
      line(svg, left, y(v), width - right, y(v));
      label(svg, left - 8, y(v) + 4, number(v), {'text-anchor': 'end'});
    }
    label(svg, left, 20, timeline ? window.qaTranslate('Horas') : window.qaTranslate('Activaciones'), {fill: blue});
    if (timeline) {
      label(svg, width - right, 20, window.qaTranslate('Activaciones'), {fill: yellow, 'text-anchor': 'end'});
      for (let v = 0; v <= secondary.max; v += secondary.step) {
        label(svg, width - right + 8, top + ph - v / secondary.max * ph + 4, number(v), {fill: yellow});
      }
    }
    const slot = pw / Math.max(points.length, 1);
    const tickEvery = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(pw / (timeline ? 85 : 30)))));
    const path = [];
    points.forEach((point, index) => {
      const x = left + (index + .5) * slot;
      const value = timeline ? point.hours : point.count;
      const date = timeline ? new Date(point.name + 'T00:00:00Z') : null;
      const full = timeline ? date.toLocaleDateString(document.documentElement.lang, {timeZone: 'UTC'}) : `${String(point.name).padStart(2, '0')}:00 UTC`;
      const desc = `${full}: ${point.duration}, ${point.count} activaciones`;
      const rect = el('rect', {x: x - slot * .41, y: y(value), width: slot * .82,
        height: Math.max(0, value / primary.max * ph), fill: blue,
        opacity: timeline ? 1 : .3 + .7 * value / primary.max});
      svg.append(hit(rect, desc, tooltip));
      if (timeline) path.push([x, top + ph - point.count / secondary.max * ph, desc]);
      if (index % tickEvery === 0) {
        label(svg, x, height - bottom + 22, timeline ? date.toLocaleDateString(document.documentElement.lang, {day: '2-digit', month: 'short', timeZone: 'UTC'}) : point.name, {'text-anchor': 'middle', 'font-size': 11});
        if (timeline) label(svg, x, height - bottom + 39, date.getUTCFullYear(), {'text-anchor': 'middle', 'font-size': 10, fill: '#9da3af'});
      }
    });
    if (timeline) {
      svg.append(el('polyline', {points: path.map(p => `${p[0]},${p[1]}`).join(' '), fill: 'none', stroke: yellow, 'stroke-width': 2}));
      path.forEach(([cx, cy, desc]) => svg.append(hit(el('circle', {cx, cy, r: 4, fill: yellow}), desc, tooltip)));
    } else label(svg, left + pw / 2, height - 10, window.qaTranslate('UTC'), {'text-anchor': 'middle'});
  }
  function horizontal(host, width, tooltip, operators) {
    const points = operators ? data.operators : data.bands;
    const mobile = width < 540, left = mobile ? 65 : 85, right = mobile ? 12 : 130;
    const rowHeight = mobile ? 50 : 34, top = 16, height = Math.max(180, points.length * rowHeight + 65);
    const pw = width - left - right, primary = scale(Math.max(...points.map(p => p.hours), 0));
    const svg = svgFor(host, width, height, operators ? window.qaTranslate('Tiempo por operador') : window.qaTranslate('Tiempo por banda'));
    points.forEach((point, index) => {
      const y = top + index * rowHeight, barWidth = point.hours / primary.max * pw;
      const name = mobile && point.name.length > 9 ? point.name.slice(0, 8) + '…' : point.name;
      label(svg, left - 8, y + 15, name, {'text-anchor': 'end', 'font-size': 11});
      const desc = `${point.name}: ${point.duration} (${point.count} activaciones)`;
      svg.append(hit(el('rect', {x: left, y, width: barWidth, height: 23, fill: operators ? yellow : blue}), desc, tooltip));
      label(svg, mobile ? left : left + barWidth + 5, mobile ? y + 39 : y + 15,
        `${point.duration} (${point.count}×)`, {'font-size': 11});
    });
    const baseline = top + points.length * rowHeight;
    line(svg, left, baseline, width - right, baseline);
    for (let v = 0; v <= primary.max + primary.step / 2; v += primary.step) {
      label(svg, left + v / primary.max * pw, baseline + 20, number(v), {'text-anchor': 'middle', 'font-size': 11});
    }
    label(svg, left + pw / 2, baseline + 43, window.qaTranslate('Horas'), {'text-anchor': 'middle'});
  }
  function donut(host, width, tooltip) {
    const points = data.mode_times;
    const total = points.reduce((sum, p) => sum + p.hours, 0);
    const height = 310, cx = width / 2, cy = 150, radius = Math.min(110, width * .32), stroke = radius * .53;
    const svg = svgFor(host, width, height, window.qaTranslate('Porcentaje del tiempo por modo'));
    const colors = {SSB: yellow, CW: blue, FM: '#91d999', FT8: '#b895e8', FT4: '#ff9c6e', RTTY: '#f077a1'};
    if (!total) {
      svg.append(el('circle', {cx, cy, r: radius, fill: 'none', stroke: grid, 'stroke-width': stroke}));
      label(svg, cx, cy, window.qaTranslate('Sin duración acumulada'), {'text-anchor': 'middle'});
      return;
    }
    let offset = 0;
    points.forEach(point => {
      const share = point.hours / total, circumference = 2 * Math.PI * radius;
      const desc = `${point.name}: ${number(share * 100)} % · ${point.duration} (${point.count} activaciones)`;
      if (share > 0) {
        svg.append(hit(el('circle', {cx, cy, r: radius, fill: 'none', stroke: colors[point.name] || blue,
          'stroke-width': stroke, 'stroke-dasharray': `${share * circumference} ${circumference}`,
          'stroke-dashoffset': -offset * circumference, transform: `rotate(-90 ${cx} ${cy})`}), desc, tooltip));
        if (share >= .08) {
          const angle = (offset + share / 2) * Math.PI * 2 - Math.PI / 2;
          const x = cx + Math.cos(angle) * radius, y = cy + Math.sin(angle) * radius;
          label(svg, x, y - 3, point.name, {'text-anchor': 'middle', fill: '#111827', 'pointer-events': 'none'});
          label(svg, x, y + 14, `${number(share * 100)} %`, {'text-anchor': 'middle', fill: '#111827', 'font-size': 11, 'pointer-events': 'none'});
        }
      }
      offset += share;
    });
    const legend = document.createElement('ul'); legend.className = 'chart-legend';
    points.forEach(point => {
      const item = document.createElement('li');
      const swatch = document.createElement('span'); swatch.className = 'chart-swatch'; swatch.style.backgroundColor = colors[point.name] || blue;
      item.append(swatch, document.createTextNode(`${point.name} · ${number(point.hours / total * 100)} % · ${point.duration}`));
      legend.append(item);
    });
    host.append(legend);
  }
  window.renderActivationChart = (host, type, width, tooltip=document.createElement('p')) => {
    if (type === 'timeline' || type === 'hours') vertical(host, width, tooltip, type === 'timeline');
    else if (type === 'modes') donut(host, width, tooltip);
    else horizontal(host, width, tooltip, type === 'operators');
  };
  document.querySelectorAll('[data-chart]').forEach(host => {
    let previousWidth = 0;
    function draw() {
      const width = Math.floor(host.clientWidth);
      if (!width || width === previousWidth) return;
      previousWidth = width; host.replaceChildren();
      const tooltip = document.createElement('p'); tooltip.className = 'chart-tooltip'; tooltip.hidden = true; tooltip.setAttribute('role', 'status');
      window.renderActivationChart(host, host.dataset.chart, width, tooltip);
      host.append(tooltip);
    }
    new ResizeObserver(draw).observe(host);
    draw();
  });
})();
