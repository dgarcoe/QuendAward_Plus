const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

test('activation overview exports all charts from the recent tab without changing tabs', async () => {
  const button = {dataset:{save:'overview'}, textContent:'PNG'};
  const box = {
    dataset:{type:'activation', award:'EG40RKV', section:'recent', summary:'Resumen'},
    querySelector:()=>({}), querySelectorAll:()=>[button],
  };
  const labels=[], charts=[], downloads=[];
  const tabs=['timeline','operators','bands','hours','recent'].map(kind=>({
    href:'https://example.org/?section='+kind, textContent:kind,
  }));
  const metrics=[3, '1h', '20m', 2].map(value=>({
    querySelector:tag=>({textContent:tag==='strong'?String(value):tag}),
  }));
  const canvas={
    getContext:()=>({canvas, scale(){}, fillRect(){}, fillText:t=>labels.push(t), drawImage(){}}),
    toBlob:(done,type)=>done(new Blob(['PNG'],{type})),
  };
  const document={
    getElementById:id=>id==='qa-report'?box:{textContent:'{"dates":[{"name":"2026-06-22"}]}'},
    querySelectorAll:s=>s==='.local-tabs a'?tabs:metrics,
    querySelector:()=>({textContent:'Estadísticas'}),
    body:{append(){}},
    createElement(tag){
      if(tag==='canvas')return canvas;
      if(tag==='a')return {click(){downloads.push(this.download);}};
      return {style:{},setAttribute(){},remove(){},querySelectorAll:()=>[],
        querySelector:()=>({setAttribute(){},viewBox:{baseVal:{height:300}}})};
    },
  };
  vm.runInNewContext(fs.readFileSync('static/report.js','utf8'),{
    document, URL, console, setTimeout:fn=>fn(),
    window:{renderActivationChart:(_,kind)=>charts.push(kind)},
    Image:class {height=480;async decode(){}},
    XMLSerializer:class {serializeToString(){return '<svg/>';}},
  });
  await button.onclick();
  assert.deepEqual(charts,['timeline','operators','bands','modes','hours']);
  assert.deepEqual(downloads,['EG40RKV-activation-overview.png']);
  assert.ok(labels.includes('EG40RKV   /   Estadísticas'));
  assert.ok(labels.includes('2026-06-22 UTC'));
  assert.ok(labels.includes('20m'));
  assert.equal(button.disabled,false);
});
