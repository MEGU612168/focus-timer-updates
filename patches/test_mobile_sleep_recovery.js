'use strict';
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync(__dirname + '/FocusTimer.py', 'utf8');
const marker = 'MOBILE_HTML = r"""';
const start = source.indexOf(marker);
assert(start >= 0, 'MOBILE_HTML marker missing');
const scriptStart = source.indexOf('<script>', start) + '<script>'.length;
const scriptEnd = source.indexOf('</script>', scriptStart);
assert(scriptStart >= 0 && scriptEnd > scriptStart, 'mobile JavaScript block missing');
let js = source.slice(scriptStart, scriptEnd);
// Do not start the background poll during deterministic unit tests.
js = js.replace("setConnection(false);\nload();", "setConnection(false);");

const store = new Map();
let failSetKey = null;
const localStorage = {
  getItem(key) { return store.has(key) ? store.get(key) : null; },
  setItem(key, value) {
    if (key === failSetKey) throw new Error('simulated quota/write interruption');
    store.set(key, String(value));
  },
  removeItem(key) { store.delete(key); }
};
const elements = new Map();
function element(id) {
  if (!elements.has(id)) elements.set(id, {textContent:'', hidden:true, disabled:false, click(){}, remove(){}});
  return elements.get(id);
}
const document = {
  hidden:false,
  getElementById:element,
  querySelectorAll(){ return [{disabled:false},{disabled:false}]; },
  addEventListener(){},
  createElement(){ return {click(){},remove(){},set href(v){},set download(v){}}; },
  body:{appendChild(){}}
};
const window = {addEventListener(){}};
const navigator = {serviceWorker:{register(){return Promise.resolve({});}}};
const batches=[];
const blobs=[];
let ackMode='all';
class BlobSpy { constructor(parts,options){blobs.push({parts,options});} }
const fixedServerNow=Date.now();
async function fetchMock(url, options={}) {
  if (String(url).includes('/api/state')) {
    return {ok:true,json:async()=>({ok:true,state:'STUDYING',study:100,rest:50,sleep:200,total_study:100,current:100,server_now_ms:fixedServerNow,recovery_waiting:false})};
  }
  if (String(url).includes('/api/actions')) {
    const body=JSON.parse(options.body || '{}');
    batches.push(body);
    const ids=(body.events||[]).map(e=>e.id);
    const ackIds=ackMode==='partial'?ids.slice(0,1):ids;
    return {ok:true,json:async()=>({ok:true,ack_ids:ackIds,state:'STUDYING',study:100,rest:50,sleep:200,total_study:100,current:100,server_now_ms:fixedServerNow,recovery_waiting:false})};
  }
  throw new Error('unexpected URL: ' + url);
}
const context = {
  console, localStorage, document, window, navigator, location:{search:'?token=test-token'},
  fetch:fetchMock, confirm:()=>true, AbortController, URLSearchParams, Date,
  setTimeout:()=>1, clearTimeout:()=>{}, Blob:BlobSpy,
  URL:{createObjectURL:()=> 'blob:recovery',revokeObjectURL:()=>{}},
  Math, Number, String, JSON, Array, Object, Set, Error, Promise,
  encodeURIComponent
};
vm.createContext(context);
vm.runInContext(js, context, {timeout:5000});

