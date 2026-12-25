(() => {
  const qsoTabs = document.querySelector('[data-qso-tabs]');
  if (qsoTabs) {
    const plot = document.getElementById('qso-plot');
    const data = JSON.parse(document.getElementById('qso-chart-data').textContent);
    const palette = [
      '#81C784',
      '#4FC3F7',
      '#FFD54F',
      '#FF8A65',
      '#BA68C8',
      '#4DD0E1',
      '#AED581',
      '#FFB74D',
      '#F06292',
      '#90A4AE',
      '#DCE775',
      '#7986CB',
      '#A1887F',
      '#80DEEA',
      '#E6EE9C',
    ];
    const modeColors = ['#4FC3F7', '#FFD54F', '#81C784', '#FF8A65', '#BA68C8', '#4DB6AC'];
    const bandOrder = [
      '160m',
      '80m',
      '60m',
      '40m',
      '30m',
      '20m',
      '17m',
      '15m',
      '12m',
      '10m',
      '8m',
      '6m',
      '2m',
      '70cm',
      'SAT',
    ];
    const order = new Map(bandOrder.map((band, index) => [band, index]));
    const bands = [...data.bands].sort(
      (a, b) => (order.get(a.band) ?? 99) - (order.get(b.band) ?? 99),
    );
    const config = { responsive: true, displayModeBar: false, scrollZoom: false };
    const axis = {
      fixedrange: true,
      gridcolor: '#30343c',
      zerolinecolor: '#30343c',
      tickfont: { size: 11 },
      automargin: true,
    };
    const panels = {};
    let selected = 'timeline';
    function layout(height, extra = {}) {
      return {
        height,
        autosize: true,
        paper_bgcolor: '#0e1117',
        plot_bgcolor: '#0e1117',
        font: { color: '#fafafa', size: 12 },
        margin: { l: 50, r: 50, t: 35, b: 40 },
        xaxis: { ...axis },
        yaxis: { ...axis },
        showlegend: false,
        hoverlabel: { bgcolor: '#262730', font: { color: '#fff' } },
        ...extra,
      };
    }
    function draw(target, traces, settings) {
      return Plotly.newPlot(target, traces, settings, config);
    }
    function element(parent) {
      const node = document.createElement('div');
      node.className = 'qso-plot-canvas';
      parent.append(node);
      return node;
    }
    async function render(kind, panel) {
      if (!data.dates.length) {
        panel.textContent = window.qaTranslate('Todavía no hay QSOs para mostrar.');
        return;
      }
      if (kind === 'map') return window.contactMap.mount(panel, data.map);
      return charts[kind](panel);
    }
    const charts = {
      async timeline(panel) {
        await draw(
          element(panel),
          [
            {
              type: 'bar',
              x: data.dates.map((r) => r.date),
              y: data.dates.map((r) => r.count),
              name: window.qaTranslate('Diarios'),
              marker: { color: '#4FC3F7' },
              hovertemplate: '%{x}: %{y} QSOs<extra></extra>',
            },
            {
              type: 'scatter',
              mode: 'lines',
              x: data.dates.map((r) => r.date),
              y: data.dates.map((r) => r.cumulative),
              name: window.qaTranslate('Acumulados'),
              line: { color: '#FFD54F', width: 2 },
              yaxis: 'y2',
            },
          ],
          layout(260, {
            bargap: 0.15,
            showlegend: true,
            legend: { orientation: 'h', x: 1, xanchor: 'right', y: 1.04, yanchor: 'bottom' },
            xaxis: { ...axis, type: 'date', showgrid: false },
            yaxis: {
              ...axis,
              rangemode: 'tozero',
              title: { text: window.qaTranslate('Diarios'), font: { color: '#4FC3F7', size: 11 } },
            },
            yaxis2: {
              ...axis,
              title: {
                text: window.qaTranslate('Acumulados'),
                font: { color: '#FFD54F', size: 11 },
              },
              overlaying: 'y',
              side: 'right',
              showgrid: false,
              tickfont: { color: '#FFD54F', size: 10 },
            },
          }),
        );
      },
      async matrix(panel) {
        const modes = data.matrix[0].cells
          .filter((c, i) => data.matrix.some((r) => r.cells[i].count > 0))
          .map((c) => c.mode);
        await draw(
          element(panel),
          [
            {
              type: 'heatmap',
              x: modes,
              y: data.matrix.map((r) => r.band),
              z: data.matrix.map((r) =>
                modes.map((m) => r.cells.find((c) => c.mode === m).count || null),
              ),
              text: data.matrix.map((r) =>
                modes.map((m) => r.cells.find((c) => c.mode === m).count || ''),
              ),
              texttemplate: '%{text}',
              textfont: { size: 12, color: '#fff' },
              hoverongaps: false,
              colorscale: [
                [0, '#1a237e'],
                [0.25, '#1565c0'],
                [0.5, '#42a5f5'],
                [0.75, '#ffb74d'],
                [1, '#ff5722'],
              ],
              colorbar: { title: { text: 'QSOs' }, thickness: 20, len: 0.85 },
              xgap: 2,
              ygap: 2,
              hovertemplate: '%{y} / %{x}: %{z} QSOs<extra></extra>',
            },
          ],
          layout(Math.max(150, data.matrix.length * 28 + 60), {
            margin: { l: 50, r: 65, t: 35, b: 5 },
            xaxis: { ...axis, side: 'top', type: 'category' },
            yaxis: { ...axis, autorange: 'reversed', type: 'category' },
          }),
        );
        await draw(
          element(panel),
          [
            {
              type: 'pie',
              labels: data.modes.map((r) => r.mode),
              values: data.modes.map((r) => r.count),
              hole: 0.45,
              sort: false,
              marker: { colors: modeColors },
              textinfo: 'label+percent',
              textposition: 'inside',
              textfont: { size: 12, color: '#fff' },
              hovertemplate: '%{label}: %{value} QSOs (%{percent})<extra></extra>',
            },
          ],
          layout(280, {
            margin: { l: 5, r: 5, t: 15, b: 5 },
            uniformtext: { minsize: 10, mode: 'hide' },
          }),
        );
      },
      async bands(panel) {
        const max = Math.max(...bands.map((r) => r.count));
        await draw(
          element(panel),
          [
            {
              type: 'bar',
              orientation: 'h',
              x: bands.map((r) => r.count),
              y: bands.map((r) => r.band),
              marker: { color: '#4FC3F7' },
              text: bands.map((r) => r.count),
              textposition: 'outside',
              cliponaxis: false,
              hovertemplate: '%{y}: %{x} QSOs<extra></extra>',
            },
          ],
          layout(Math.max(180, bands.length * 28 + 50), {
            margin: { l: 50, r: 35, t: 5, b: 35 },
            bargap: 0.2,
            xaxis: { ...axis, range: [0, max * 1.05], showgrid: false },
            yaxis: { ...axis, autorange: 'reversed', type: 'category', showgrid: false },
          }),
        );
      },
      async hours(panel) {
        const max = Math.max(...data.hours.map((r) => r.count), 1);
        await draw(
          element(panel),
          [
            {
              type: 'bar',
              x: data.hours.map((r) => r.hour),
              y: data.hours.map((r) => r.count),
              marker: {
                color: data.hours.map(
                  (r) => 'rgba(79,195,247,' + (0.3 + (0.7 * r.count) / max) + ')',
                ),
              },
              hovertemplate: '%{x}:00 UTC: %{y} QSOs<extra></extra>',
            },
          ],
          layout(240, {
            margin: { l: 40, r: 10, t: 20, b: 45 },
            bargap: 0.2,
            xaxis: {
              ...axis,
              title: { text: window.qaTranslate('UTC') },
              range: [-0.5, 23.5],
              dtick: 2,
              showgrid: false,
            },
            yaxis: { ...axis, rangemode: 'tozero' },
          }),
        );
      },
      async dxcc(panel) {
        const rows = [...data.dxcc].sort((a, b) => b.total - a.total),
          names = rows.map((r) => r.entity);
        const note = document.createElement('p');
        note.className = 'muted';
        note.textContent =
          window.qaTranslate('Entidades DXCC: ') +
          rows.filter((r) => r.entity !== 'Other / unknown').length;
        panel.append(note);
        const max = Math.max(...rows.map((r) => r.total), 1);
        const prefixes = [...new Set(rows.flatMap((r) => r.prefixes.map((p) => p.prefix)))];
        const width = panel.clientWidth;
        const byPrefix = rows.map((row) => new Map(row.prefixes.map((p) => [p.prefix, p.count])));
        const traces = prefixes.map((prefix, i) => ({
          type: 'bar',
          orientation: 'h',
          name: prefix,
          y: names,
          x: byPrefix.map((counts) => counts.get(prefix) || 0),
          marker: { color: palette[i % palette.length] },
          text: byPrefix.map((counts) => {
            const count = counts.get(prefix) || 0;
            return (count / max) * Math.max(100, width - 220) > prefix.length * 7 + 12
              ? prefix
              : '';
          }),
          textposition: 'inside',
          insidetextanchor: 'end',
          textfont: { size: 11, color: '#fff' },
          constraintext: 'inside',
          hovertemplate: '%{y}<br>' + prefix + ': %{x} QSOs<extra></extra>',
          showlegend: false,
        }));
        await draw(
          element(panel),
          traces,
          layout(Math.max(200, rows.length * 30 + 40), {
            barmode: 'stack',
            bargap: 0.18,
            margin: { l: width < 600 ? 105 : 150, r: 40, t: 10, b: 10 },
            xaxis: { ...axis, range: [0, max * 1.05], visible: false },
            yaxis: {
              ...axis,
              type: 'category',
              categoryorder: 'array',
              categoryarray: names,
              autorange: 'reversed',
              showgrid: false,
              tickfont: { size: width < 600 ? 10 : 12 },
            },
            uniformtext: { minsize: 10, mode: 'hide' },
            annotations: rows.map((r) => ({
              x: r.total,
              y: r.entity,
              xref: 'x',
              yref: 'y',
              text: String(r.total),
              showarrow: false,
              xanchor: 'left',
              xshift: 5,
              font: { size: 11, color: '#fff' },
            })),
          }),
        );
      },
    };
    async function select(kind) {
      selected = kind;
      document.querySelector('.qso-filters [name=section]').value = kind;
      qsoTabs.querySelectorAll('button').forEach((button) => {
        const active = button.dataset.chart === kind;
        button.classList.toggle('active', active);
        button.setAttribute('aria-selected', String(active));
        button.setAttribute('role', 'tab');
      });
      Object.values(panels).forEach((panel) => {
        panel.hidden = true;
      });
      if (!panels[kind]) {
        const panel = element(plot);
        panel.setAttribute('role', 'tabpanel');
        panels[kind] = panel;
        if (kind !== 'map' && !window.Plotly) {
          panel.textContent = window.qaTranslate(
            'No se pudo cargar el motor de gráficas. Recarga la página para reintentar.',
          );
        } else await render(kind, panel);
        panel.hidden = selected !== kind;
      } else {
        panels[kind].hidden = false;
        panels[kind]
          .querySelectorAll('.js-plotly-plot')
          .forEach((node) => Plotly.Plots.resize(node));
      }
    }
    qsoTabs.setAttribute('role', 'tablist');
    qsoTabs.addEventListener('click', (event) => {
      const button = event.target.closest('button[data-chart]');
      if (button) select(button.dataset.chart);
    });
    window.renderQsoChart = render;
    select(qsoTabs.dataset.initial || 'timeline');
  }
})();
