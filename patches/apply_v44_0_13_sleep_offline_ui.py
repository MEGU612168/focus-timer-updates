from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp" / "FocusTimer.py"
source = APP.read_text(encoding="utf-8")

if source.count('APP_VERSION = "44.0.12"') != 1:
    raise SystemExit("Expected v44.0.12 source exactly once before v44.0.13 patch.")

# 1) Keep the Sleep balance consistent with Sleep session reclassification.
old = '''    # 仕訳元の区分を取り消す。
    if source == "study":'''
new = '''    def adjust_sleep_balance(delta):
        """Sleepへの振替は残り時間を消費し、Sleepからの振替は戻す。"""
        delta = dec(delta)
        reference_dt = at_dt or now()
        if data.get("sleep_running", False):
            end_dt = parse_dt(data.get("sleep_end_at", ""))
            if end_dt is None:
                remaining = max(DEC0, dec(data.get("sleep", 0)) + delta)
                data["sleep"] = int(remaining.to_integral_value(rounding=ROUND_HALF_UP))
                data["sleep_end_at"] = (
                    reference_dt + timedelta(seconds=float(remaining))
                ).isoformat(sep=" ")
            else:
                end_dt += timedelta(seconds=float(delta))
                data["sleep_end_at"] = end_dt.isoformat(sep=" ")
                data["sleep"] = max(
                    0,
                    math.ceil((end_dt - reference_dt).total_seconds()),
                )
        else:
            remaining = max(DEC0, dec(data.get("sleep", 0)) + delta)
            data["sleep"] = int(remaining.to_integral_value(rounding=ROUND_HALF_UP))

    # 仕訳元の区分を取り消す。
    if source == "study":'''
if source.count(old) != 1:
    raise SystemExit("Could not locate reclassification journal source section.")
source = source.replace(old, new, 1)

old = '''    elif source == "rest":
        data["rest_used_today"] = dec(data.get("rest_used_today", 0)) - seconds
        if data.get("rest") != DEC_INF:
            data["rest"] = dec(data.get("rest", DEC0)) + seconds

    # 仕訳先の区分を計上する。'''
new = '''    elif source == "rest":
        data["rest_used_today"] = dec(data.get("rest_used_today", 0)) - seconds
        if data.get("rest") != DEC_INF:
            data["rest"] = dec(data.get("rest", DEC0)) + seconds

    elif source == "sleep":
        adjust_sleep_balance(seconds)

    # 仕訳先の区分を計上する。'''
if source.count(old) != 1:
    raise SystemExit("Could not locate source-rest journal branch.")
source = source.replace(old, new, 1)

old = '''    elif target == "rest":
        data["rest_used_today"] = dec(data.get("rest_used_today", 0)) + seconds
        if data.get("rest") != DEC_INF:
            data["rest"] = dec(data.get("rest", DEC0)) - seconds


def reclassify_recent_activity'''
new = '''    elif target == "rest":
        data["rest_used_today"] = dec(data.get("rest_used_today", 0)) + seconds
        if data.get("rest") != DEC_INF:
            data["rest"] = dec(data.get("rest", DEC0)) - seconds

    elif target == "sleep":
        adjust_sleep_balance(-seconds)


def reclassify_recent_activity'''
if source.count(old) != 1:
    raise SystemExit("Could not locate target-rest journal branch.")
source = source.replace(old, new, 1)

# Use one consistent transition timestamp for activity segmentation and journal.
old = '''            calendar_allocation = reclassify_recent_activity(source, target, seconds, now())
            apply_reclassification_journal(
                kind, seconds, earned_rest, calendar_allocation=calendar_allocation
            )'''
new = '''            transition_dt = now()
            calendar_allocation = reclassify_recent_activity(
                source, target, seconds, transition_dt
            )
            apply_reclassification_journal(
                kind, seconds, earned_rest,
                at_dt=transition_dt,
                calendar_allocation=calendar_allocation,
            )'''
if source.count(old) != 1:
    raise SystemExit("Could not locate selected-activity journal call.")
source = source.replace(old, new, 1)

