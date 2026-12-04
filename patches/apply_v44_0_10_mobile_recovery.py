from pathlib import Path
import copy
import re

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / 'FocusTimerApp' / 'FocusTimer.py'
source = APP.read_text(encoding='utf-8')

if source.count('APP_VERSION = \"44.0.9\"') != 1:
    raise SystemExit('Expected v44.0.9 source exactly once before mobile recovery patch.')

# copy module is used to roll back the in-memory state if a manual skip cannot
# be committed. This must not mutate the user's live data on a failed save.
if not re.search(r'^import copy\s*$', source, re.M):
    source = source.replace('import calendar as calendar_module\n', 'import calendar as calendar_module\nimport copy\n', 1)

# Replace the fixed 30-second recovery deadline with an explicit held state.
old = '''MOBILE_SERVER_DEFAULT_PORT = 8765
MOBILE_RECOVERY_GAP_SECONDS = 2.0
MOBILE_RECOVERY_GRACE_SECONDS = 30.0
MOBILE_EVENT_ID_LIMIT = 10000
mobile_server = None'''
new = '''MOBILE_SERVER_DEFAULT_PORT = 8765
# This process-start marker distinguishes resume from a normal app restart.
MOBILE_PROCESS_STARTED_AT = datetime.now()
# A long PC suspend is treated as an incomplete mobile-sync transaction.
# Recovery stays open until the phone queue is ACKed, or the user explicitly
# chooses to resume without the phone. There is no silent 30-second expiry.
MOBILE_RECOVERY_GAP_SECONDS = 5.0
MOBILE_EVENT_ID_LIMIT = 10000
mobile_server = None'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile recovery constants.')
source = source.replace(old, new, 1)

old = '''# Windows復帰直後は、スマホに保存されたオフライン操作が届くまで
# 経過時間の一括精算を一時保留する。スマホ側の同期完了、または猶予時間経過で解除。
_mobile_recovery_active = False
_mobile_recovery_deadline_perf = 0.0
_mobile_unsaved_event_ids = set()'''
new = '''# Windows復帰直後は、スマホに保存されたオフライン操作の同期が完了するまで
# PC側の経過時間精算を止める。タイムアウトで勝手に解除しない。
_mobile_recovery_active = False
_mobile_recovery_started_perf = 0.0
_mobile_unsaved_event_ids = set()
_mobile_recovery_checkpoint_path = ""
mobile_recovery_button = None'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile recovery globals.')
source = source.replace(old, new, 1)

# Persist explicit skip metadata and an audit list; migrate() fills these in old files.
old = '''        "mobile_processed_event_ids": [],
        "mobile_last_event_at": "",

        "history": {},'''
new = '''        "mobile_processed_event_ids": [],
        "mobile_last_event_at": "",
        "mobile_recovery_skipped_at": "",
        "mobile_recovery_skip_backup": "",
        "mobile_recovery_checkpoint": "",
        "mobile_recovery_adjustments": [],

        "history": {},'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile default data fields.')
source = source.replace(old, new, 1)

# Normalize recovery metadata without disturbing any existing timer/history values.
old = '''    data["mobile_last_event_at"] = str(data.get("mobile_last_event_at", ""))

    try:
        cleaned_deferred_history = []'''
new = '''    data["mobile_last_event_at"] = str(data.get("mobile_last_event_at", ""))
    data["mobile_recovery_skipped_at"] = str(data.get("mobile_recovery_skipped_at", ""))
    data["mobile_recovery_skip_backup"] = str(data.get("mobile_recovery_skip_backup", ""))
    data["mobile_recovery_checkpoint"] = str(data.get("mobile_recovery_checkpoint", ""))
    if not isinstance(data.get("mobile_recovery_adjustments"), list):
        data["mobile_recovery_adjustments"] = []
    else:
        data["mobile_recovery_adjustments"] = data["mobile_recovery_adjustments"][-5000:]

    try:
        cleaned_deferred_history = []'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile data normalization.')
source = source.replace(old, new, 1)

# Change recovery activation in the batch handler: keep an open-ended hold.
old = '''    global _mobile_recovery_active, _mobile_recovery_deadline_perf
    global _mobile_unsaved_event_ids'''
new = '''    global _mobile_recovery_active, _mobile_recovery_started_perf
    global _mobile_unsaved_event_ids'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate process_mobile_action_batch globals.')
source = source.replace(old, new, 1)
old = '''        _mobile_recovery_active = True
        _mobile_recovery_deadline_perf = time.perf_counter() + MOBILE_RECOVERY_GRACE_SECONDS'''
new = '''        _mobile_recovery_active = True
        _mobile_recovery_started_perf = time.perf_counter()'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate batch recovery activation.')
