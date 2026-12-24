(() => {
  const box = document.getElementById('qa-report');
  if (!box) return;
  const labels = box.dataset;
  const colors = {grid:'#57d6ff', dxcc:'#ffcb63', missing:'#a8b7c8'};
  const land = new Image();
  land.src = labels.map;
  const view = {zoom:1, x:.5, y:.5};
  const legend = data => Object.keys(colors).map(k => labels[k]+' · '+data[k]);
  function paint(canvas, data, camera) {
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
    const hits=[];
    for(const [lon,lat,n,kind,name] of data.points){
      const px=left+(lon+180)*w*z/360, py=top+(90-lat)*h*z/180;
      const r=(4+Math.min(17,2*Math.log2(n)))*w/1450;
      if(px < -r || px>w+r || py < -r || py>h+r) continue;
      ctx.beginPath();ctx.arc(px,py,r,0,Math.PI*2);
      ctx.fillStyle=colors[kind]+'cc';ctx.fill();
      ctx.strokeStyle='#0b1626';ctx.lineWidth=w/1400;ctx.stroke();
      hits.push({px,py,r,text:name+' · '+n+' QSOs · '+labels[kind]});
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
    let hits=[],drag;
    function draw(){
      const limit=.5/view.zoom;
      for(const k of ['x','y']) view[k]=Math.max(limit,Math.min(1-limit,view[k]));
      canvas.style.touchAction=view.zoom===1?'pan-y':'none';
      hits=paint(canvas,data,view);
    }
    for(const [title,scale] of [['−',.5],['+',2],[labels.reset,0]]){
      const b=document.createElement('button');
      b.type='button';b.className='secondary';b.textContent=title;
      b.onclick=()=>{view.zoom=Math.min(32,Math.max(1,view.zoom*scale));draw();};
      tools.append(b);
    }
    legend(data).forEach((label,i)=>{
      const item=document.createElement('span');
      item.style.color=Object.values(colors)[i];item.textContent=label;tools.append(item);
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
    try {await land.decode();draw();} catch {info.textContent=labels.error;}
  }
  window.contactMap={mount,async image(data,current){
    await land.decode();
    const canvas=document.createElement('canvas');
    canvas.width=1920;canvas.height=960;
    paint(canvas,data,current?view:{zoom:1,x:.5,y:.5});
    return {image:canvas,notes:legend(data)};
  }};
})();
