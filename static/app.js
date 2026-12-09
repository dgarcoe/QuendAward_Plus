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
    button.setAttribute('aria-label', show ? 'Ocultar contraseña' : 'Mostrar contraseña');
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
        message('La sesión o el acceso ha cambiado. Recarga la página para continuar.');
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
      message('Actualización automática activa · cada segundo');
    } catch (error) {
      failures += 1;
      message('Sin conexión: los datos pueden estar desactualizados. Reintentando…');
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
if (qsoTabs && window.Plotly) {
  const plot = document.getElementById('qso-plot');
  const data = JSON.parse(document.getElementById('qso-chart-data').textContent);
  const colors = ['#81c784','#4fc3f7','#ffd54f','#ff8a65','#ba68c8','#71d3df','#aed581','#7986cb','#a1887f','#e57373'];
  const base = {
    paper_bgcolor:'#0e1117', plot_bgcolor:'#0e1117', font:{color:'#fafafa',size:12},
    margin:{l:60,r:45,t:30,b:45}, hoverlabel:{bgcolor:'#262730',font:{color:'#fff'}},
    xaxis:{fixedrange:true,gridcolor:'#30343c',zerolinecolor:'#30343c'},
    yaxis:{fixedrange:true,gridcolor:'#30343c',zerolinecolor:'#30343c'}
  };
  const config = {responsive:true,displayModeBar:false};
  function render(kind) {
    let traces = [], layout = {...base};
    if (kind === 'timeline') {
      traces = [
        {type:'bar',x:data.dates.map(x=>x.date),y:data.dates.map(x=>x.count),name:'Diarios',marker:{color:'#4fc3f7'},hovertemplate:'%{x}: %{y} QSOs<extra></extra>'},
        {type:'scatter',mode:'lines',x:data.dates.map(x=>x.date),y:data.dates.map(x=>x.cumulative),name:'Acumulados',line:{color:'#ffd54f',width:2},yaxis:'y2',hovertemplate:'%{x}: %{y} acumulados<extra></extra>'}
      ];
      layout = {...layout,height:340,legend:{orientation:'h',x:1,xanchor:'right',y:1.12},yaxis:{...base.yaxis,title:'Diarios'},yaxis2:{title:'Acumulados',overlaying:'y',side:'right',fixedrange:true,gridcolor:'#30343c'}};
    } else if (kind === 'matrix') {
      const modes = data.matrix.length ? data.matrix[0].cells.map(x=>x.mode) : [];
      traces = [{type:'heatmap',x:modes,y:data.matrix.map(x=>x.band),z:data.matrix.map(row=>row.cells.map(cell=>cell.count || null)),text:data.matrix.map(row=>row.cells.map(cell=>cell.count || '')),texttemplate:'%{text}',colorscale:[[0,'#1a237e'],[.25,'#1565c0'],[.5,'#42a5f5'],[.75,'#ffb74d'],[1,'#ff5722']],colorbar:{title:'QSOs'},xgap:2,ygap:2,hovertemplate:'%{y} / %{x}: %{z} QSOs<extra></extra>',xaxis:'x',yaxis:'y'},
        {type:'pie',labels:data.modes.map(x=>x.mode),values:data.modes.map(x=>x.count),hole:.48,marker:{colors},textinfo:'label+percent',hovertemplate:'%{label}: %{value} QSOs (%{percent})<extra></extra>',domain:{x:[.36,.64],y:[0,.36]},showlegend:false}];
      layout = {...layout,height:Math.max(560,data.matrix.length*35+350),xaxis:{...base.xaxis,side:'top',domain:[0,1]},yaxis:{...base.yaxis,domain:[.48,1],autorange:'reversed'}};
    } else if (kind === 'bands') {
      traces = [{type:'bar',orientation:'h',x:data.bands.map(x=>x.count),y:data.bands.map(x=>x.band),marker:{color:'#4fc3f7'},text:data.bands.map(x=>x.count),textposition:'outside',cliponaxis:false,hovertemplate:'%{y}: %{x} QSOs<extra></extra>'}];
      layout = {...layout,height:Math.max(240,data.bands.length*38+70),yaxis:{...base.yaxis,autorange:'reversed',gridcolor:'#0e1117'},xaxis:{...base.xaxis,showgrid:false}};
    } else if (kind === 'hours') {
      const max = Math.max(...data.hours.map(x=>x.count),1);
      traces = [{type:'bar',x:data.hours.map(x=>String(x.hour).padStart(2,'0')),y:data.hours.map(x=>x.count),marker:{color:data.hours.map(x=>`rgba(79,195,247,${x.count ? .3+.7*x.count/max : .08})`)},hovertemplate:'%{x}:00 UTC: %{y} QSOs<extra></extra>'}];
      layout = {...layout,height:320,xaxis:{...base.xaxis,title:'UTC',dtick:2},showlegend:false};
    } else {
      const entities = data.dxcc.map(x=>x.entity), totals = Object.fromEntries(data.dxcc.map(x=>[x.entity,x.total]));
      const prefixes = [...new Set(data.dxcc.flatMap(x=>x.prefixes.map(p=>p.prefix)))];
      traces = prefixes.map((prefix,index)=>({type:'bar',orientation:'h',name:prefix,y:entities,x:data.dxcc.map(row=>(row.prefixes.find(p=>p.prefix===prefix)||{}).count||0),marker:{color:colors[index%colors.length]},text:data.dxcc.map(row=>{const p=row.prefixes.find(p=>p.prefix===prefix);return p&&p.count/totals[row.entity]>=.08?prefix:''}),textposition:'inside',insidetextanchor:'end',hovertemplate:`%{y}<br>${prefix}: %{x} QSOs<extra></extra>`,showlegend:false}));
      layout = {...layout,barmode:'stack',height:Math.max(400,entities.length*30+70),margin:{l:170,r:70,t:25,b:35},yaxis:{...base.yaxis,autorange:'reversed',gridcolor:'#0e1117'},xaxis:{...base.xaxis,showgrid:false},uniformtext:{mode:'hide',minsize:10},showlegend:false};
    }
    Plotly.react(plot,traces,layout,config);
  }
  qsoTabs.addEventListener('click', event => {
    const button = event.target.closest('button[data-chart]');
    if (!button) return;
    qsoTabs.querySelectorAll('button').forEach(item=>item.classList.toggle('active',item===button));
    render(button.dataset.chart);
  });
  render('timeline');
}