source = source.replace(old, new, 1)
old = '''    last_tick_for_gap = parse_dt(data.get("last_tick_at", ""))
    if (
        not _mobile_recovery_active
        and last_tick_for_gap is not None
        and (now() - last_tick_for_gap).total_seconds() >= MOBILE_RECOVERY_GAP_SECONDS
    ):'''
new = '''    process_started_at = globals().get("MOBILE_PROCESS_STARTED_AT")
    last_tick_for_gap = parse_dt(data.get("last_tick_at", ""))
    if (
        not _mobile_recovery_active
        and process_started_at is not None
        and last_tick_for_gap is not None
        and last_tick_for_gap >= process_started_at - timedelta(seconds=2)
        and (now() - last_tick_for_gap).total_seconds() >= MOBILE_RECOVERY_GAP_SECONDS
    ):'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate batch recovery gap detection.')
source = source.replace(old, new, 1)

source_anchor = "def process_mobile_action_batch(events, finalize=False):"
checkpoint_helper = '''def _ensure_mobile_recovery_checkpoint():
    global _mobile_recovery_checkpoint_path

    checkpoint_path = _mobile_recovery_checkpoint_path
    if not checkpoint_path or not os.path.isfile(checkpoint_path):
        recovery_dir = os.path.join(os.path.dirname(os.path.abspath(FILE)), "mobile_sync_recovery")
        os.makedirs(recovery_dir, exist_ok=True)
        stamp = now().strftime("%Y%m%d-%H%M%S-%f")
        checkpoint_path = os.path.join(recovery_dir, "before-sync-" + stamp + ".json")
        temp_path = checkpoint_path + ".tmp"
        snapshot = copy.deepcopy(data)
        try:
            with open(temp_path, "w", encoding="utf-8") as stream:
                json.dump(snapshot, stream, ensure_ascii=False, indent=2, default=_json_default)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_path, checkpoint_path)
        except Exception:
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass
            raise
        _mobile_recovery_checkpoint_path = checkpoint_path

    # Persist the marker as well as the snapshot file. This restores the hold
    # if the PC app exits after wake but before the phone reconnects.
    checkpoint_name = os.path.basename(checkpoint_path)
    previous_name = data.get("mobile_recovery_checkpoint", "")
    if previous_name != checkpoint_name:
        data["mobile_recovery_checkpoint"] = checkpoint_name
        if not save():
            if previous_name:
                data["mobile_recovery_checkpoint"] = previous_name
            else:
                data.pop("mobile_recovery_checkpoint", None)
            raise RuntimeError("スマホ同期の復旧状態をPCデータへ保存できません。操作はまだ適用していません。")

    return checkpoint_path


'''
if source.count(source_anchor) != 1:
    raise SystemExit("Could not uniquely locate process_mobile_action_batch in app source.")
source = source.replace(source_anchor, checkpoint_helper + source_anchor, 1)

# Preserve information about explicitly rebased events (the phone only offers
# this after the user confirms that exact historical replay is no longer possible).
old = '''        event_dt = _mobile_event_datetime(event)
        if event_dt > max_future:
            raise ValueError("スマホの時計がPCより大幅に進んでいます。時刻同期を確認してください")
        normalized.append((event_dt, original_index, event_id, action))

    normalized.sort(key=lambda item: (item[0], item[1]))
    ack_ids = []

    for event_dt, _, event_id, action in normalized:'''
new = '''        event_dt = _mobile_event_datetime(event)
        if event_dt > max_future:
            raise ValueError("スマホの時計がPCより大幅に進んでいます。時刻同期を確認してください")
        rebased = bool(event.get("recovery_rebased", False))
        original_at_ms = event.get("original_at_ms")
        normalized.append((event_dt, original_index, event_id, action, rebased, original_at_ms))

    normalized.sort(key=lambda item: (item[0], item[1]))
    ack_ids = []

    for event_dt, _, event_id, action, rebased, original_at_ms in normalized:'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile event normalization/iteration.')
source = source.replace(old, new, 1)

old_batch = '    normalized.sort(key=lambda item: (item[0], item[1]))\n    ack_ids = []\n\n    for event_dt, _, event_id, action, rebased, original_at_ms in normalized:'
new_batch = '    normalized.sort(key=lambda item: (item[0], item[1]))\n    ack_ids = []\n\n    if _mobile_recovery_active and (finalize or any(item[2] not in processed_set for item in normalized)):\n        try:\n            _ensure_mobile_recovery_checkpoint()\n        except Exception as exc:\n            raise RuntimeError("スマホ同期前のバックアップを作成できないため、操作は適用していません: " + str(exc)) from exc\n\n    for event_dt, _, event_id, action, rebased, original_at_ms in normalized:'
if source.count(old_batch) != 1:
    raise SystemExit("Could not uniquely locate mobile batch checkpoint insertion point.")