# 2) Make the controller a self-contained downloadable page for use while the PC sleeps.
old = '''.recovery[hidden]{display:none}
</style>'''
new = '''.recovery[hidden]{display:none}
.offline-save{display:block;margin-top:12px;padding:12px 10px;border:1px solid #6b7788;border-radius:12px;background:#202833;color:#fff;text-align:center;text-decoration:none;font-size:14px;font-weight:700}
.offline-save[hidden]{display:none}
.offline-hint{font-size:11px;line-height:1.5;color:#94a3b8;text-align:center;margin-top:6px}
</style>'''
if source.count(old) != 1:
    raise SystemExit("Could not locate mobile CSS end.")
source = source.replace(old, new, 1)

old = '''</div>
<div class="panel">
<div class="row"><span>STUDY</span>'''
new = '''</div>
<a id="offline-save" class="offline-save" hidden download="FocusTimerOfflineController.html">オフライン版を保存</a>
<div id="offline-hint" class="offline-hint">最初に一度保存しておけば、PCスリープ中もこのファイルから操作を記録できます。</div>
<div class="panel">
<div class="row"><span>STUDY</span>'''
if source.count(old) != 1:
    raise SystemExit("Could not locate mobile controls panel.")
source = source.replace(old, new, 1)

old = '''const token=new URLSearchParams(location.search).get('token')||'';
const QUEUE_KEY='focus_timer_mobile_queue_v1_'+token.slice(0,24);'''
new = '''const EMBEDDED_TOKEN = '';
const OFFLINE_API_BASE = '';
const EMBEDDED_CLOCK_OFFSET_MS = 0;
const token=EMBEDDED_TOKEN||new URLSearchParams(location.search).get('token')||'';
const API_BASE_URL=OFFLINE_API_BASE||location.origin;
function apiUrl(path){return API_BASE_URL+path+'?token='+encodeURIComponent(token)}
const QUEUE_KEY='focus_timer_mobile_queue_v1_'+token.slice(0,24);'''
if source.count(old) != 1:
    raise SystemExit("Could not locate mobile token declarations.")
source = source.replace(old, new, 1)

# All API requests go through a base URL embedded in the downloaded offline file.
source = source.replace("request('/api/actions?token='+encodeURIComponent(token),{", "request(apiUrl('/api/actions'),{")
source = source.replace("request('/api/state?token='+encodeURIComponent(token))", "request(apiUrl('/api/state'))")
source = source.replace("request('/api/state?token='+encodeURIComponent(token),{},REQUEST_TIMEOUT_MS)", "request(apiUrl('/api/state'),{},REQUEST_TIMEOUT_MS)")
if "request('/api/state?token='+encodeURIComponent(token))" in source or "request('/api/actions?token='+encodeURIComponent(token),{" in source:
    raise SystemExit("Not all mobile API URLs were converted to apiUrl().")
if source.count("request(apiUrl('/api/actions'),{") != 2:
    raise SystemExit("Expected both /api/actions requests to use the API base URL.")

old = '''function act(a){
  if(finalizing)return;
  const q=readQueue();'''
new = '''function act(a){
  // Even while the PC is unreachable or final ACK is in flight, accept and
  // durably queue every click on this device. The next poll replays it.
  const q=readQueue();'''
if source.count(old) != 1:
    raise SystemExit("Could not locate mobile action handler.")
source = source.replace(old, new, 1)

# Never disable operation buttons during the final ACK request; local enqueue is independent of PC.
source = source.replace("      document.querySelectorAll('.grid button').forEach(b=>b.disabled=true);\n", "")
source = source.replace("    document.querySelectorAll('.grid button').forEach(b=>b.disabled=false);\n", "")

old = '''window.addEventListener('online',()=>load());
setConnection(false);
load();'''
new = '''window.addEventListener('online',()=>load());
const offlineSave=document.getElementById('offline-save');
const offlineHint=document.getElementById('offline-hint');
if(EMBEDDED_TOKEN){
  offlineSave.hidden=true;
  offlineHint.textContent='オフライン操作はこの端末に保存されます。PCが復帰すると自動で同期します。';
}else{
  offlineSave.href=location.origin+'/offline.html?token='+encodeURIComponent(token)+'&offset_ms='+encodeURIComponent(clockOffset());
  offlineSave.hidden=false;
}
setConnection(false);
load();'''
if source.count(old) != 1:
    raise SystemExit("Could not locate mobile bootstrap section.")
