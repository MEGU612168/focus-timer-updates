from pathlib import Path
import ast
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
path = Path("FocusTimerApp/FocusTimer.py")
source = path.read_text(encoding="utf-8")
tree = ast.parse(source)
wanted = {
    "apply_reclassification_journal", "reclassify_recent_activity", "adjust_rest",
    "refresh_state", "tick", "update_ui", "build_main_layout",
    "open_mobile_control", "_apply_mobile_action_at", "mobile_state_snapshot",
    "process_mobile_action_batch",
}
print("APP_VERSION:", re.search(r'^APP_VERSION\s*=\s*(.+)$', source, re.M).group(1))
print("SOURCE_LINES:", len(source.splitlines()))
for node in sorted((n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in wanted), key=lambda n: n.lineno):
    print(f"\n===== FUNCTION {node.name} L{node.lineno}-L{node.end_lineno} =====")
    print(ast.get_source_segment(source, node))
lines = source.splitlines()
print("\n===== MOBILE HTML / JS MATCHING WINDOWS =====")
try:
    start = source.index('MOBILE_HTML = r"""')
    end = source.index('"""', start + len('MOBILE_HTML = r"""'))
    html_start_line = source[:start].count("\n")
    html_lines = source[start:end].splitlines()
    rx = re.compile(r"MOBILE_HTML|<button|disabled|setConnection|function load|async function load|api/state|api/actions|syncPending|function queue|enqueue|addEventListener|\\.onclick|onclick|button", re.I)
    hits = set()
    for i, line in enumerate(html_lines):
        if rx.search(line):
            for j in range(max(0, i-2), min(len(html_lines), i+4)):
                hits.add(j)
    for j in sorted(hits):
        print(f"{html_start_line+j+1:5}: {html_lines[j]}")
except Exception as exc:
    print("MOBILE HTML extraction error:", repr(exc))