source = source.replace(old_batch, new_batch, 1)

old = '''        processed.append(event_id)
        processed_set.add(event_id)
        ack_ids.append(event_id)
        if len(processed) > MOBILE_EVENT_ID_LIMIT:'''
new = '''        if rebased:
            adjustments = data.setdefault("mobile_recovery_adjustments", [])
            adjustments.append({
                "event_id": event_id,
                "action": action,
                "original_at_ms": original_at_ms,
                "applied_at": event_dt.isoformat(sep=" "),
                "recovered_at": now().isoformat(sep=" "),
            })
            if len(adjustments) > 5000:
                del adjustments[:-5000]

        processed.append(event_id)
        processed_set.add(event_id)
        ack_ids.append(event_id)
        if len(processed) > MOBILE_EVENT_ID_LIMIT:'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate processed event commit point.')
source = source.replace(old, new, 1)

old = '''        _mobile_recovery_active = False
        _mobile_recovery_deadline_perf = 0.0

    result = mobile_state_snapshot()'''
new = '''        _mobile_recovery_active = False
        _mobile_recovery_started_perf = 0.0
        _mobile_recovery_checkpoint_path = ""

    result = mobile_state_snapshot()'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate recovery finalization.')
source = source.replace(old, new, 1)

# Expose recovery status to the mobile page. Its reconnect path must run an
# empty finalize request even if there are no queued clicks.
old = '''        "server_now_ms": int(time.time() * 1000),
    }'''
