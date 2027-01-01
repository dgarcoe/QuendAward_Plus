/* Render at a fixed width independently of the visible tab and device. */
(() => {
  const box=document.getElementById('qa-report');
  if(!box)return;
  const cfg=box.dataset, qso=cfg.type==='qso';
  const data=JSON.parse(document.getElementById(qso?'qso-chart-data':'activation-chart-data').textContent);
  const tabs=[...document.querySelectorAll(qso?'[data-qso-tabs] button':'.local-tabs a')];
  const titles={summary:cfg.summary};
  for(const tab of tabs){
    const kind=qso?tab.dataset.chart:new URL(tab.href).searchParams.get('section');
    if(kind!=='recent')titles[kind]=tab.textContent.trim();
  }
  const metrics=[...document.querySelectorAll(qso?'.qso-summary > div':'.metrics.four > div')].map(row=>
    ['span','strong','small'].map(tag=>row.querySelector(tag)?.textContent.trim() || ''));
  const scope=[];
  if(qso)scope.push(data.dxcc.filter(row=>row.entity!=='Other / unknown').length+' DXCC');
  const dates=data.dates.map(r=>qso?r.date:r.name);
  scope.push([dates[0],dates.at(-1)].filter((v,i,a)=>v && a.indexOf(v)===i).join(' — ')+' UTC');
  // Use submitted filters, never unsaved selections.
  if(qso){
    const params=new URLSearchParams(location.search);
    for(const field of document.querySelectorAll('.qso-filters [name]')){
      const value=params.get(field.name);
      if(!value || ['from','section','view','date_from','date_to'].includes(field.name))continue;
      const option=[...(field.options||[])].find(o=>o.value===value);
      scope.push(option?option.textContent:value);
    }
  }
  const ink='#f2f6fb',blue='#51c6ee';
  function sheet(title,height,scale=1){
    const canvas=document.createElement('canvas');
    canvas.width=Math.floor(2048*scale);canvas.height=Math.ceil(height*scale);
    const c=canvas.getContext('2d');
    c.scale(scale,scale);
    c.fillStyle='#0e1117';c.fillRect(0,0,2048,height);
    c.fillStyle=blue;c.fillRect(64,46,9,90);
    c.font='bold 46px sans-serif';c.fillStyle=ink;
    c.fillText(cfg.award+'   /   '+title,100,84,1870);
    c.font='27px sans-serif';c.fillStyle='#b4c5d8';
    c.fillText(scope.filter(Boolean).join('    ·    '),100,133,1870);
    c.font='24px sans-serif';c.fillStyle=blue;
    c.fillText('QuendAward Plus',64,height-32);
    c.fillStyle='#abbace';c.textAlign='right';
    c.fillText(metrics[0][0]+'   '+metrics[0][1],1984,height-32);
    c.textAlign='left';
    return c;
  }
  function summary(){
    const c=sheet(qso?cfg.summary:cfg.summary+' · '+document.querySelector('.section-heading').textContent.trim(),metrics.length>4?870:590);
    drawMetrics(c);
    return c.canvas;
  }
  function drawMetrics(c,rows=metrics){
    rows.forEach(([label,value,note=''],i)=>{
      const x=64+(i%4)*488, y=195+Math.floor(i/4)*284;
      c.fillStyle='#192432';c.fillRect(x,y,456,252);
      c.fillStyle='#b8cadd';c.font='30px sans-serif';c.fillText(label,x+28,y+58,400);
      c.fillStyle=ink;c.font='bold 66px sans-serif';c.fillText(value,x+28,y+151,400);
      c.fillStyle=blue;c.font='28px sans-serif';c.fillText(note,x+28,y+211,400);
    });
  }
  async function picture(src){
    const image=new Image();image.src=src;await image.decode();return image;
  }
  async function parts(kind,current){
    if(qso && kind==='map')return [await window.contactMap.image(data.map,current)];
    const host=document.createElement('div');
    host.style.cssText='position:fixed;left:-5000px;top:0;width:1200px;pointer-events:none';
    host.setAttribute('aria-hidden','true');
    document.body.append(host);
    const images=[];
    try {
      if(qso){
        await window.renderQsoChart(kind,host);
        for(const node of host.querySelectorAll('.js-plotly-plot')){
          const url=await Plotly.toImage(node,{format:'png',width:1200,height:node.layout.height,scale:1.6});
          images.push({image:await picture(url),notes:[...host.querySelectorAll(':scope > p')].map(p=>p.textContent)});
        }
      } else {
        for(const name of kind==='bands'?['bands','modes']:[kind]){
          const target=document.createElement('div');
          window.renderActivationChart(target,name,1200);
          const svg=target.querySelector('svg');
          svg.setAttribute('font-family','sans-serif');
          svg.setAttribute('width',1920);
          svg.setAttribute('height',Math.ceil(svg.viewBox.baseVal.height*1.6));
          const xml=new XMLSerializer().serializeToString(svg);
          const image=await picture('data:image/svg+xml;charset=utf-8,'+encodeURIComponent(xml));
          images.push({image,notes:[...target.querySelectorAll('li')].map(li=>li.textContent)});
        }
      }
      return images;
    }finally{
      host.querySelectorAll('.js-plotly-plot').forEach(node=>Plotly.purge(node));
      host.remove();
    }
  }
  const itemHeight = item => item.image.height + Math.ceil(item.notes.length/3)*46 + 16;

  function drawItems(c,items,y,kind){
    for(const {image,notes} of items){
      c.drawImage(image,64,y,1920,image.height);
      y+=image.height;
      c.font='27px sans-serif';
      notes.forEach((text,i)=>{
        c.fillStyle=kind==='map'?text.startsWith(cfg.grid)?'#57d6ff':text.startsWith(cfg.dxcc)?'#ffcb63':'#a8b7c8':ink;
        c.fillText(text,64+(i%3)*640,y+34+Math.floor(i/3)*46,620);
      });
      y+=Math.ceil(notes.length/3)*46+16;
    }
    return y;
  }

  async function overview(){
    // Render from the full award data, even when the recent activity table is open.
    const sections=[];
    let height=qso?844:560;
    for(const kind of (qso?['timeline','bands','matrix','hours','map']:['timeline','operators','bands','hours'])){
      const items=await parts(kind,false);
      sections.push({kind,items});
      height+=94+items.reduce((sum,item)=>sum+itemHeight(item),0);
    }
    // Limit canvas memory on phones for activities with many operators.
    const scale=Math.min(1,8192/height,Math.sqrt(12000000/(2048*height)));
    const c=sheet(qso?cfg.summary:document.querySelector('.section-heading').textContent.trim(),height,scale);
    drawMetrics(c);
    let y=qso?760:476;
    for(const {kind,items} of sections){
      c.fillStyle=blue;
      c.font='bold 34px sans-serif';
      c.fillText(titles[kind],64,y+54,1920);
      y=drawItems(c,items,y+94,kind);
    }
    return c.canvas;
  }

  async function finalReport(button){
    const extra=[...document.getElementById('activity-metrics').content.querySelectorAll('span')]
      .map(row=>row.textContent.split('|'));
    let page=0;
    function frame(title){
      const c=sheet(title,1448);
      c.fillStyle=ink;c.font='26px sans-serif';c.textAlign='center';
      c.fillText(String(++page),1024,1416);
      c.textAlign='left';
      status.textContent=title+' · '+page;
      return c;
    }
    return window.activityPDF(async add=>{
      const intro=frame(button.textContent.split(' · ')[0]);
      const file=box.querySelector('[data-report-logo]')?.files[0];
      if(file){
        if(!['image/png','image/jpeg'].includes(file.type) || file.size>10*1024*1024)throw Error('Logo');
        const url=URL.createObjectURL(file);
        try{
          const logo=await picture(url);
          const factor=Math.min(800/logo.width,310/logo.height);
          intro.drawImage(logo,1024-logo.width*factor/2,360-logo.height*factor/2,logo.width*factor,logo.height*factor);
        }finally{URL.revokeObjectURL(url);}
      }
      intro.textAlign='center';
      intro.fillStyle=blue;intro.font='bold 142px sans-serif';
      intro.fillText(cfg.award,1024,file?695:540,1860);
      intro.fillStyle=ink;intro.font='bold 54px sans-serif';
      intro.fillText(scope.join('   ·   '),1024,file?800:650,1840);
      const lang=document.documentElement.lang.split('-')[0];
      const totals=metrics[0][1], unique=metrics[1][1], days=metrics[7][1];
      const line=lang==='en'
        ? totals+' '+(totals==='1'?'QSO':'QSOs')+' with '+unique+' unique '+(unique==='1'?'callsign':'callsigns')+' over '+days+(days==='1'?' active day.':' active days.')
        : totals+(totals==='1'?' QSO':' QSOs')+' con '+unique+(unique==='1'?' indicativo único':' indicativos únicos')+
          ' en '+days+(days==='1'?' día':' días')+(lang==='gl'?' de actividade.':' de actividad.');
      intro.font='44px sans-serif';
      intro.fillText(line,1024,1000,1830);
      intro.fillStyle=blue;
      intro.fillText([2,3,4].map(i=>metrics[i][0]+' · '+metrics[i][1]).join('     /     '),1024,1100,1840);
      await add(intro.canvas);
      const cover=frame(cfg.summaryTitle);
      drawMetrics(cover,[...metrics,...extra,['DXCC',String(data.dxcc.filter(r=>r.entity!=='Other / unknown').length)],
        ['UTC',new Date().toISOString().slice(0,16).replace('T',' ')]]);
      await add(cover.canvas);
      for(const key of ['timeline','bands','matrix','hours','map']){
        const items=await parts(key,false);
        if(!items.length)throw Error(key);
        for(const item of items){
          const c=frame(key==='matrix' && item===items[1]?cfg.modes:titles[key]);
          const scale=Math.min(1,1180/itemHeight(item));
          c.translate(1024*(1-scale),180+(1180-itemHeight(item)*scale)/2);
          c.scale(scale,scale);
          drawItems(c,[item],0,key);
          await add(c.canvas);
        }
      }
      // Keep every entity legible, including activities with hundreds of DXCCs.
      const rows=[...data.dxcc].sort((a,b)=>b.total-a.total);
      for(let start=0;start<rows.length;start+=40){
        const c=frame('DXCC · '+(start+1)+'–'+Math.min(start+40,rows.length)+' / '+rows.length);
        rows.slice(start,start+40).forEach(({entity,total},i)=>{
          const x=i<20?64:1048,y=185+(i%20)*59;
          c.fillStyle='#192432';c.fillRect(x,y,936,53);
          c.fillStyle=blue;c.fillRect(x,y+49,936*total/rows[0].total,4);
          c.fillStyle=ink;c.font='28px sans-serif';c.textAlign='left';
          c.fillText(entity,x+14,y+35,712);
          c.textAlign='right';c.fillText(total+' QSOs',x+920,y+35);
        });
        await add(c.canvas);
      }
    });
  }
  async function png(kind,current){
    let canvas;
    if(kind==='summary')canvas=summary();
    else if(kind==='overview')canvas=await overview();
    else{
      const items=await parts(kind,current);
      if(!items.length)throw Error(kind);
      const height=items.reduce((h,item)=>h+itemHeight(item),248);
      const c=sheet(titles[kind],height);
      drawItems(c,items,164,kind);
      canvas=c.canvas;
    }
    const result=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
    canvas.width=0;
    if(!result)throw Error(kind);
    return result;
  }
  function save(blob,name){
    const link=document.createElement('a');
    link.href=URL.createObjectURL(blob);link.download=name;
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }
  const status=box.querySelector('small');
  const buttons=box.querySelectorAll('button');
  const prefix=cfg.award.replace(/[^A-Za-z0-9_-]/g,'-')+'-'+cfg.type;
  for(const button of buttons)button.onclick=async()=>{
    buttons.forEach(b=>b.disabled=true);
    try{
      const mode=button.dataset.save;
      if(mode==='pdf'){
        save(await finalReport(button),prefix+'-report.pdf');
        status.textContent='';
        return;
      }
      const kind=['summary','overview'].includes(mode)?mode:qso?document.querySelector('[data-qso-tabs] .active').dataset.chart:cfg.section;
      const kinds=mode==='all'?Object.keys(titles):[kind];
      const files={};
      for(const [i,key] of kinds.entries()){
        status.textContent=(i+1)+' / '+kinds.length+' · '+(titles[key] || button.textContent);
        const blob=await png(key,mode!=='all');
        const name=prefix+'-'+key+'.png';
        if(mode==='all')files[name]=new Uint8Array(await blob.arrayBuffer());
        else save(blob,name);
      }
      if(mode==='all')save(new Blob([fflate.zipSync(files,{level:0})],{type:'application/zip'}),prefix+'.zip');
      status.textContent='';
    }catch(error){console.error(error);status.textContent=cfg.error;}
    finally{buttons.forEach(b=>b.disabled=false);}
  };
})();
