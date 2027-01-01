// Framework-independent logic shared by the browser and Node tests.
const QuendaReport = (() => {
  'use strict';
  const charts=Object.freeze(['timeline','bands','matrix','hours','map']);
  function entityCount(rows){
    return rows.filter(r=>r.entity!=='Other / unknown').length;
  }
  // Await each page to avoid retaining all full-resolution canvases.
  async function generate(rows, {introduction,summary,chart,entities}){
    await introduction();
    await summary(entityCount(rows));
    for(const key of charts)await chart(key);
    const sorted=[...rows].sort((a,b)=>b.total-a.total);
    for(let start=0;start<sorted.length;start+=40){
      await entities(sorted.slice(start,start+40),start,sorted.length,sorted[0].total);
    }
  }
  return Object.freeze({generate, charts, entityCount});
})();
if (typeof module !== 'undefined' && module.exports) module.exports = QuendaReport;