new = '''        "server_now_ms": int(time.time() * 1000),
        "recovery_waiting": bool(_mobile_recovery_active),
    }'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile state snapshot server clock.')
source = source.replace(old, new, 1)

# Mobile page: queue backup journal (revisioned, dual-key) and explicit
# late-replay recovery controls.
old = '''.err{color:#ff7777;text-align:center;margin-top:10px;min-height:36px;white-space:pre-wrap}
</style>'''
new = '''.err{color:#ff7777;text-align:center;margin-top:10px;min-height:36px;white-space:pre-wrap}
.recovery{width:100%;margin-top:8px;padding:11px;font-size:14px;border-color:#ffbd72}
.recovery[hidden]{display:none}
</style>'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile CSS error style.')
source = source.replace(old, new, 1)

old = '''<div id="err" class="err"></div>
</div>
<script>
const token=new URLSearchParams(location.search).get('token')||'';
const QUEUE_KEY='focus_timer_mobile_queue_v1_'+token.slice(0,24);
const OFFSET_KEY='focus_timer_mobile_clock_offset_v1_'+token.slice(0,24);'''
new = '''<div id="err" class="err"></div>
<button id="rebase" class="recovery" hidden onclick="rebaseQueuedActions()">未同期操作を記録順のまま今から復元</button>
<button id="export" class="recovery" hidden onclick="exportQueuedActions()">未同期操作ログを書き出す</button>
</div>
<script>
const token=new URLSearchParams(location.search).get('token')||'';
const QUEUE_KEY='focus_timer_mobile_queue_v1_'+token.slice(0,24);
const QUEUE_BACKUP_KEY=QUEUE_KEY+'_backup';
const OFFSET_KEY='focus_timer_mobile_clock_offset_v1_'+token.slice(0,24);
let queueRevision=0;
let queueStorageError=false;
let lastServerNowMs=Date.now();'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile queue key/script header.')
source = source.replace(old, new, 1)

old = '''function readQueue(){
  try{
    const q=JSON.parse(localStorage.getItem(QUEUE_KEY)||'[]');
    return Array.isArray(q)?q.filter(x=>x&&typeof x.id==='string'&&['study','rest','sleep','top'].includes(x.action)&&Number.isFinite(Number(x.at_ms))):[];
  }catch(_){return [];}
}
function writeQueue(q){
  try{localStorage.setItem(QUEUE_KEY,JSON.stringify(q));return true;}
  catch(_){document.getElementById('err').textContent='端末内に操作履歴を保存できません。ブラウザのストレージ設定を確認してください。';return false;}
}'''
new = '''function validQueueEvents(events){
  if(!Array.isArray(events))return null;
  for(const e of events){
    if(!e||typeof e.id!=='string'||!e.id||!['study','rest','sleep','top'].includes(e.action)||!Number.isFinite(Number(e.at_ms))||Number(e.at_ms)<=0)return null;
  }
  return events;
}
function decodeQueueRecord(raw){
  if(raw===null)return null;
  try{
    const value=JSON.parse(raw);
    if(Array.isArray(value)){
      const events=validQueueEvents(value);
      return events?{revision:0,events}:null;
    }
    if(value&&value.version===2&&Number.isSafeInteger(value.revision)&&value.revision>=0){
      const events=validQueueEvents(value.events);
      return events?{revision:value.revision,events}:null;
    }
  }catch(_){}
  return null;
}
function readQueueRecord(){
  try{
    const mainRaw=localStorage.getItem(QUEUE_KEY);
    const backupRaw=localStorage.getItem(QUEUE_BACKUP_KEY);
    const main=decodeQueueRecord(mainRaw);
    const backup=decodeQueueRecord(backupRaw);
    const candidates=[];
    if(main)candidates.push({key:'main',...main});
    if(backup)candidates.push({key:'backup',...backup});
    if(!candidates.length){
      queueStorageError=mainRaw!==null||backupRaw!==null;
      queueRevision=0;
      return {revision:0,events:[]};
    }
    candidates.sort((a,b)=>b.revision-a.revision||(a.key==='main'?-1:1));
    queueStorageError=false;
    queueRevision=candidates[0].revision;
    return candidates[0];
  }catch(_){
    queueStorageError=true;
    return {revision:queueRevision,events:[]};
  }
}
function readQueue(){return readQueueRecord().events.slice()}
function writeQueue(q){
  const clean=validQueueEvents(q);
  if(!clean){document.getElementById('err').textContent='操作履歴の形式が不正です。元の記録は上書きしていません。';return false;}
  const previous=readQueueRecord();
  if(queueStorageError){document.getElementById('err').textContent='端末内の操作履歴を読み取れません。ログを書き出して復旧してください。';return false;}
  const revision=Math.max(queueRevision,previous.revision)+1;
  const raw=JSON.stringify({version:2,revision,events:clean});
  try{
    // Backup first. If the second write is interrupted, readQueueRecord picks
    // the highest revision and therefore never resurrects an older ACKed queue.
    localStorage.setItem(QUEUE_BACKUP_KEY,raw);
    queueRevision=revision;
    localStorage.setItem(QUEUE_KEY,raw);
    queueStorageError=false;
    return true;
  }catch(_){
    document.getElementById('err').textContent='端末内の操作履歴を完全に保存できません。バックアップを保持しました。';
    return false;
  }
}'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile readQueue/writeQueue functions.')
source = source.replace(old, new, 1)

old = '''function renderPending(){
  const n=readQueue().length;
  document.getElementById('pending').textContent=n?('未反映の操作：'+n+'件（PC復帰後に自動反映）'):(finalizing?'同期確定中…':'');
}'''
new = '''function renderPending(){
  const n=readQueue().length;
  document.getElementById('pending').textContent=queueStorageError?'端末内の操作履歴を読み込めません。バックアップを確認してください。':(n?('未反映の操作：'+n+'件（PC復帰後に自動反映）'):(finalizing?'同期確定中…':''));
  document.getElementById('export').hidden=!(n||queueStorageError);
}'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate renderPending().')
source = source.replace(old, new, 1)

# Preserve the server's state clock and show whether it is still waiting for mobile replay.
old = '''function render(j){
  document.getElementById('mode').textContent=j.state||'STOPPED';'''
new = '''function render(j){
  if(Number.isFinite(Number(j.server_now_ms)))lastServerNowMs=Number(j.server_now_ms);
  document.getElementById('mode').textContent=j.state||'STOPPED';
  if(j.recovery_waiting)document.getElementById('connection').textContent='PC ONLINE・スマホ同期待ち（PC精算保留中）';'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile render function.')
source = source.replace(old, new, 1)

# Increase mobile HTTP wait and force reconnect after every mobile resume signal.
source = source.replace('const REQUEST_TIMEOUT_MS=4500;', 'const REQUEST_TIMEOUT_MS=12000;', 1)
old = '''    updateClockOffset(j.server_now_ms,start,Date.now());
    const wasOnline=online;'''
new = '''    updateClockOffset(j.server_now_ms,start,Date.now());
    lastServerNowMs=Number(j.server_now_ms)||Date.now();
    const wasOnline=online;'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile state clock update.')
source = source.replace(old, new, 1)
old = '''    if(readQueue().length||!wasOnline){
      loadBusy=false;
      await syncPending(true);'''
new = '''    if(readQueue().length||!wasOnline||j.recovery_waiting){
      loadBusy=false;
      await syncPending(true);'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate reconnect sync trigger.')
source = source.replace(old, new, 1)

# Surface stale replay conflict as an explicit, user-approved rebase option.
old = '''  }catch(e){
    setConnection(false);
    document.getElementById('err').textContent='同期できません。操作履歴は端末に保存されています。\\n'+(e&&e.message?e.message:'通信エラー');
  }finally{'''
new = '''  }catch(e){
    setConnection(false);
    const message=e&&e.message?e.message:'通信エラー';
    const stale=message.includes('この操作の時刻より先までPC側の精算が進んでいます');
    document.getElementById('rebase').hidden=!stale;
    document.getElementById('err').textContent=stale
      ?'過去の押下時刻へ安全に戻せないため、自動同期を止めました。端末の操作履歴は保持しています。\\n記録順を保って現在時刻から復元する場合だけ、下のボタンを押してください。過去の区間時間は再現されません。'
      :'同期できません。操作履歴は端末に保存されています。\\n'+message;
  }finally{'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile sync error handler.')
source = source.replace(old, new, 1)

# Clear recovery controls when there is no pending queue, add export/rebase handlers.
old = '''    setConnection(true);
  }catch(e){'''
new = '''    setConnection(true);
    if(!readQueue().length)document.getElementById('rebase').hidden=true;
  }catch(e){'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate sync success branch.')
source = source.replace(old, new, 1)

anchor = '''function act(a){
  if(finalizing)return;'''
insert = '''function exportQueuedActions(){
  const payload={schema:1,exported_at:new Date().toISOString(),events:readQueue(),queue_storage:{primary:localStorage.getItem(QUEUE_KEY),backup:localStorage.getItem(QUEUE_BACKUP_KEY)}};
  try{
    const blob=new Blob([JSON.stringify(payload,null,2)],{type:'application/json'});
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url;
    a.download='focus-timer-mobile-recovery-'+new Date().toISOString().replace(/[:.]/g,'-')+'.json';
    document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(e){document.getElementById('err').textContent='未同期ログを書き出せませんでした。ブラウザの保存先を確認してください。';}
}
async function rebaseQueuedActions(){
  const q=readQueue().slice().sort((a,b)=>Number(a.at_ms)-Number(b.at_ms));
  if(!q.length)return;
  const ok=confirm('PC側の時間精算がすでに進んでいるため、押下当時の時刻へは戻せません。\\n\\n未同期操作の元の時刻を記録に残し、押下順を保ったまま「今」から連続して再適用します。操作間の過去の経過時間は復元されません。\\n\\n続行しますか？');
  if(!ok)return;
  try{
    const start=Date.now();
    const state=await request('/api/state?token='+encodeURIComponent(token),{},REQUEST_TIMEOUT_MS);
    updateClockOffset(state.server_now_ms,start,Date.now());
    const applyAt=Math.round(Date.now()+clockOffset()+100);
    const rebased=q.map(e=>Object.assign({},e,{original_at_ms:Number(e.original_at_ms)||Number(e.at_ms),at_ms:applyAt,recovery_rebased:true}));
    if(!writeQueue(rebased))throw new Error('端末内に復旧後の操作履歴を保存できませんでした。');
    document.getElementById('rebase').hidden=true;
    document.getElementById('err').textContent='元の押下時刻を含む復旧記録を保存しました。記録順で再同期しています…';
    await syncPending(true);
  }catch(e){document.getElementById('err').textContent='復旧に失敗しました。操作履歴は端末に残しています。\\n'+(e&&e.message?e.message:'通信エラー');}
}

function act(a){
  if(finalizing)return;'''
if source.count(anchor) != 1:
    raise SystemExit('Could not uniquely locate mobile act() anchor.')
source = source.replace(anchor, insert, 1)

old = '''document.addEventListener('visibilitychange',()=>{if(!document.hidden)load()});
window.addEventListener('online',()=>load());'''
new = '''document.addEventListener('visibilitychange',()=>{if(!document.hidden)load()});
window.addEventListener('pageshow',()=>{if(!document.hidden)load()});
window.addEventListener('focus',()=>{if(!document.hidden)load()});
window.addEventListener('online',()=>load());'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate browser wake/reconnect listeners.')
source = source.replace(old, new, 1)

# PC-side manual fallback: backup first, then catch up and release the recovery hold.
anchor = '''def build_main_layout():
    global state_label'''
skip_fn = '''def skip_mobile_recovery_and_resume():
    """Explicitly resume PC time without waiting for an offline phone queue."""
    global _mobile_recovery_active, _mobile_recovery_started_perf
    global mode

    if not _mobile_recovery_active:
        messagebox.showinfo("スマホ同期", "現在、スマホ同期の保留はありません。")
        return

    if not messagebox.askyesno(
        "スマホ同期をスキップ",
        "PCの時間精算を再開します。\\n\\n"
        "スマホに未同期操作が残っている場合、その操作は元の時刻では自動反映できません。"
        "スマホ側の操作履歴は消さずに保持され、後から同期した場合は記録順で現在時刻から復元する選択肢を表示します。\\n\\n"
        "現在のタイマー記録を別ファイルへバックアップしてから再開します。\\n\\n続行しますか？",
    ):
        return

    stamp = now().strftime("%Y%m%d-%H%M%S-%f")
    recovery_dir = os.path.join(os.path.dirname(os.path.abspath(FILE)), "mobile_sync_recovery")
    backup_path = os.path.join(recovery_dir, "before-skip-" + stamp + ".json")
    before = copy.deepcopy(data)
    before_mode = mode
    backup_tmp = backup_path + ".tmp"
    try:
        os.makedirs(recovery_dir, exist_ok=True)
        with open(backup_tmp, "w", encoding="utf-8") as stream:
            json.dump(before, stream, ensure_ascii=False, indent=2, default=_json_default)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(backup_tmp, backup_path)
    except Exception as exc:
        try:
            if os.path.exists(backup_tmp):
                os.remove(backup_tmp)
        except Exception:
            pass
        messagebox.showerror("スマホ同期", "再開前バックアップを作成できません。精算は保留したままです。\\n" + str(exc))
        return

    resume_at = now()
    try:
        data["mobile_recovery_skipped_at"] = resume_at.isoformat(sep=" ")
        data["mobile_recovery_skip_backup"] = os.path.basename(backup_path)
        previous_checkpoint = data.get("mobile_recovery_checkpoint", "")
        data["mobile_recovery_checkpoint"] = ""
        check_sleep_reset()
        refresh_sleep_state()
        refresh_alarm_state()
        process_elapsed(until_dt=resume_at)
        check_date(resume_at)
        check_timer_reset(resume_at)
        apply_due_deferred_entries(
            timer_day_key(resume_at), resume_at.strftime("%Y-%m-%d"), resume_at
        )
        if not save():
            data["mobile_recovery_checkpoint"] = previous_checkpoint
            raise RuntimeError("PC側の再開状態を保存できませんでした")
    except Exception as exc:
        data.clear()
        data.update(before)
        mode = before_mode
        try:
            shutil.copy2(backup_path, FILE)
        except Exception:
            pass
        _mobile_recovery_active = True
        _mobile_recovery_started_perf = time.perf_counter()
        update_ui()
        messagebox.showerror("スマホ同期", "再開処理を保存できなかったため、同期待機へ戻しました。\\n" + str(exc))
        return

    _mobile_recovery_active = False
    _mobile_recovery_started_perf = 0.0
    _mobile_recovery_checkpoint_path = ""
    update_ui()
    messagebox.showinfo(
        "スマホ同期",
        "PCの時間精算を再開しました。\\n\\n"
        "再開前のデータは mobile_sync_recovery フォルダへ保存済みです。"
        "古いスマホ操作が後から届いた場合、端末側に記録を保持したまま、記録順で現在時刻から復元するか選べます。",
    )


def refresh_mobile_recovery_ui():
    try:
        if mobile_recovery_button is None:
            return
        if _mobile_recovery_active:
            if not mobile_recovery_button.winfo_manager():
                mobile_recovery_button.pack(side="right", padx=(8, 0))
        else:
            mobile_recovery_button.pack_forget()
    except Exception:
        pass


'''
if source.count(anchor) != 1:
    raise SystemExit('Could not uniquely locate main layout function.')
source = source.replace(anchor, skip_fn + anchor, 1)

# Add a visible one-click manual resume control beside the main state label.
old = '''    global small_stats_text_label
    global small_stats_total_label'''
new = '''    global small_stats_text_label
    global mobile_recovery_button
    global small_stats_total_label'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate build_main_layout globals.')
source = source.replace(old, new, 1)
old = '''    state_label.pack(
        side="left"
    )

    info_frame = tk.Frame('''
new = '''    state_label.pack(
        side="left"
    )

    mobile_recovery_button = tk.Button(
        status_frame,
        text="同期をスキップして再開",
        command=skip_mobile_recovery_and_resume,
        fg="#ffbd72",
        width=18,
    )
    refresh_mobile_recovery_ui()

    info_frame = tk.Frame('''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate main status label placement.')
source = source.replace(old, new, 1)

# Add Options fallback in addition to the visible warning-row button.
old = '''opt.add_command(
    label="スマホ操作",
    command=open_mobile_control,
)

refresh_options_menu_labels()'''
new = '''opt.add_command(
    label="スマホ操作",
    command=open_mobile_control,
)
opt.add_command(
    label="スマホ同期をスキップしてPC再開",
    command=skip_mobile_recovery_and_resume,
)

refresh_options_menu_labels()'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate mobile Options menu item.')
source = source.replace(old, new, 1)

# Replace the 30-second automatic release in tick with an indefinite hold.
old = '''    global _mobile_recovery_active
    global _mobile_recovery_deadline_perf'''
new = '''    global _mobile_recovery_active
    global _mobile_recovery_started_perf'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate tick recovery globals.')
