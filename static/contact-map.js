(() => {
  const box = document.getElementById('qa-report');
  if (!box) return;
  const labels = box.dataset;
  const colors = {grid:'#57d6ff', dxcc:'#ffcb63', missing:'#a8b7c8'};
  const land = new Image();
  land.src = labels.map;
  const view = {zoom:1, x:.5, y:.5};
  const layers=new Set(['grid','dxcc']);
  const legend = (data,current=false) => Object.keys(colors).filter(k=>!current || k==='missing' || layers.has(k)).map(k => labels[k]+' · '+data[k]);
  // Distances refer to square centres or DXCC reference positions.
  const rad=Math.PI/180;
  const locatorKey='qa.map.'+labels.awardId;
  let home=null, routes=false, group=true;
  function locator(value){
    const code=value.trim().toUpperCase();
    if(!/^[A-R]{2}\d{2}(?:[A-X]{2}(?:\d{2}(?:[A-X]{2})?)?)?$/.test(code))return null;
    let lon=-180,lat=-90,size=180;
    for(let i=0;i<code.length/2;i++){
      size/=[18,10,24,10,24][i];
      const base=i%2?48:65;
      lon+=2*size*(code.charCodeAt(2*i)-base);
      lat+=size*(code.charCodeAt(2*i+1)-base);
    }
    return [lon+size,lat+size/2,code];
  }
  function vector([x,y]){
    return [Math.cos(y*rad)*Math.cos(x*rad),Math.cos(y*rad)*Math.sin(x*rad),Math.sin(y*rad)];
  }
  function angle(a,b){
    return Math.acos(Math.max(-1,Math.min(1,a[0]*b[0]+a[1]*b[1]+a[2]*b[2])));
  }
  function distances(data,current){
    if(!home)return [];
    const origin=vector(home), notes=[];
    for(const kind of ['grid','dxcc']){
      if(current && !layers.has(kind))continue;
      let total=0,count=0,max=-1,place='';
      for(const row of data.points){
        if(row[3]!==kind)continue;
        const km=6371*angle(origin,vector(row));
        total+=row[2]*km;count+=row[2];
        if(km>max){max=km;place=row[4];}
      }
      if(count)notes.push(labels[kind]+' · '+labels.mean+' '+Math.round(total/count)+' km · '+labels.max+' '+Math.round(max)+' km ('+place+')');
    }
    return notes;
  }
  function arc(ctx,a,b,project,w){
    const d=angle(a,b);
    if(d<1e-6 || Math.PI-d<1e-6)return;
    let last;
    for(let i=0;i<=48;i++){
      const u=Math.sin(d*(1-i/48)),v=Math.sin(d*i/48);
      const [x,y,z]=a.map((value,k)=>value*u+b[k]*v);
      const [px,py]=project(Math.atan2(y,x)/rad,Math.atan2(z,Math.hypot(x,y))/rad);
      if(last===undefined || Math.abs(px-last)>w/2)ctx.moveTo(px,py);
      else ctx.lineTo(px,py);
      last=px;
    }
  }
  function paint(canvas, data, camera, current=false) {
    const ctx = canvas.getContext('2d');
    const {width:w, height:h} = canvas;
    const {zoom:z,x,y} = camera;
    const left = (.5-x*z)*w, top = (.5-y*z)*h;
    ctx.fillStyle='#0a1a29';
    ctx.fillRect(0,0,w,h);
    ctx.drawImage(land,left,top,w*z,h*z);
    ctx.strokeStyle='#91b6cf23';
    ctx.lineWidth=w/1800;
    ctx.beginPath();
    for(let i=1;i<12;i++){
      const a=left+i*w*z/12, b=top+i*h*z/6;
      ctx.moveTo(a,0);ctx.lineTo(a,h);
      if(i<6){ctx.moveTo(0,b);ctx.lineTo(w,b);}
    }
    ctx.stroke();
    const hits=[], bins=new Map();
    const project=(lon,lat)=>[left+(lon+180)*w*z/360,top+(90-lat)*h*z/180];
    const origin=current && home && vector(home);
    if(origin && routes){
      ctx.beginPath();ctx.strokeStyle='#c1edff98';ctx.lineWidth=w/1150;
      for(const row of data.points.filter(row=>layers.has(row[3])).slice(0,250)){
        arc(ctx,origin,vector(row),project,w*z);
      }
      ctx.stroke();
    }
    for(const row of data.points){
      const [x,y,n,kind]=row;
      if(current && !layers.has(kind))continue;
      const [px,py]=project(x,y);
      const key=current && group ? [kind,Math.floor(px*58/w),Math.floor(py*58/w)].join('/') : row;
      const bin=bins.get(key);
      if(bin){bin[2]+=n;bin[5]++;}
      else bins.set(key,[...row,1]);
    }
    for(const [lon,lat,n,kind,name,amount] of bins.values()){
      if(current && !layers.has(kind))continue;
      const px=left+(lon+180)*w*z/360, py=top+(90-lat)*h*z/180;
      const r=(6+Math.min(17,2*Math.log2(n)))*w/1450;
      if(px < -r || px>w+r || py < -r || py>h+r) continue;
      ctx.beginPath();ctx.arc(px,py,r,0,Math.PI*2);
      ctx.fillStyle=colors[kind]+'cc';ctx.fill();
      ctx.strokeStyle='#0b1626';ctx.lineWidth=w/1400;ctx.stroke();
      const distance=origin && amount===1?' · ≈ '+Math.round(6371*angle(origin,vector([lon,lat])))+' km':'';
      const title=amount===1?name:'× '+amount;
      hits.push({px,py,r,text:title+' · '+n+' QSOs · '+labels[kind]+distance});
    }
    if(origin){
      const [x,y]=project(...home);
      ctx.fillStyle='white';ctx.fillRect(x-8,y-8,16,16);
      ctx.strokeRect(x-8,y-8,16,16);
    }
    return hits;
  }
  async function mount(panel,data){
    const tools=document.createElement('div');
    tools.style.cssText='display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;margin-bottom:.6rem';
    const canvas=document.createElement('canvas'), info=document.createElement('small');
    canvas.width=2400;canvas.height=1200;
    canvas.style.cssText='width:100%;display:block;cursor:grab;touch-action:pan-y';
    canvas.setAttribute('aria-label',legend(data).join(', '));
    info.setAttribute('role','status');
    info.style.cssText='display:block;min-height:2em;padding-top:.45rem';
    panel.append(tools,canvas,info);
    const options=document.createElement('div'), stats=document.createElement('div');
    options.style.cssText=tools.style.cssText;
    const origin=document.createElement('input');
    origin.placeholder='IN52';origin.maxLength=10;origin.style.width='9em';
    const caption=document.createElement('label');
    caption.append(labels.origin+' ',origin);
    options.append(caption);
    function toggle(title,checked,change){
      const label=document.createElement('label'), input=document.createElement('input');
      input.type='checkbox';input.checked=checked;
      input.onchange=()=>{change(input.checked);draw();};
      label.append(input,' '+title);options.append(label);
      return input;
    }
    const routeToggle=toggle(labels.routes,false,v=>routes=v);
    routeToggle.parentElement.title=labels.cap;
    toggle(labels.group,group,v=>group=v);
    function updateOrigin(){
      home=locator(origin.value);
      origin.setAttribute('aria-invalid',String(!!origin.value && !home));
      routeToggle.disabled=!home;
      try{
        if(home)localStorage.setItem(locatorKey,home[2]);
        else localStorage.removeItem(locatorKey);
      }catch{}
      draw();
    }
    try{origin.value=localStorage.getItem(locatorKey)||'';}catch{}
    origin.oninput=updateOrigin;
    if(document.fullscreenEnabled && panel.requestFullscreen){
      const full=document.createElement('button');
      full.type='button';full.className='secondary';full.textContent=labels.full;
      full.onclick=async()=>{
        try{
          if(document.fullscreenElement)await document.exitFullscreen();
          else await panel.requestFullscreen();
        }catch{info.textContent=labels.error;}
      };
      panel.addEventListener('fullscreenchange',()=>full.textContent=document.fullscreenElement?labels.exit:labels.full);
      options.append(full);
    }
    const filters=document.querySelector('.qso-filters');
    if(filters){
      for(const field of ['band','mode']){
        const source=filters.elements.namedItem(field);
        if(!source)continue;
        const label=source.closest('label').cloneNode(true);
        const select=label.querySelector('select');
        select.value=source.value;
        select.onchange=()=>{
          source.value=select.value;
          filters.elements.namedItem('section').value='map';
          filters.action=location.pathname+'#qso-charts';
          filters.requestSubmit();
        };
        options.append(label);
      }
    }
    panel.classList.add('geo-panel');
    tools.after(options,stats);
    let hits=[],drag;
    function draw(){
      const limit=.5/view.zoom;
      for(const k of ['x','y']) view[k]=Math.max(limit,Math.min(1-limit,view[k]));
      canvas.style.touchAction=view.zoom===1?'pan-y':'none';
      stats.textContent=home?distances(data,true).join('   /   '):origin.value?labels.invalid:'';
      if(home && routes && data.points.length>250)stats.textContent+=' · '+labels.cap;
      if(!land.naturalWidth)return;
      hits=paint(canvas,data,view,true);
      info.textContent='';
      canvas.setAttribute('aria-label',legend(data,true).join(', '));
    }
    for(const [title,scale] of [['−',.5],['+',2],[labels.reset,0]]){
      const b=document.createElement('button');
      b.type='button';b.className='secondary';b.textContent=title;
      b.onclick=()=>{view.zoom=Math.min(32,Math.max(1,view.zoom*scale));draw();};
      tools.append(b);
    }
    legend(data).forEach((label,i)=>{
      const item=document.createElement('span');
      const kind=Object.keys(colors)[i];
      const control=document.createElement('label');
      if(kind!=='missing'){
        const toggle=document.createElement('input');
        toggle.type='checkbox';toggle.checked=layers.has(kind);
        toggle.onchange=()=>{
          if(toggle.checked)layers.add(kind);else layers.delete(kind);
          draw();
        };
        control.append(toggle);
      }
      item.style.color=colors[kind];item.textContent=label;
      control.append(item);tools.append(control);
    });
    function point(e){
      const r=canvas.getBoundingClientRect();
      return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height];
    }
    function hover(e){
      const [x,y]=point(e);
      let best=Infinity, label='';
      for(const h of hits){
        const d=Math.hypot(h.px-x*canvas.width,h.py-y*canvas.height);
        if(d<best && d<Math.max(h.r,canvas.width*10/canvas.clientWidth)){best=d;label=h.text;}
      }
      info.textContent=label;
    }
    canvas.addEventListener('wheel',e=>{
      if(!e.shiftKey)return;
      e.preventDefault();
      const [x,y]=point(e), old=view.zoom;
      view.zoom=Math.min(32,Math.max(1,old*(e.deltaY<0?2:.5)));
      view.x+=(x-.5)*(1/old-1/view.zoom);
      view.y+=(y-.5)*(1/old-1/view.zoom);
      draw();
    },{passive:false});
    canvas.onpointerdown=e=>{
      hover(e);
      if(view.zoom===1)return;
      canvas.setPointerCapture(e.pointerId);
      drag={p:point(e),x:view.x,y:view.y};
    };
    canvas.onlostpointercapture=()=>{drag=null;};
    canvas.onpointermove=e=>{
      if(!drag)return hover(e);
      const [x,y]=point(e);
      view.x=drag.x+(drag.p[0]-x)/view.zoom;
      view.y=drag.y+(drag.p[1]-y)/view.zoom;
      draw();
    };
    try {await land.decode();updateOrigin();} catch {info.textContent=labels.error;}
  }
  window.contactMap={mount,async image(data,current){
    await land.decode();
    const canvas=document.createElement('canvas');
    canvas.width=1920;canvas.height=960;
    paint(canvas,data,current?view:{zoom:1,x:.5,y:.5},current);
    const notes=legend(data,current);
    if(current && home)notes.push(labels.origin+' · '+home[2],...distances(data,true));
    return {image:canvas,notes};
  }};
})();
