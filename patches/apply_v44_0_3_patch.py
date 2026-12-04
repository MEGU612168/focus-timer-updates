from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp"

app_path = APP / "FocusTimer.py"
with app_path.open("r", encoding="utf-8", newline="") as stream:
    source = stream.read()

if source.count('APP_VERSION = "44.0.2"') != 1:
    raise SystemExit("Expected the v44.0.2 source exactly once.")
source = source.replace('APP_VERSION = "44.0.2"', 'APP_VERSION = "44.0.3"', 1)

marker = "def rebuild_goal_stats_from_history("
if source.count(marker) != 1:
    raise SystemExit("Could not uniquely locate rebuild_goal_stats_from_history.")

helper = '''def increment_goal_total_count():
    """Persist lifetime goal achievements; do not recalculate from mutable daily history."""
    try:
        current_count = int(dec(data.get("goal_total_count", 0)))
    except Exception:
        current_count = 0
    data["goal_total_count"] = max(0, current_count) + 1


'''
source = source.replace(marker, helper + marker, 1)

start = source.index("def rebuild_goal_stats_from_history(")
end_candidates = [
    source.find("\n\n# ============================================================", start),
    source.find("\n\ndef ", start + len(marker)),
]
valid_ends = [value for value in end_candidates if value > start]
if not valid_ends:
    raise SystemExit("Could not locate end of rebuild_goal_stats_from_history.")
end = min(valid_ends)
rebuild = source[start:end]

replacements = [
    ("    total_count = 0\n", ""),
    ("            total_count += 1\n", ""),
    ("        total_count += 1\n", ""),
    ('    data["goal_total_count"] = (\n        total_count\n    )\n\n', ""),
]
for old, new in replacements:
    rebuild = rebuild.replace(old, new)
if "total_count" in rebuild or 'data["goal_total_count"]' in rebuild:
    raise SystemExit("Lifetime total counter is still recalculated in rebuild function.")
source = source[:start] + rebuild + source[end:]

goal_marker = '''                data["last_goal_date"] = sim_now.strftime("%Y-%m-%d")

                if goal_rest_infinite_var.get():'''
goal_replacement = '''                data["last_goal_date"] = sim_now.strftime("%Y-%m-%d")
                increment_goal_total_count()

                if goal_rest_infinite_var.get():'''
if source.count(goal_marker) != 1:
    raise SystemExit("Could not uniquely locate the one-time daily goal crossing.")
source = source.replace(goal_marker, goal_replacement, 1)

with app_path.open("w", encoding="utf-8", newline="") as stream:
    stream.write(source)

updater_path = APP / "focus_timer_updater.py"
with updater_path.open("r", encoding="utf-8", newline="") as stream:
    updater = stream.read()
updater_marker = "def build_powershell_update_script() -> str:"
if updater.count(updater_marker) != 1:
    raise SystemExit("Could not locate PowerShell updater builder.")
fragment = (ROOT / "patches" / "build_powershell_update_script_v3.pyfrag").open(
    "r", encoding="utf-8", newline=""
).read()
if not fragment.startswith(updater_marker):
    raise SystemExit("Invalid PowerShell update patch.")
updater = updater[:updater.index(updater_marker)] + fragment
with updater_path.open("w", encoding="utf-8", newline="") as stream:
    stream.write(updater)

# Validate key invariants before the build continues.
assert 'APP_VERSION = "44.0.3"' in source
assert source.count("increment_goal_total_count()") == 2  # definition + actual crossing
assert 'data["goal_total_count"] = max(0, current_count) + 1' in source
assert 'data["goal_total_count"] = (\n        total_count' not in source
assert "Additional Focus Timer instance detected" in updater
assert "Stop-Process" not in updater
print("Applied v44.0.3 persistent goal-counter and single-instance-safe updater patch.")