source = source.replace(old, new, 1)
old = '''            _mobile_recovery_active = True
            _mobile_recovery_deadline_perf = current_perf + MOBILE_RECOVERY_GRACE_SECONDS

    if _mobile_recovery_active and current_perf < _mobile_recovery_deadline_perf:
        # 精算だけを待機。監視ループ・UI更新・HTTP受信は継続する。
        ui_signature = _make_ui_refresh_signature(current_dt)
        if ui_signature != _last_ui_refresh_signature:
            _last_ui_refresh_signature = ui_signature
            update_ui()
    else:
        _mobile_recovery_active = False
        _mobile_recovery_deadline_perf = 0.0
        check_sleep_reset()'''
new = '''            _mobile_recovery_active = True
            _mobile_recovery_started_perf = current_perf
            # Snapshot and persist the state immediately at the wake boundary.
            # If the PC app is restarted before the phone reconnects, tick()
            # will restore this recovery hold from the persisted marker.
            try:
                _ensure_mobile_recovery_checkpoint()
                save()
            except Exception:
                # Keep the hold; the HTTP batch path retries the checkpoint
                # and refuses to apply queued events until it succeeds.
                pass

    if _mobile_recovery_active:
        # Do not silently expire this state. The phone may itself have been
        # asleep and reconnect minutes later. Only a successful finalize ACK
        # or the explicit PC-side skip command releases the hold.
        ui_signature = _make_ui_refresh_signature(current_dt)
        if ui_signature != _last_ui_refresh_signature:
            _last_ui_refresh_signature = ui_signature
            update_ui()
        refresh_mobile_recovery_ui()
    else:
        check_sleep_reset()'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate tick 30-second auto-release branch.')
source = source.replace(old, new, 1)
old = '''        if last_dt is not None and (current_dt - last_dt).total_seconds() >= MOBILE_RECOVERY_GAP_SECONDS:'''
new = '''        if (
            last_dt is not None
            and last_dt >= MOBILE_PROCESS_STARTED_AT - timedelta(seconds=2)
            and (current_dt - last_dt).total_seconds() >= MOBILE_RECOVERY_GAP_SECONDS
        ):'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate tick recovery gap detection.')
