from pathlib import Path
import ast
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
path = Path("FocusTimerApp/FocusTimer.py")
source = path.read_text(encoding="utf-8")
tree = ast.parse(source)
lines = source.splitlines()
version_match = re.search(r'^APP_VERSION\s*=\s*(.+)$', source, re.M)
print("APP_VERSION:", version_match.group(1) if version_match else "not found")
print("SOURCE_LINES:", len(lines))
print("\n=== FUNCTION INDEX ===")
for node in sorted((n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))), key=lambda n: n.lineno):
    args = [a.arg for a in node.args.args]
    print(f"{node.lineno:5}-{node.end_lineno:5} {node.name}({', '.join(args)})")
print("\n=== MATCHING SOURCE WINDOWS ===")
patterns = re.compile(r"sleep|adjust|correction|修正|仕訳|black|screen|mainloop|tick\(|update_ui|process_elapsed|_apply_mobile_action_at|mode\s*=\s*['\"]sleep", re.I)
hits = set()
for i, line in enumerate(lines):
    if patterns.search(line):
        for j in range(max(0, i-2), min(len(lines), i+4)):
            hits.add(j)
for j in sorted(hits):
    print(f"{j+1:5}: {lines[j]}")
