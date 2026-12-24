const languagePicker = document.querySelector('.language-picker');
languagePicker?.addEventListener('change', event => {
  if (event.target.name !== 'language') return;
  languagePicker.elements.next.value = location.pathname + location.search + location.hash;
  languagePicker.requestSubmit();
});
const uiMessages = JSON.parse(document.getElementById("client-translations")?.textContent || "{}");
window.qaTranslate = text => uiMessages[text] ?? text;
// Keep the selected tab visible on narrow screens without scrolling the page.
document.querySelectorAll('.tabs').forEach(strip => {
  const active = strip.querySelector('a.active');
  if (active && strip.scrollWidth > strip.clientWidth) {
    const left = active.getBoundingClientRect().left - strip.getBoundingClientRect().left;
    strip.scrollLeft += left - (strip.clientWidth - active.offsetWidth) / 2;
  }
});
document.querySelectorAll('[data-award-selector]').forEach(form => {
  const select = form.querySelector('select');
  const navigate = () => { if (select.value) window.location.assign(select.value); };
  select.addEventListener('change', navigate);
  form.addEventListener('submit', event => { event.preventDefault(); navigate(); });
});
document.querySelectorAll('[data-password-toggle]').forEach(button => {
  button.addEventListener('click', () => {
    const input = document.getElementById(button.getAttribute('aria-controls'));
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(show));
    button.setAttribute('aria-label', show ? window.qaTranslate('Ocultar contraseña') : window.qaTranslate('Mostrar contraseña'));
  });
});

// A single delegated handler also covers forms inserted by live updates.
let pendingAction = null;
const confirmDialog = document.getElementById('action-confirm');
document.addEventListener('submit', event => {
  const form = event.target;
  if (!form.matches('form[data-confirm]') || form.dataset.confirmed === 'yes') return;
  event.preventDefault();
  let prompt = form.dataset.confirm;
  if (prompt === 'reserve') {
    prompt = `¿Reservar ${form.elements.band.value} · ${form.elements.mode.value}? Si ya tienes una reserva en este indicativo, se liberará automáticamente.`;
  }
  pendingAction = form;
  confirmDialog.querySelector('#confirm-text').textContent = prompt;
  confirmDialog.returnValue = 'cancel';
  confirmDialog.showModal();
});
if (confirmDialog) confirmDialog.addEventListener('close', () => {
  const form = pendingAction;
  pendingAction = null;
  if (form && confirmDialog.returnValue === 'confirm') {
    const confirmed = document.createElement('input');
    confirmed.type = 'hidden';
    confirmed.name = 'confirmed';
    confirmed.value = '1';
    form.append(confirmed);
    form.dataset.confirmed = 'yes';
    form.requestSubmit();
  }
});

const liveMatrix = document.querySelector('[data-live-url]');
if (liveMatrix) {
  const status = document.getElementById('live-status');
  let revision = '';
  let timer;
  let inFlight = false;
  let stopped = false;
  let failures = 0;
  function message(text) { if (status.textContent !== text) status.textContent = text; }
  async function refresh() {
    clearTimeout(timer);
    if (stopped) return;
    if (inFlight) return;
    if (document.hidden || pendingAction) { timer = setTimeout(refresh, 1000); return; }
    inFlight = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const url = new URL(liveMatrix.dataset.liveUrl, window.location.origin);
      url.searchParams.set('revision', revision);
      const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store', signal: controller.signal});
      if (response.redirected || [401, 403, 404].includes(response.status)) {
        stopped = true;
        liveMatrix.replaceChildren();
        message(window.qaTranslate('La sesión o el acceso ha cambiado. Recarga la página para continuar.'));
        return;
      }
      if (!response.ok) throw new Error('Refresh failed');
      const result = await response.json();
      // Do not replace the target of an open confirmation dialog.
      if (!pendingAction && result.html && result.revision !== revision) {
        const scroll = liveMatrix.querySelector('.matrix-scroll');
        const left = scroll ? scroll.scrollLeft : 0;
        liveMatrix.innerHTML = result.html;
        liveMatrix.querySelector('.matrix-scroll').scrollLeft = left;
        revision = result.revision;
      }
      failures = 0;
      liveMatrix.querySelectorAll('[data-disconnected]').forEach(button => {
        button.disabled = false;
        delete button.dataset.disconnected;
      });
      message(window.qaTranslate('Actualización automática activa · cada segundo'));
    } catch (error) {
      failures += 1;
      message(window.qaTranslate('Sin conexión: los datos pueden estar desactualizados. Reintentando…'));
      liveMatrix.querySelectorAll('button:not(:disabled)').forEach(button => {
        button.disabled = true;
        button.dataset.disconnected = 'yes';
      });
    } finally {
      clearTimeout(timeout);
      inFlight = false;
      if (!stopped) timer = setTimeout(refresh, Math.min(1000 * (2 ** failures), 15000));
    }
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  window.addEventListener('online', refresh);
  refresh();
}

