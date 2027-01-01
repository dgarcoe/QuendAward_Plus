// Framework-independent logic shared by the browser and Node tests.
const QuendaEditor = (() => {
  'use strict';
  function action(published,enabled){
    return published===enabled?'save':enabled?'publish':'withdraw';
  }
  function changed(initial,values,draft){
    return draft || values.length!==initial.length || values.some((value,i)=>value!==initial[i]);
  }
  return Object.freeze({action, changed});
})();
if (typeof module !== 'undefined' && module.exports) module.exports = QuendaEditor;