source = source.replace(old, new, 1)

# Keep the warning visible in both normal and compact views.
old = '''        state_label.config(
            text=state_text(),
            fg=state_color(),
        )'''
new = '''        state_label.config(
            text=(state_text() + "  ⚠ SMARTPHONE SYNC WAIT") if _mobile_recovery_active else state_text(),
            fg="#ffbd72" if _mobile_recovery_active else state_color(),
        )

    refresh_mobile_recovery_ui()'''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate main state label update.')
source = source.replace(old, new, 1)
old = '''    if compact_label is not None:

        if data.get('''
new = '''    if compact_label is not None:

        if _mobile_recovery_active:
            compact_label.config(text="SMARTPHONE SYNC WAIT", fg="#ffbd72")

        elif data.get('''
if source.count(old) != 1:
    raise SystemExit('Could not uniquely locate compact label update.')
source = source.replace(old, new, 1)

# Version bump: current release is 44.0.9.
source = source.replace('APP_VERSION = "44.0.9"', 'APP_VERSION = "44.0.10"', 1)
if source.count('APP_VERSION = "44.0.10"') != 1:
    raise SystemExit('Version bump to 44.0.10 failed.')

# Structural safety checks after all replacements.
if 'MOBILE_RECOVERY_GRACE_SECONDS' in source or '_mobile_recovery_deadline_perf' in source:
    raise SystemExit('A fixed mobile recovery timeout reference remains.')
