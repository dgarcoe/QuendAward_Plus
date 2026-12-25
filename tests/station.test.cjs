const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../static/station.js'), 'utf8');

function fixture(narrow) {
  function node() {
    const classes = new Set();
    return {
      classList: {
        toggle(name, enable) { if (enable) classes.add(name); else classes.delete(name); },
        contains(name) { return classes.has(name); },
      },
      dataset: {},
      setAttribute(name, value) { this[name] = value; },
      removeAttribute(name) { delete this[name]; },
      getAttribute(name) { return this[name]; },
      addEventListener(name, fn) { this[name] = fn; },
      focus() { this.focused = true; },
      querySelector() { return node(); },
      querySelectorAll() { return []; },
    };
  }
  const fields = ['name','members','is_restricted','managers'].map(field => ({dataset:{field}}));
  const links = Array.from({length:3}, node);
  links[0].href = '/quendaward/manage/2/';
  const plan = node();
  const form = {...node(), querySelectorAll: () => fields,
    querySelector: key => key === '#band-plan' ? plan : null};
  const toggle = node();
  const timer = {...node(), dataset:{start:'1000'}};
  const elements = {
    '#rail':node(), '.rail-shade':node(), '.mobile-dock':node(), '#utc-clock':node(),
    '.management-form':form, '.award-nav':{querySelectorAll:()=>links},
    '#live-matrix [data-start]':timer,
  };
  const document = {...node(), body:node(), querySelector:s=>elements[s],
    querySelectorAll:s=>s==='.rail-toggle'?[toggle]:[]};
  const location = {hash:'#operators'};
  class Clock extends Date { static now() { return 4661000; } }
  vm.runInNewContext(source, {
    document, location, Date:Clock, setInterval(){},
    history:{replaceState(a,b,hash){location.hash=hash;}},
    matchMedia:()=>({...node(),matches:narrow}),
  });
  return {document, elements, timer, toggle, fields, links, plan, form};
}

test('drawer, Escape and TX elapsed time', () => {
  const {document, elements, timer, toggle} = fixture(true);
  assert.equal(timer.textContent,'01:01:01');
  assert.equal(elements['#rail'].inert,true);
  toggle.onclick();
  assert.equal(elements['#rail'].inert,false);
  document.keydown({key:'Escape'});
  assert.equal(elements['#rail'].inert,true);
});

test('settings preserve selections across tabs and submit to the selected award', () => {
  const {fields, links, plan, form} = fixture(false);
  assert.equal(fields[1].hidden,false);
  fields[1].checked=true;
  links[2].click({preventDefault(){}});
  assert.equal(plan.hidden,false);
  assert.equal(fields[1].hidden,true);
  assert.equal(fields[1].checked,true);
  assert.equal(fields[1].disabled,undefined);
  form.submit();
  assert.equal(form.action,'/quendaward/manage/2/#bands');
});