function run(expr){ return vm.runInContext(expr, context, {timeout:5000}); }
(async()=>{
  // A normal write creates a revisioned primary plus a second durable copy.
  assert.strictEqual(run("writeQueue([{id:'a',action:'study',at_ms:1000}])"), true);
  const qkey=run('QUEUE_KEY');
  const bkey=run('QUEUE_BACKUP_KEY');
  const main1=JSON.parse(store.get(qkey));
  const backup1=JSON.parse(store.get(bkey));
  assert.strictEqual(main1.version,2);
  assert.strictEqual(main1.revision,1);
  assert.deepStrictEqual(main1.events.map(x=>x.id),['a']);
  assert.strictEqual(backup1.revision,main1.revision);

  // Simulate power loss between backup write and primary write. The newest
  // backup revision must win; the last click must not disappear.
  failSetKey=qkey;
  assert.strictEqual(run("writeQueue([{id:'a',action:'study',at_ms:1000},{id:'b',action:'rest',at_ms:2000}])"), false);
  failSetKey=null;
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),['a','b']);

  // A corrupt primary must fall back to the valid backup, never reset silently.
  store.set(qkey,'{corrupt json');
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),['a','b']);

  // If both queue copies are corrupt, the export must include their original raw bytes.
  store.set(qkey,'{bad-primary');
  store.set(bkey,'{bad-backup');
  run('readQueue()');
  run('exportQueuedActions()');
  const exported=JSON.parse(blobs[blobs.length-1].parts[0]);
  assert.strictEqual(exported.queue_storage.primary,'{bad-primary');
  assert.strictEqual(exported.queue_storage.backup,'{bad-backup');

  // Restore one valid copy after exporting both corrupt copies.
  store.set(qkey,JSON.stringify(main1));
  store.set(bkey,JSON.stringify(backup1));
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),['a']);

  // An ACKed empty queue has a newer revision. A stale/corrupt old primary
  // cannot resurrect already-ACKed events after another restart.
  assert.strictEqual(run('writeQueue([])'),true);
  store.set(qkey,JSON.stringify(main1));
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),[]);

  // Legacy v1 arrays migrate to the revisioned dual-write envelope.
  store.delete(qkey); store.delete(bkey);
  store.set(qkey,JSON.stringify([{id:'legacy',action:'sleep',at_ms:3000}]));
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),['legacy']);
  assert.strictEqual(run("writeQueue([{id:'legacy',action:'sleep',at_ms:3000}])"),true);
  assert.strictEqual(JSON.parse(store.get(qkey)).version,2);

  // Partial server ACK: keep every local event; retrying the full batch is
  // safe because the server deduplicates IDs it already processed.
  store.clear(); batches.length=0;
  assert.strictEqual(run("writeQueue([{id:'p1',action:'study',at_ms:4000},{id:'p2',action:'rest',at_ms:5000}])"),true);
  ackMode='partial';
  await run('syncPending(true)');
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),['p1','p2']);
  ackMode='all';

  // The server may ACK an action while the phone storage write fails. Keep the
  // queue intact and retry; do not locally discard an unconfirmed queue clear.
  failSetKey=bkey;
  await run('syncPending(true)');
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),['p1','p2']);
  failSetKey=null;
  await run('syncPending(true)');
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),[]);

  // Confirmed rebase preserves old click order, keeps original timestamps for
  // audit, and clears the device queue only after the server ACKs every ID.
  store.clear(); batches.length=0;
  assert.strictEqual(run("writeQueue([{id:'later',action:'rest',at_ms:3000},{id:'earlier',action:'study',at_ms:2000}])"),true);
  await run('rebaseQueuedActions()');
  const applyBatch=batches.find(b=>Array.isArray(b.events)&&b.events.length===2);
  assert.ok(applyBatch,'rebased event batch was sent');
  assert.deepStrictEqual(applyBatch.events.map(e=>e.id),['earlier','later']);
  assert.deepStrictEqual(applyBatch.events.map(e=>e.original_at_ms),[2000,3000]);
  assert.ok(applyBatch.events.every(e=>e.recovery_rebased===true));
  assert.strictEqual(applyBatch.events[0].at_ms,applyBatch.events[1].at_ms);
  assert.deepStrictEqual(run('readQueue().map(x=>x.id)'),[]);
  assert.ok(batches.some(b=>b.finalize===true),'final empty finalize ACK was sent');

  console.log('PASS: dual queue journal, interrupted-write recovery, corrupt-primary fallback, raw export, partial ACK retry, failed ACK-write retry, legacy migration, and explicit ordered rebase.');
})().catch(err=>{ console.error(err); process.exitCode=1; });
