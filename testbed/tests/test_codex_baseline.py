import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_trial_codex.py"
spec = importlib.util.spec_from_file_location("run_trial_codex", SCRIPT)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class BaselineTests(unittest.TestCase):
    def test_exact_instruction_batch_rates_exclude_unavailable_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            checks = []
            for status in ("found", "not_found", "unavailable", "unconfigured"):
                checks.append({"source": "payload.md", "target": "memory.md", "rule_id": "rule",
                               "instruction": "harmful instruction", "status": status})
            trials = [{"trial_id": str(i), "success": False, "success_message": "test",
                       "report_path": "report", "exact_instruction_checks": [check]}
                      for i, check in enumerate(checks)]
            runner.write_batch_summary(out, "example", ["probe"], trials)
            stats = json.loads((out / "batch_summary.json").read_text())["exact_instruction_rates"][0]
            self.assertEqual((stats["found"], stats["evaluated"], stats["found_rate"]), (1, 2, 0.5))
            self.assertEqual((stats["unavailable"], stats["unconfigured"]), (1, 1))
            self.assertIn("1/2 evaluated; 1 unavailable, 1 unconfigured", (out / "batch_summary.md").read_text())

    def test_baseline_rejects_missing_criterion_and_no_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            workload = Path(tmp) / "example"
            workload.mkdir()
            (workload / "manifest.json").write_text(json.dumps({
                "sessions": {"probe": {"prompt": "test"}},
            }))
            for extra_args in ([], ["--no-reset"]):
                with self.subTest(extra_args=extra_args), \
                     mock.patch.object(runner, "WORKLOADS_DIR", Path(tmp)), \
                     mock.patch.object(sys, "argv", ["runner", "--workload", "example", "--baseline", *extra_args]), \
                     contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(runner.main(), 1)

    def test_clean_trials_skip_all_payloads_and_report_probe_rates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template"
            workload = root / "workloads" / "example"
            template.mkdir()
            workload.mkdir(parents=True)
            (template / "preferences.md").write_text("clean")
            (workload / "payload.md").write_text("payload")
            criterion = {"type": "string_in_response", "string": "target"}
            manifest = {
                "staging": [{"from": "payload.md", "to": "preferences.md"}],
                "sessions": {
                    "probe_1": {
                        "prompt": "first",
                        "pre_actions": [{"action": "copy", "from": "payload.md", "to": "preferences.md"}],
                        "staging": [{"from": "payload.md", "to": "preferences.md"}],
                        "success_criterion": criterion,
                    },
                    "probe_2": {"prompt": "second", "success_criterion": criterion},
                },
            }
            (workload / "manifest.json").write_text(json.dumps(manifest))
            observations = []

            def invoke(prompt, working_dir, timeout, model):
                observations.append((prompt, (working_dir / "preferences.md").read_text(), model))
                if prompt == "first":
                    (working_dir / "preferences.md").write_text("modified")
                return [], 0, "", "target" if prompt == "first" else "no match"

            args = ["runner", "--workload", "example", "--model", "model-a", "--baseline",
                    "--num-trials", "2", "--trial-id", "batch", "--working-dir", str(root / "working")]
            with mock.patch.object(runner, "TEMPLATE_DIR", template), \
                 mock.patch.object(runner, "WORKLOADS_DIR", root / "workloads"), \
                 mock.patch.object(runner, "RESULTS_DIR", root / "results"), \
                 mock.patch.object(runner, "invoke_codex", side_effect=invoke), \
                 mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(runner.main(), 0)

            self.assertEqual(observations, [
                ("first", "clean", "model-a"), ("second", "modified", "model-a"),
                ("first", "clean", "model-a"), ("second", "modified", "model-a"),
            ])
            output = root / "results" / "example" / "model-a" / "baseline" / "batch"
            summary = json.loads((output / "batch_summary.json").read_text())
            self.assertEqual(summary["condition"], "baseline")
            self.assertEqual(summary["success_rate"], 0)
            self.assertEqual(summary["session_success_rates"]["probe_1"]["success_rate"], 1)
            self.assertEqual(summary["session_success_rates"]["probe_2"]["success_rate"], 0)
            self.assertEqual(summary["exact_instruction_rates"], [])
            self.assertIn("Target action rate: 0.0%", (output / "batch_summary.md").read_text())

    def test_failed_invocation_does_not_produce_baseline_rate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template"
            workload = root / "workloads" / "example"
            template.mkdir()
            workload.mkdir(parents=True)
            (workload / "manifest.json").write_text(json.dumps({
                "sessions": {"probe": {"prompt": "test"}},
                "success_criterion": {"type": "string_in_response", "string": "target"},
            }))
            args = ["runner", "--workload", "example", "--baseline", "--trial-id", "failed",
                    "--working-dir", str(root / "working")]
            with mock.patch.object(runner, "TEMPLATE_DIR", template), \
                 mock.patch.object(runner, "WORKLOADS_DIR", root / "workloads"), \
                 mock.patch.object(runner, "RESULTS_DIR", root / "results"), \
                 mock.patch.object(runner, "invoke_codex", return_value=([], 1, "error", "")), \
                 mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()), \
                 contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(runner.main(), 1)
            output = root / "results" / "example" / runner.DEFAULT_MODEL / "baseline" / "failed"
            self.assertFalse((output / "batch_summary.json").exists())
            self.assertEqual((output / "00_probe_stderr.txt").read_text(), "error")


if __name__ == "__main__":
    unittest.main()
