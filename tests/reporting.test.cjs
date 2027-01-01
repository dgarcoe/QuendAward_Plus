const test = require('node:test');
const assert = require('node:assert/strict');
const geo = require('../static/geography.js');
const reports = require('../static/report-plan.js');
const editor = require('../static/editor-policy.js');

test('Maidenhead validation and centre', () => {
  assert.deepEqual(geo.locator(' in52 '), [-9,42.5,'IN52']);
  assert.equal(geo.locator('ZZ99'), null);
});
test('weighted distances and reference locations stay separate', () => {
  const data = {points:[[0,0,3,'grid','A'],[90,0,1,'grid','B'],[180,0,1,'dxcc','C']]};
  const results = geo.distances(data,[0,0]);
  assert.equal(results[0].mean,2502);
  assert.equal(results[0].place,'B');
  assert.equal(results[1].maximum,20015);
  assert.equal(geo.distances(data,[0,0],new Set(['grid'])).length,1);
});
test('map filters combine counts without changing global statistics', () => {
  const data={points:[[0,0,4,'grid','A']],breakdown:[
    [0,'20m','CW',2],[0,'20m','SSB',1],[0,'40m','CW',1],[-1,'20m','CW',1]]};
  assert.equal(geo.filterMap(data,{band:'20m'}).grid,3);
  const filtered=geo.filterMap(data,{band:'20m',mode:'CW'});
  assert.equal(filtered.points[0][2],2);
  assert.equal(filtered.missing,1);
  assert.equal(geo.filterMap(data,{band:'40m',mode:'SSB'}).points.length,0);
  assert.equal(geo.filterMap(data,{}).points[0][2],4);
});
test('grouping does not modify coordinates or combine different sources', () => {
  const data={points:[[0,0,1,'grid','A'],[0,0,2,'grid','B'],[0,0,4,'dxcc','C']]};
  const bins=[...geo.clusters(data,null,true,(x,y)=>[x,y],100)];
  assert.deepEqual(bins.map(b=>b[2]),[3,4]);
  assert.equal(data.points[0][2],1);
});
test('report sequence and entity page boundaries', async () => {
  const pages=[];
  const rows=Array.from({length:41},(_,i)=>({entity:String(i),total:i+1}));
  await reports.generate(rows,{
    introduction:()=>pages.push('intro'),summary:n=>pages.push(n),chart:key=>pages.push(key),
    entities:(batch,start,n,max)=>pages.push([batch.length,start,n,max])
  });
  assert.deepEqual(pages,['intro',41,'timeline','bands','matrix','hours','map',[40,0,41,41],[1,40,41,41]]);
  assert.equal(rows[0].total,1);
});
test('publication and unsaved design decisions', () => {
  assert.equal(editor.action(true,false),'withdraw');
  assert.equal(editor.action(false,true),'publish');
  assert.equal(editor.action(true,true),'save');
  assert.equal(editor.changed(['a'],['a'],false),false);
  assert.equal(editor.changed(['a'],['b'],false),true);
  assert.equal(editor.changed([],[],true),true);
});
