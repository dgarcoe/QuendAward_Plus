// Framework-independent logic shared by the browser and Node tests.
const QuendaGeo = (() => {
  'use strict';
  const rad=Math.PI/180;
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
  function distances(data,home,layers){
    if(!home)return [];
    const origin=vector(home), notes=[];
    for(const kind of ['grid','dxcc']){
      if(layers && !layers.has(kind))continue;
      let total=0,count=0,max=-1,place='';
      for(const row of data.points){
        if(row[3]!==kind)continue;
        const km=6371*angle(origin,vector(row));
        total+=row[2]*km;count+=row[2];
        if(km>max){max=km;place=row[4];}
      }
      if(count)notes.push({kind,count,mean:Math.round(total/count),maximum:Math.round(max),place});
    }
    return notes;
  }
  function* route(a,b){
    const d=angle(a,b);
    if(d<1e-6 || Math.PI-d<1e-6)return;
    for(let i=0;i<=48;i++){
      const u=Math.sin(d*(1-i/48)),v=Math.sin(d*i/48);
      const [x,y,z]=a.map((value,k)=>value*u+b[k]*v);
      yield [Math.atan2(y,x)/rad,Math.atan2(z,Math.hypot(x,y))/rad];
    }
  }
  function clusters(data,layers,group,project,w){
    const bins=new Map();
    for(const row of data.points){
      const [x,y,n,kind]=row;
      if(layers && !layers.has(kind))continue;
      const [px,py]=project(x,y);
      const key=group ? [kind,Math.floor(px*58/w),Math.floor(py*58/w)].join('/') : row;
      const bin=bins.get(key);
      if(bin){bin[2]+=n;bin[5]++;}
      else bins.set(key,[...row,1]);
    }
    return bins.values();
  }
  return Object.freeze({locator, vector, angle, distances, route, clusters});
})();
if (typeof module !== 'undefined' && module.exports) module.exports = QuendaGeo;