// A lightweight badge update, independent of the reservation table.
const notificationLink = document.querySelector('[data-notifications-url]');
if (notificationLink) {
  let notificationTimer;
  let notificationBusy = false;
  let notificationStopped = false;
  async function refreshNotifications() {
    clearTimeout(notificationTimer);
    if (notificationStopped || notificationBusy) return;
    if (document.hidden) { notificationTimer = setTimeout(refreshNotifications, 10000); return; }
    notificationBusy = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(notificationLink.dataset.notificationsUrl, {
        credentials: 'same-origin', cache: 'no-store', signal: controller.signal
      });
      if (response.redirected || [401, 403].includes(response.status)) { notificationStopped = true; return; }
      if (!response.ok) throw new Error('Notifications unavailable');
      const result = await response.json();
      notificationLink.querySelector('[data-unread-count]').textContent = result.unread;
      notificationLink.setAttribute('aria-label', `Anuncios pendientes: ${result.unread}`);
    } catch (error) {
      // Preserve the last known count on transient connection failures.
    } finally {
      clearTimeout(timeout);
      notificationBusy = false;
      if (!notificationStopped) notificationTimer = setTimeout(refreshNotifications, 10000);
    }
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshNotifications(); });
  refreshNotifications();
}

const qsoTabs = document.querySelector('[data-qso-tabs]');
if (qsoTabs) {
  const plot = document.getElementById('qso-plot');
  const data = JSON.parse(document.getElementById('qso-chart-data').textContent);
  const palette = ['#81C784','#4FC3F7','#FFD54F','#FF8A65','#BA68C8','#4DD0E1','#AED581','#FFB74D','#F06292','#90A4AE','#DCE775','#7986CB','#A1887F','#80DEEA','#E6EE9C'];
  const modeColors = ['#4FC3F7','#FFD54F','#81C784','#FF8A65','#BA68C8','#4DB6AC'];
  const bandOrder = ['160m','80m','60m','40m','30m','20m','17m','15m','12m','10m','8m','6m','2m','70cm','SAT'];
  const bands = [...data.bands].sort((a,b)=>(bandOrder.indexOf(a.band)<0?99:bandOrder.indexOf(a.band))-(bandOrder.indexOf(b.band)<0?99:bandOrder.indexOf(b.band)));
  const config = {responsive:true,displayModeBar:false,scrollZoom:false};
  const axis = {fixedrange:true,gridcolor:'#30343c',zerolinecolor:'#30343c',tickfont:{size:11},automargin:true};
  const panels = {};
  let selected = 'timeline';
  function layout(height, extra={}) {
    return {height,autosize:true,paper_bgcolor:'#0e1117',plot_bgcolor:'#0e1117',
      font:{color:'#fafafa',size:12},margin:{l:50,r:50,t:35,b:40},
      xaxis:{...axis},yaxis:{...axis},showlegend:false,
      hoverlabel:{bgcolor:'#262730',font:{color:'#fff'}},...extra};
  }
  function draw(target, traces, settings) {
    return Plotly.newPlot(target,traces,settings,config);
  }
  function element(parent) {
    const node=document.createElement('div'); node.className='qso-plot-canvas'; parent.append(node); return node;
  }
  async function render(kind, panel) {
    if (!data.dates.length) { panel.textContent=window.qaTranslate('Todavía no hay QSOs para mostrar.'); return; }
    if (kind==='map') return window.contactMap.mount(panel,data.map);
    if (kind==='timeline') {
      await draw(element(panel),[
        {type:'bar',x:data.dates.map(r=>r.date),y:data.dates.map(r=>r.count),name:window.qaTranslate('Diarios'),marker:{color:'#4FC3F7'},hovertemplate:'%{x}: %{y} QSOs<extra></extra>'},
        {type:'scatter',mode:'lines',x:data.dates.map(r=>r.date),y:data.dates.map(r=>r.cumulative),name:window.qaTranslate('Acumulados'),line:{color:'#FFD54F',width:2},yaxis:'y2'}
      ],layout(260,{bargap:.15,showlegend:true,legend:{orientation:'h',x:1,xanchor:'right',y:1.04,yanchor:'bottom'},
        xaxis:{...axis,type:'date',showgrid:false},
        yaxis:{...axis,rangemode:'tozero',title:{text:window.qaTranslate('Diarios'),font:{color:'#4FC3F7',size:11}}},
        yaxis2:{...axis,title:{text:window.qaTranslate('Acumulados'),font:{color:'#FFD54F',size:11}},overlaying:'y',side:'right',showgrid:false,tickfont:{color:'#FFD54F',size:10}}}));
    } else if (kind==='matrix') {
      const modes=data.matrix[0].cells.filter((c,i)=>data.matrix.some(r=>r.cells[i].count>0)).map(c=>c.mode);
      await draw(element(panel),[{type:'heatmap',x:modes,y:data.matrix.map(r=>r.band),
        z:data.matrix.map(r=>modes.map(m=>r.cells.find(c=>c.mode===m).count||null)),
        text:data.matrix.map(r=>modes.map(m=>r.cells.find(c=>c.mode===m).count||'')),
        texttemplate:'%{text}',textfont:{size:12,color:'#fff'},hoverongaps:false,
        colorscale:[[0,'#1a237e'],[.25,'#1565c0'],[.5,'#42a5f5'],[.75,'#ffb74d'],[1,'#ff5722']],
        colorbar:{title:{text:'QSOs'},thickness:20,len:.85},xgap:2,ygap:2,hovertemplate:'%{y} / %{x}: %{z} QSOs<extra></extra>'}],
        layout(Math.max(150,data.matrix.length*28+60),{margin:{l:50,r:65,t:35,b:5},xaxis:{...axis,side:'top',type:'category'},yaxis:{...axis,autorange:'reversed',type:'category'}}));
      await draw(element(panel),[{type:'pie',labels:data.modes.map(r=>r.mode),values:data.modes.map(r=>r.count),
        hole:.45,sort:false,marker:{colors:modeColors},textinfo:'label+percent',textposition:'inside',
        textfont:{size:12,color:'#fff'},hovertemplate:'%{label}: %{value} QSOs (%{percent})<extra></extra>'}],
        layout(280,{margin:{l:5,r:5,t:15,b:5},uniformtext:{minsize:10,mode:'hide'}}));
    } else if (kind==='bands') {
      const max=Math.max(...bands.map(r=>r.count));
      await draw(element(panel),[{type:'bar',orientation:'h',x:bands.map(r=>r.count),y:bands.map(r=>r.band),
        marker:{color:'#4FC3F7'},text:bands.map(r=>r.count),textposition:'outside',cliponaxis:false,
        hovertemplate:'%{y}: %{x} QSOs<extra></extra>'}],
        layout(Math.max(180,bands.length*28+50),{margin:{l:50,r:35,t:5,b:35},bargap:.2,
          xaxis:{...axis,range:[0,max*1.05],showgrid:false},yaxis:{...axis,autorange:'reversed',type:'category',showgrid:false}}));
    } else if (kind==='hours') {
      const max=Math.max(...data.hours.map(r=>r.count),1);
      await draw(element(panel),[{type:'bar',x:data.hours.map(r=>r.hour),y:data.hours.map(r=>r.count),
        marker:{color:data.hours.map(r=>'rgba(79,195,247,'+(.3+.7*r.count/max)+')')},
        hovertemplate:'%{x}:00 UTC: %{y} QSOs<extra></extra>'}],
        layout(240,{margin:{l:40,r:10,t:20,b:45},bargap:.2,xaxis:{...axis,title:{text:window.qaTranslate('UTC')},range:[-.5,23.5],dtick:2,showgrid:false},yaxis:{...axis,rangemode:'tozero'}}));
    } else {
      const rows=[...data.dxcc].sort((a,b)=>b.total-a.total), names=rows.map(r=>r.entity);
      const note=document.createElement('p'); note.className='muted';
      note.textContent=window.qaTranslate('Entidades DXCC: ')+rows.filter(r=>r.entity!=='Other / unknown').length;
      panel.append(note);
      const max=Math.max(...rows.map(r=>r.total),1);
      const prefixes=[...new Set(rows.flatMap(r=>r.prefixes.map(p=>p.prefix)))];
      const width=panel.clientWidth;
      const traces=prefixes.map((prefix,i)=>({
        type:'bar',orientation:'h',name:prefix,y:names,
        x:rows.map(r=>(r.prefixes.find(p=>p.prefix===prefix)||{}).count||0),
        marker:{color:palette[i%palette.length]},text:rows.map(r=>{
          const count=(r.prefixes.find(p=>p.prefix===prefix)||{}).count||0;
          return count/max*Math.max(100,width-220)>prefix.length*7+12?prefix:'';
        }),textposition:'inside',insidetextanchor:'end',textfont:{size:11,color:'#fff'},constraintext:'inside',
        hovertemplate:'%{y}<br>'+prefix+': %{x} QSOs<extra></extra>',showlegend:false
      }));
      await draw(element(panel),traces,layout(Math.max(200,rows.length*30+40),{
        barmode:'stack',bargap:.18,margin:{l:width<600?105:150,r:40,t:10,b:10},
        xaxis:{...axis,range:[0,max*1.05],visible:false},
        yaxis:{...axis,type:'category',categoryorder:'array',categoryarray:names,autorange:'reversed',showgrid:false,tickfont:{size:width<600?10:12}},
        uniformtext:{minsize:10,mode:'hide'},annotations:rows.map(r=>({x:r.total,y:r.entity,xref:'x',yref:'y',text:String(r.total),showarrow:false,xanchor:'left',xshift:5,font:{size:11,color:'#fff'}}))
      }));
    }
  }
  async function select(kind) {
    selected=kind;
    document.querySelector('.qso-filters [name=section]').value=kind;
    qsoTabs.querySelectorAll('button').forEach(button=>{
      const active=button.dataset.chart===kind; button.classList.toggle('active',active);
      button.setAttribute('aria-selected',String(active)); button.setAttribute('role','tab');
    });
    Object.values(panels).forEach(panel=>{panel.hidden=true;});
    if (!panels[kind]) {
      const panel=element(plot); panel.setAttribute('role','tabpanel'); panels[kind]=panel;
      if(kind!=='map' && !window.Plotly){
        panel.textContent=window.qaTranslate('No se pudo cargar el motor de gráficas. Recarga la página para reintentar.');
      } else await render(kind,panel);
      panel.hidden=selected!==kind;
    } else {
      panels[kind].hidden=false;
      panels[kind].querySelectorAll('.js-plotly-plot').forEach(node=>Plotly.Plots.resize(node));
    }
  }
  qsoTabs.setAttribute('role','tablist');
  qsoTabs.addEventListener('click',event=>{
    const button=event.target.closest('button[data-chart]'); if(button) select(button.dataset.chart);
  });
  window.renderQsoChart=render;
  select(qsoTabs.dataset.initial || 'timeline');
}

document.querySelectorAll('[data-import-progress]').forEach(container => {
  const meter = container.querySelector('progress');
  const label = container.querySelector('span');
  async function update() {
    try {
      const response = await fetch(container.dataset.importProgress, {cache: 'no-store'});
      if ([403, 404].includes(response.status)) {
        label.textContent = window.qaTranslate('Importación no disponible.');
        meter.hidden = true;
        return;
      }
      if (!response.ok) throw new Error();
      const state = await response.json();
      meter.value = state.percent;
      if (state.failed) {
        label.textContent = window.qaTranslate('Error de importación. Puedes volver a subir el archivo.');
        meter.hidden = true;
        return;
      }
      if (state.done) {
        label.textContent = state.inserted + window.qaTranslate(' importados · ') + state.duplicates +
          window.qaTranslate(' duplicados · ') + state.invalid + window.qaTranslate(' inválidos');
        container.querySelector('a').hidden = false;
        return;
      }
      label.textContent = state.percent ? state.percent + window.qaTranslate('% procesado') : window.qaTranslate('Pendiente de procesar');
    } catch {
      label.textContent = window.qaTranslate('Reconectando…');
    }
    window.setTimeout(update, 1200);
  }
  update();
});