if 'window.addEventListener(\'pageshow\'' not in source or 'window.addEventListener(\'focus\'' not in source:
    raise SystemExit('Mobile wake/reconnect listeners are missing.')
if 'function rebaseQueuedActions()' not in source or 'function exportQueuedActions()' not in source:
    raise SystemExit('Mobile recovery controls are missing.')
if 'mobile_sync_recovery' not in source:
    raise SystemExit('PC-side recovery snapshot path is missing.')


# Additional crash/relaunch guard: do not enter an indefinite wait for a normal
# app restart, but do restore a persisted in-progress mobile sync transaction.
old = '''    global _mobile_recovery_active
    global _mobile_recovery_started_perf'''
new = '''    global _mobile_recovery_active
    global _mobile_recovery_started_perf
    global _mobile_recovery_checkpoint_path'''
if source.count(old) != 1:
    raise SystemExit('Could not add recovery checkpoint global to tick().')
source = source.replace(old, new, 1)

old = '''    if not _mobile_recovery_active:
        last_dt = parse_dt(data.get("last_tick_at", ""))
        if (
            last_dt is not None
            and last_dt >= MOBILE_PROCESS_STARTED_AT - timedelta(seconds=2)
            and (current_dt - last_dt).total_seconds() >= MOBILE_RECOVERY_GAP_SECONDS
        ):
            _mobile_recovery_active = True
            _mobile_recovery_started_perf = current_perf'''
