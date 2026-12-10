'use strict';
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const source = fs.readFileSync(__dirname + '/FocusTimer.py', 'utf8');
const marker = 'MOBILE_HTML = r"""';
const htmlStart = source.indexOf(marker);
assert(htmlStart >= 0, 'MOBILE_HTML marker missing');
const scriptStart = source.indexOf('<script>', htmlStart) + '<script>'.length;
const scriptEnd = source.indexOf('</script>', scriptStart);
assert(scriptStart > htmlStart && scriptEnd > scriptStart, 'mobile script missing');
const js = source.slice(scriptStart, scriptEnd);

const store = new Map();
const localStorage = {
  getItem(key) { return store.has(key) ? store.get(key) : null; },
  setItem(key, value) { store.set(key, String(value)); },
  removeItem(key) { store.delete(key); }
};
const elements = new Map();
function element(id) {
  if (!elements.has(id)) {
    elements.set(id, {
      textContent: '', hidden: true, disabled: false, href: '',
      click() {}, remove() {}, setAttribute() {},
    });
  }
  return elements.get(id);
}
const gridButtons = [{disabled:false},{disabled:false},{disabled:false},{disabled:false}];
const document = {
  hidden: false,
  getElementById: element,
  querySelectorAll(selector) { return selector === '.grid button' ? gridButtons : []; },
  addEventListener() {},
  createElement() { return {click(){},remove(){},set href(v){},set download(v){}}; },
  body: {appendChild(){}}
};
const window = {addEventListener(){}};
const context = {
  console, localStorage, document, window,
  location: {search:'?token=phone-token', origin:'http://192.168.1.20:8765'},
  fetch: async () => { throw new Error('PC is asleep'); },
  confirm: () => true,
  AbortController, URLSearchParams, Date,
  setTimeout: () => 1, clearTimeout: () => {},
  Blob: class Blob {},
  URL: {createObjectURL:()=> 'blob:test', revokeObjectURL:()=>{}},
  Math, Number, String, JSON, Array, Object, Set, Error, Promise,
  encodeURIComponent
};
vm.createContext(context);
vm.runInContext(js, context, {timeout:5000});

(async () => {
  await Promise.resolve();
  await Promise.resolve();
  // A failed initial state request must not disable local controls.
  assert.strictEqual(element('connection').textContent, 'PCに再接続中…（操作は端末に保存されます）');
  assert.ok(gridButtons.every(button => button.disabled === false));
  assert.ok(element('offline-save').href.includes('/offline.html?token=phone-token'));
  assert.strictEqual(element('offline-save').hidden, false);

  // An offline click is journaled on this device, without a PC response.
  vm.runInContext("act('sleep')", context, {timeout:5000});
  const key = [...store.keys()].find(k => k.startsWith('focus_timer_mobile_queue_v1_'));
  assert.ok(key, 'local event queue created');
  const saved = JSON.parse(store.get(key));
  assert.strictEqual(saved.events.length, 1);
  assert.strictEqual(saved.events[0].action, 'sleep');
  assert.ok(saved.events[0].id);
  assert.ok(Number(saved.events[0].at_ms) > 0);
  assert.ok(gridButtons.every(button => button.disabled === false));

  console.log('PASS: PC-offline controller remains interactive and persists clicks locally before reconnection.');
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