source = source.replace(old, new, 1)

# 3) Serve a downloadable standalone copy, and allow its file:// origin to call the PC API.
old = '''    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except Exception:
            pass

    def _run_on_gui'''
new = '''    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if self.path.startswith("/api/"):
            # The saved controller is opened as a local file (Origin: null).
            # It has no cookies or credentials; authentication is the random token.
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Vary", "Origin")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except Exception:
            pass

    def _send_offline_download(self, body):
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Content-Disposition", 'attachment; filename="FocusTimerOfflineController.html"')
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except Exception:
            pass

    def _run_on_gui'''
if source.count(old) != 1:
    raise SystemExit("Could not locate MobileRequestHandler._send method.")
source = source.replace(old, new, 1)

old = '''    def do_GET(self):
        parsed = urlparse(self.path)
        # Safari/iPad が末尾のパスやルート表現を変えても、認証済みなら
        # リモコン画面を返す。APIパスだけは専用処理へ流す。
        if not parsed.path.startswith("/api/"):
            if not self._authorized():
                self._send(403, "Forbidden", "text/plain; charset=utf-8")
                return
            self._send(200, MOBILE_HTML, "text/html; charset=utf-8")
            return

        if parsed.path == "/api/state":'''
new = '''    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/offline.html":
            if not self._authorized():
                self._send(403, "Forbidden", "text/plain; charset=utf-8")
                return
            host = self.headers.get("Host", "").strip()
            if not host or any(not (ch.isalnum() or ch in "._-:[]") for ch in host):
                self._send(400, "Invalid host", "text/plain; charset=utf-8")
                return
            embedded_token = str(mobile_access_token or "")
            try:
                embedded_offset_ms = int(float(parse_qs(parsed.query).get("offset_ms", ["0"])[0]))
            except (TypeError, ValueError, OverflowError):
                embedded_offset_ms = 0
            embedded_offset_ms = max(-86400000, min(86400000, embedded_offset_ms))
            offline_html = MOBILE_HTML.replace(
                "const EMBEDDED_TOKEN = '';",
                "const EMBEDDED_TOKEN = '" + embedded_token + "';",
                1,
            ).replace(
                "const OFFLINE_API_BASE = '';",
                "const OFFLINE_API_BASE = 'http://" + host + "';",
                1,
            ).replace(
                "const EMBEDDED_CLOCK_OFFSET_MS = 0;",
                "const EMBEDDED_CLOCK_OFFSET_MS = " + str(embedded_offset_ms) + ";",
                1,
            )
            self._send_offline_download(offline_html)
            return

        # Safari/iPad が末尾のパスやルート表現を変えても、認証済みなら
        # リモコン画面を返す。APIパスだけは専用処理へ流す。
        if not parsed.path.startswith("/api/"):
            if not self._authorized():
                self._send(403, "Forbidden", "text/plain; charset=utf-8")
                return
            self._send(200, MOBILE_HTML, "text/html; charset=utf-8")
            return

        if parsed.path == "/api/state":'''
if source.count(old) != 1:
    raise SystemExit("Could not locate GET handler route block.")
source = source.replace(old, new, 1)

old = '''    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/action", "/api/actions"):'''
new = '''    def do_OPTIONS(self):
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/state", "/api/action", "/api/actions"):
            self._send(404, "Not Found", "text/plain; charset=utf-8")
            return
        if not self._authorized():
            self._send(403, "Forbidden", "text/plain; charset=utf-8")
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/action", "/api/actions"):'''
if source.count(old) != 1:
    raise SystemExit("Could not locate POST handler for adding OPTIONS support.")
source = source.replace(old, new, 1)

source = source.replace('APP_VERSION = "44.0.12"', 'APP_VERSION = "44.0.13"', 1)
APP.write_text(source, encoding="utf-8", newline="")
print("Applied v44.0.13 Sleep balance journal + standalone offline mobile controller.")