new = '''    if not _mobile_recovery_active:
        checkpoint_name = str(data.get("mobile_recovery_checkpoint", "")).strip()
        if checkpoint_name:
            _mobile_recovery_active = True
            _mobile_recovery_started_perf = current_perf
            checkpoint_candidate = os.path.join(
                os.path.dirname(os.path.abspath(FILE)),
                "mobile_sync_recovery",
                os.path.basename(checkpoint_name),
            )
            if os.path.isfile(checkpoint_candidate):
                _mobile_recovery_checkpoint_path = checkpoint_candidate

    if not _mobile_recovery_active:
        last_dt = parse_dt(data.get("last_tick_at", ""))
        if (
            last_dt is not None
            and last_dt >= MOBILE_PROCESS_STARTED_AT - timedelta(seconds=2)
            and (current_dt - last_dt).total_seconds() >= MOBILE_RECOVERY_GAP_SECONDS
        ):
            _mobile_recovery_active = True
            _mobile_recovery_started_perf = current_perf'''
if source.count(old) != 1:
    raise SystemExit('Could not restore persisted mobile recovery hold in tick().')
source = source.replace(old, new, 1)

# The persistent checkpoint marker remains set across a crash while batches
# are still being applied. Clear it only as part of the final durable save.
old = '''        if not save():
            raise RuntimeError("復帰後の時間精算を保存できません。スマホ側の同期記録は保持しています。")
        _mobile_recovery_active = False'''
new = '''        previous_checkpoint = data.get("mobile_recovery_checkpoint", "")
        data["mobile_recovery_checkpoint"] = ""
        if not save():
            data["mobile_recovery_checkpoint"] = previous_checkpoint
            raise RuntimeError("復帰後の時間精算を保存できません。スマホ側の同期記録は保持しています。")
        _mobile_recovery_active = False'''
if source.count(old) != 1:
    raise SystemExit('Could not make recovery checkpoint removal part of the final save.')
source = source.replace(old, new, 1)


# Keep older isolated source tests compatible with the current update contracts.
legacy_update_test = APP / "test_app_update.py"
if legacy_update_test.is_file():
    test_source = legacy_update_test.read_text(encoding="utf-8")
    test_source = test_source.replace(
        'self.assertIn("Copy-Item -LiteralPath $Target -Destination $Backup", script)',
        'self.assertIn("[System.IO.File]::Copy($TargetFull, $BackupFull, $true)", script)',
    )
    legacy_update_test.write_text(test_source, encoding="utf-8", newline="")

single_instance_test = APP / "test_update_process_exit.py"
if single_instance_test.is_file():
    test_source = single_instance_test.read_text(encoding="utf-8")
    test_source = test_source.replace("Additional Focus Timer instance detected", "Another FocusTimer.exe instance is still running")
    test_source = test_source.replace("Close the other Focus Timer window first", "Close all other Focus Timer windows")
    test_source = test_source.replace("No files were replaced", "No files were changed")
    single_instance_test.write_text(test_source, encoding="utf-8", newline="")

APP.write_text(source, encoding='utf-8', newline='')
print('Applied v44.0.10 indefinite mobile sync recovery, queue journal, export and explicit rebase/skip.')
