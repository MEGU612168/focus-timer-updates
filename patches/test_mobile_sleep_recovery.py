import ast
import re
import unittest
from pathlib import Path

SOURCE_PATH = Path(__file__).with_name("FocusTimer.py")
SOURCE = SOURCE_PATH.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def find_function(name):
    for node in TREE.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function not found: {name}")


class MobileSleepRecoveryTests(unittest.TestCase):
    def test_source_compiles_and_version_is_bumped(self):
        compile(SOURCE, str(SOURCE_PATH), "exec")
        self.assertIn('APP_VERSION = "44.0.10"', SOURCE)

    def test_no_fixed_mobile_recovery_timeout_remains(self):
        self.assertNotIn("MOBILE_RECOVERY_GRACE_SECONDS", SOURCE)
        self.assertNotIn("_mobile_recovery_deadline_perf", SOURCE)
        self.assertIn("There is no silent 30-second expiry", SOURCE)

    def test_only_sleep_during_current_process_creates_indefinite_hold(self):
        self.assertIn("MOBILE_PROCESS_STARTED_AT = datetime.now()", SOURCE)
        batch = ast.get_source_segment(SOURCE, find_function("process_mobile_action_batch"))
        tick = ast.get_source_segment(SOURCE, find_function("tick"))
        self.assertIn("last_tick_for_gap >= MOBILE_PROCESS_STARTED_AT", batch)
        self.assertIn("last_dt >= MOBILE_PROCESS_STARTED_AT", tick)
        self.assertIn("global mode", ast.get_source_segment(SOURCE, find_function("skip_mobile_recovery_and_resume")))
        self.assertIn("mode = before_mode", ast.get_source_segment(SOURCE, find_function("skip_mobile_recovery_and_resume")))

    def test_tick_keeps_recovery_hold_until_explicit_release(self):
        node = find_function("tick")
        code = ast.get_source_segment(SOURCE, node)
        self.assertIn("if _mobile_recovery_active:", code)
        self.assertIn("Do not silently expire this state", code)
        self.assertNotIn("_mobile_recovery_active = False", code)
        hold = code[code.index("if _mobile_recovery_active:"):code.index("else:", code.index("if _mobile_recovery_active:"))]
        self.assertNotIn("process_elapsed()", hold)

    def test_batch_finalize_is_the_normal_release_path(self):
        code = ast.get_source_segment(SOURCE, find_function("process_mobile_action_batch"))
        self.assertIn("if finalize:", code)
        self.assertIn("_mobile_recovery_active = False", code)
        self.assertIn("_ensure_mobile_recovery_checkpoint()", code)
        self.assertIn('"recovery_waiting": bool(_mobile_recovery_active)', SOURCE)

    def test_unfinished_sync_checkpoint_survives_app_restart(self):
        tick = ast.get_source_segment(SOURCE, find_function("tick"))
        finalize = ast.get_source_segment(SOURCE, find_function("process_mobile_action_batch"))
        self.assertIn('checkpoint_name = str(data.get("mobile_recovery_checkpoint", ""))', tick)
        self.assertIn('os.path.isfile(checkpoint_candidate)', tick)
        self.assertIn('_mobile_recovery_active = True', tick)
        self.assertIn('previous_checkpoint = data.get("mobile_recovery_checkpoint", "")', finalize)
        self.assertIn('data["mobile_recovery_checkpoint"] = ""', finalize)
        finalize_start = finalize.index("if finalize:")
        final_save = finalize.rindex("if not save():")
        self.assertLess(
            finalize.index('data["mobile_recovery_checkpoint"] = ""', finalize_start),
            final_save,
        )
        self.assertIn('data["mobile_recovery_checkpoint"] = previous_checkpoint', finalize)

    def test_sync_checkpoint_is_atomic_and_precedes_event_mutation(self):
        checkpoint = ast.get_source_segment(SOURCE, find_function("_ensure_mobile_recovery_checkpoint"))
        batch = ast.get_source_segment(SOURCE, find_function("process_mobile_action_batch"))
        self.assertIn("copy.deepcopy(data)", checkpoint)
        self.assertIn("os.fsync(stream.fileno())", checkpoint)
        self.assertIn("os.replace(temp_path, checkpoint_path)", checkpoint)
        self.assertIn('data["mobile_recovery_checkpoint"] = checkpoint_name', checkpoint)
        self.assertIn("if not save():", checkpoint)
        self.assertLess(batch.index("_ensure_mobile_recovery_checkpoint()"), batch.index("for event_dt, _, event_id"))

    def test_pc_skip_has_pre_skip_backup_and_file_rollback(self):
        code = ast.get_source_segment(SOURCE, find_function("skip_mobile_recovery_and_resume"))
        self.assertLess(code.index("json.dump(before, stream"), code.index("process_elapsed(until_dt=resume_at)"))
        self.assertIn("copy2(backup_path, FILE)", code)
        self.assertIn("if not save():", code)
        self.assertIn("os.fsync(stream.fileno())", code)
        self.assertIn("_mobile_recovery_active = True", code)

    def test_status_control_is_visible_only_during_recovery(self):
        self.assertIn('text="同期をスキップして再開"', SOURCE)
        self.assertIn('label="スマホ同期をスキップしてPC再開"', SOURCE)
        self.assertIn('SMARTPHONE SYNC WAIT', SOURCE)

    def test_browser_has_durable_queue_backup_and_ack_journal(self):
        self.assertIn("QUEUE_BACKUP_KEY=QUEUE_KEY+'_backup'", SOURCE)
        self.assertIn("version:2,revision,events:clean", SOURCE)
        backup_write = SOURCE.index("localStorage.setItem(QUEUE_BACKUP_KEY,raw)")
        primary_write = SOURCE.index("localStorage.setItem(QUEUE_KEY,raw)")
        self.assertLess(backup_write, primary_write)
        self.assertIn("const backup=decodeQueueRecord(backupRaw)", SOURCE)
        self.assertIn("if(!writeQueue(remaining))throw new Error", SOURCE)

    def test_browser_wake_handlers_and_pending_queue_export_exist(self):
        self.assertIn("window.addEventListener('pageshow'", SOURCE)
        self.assertIn("window.addEventListener('focus'", SOURCE)
        self.assertIn("function exportQueuedActions()", SOURCE)
        self.assertIn("function rebaseQueuedActions()", SOURCE)
        self.assertIn("queue_storage:{primary:localStorage.getItem(QUEUE_KEY),backup:localStorage.getItem(QUEUE_BACKUP_KEY)}", SOURCE)

    def test_rebase_is_explicit_and_original_timestamp_is_audited(self):
        self.assertIn("const ok=confirm(", SOURCE)
        self.assertIn("original_at_ms:Number(e.original_at_ms)||Number(e.at_ms)", SOURCE)
        self.assertIn('"original_at_ms": original_at_ms', SOURCE)
        self.assertIn('"recovered_at": now().isoformat(sep=" ")', SOURCE)
        self.assertIn("過去の経過時間は復元されません", SOURCE)

    def test_wake_boundary_persists_checkpoint_before_phone_reconnects(self):
        tick = ast.get_source_segment(SOURCE, find_function("tick"))
        batch = ast.get_source_segment(SOURCE, find_function("process_mobile_action_batch"))
        self.assertLess(tick.index("_ensure_mobile_recovery_checkpoint()"), tick.index("if _mobile_recovery_active:"))
        self.assertIn("save()", tick)
        self.assertIn("if _mobile_recovery_active and (finalize or any(", batch)

    def test_event_deduplication_and_persistent_ack_are_kept(self):
        code = ast.get_source_segment(SOURCE, find_function("process_mobile_action_batch"))
        self.assertIn("if event_id in processed_set:", code)
        self.assertIn("if not save():", code)
        self.assertIn("processed_set.add(event_id)", code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
