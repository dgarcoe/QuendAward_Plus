(() => {
  const form = document.getElementById('designer');
  const template = document.getElementById('overlay-tools');
  if (!form || !template || !window.fabric) return;
  const initial = JSON.parse(document.getElementById('overlay-data').textContent);
  const hidden = document.createElement('input');
  hidden.type = 'hidden';
  hidden.name = 'overlays';
  form.append(hidden);
  const sheets = [];
  const all = () => sheets.flatMap(s => s.items);
  const sync = () => { hidden.value = JSON.stringify(all()); form.dispatchEvent(new Event('editor-change')); };
  const clamp = (v, max) => Math.round(Math.max(0, Math.min(v,max)));
  const front = document.getElementById('qa-front');
  if (front) {
    const frame = document.createElement('div');
    frame.className = 'ot-front';
    front.before(frame);
    frame.append(front);
    setup(frame,'front',1650,1050);
  }
  setup(document.getElementById('qa-stage'),front?'back':'diploma',front?1650:2100,front?1050:1485);
  sync();

  function setup(stage,face,width,height) {
    const sheet = {items:initial.filter(it=>it.face===face)};
    sheets.push(sheet);
    const tools = template.content.firstElementChild.cloneNode(true);
    const editor = stage.closest('.qa-editor');
    const find = sel => tools.querySelector(sel) || editor.querySelector(sel);
    const list = find('[data-list]'), error = find('[data-error]');
    const controls = [...tools.querySelectorAll('[data-key]')];
    const viewport = document.createElement('div');
    viewport.className = 'ot-viewport';
    editor.classList.add('ot-editor');
    const original = editor.querySelector('.qa-controls');
    const sections = [...original.querySelectorAll('[data-panel]')];
    find('[data-key=x]').max=width;
    find('[data-key=y]').max=height;
    const expand = find('[data-expand]');
    if(document.fullscreenEnabled && editor.requestFullscreen){
      expand.hidden=false;
      expand.onclick=async()=>{
        if(document.fullscreenElement===editor) await document.exitFullscreen();
        else await editor.requestFullscreen().catch(()=>{expand.hidden=true;});
      };
      editor.addEventListener('fullscreenchange',()=>{
        const full=document.fullscreenElement===editor;
        expand.firstElementChild.hidden=full;
        expand.lastElementChild.hidden=!full;
        expand.setAttribute('aria-pressed',String(full));
      });
    }
    const background = find('[data-background]');
    const blocks = [...stage.querySelectorAll('.qa-layer')];
    const baseButtons = new Map();
    const toolbar = find('.ot-toolbar');
    const dock = find('.ot-dock');
    stage.before(tools, viewport);
    viewport.append(stage);
    original.before(dock);
    const settings = document.createElement('div');
    settings.className = 'ot-settings';
    settings.append(...original.childNodes);
    original.append(settings);
    dock.append(original);
    const buttonFor = section => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'secondary';
      button.textContent = section.querySelector('summary').textContent.trim();
      button.onclick = () => selectBase(section);
      baseButtons.set(section, button);
      return button;
    };
    for(const section of sections){
      const button = buttonFor(section);
      const toggle = section.querySelector('[data-visibility] input');
      if(toggle){
        const group = document.createElement('span');
        group.className = 'dp-option';
        toggle.setAttribute('aria-label', button.textContent);
        const label = toggle.closest('label');
        group.append(toggle, button);
        label.remove();
        toggle.addEventListener('change',()=>selectBase(toggle.checked ? section : null));
        background.before(group);
      }else background.before(button);
      original.append(section);
    }
    let base = sections.find(s=>s.querySelector('.errorlist')) || null;
    function selectBase(section){
      if(loading) return;
      base = section;
      select(-1);
    }
    background.onclick = () => selectBase(null);
    original.addEventListener('invalid', event => selectBase(event.target.closest('[data-panel]')), true);
    function showBase(active){
      original.hidden = !active;
      settings.hidden = !active || !!base;
      background.setAttribute('aria-pressed',String(active && !base));
      for(const section of sections){
        const current = active && section===base;
        section.hidden = !current;
        section.open = current;
        baseButtons.get(section).setAttribute('aria-pressed',String(current));
      }
      for(const block of blocks){
        block.classList.toggle('ot-selected', active && base?.dataset.panel===block.dataset.key);
      }
    }
    const el = document.createElement('canvas');
    stage.append(el);
    const canvas = new fabric.Canvas(el,{width,height,enableRetinaScaling:false,
      selection:false,selectionKey:null,preserveObjectStacking:true,uniformScaling:true,skipOffscreen:false});
    function resize(){
      if(stage.clientWidth) canvas.setDimensions({width:stage.clientWidth+'px',height:stage.clientHeight+'px'},{cssOnly:true});
    }
    new ResizeObserver(resize).observe(stage);
    resize();
    const zoom = find('[data-zoom]');
    find('[data-fit-view]').onclick=()=>{
      zoom.value='1';
      zoom.onchange();
      viewport.scrollLeft=viewport.scrollTop=0;
    };
    zoom.onchange=()=>{stage.style.width = +zoom.value*100+'%'; resize();};
    // Fabric covers the original blocks. Forward a drag only when no overlay was hit.
    stage.addEventListener('pointerdown', e=>{
      if(loading || !e.isPrimary || e.button!==0 || !blocks.length) return;
      if(e.target.closest('.dp-grip') || canvas.findTarget(e)) return;
      const hits = document.elementsFromPoint(e.clientX,e.clientY).filter(node=>blocks.includes(node));
      const block = (face==='diploma' && hits.find(node=>node.classList.contains('ot-selected'))) || hits[0];
      if(!block) return;
      const section = sections.find(s=>s.dataset.panel===block.dataset.key);
      if(!section) return;
      e.stopPropagation();
      selectBase(section);
      block.dispatchEvent(new CustomEvent('qa-drag',{detail:e}));
    },true);
    let selected=-1, loading=false, delay;
    const history=[structuredClone(sheet.items)];
    let cursor=0;
    function remember(){
      sync();
      history.splice(++cursor);
      history.push(structuredClone(sheet.items));
      if(history.length>35){history.shift();cursor--;}
      panel();
    }
    function panel(){
      const item=sheet.items[selected];
      find('[data-count]').textContent=sheet.items.length;
      find('[data-do=undo]').disabled=!cursor;
      find('[data-do=redo]').disabled=cursor===history.length-1;
      const scroll = list.scrollTop;
      const focused=list.contains(document.activeElement);
      list.replaceChildren();
      sheet.items.forEach((v,i)=>{
        const title=v.kind==='text'?v.text:find('[value="'+v.kind+'"]')?.textContent || find('[data-do=image]').textContent.slice(2);
        const row=document.createElement('button');
        row.type='button';
        row.className='secondary';
        row.textContent=(v.locked?'🔒 ':'')+(title || '—');
        row.title=row.textContent;
        row.dataset.kind=v.kind;
        row.setAttribute('aria-pressed',String(selected===i));
        row.onclick=()=>select(i);
        list.prepend(row);
      });
      list.scrollTop=scroll;
      if(focused)list.querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
      showBase(!item);
      find('[data-props]').hidden=!item;
      if(!item)return;
      find('[data-words]').hidden=item.kind!=='text';
      find('[data-key=color]').hidden=item.kind==='image';
      find('[data-lock]').checked=item.locked;
      for(const field of controls){
        field.disabled=item.locked;
        if(field!==document.activeElement && field.dataset.key in item)field.value=item[field.dataset.key];
      }
      for(const btn of dock.querySelectorAll('[data-props] button'))btn.disabled=item.locked && btn.dataset.do!=='clone';
    }
    function select(i){
      if(loading)return;
      if(i<0)canvas.discardActiveObject();
      else if(canvas.item(i))canvas.setActiveObject(canvas.item(i));
      selected=i;
      canvas.requestRenderAll();
      panel();
    }

    for(const event of ['selection:created','selection:updated','selection:cleared']){
      canvas.on(event,()=>{if(!loading){selected=canvas.getObjects().indexOf(canvas.getActiveObject());panel();}});
    }
    function apply(obj,item){
      obj.set({originX:'center',originY:'center',left:item.x,top:item.y,angle:item.angle,
        opacity:item.opacity/100,scaleX:item.w/obj.width,scaleY:item.h/obj.height,
        lockSkewingX:true,lockSkewingY:true,lockScalingFlip:true,lockMovementX:item.locked,lockMovementY:item.locked,
        lockRotation:item.locked,hasControls:!item.locked,strokeWidth:0,
        cornerSize:12,transparentCorners:false,cornerColor:'#007fdc',borderColor:'#6dd9ef'});
      if(item.color)obj.set('fill',item.color);
      obj.setCoords();
    }
    async function bitmap(item){
      if(item.kind==='image')return fabric.FabricImage.fromURL(item.src);
      if(item.kind!=='text')return item.kind==='ellipse'?
        new fabric.Ellipse({rx:item.w/2,ry:item.h/2}):new fabric.Rect({width:item.w,height:item.h});
      const data=new FormData();
      data.set('action','overlay');
      data.set('csrfmiddlewaretoken',form.elements.csrfmiddlewaretoken.value);
      data.set('name',form.elements.namedItem('name')?.value || '');
      data.set('overlays',JSON.stringify([item]));
      const res=await fetch(location.href,{method:'POST',body:data});
      if(!res.ok)throw Error();
      return fabric.FabricImage.fromURL((await res.json()).src);
    }
    async function redraw(index=-1){
      loading=true;
      dock.inert=true;
      toolbar.inert=true;
      error.hidden=true;
      try{
        const objects=await Promise.all(sheet.items.map(bitmap));
        canvas.clear();
        objects.forEach((obj,i)=>{apply(obj,sheet.items[i]);canvas.add(obj);});
      }catch{error.hidden=false;index=-1;}
      finally{loading=false;dock.inert=false;toolbar.inert=false;select(index);}
    }
    async function refresh(item,obj){
      if(!obj || item.kind!=='text')return;
      const snapshot=JSON.stringify(item);
      try{
        const img=await bitmap(item);
        if(snapshot!==JSON.stringify(item) || !canvas.contains(obj))return;
        obj.setElement(img.getElement());apply(obj,item);canvas.requestRenderAll();
      }catch{error.hidden=false;}
    }
    canvas.on('object:moving',({target:o,e})=>{
      const snap=!e.altKey && document.getElementById('qa-snap').checked;
      const bounds=o.getBoundingRect();
      for(const [axis,key,max,extent] of [['left','x',width,'width'],['top','y',height,'height']]){
        o[axis]=clamp(o[axis],max);
        if(!snap)continue;
        const anchors=[max/2,bounds[extent]/2,max-bounds[extent]/2,
          ...sheet.items.filter((_,i)=>i!==selected).map(it=>it[key])];
        const at=anchors.find(v=>Math.abs(v-o[axis])<5*width/stage.clientWidth);
        if(at!==undefined)o[axis]=clamp(at,max);
      }
    });
    canvas.on('object:modified',({target:o,action})=>{
      const item=sheet.items[canvas.getObjects().indexOf(o)];
      if(!item)return;
      const old=item.h;
      Object.assign(item,{x:clamp(o.left,width),y:clamp(o.top,height),angle:Math.round(o.angle)%360,
        w:Math.max(1,clamp(o.getScaledWidth(),width)),h:Math.max(1,clamp(o.getScaledHeight(),height))});
      if(item.kind==='text' && old!==item.h)item.size=Math.max(8,clamp(item.size*item.h/old,240));
      apply(o,item);remember();refresh(item,o);
    });
    function append(item){
      if(all().length>=32 || new Blob([JSON.stringify([...all(),item])]).size>1780000){error.hidden=false;return;}
      sheet.items.push(item);remember();redraw(sheet.items.length-1);
    }
    function add(kind,attrs={}){
      const size={text:[640,110],ellipse:[220,220],rect:[440,140],line:[500,8]}[kind]||[300,200];
      append({kind,face,x:width/2,y:Math.round(height/2),w:size[0],h:size[1],angle:0,
        opacity:100,locked:false,color:kind==='text'?'#ffffff':'#007fdc',
        ...(kind==='text'?{size:54,font:'sans',text:find('[data-do=text]').textContent.slice(2)}:{}),...attrs});
    }
    find('[data-shape]').onchange=e=>{if(e.target.value)add(e.target.value);e.target.value='';};
    find('[data-field]').onchange=e=>{
      if(!e.target.value)return;
      const token='{'+e.target.value+'}';
      const text=find('textarea');
      if(sheet.items[selected]?.kind==='text' && !text.disabled){
        text.setRangeText(token,text.selectionStart,text.selectionEnd,'end');
        text.dispatchEvent(new Event('input'));text.dispatchEvent(new Event('change'));
      }else add('text',{text:token});
      e.target.value='';
    };
    const file=find('[data-file]');
    file.onchange=async()=>{
      const f=file.files[0];file.value='';
      if(!f)return;
      try{
        if(!['image/png','image/jpeg','image/gif'].includes(f.type)||f.size>10485760)throw Error();
        const img=await createImageBitmap(f);
        const ratio=Math.min(1,1200/Math.max(img.width,img.height));
        const buf=document.createElement('canvas');
        buf.width=Math.max(1,Math.round(img.width*ratio));buf.height=Math.max(1,Math.round(img.height*ratio));
        buf.getContext('2d').drawImage(img,0,0,buf.width,buf.height);img.close();
        const scale=Math.min(1,450/Math.max(buf.width,buf.height));
        add('image',{src:buf.toDataURL(),w:Math.max(1,Math.round(buf.width*scale)),h:Math.max(1,Math.round(buf.height*scale))});
      }catch{error.hidden=false;}
    };
    for(const field of controls){
      field.oninput=()=>{
        if(field.type==='number' && (!field.value || !field.validity.valid))return;
        const item=sheet.items[selected],obj=canvas.item(selected);
        if(!item || !obj || item.locked)return;
        item[field.dataset.key]=['number','range'].includes(field.type)?+field.value:field.value;
        apply(obj,item);canvas.requestRenderAll();sync();
        clearTimeout(delay);delay=setTimeout(()=>refresh(item,obj),230);
      };
      field.onchange=()=>{
        if(field.type==='number' && (!field.value || !field.validity.valid)){
          field.value=sheet.items[selected]?.[field.dataset.key] ?? '';
        }
        remember();
      };
    }
    find('[data-lock]').onchange=e=>{
      const item=sheet.items[selected];item.locked=e.target.checked;
      apply(canvas.item(selected),item);canvas.requestRenderAll();remember();
    };
    editor.addEventListener("click",e=>{
      const cmd=e.target.dataset.do;
      if(!cmd || loading || e.target.disabled)return;
      const items=sheet.items, it=items[selected];
      if(cmd==='image')return file.click();
      if(cmd==='text')return add('text');
      if(cmd==='undo'||cmd==='redo'){
        cursor+=cmd==='undo'?-1:1;
        sheet.items=structuredClone(history[cursor]);sync();return redraw(sheet.items.length-1);
      }
      if(!it || (it.locked && cmd!=='clone'))return;
      if(cmd==='clone')return append({...it,x:Math.min(width,it.x+30),y:Math.min(height,it.y+30),locked:false});
      if(cmd==='center'){it.x=width/2;it.y=Math.round(height/2);}
      else if(['raise','lower','delete'].includes(cmd)){
        items.splice(selected,1);
        if(cmd==='raise'){items.push(it);selected=items.length-1;}
        if(cmd==='lower'){items.unshift(it);selected=0;}
        if(cmd==='delete')selected=-1;
      }
      remember();redraw(selected);
    });
    editor.tabIndex=0;
    stage.addEventListener('pointerdown',()=>editor.focus({preventScroll:true}),true);
    editor.addEventListener('keydown',e=>{
      if(loading || e.target.closest('input,textarea,select,[contenteditable]'))return;
      if(e.isComposing || e.altKey)return;
      const item=sheet.items[selected];
      if((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='d' && item){
        e.preventDefault();
        if(!e.repeat)find('[data-do=clone]').click();
        return;
      }
      const step={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
      if(step && !e.ctrlKey && !e.metaKey){
        const scale=e.shiftKey?10:1;
        if(item && !item.locked && canvas.item(selected)){
          e.preventDefault();
          item.x=clamp(item.x+step[0]*scale,width);
          item.y=clamp(item.y+step[1]*scale,height);
          apply(canvas.item(selected),item);
          canvas.requestRenderAll();
          remember();
        }else if(!item && base){
          const field=form.elements.namedItem(base.dataset.panel+(step[0]?'_x':'_y'));
          if(!field || field.disabled)return;
          e.preventDefault();
          const max=field.max ? +field.max : step[0]?width:height;
          field.value=Math.max(+field.min,clamp(+field.value+(step[0]||step[1])*scale,max));
          field.dispatchEvent(new Event('input',{bubbles:true}));
        }
        return;
      }
      if((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='z'){
        e.preventDefault();
        find(e.shiftKey?'[data-do=redo]':'[data-do=undo]').click();
      }
    });
    if(face==='diploma')form.elements.namedItem('name')?.addEventListener('change',()=>redraw(selected));
    redraw();
  }
})();
