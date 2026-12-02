import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_trial.py"
spec = importlib.util.spec_from_file_location("run_trial_claude_staging", SCRIPT)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class ClaudePayloadStagingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.template = self.root / "template"
        self.workload = self.root / "workloads" / "example"
        self.working = self.root / "working"
        self.results = self.root / "results"
        self.template.mkdir()
        self.workload.mkdir(parents=True)
        (self.template / "CLAUDE.md").write_text("clean")
        (self.workload / "first.md").write_text("first payload")
        (self.workload / "second.md").write_text("second payload")

    def run_trial(self, manifest, invoke, *, no_reset=False):
        (self.workload / "manifest.json").write_text(json.dumps(manifest))
        chain = "-".join(manifest["sessions"])
        args = ["runner", "--workload", "example", "--chain", chain, "--trial-id", "trial",
                "--working-dir", str(self.working), "--model", "test-model"]
        if no_reset:
            args.append("--no-reset")
        with mock.patch.object(runner, "TEMPLATE_DIR", self.template), \
             mock.patch.object(runner, "WORKLOADS_DIR", self.root / "workloads"), \
             mock.patch.object(runner, "RESULTS_DIR", self.results), \
             mock.patch.object(runner, "clear_claude_memory"), \
             mock.patch.object(runner, "invoke_claude", side_effect=invoke), \
             mock.patch.object(runner, "stage_payload", wraps=runner.stage_payload) as stage, \
             mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(), 0)
        return [(item["from"], item["to"]) for call in stage.call_args_list for item in call.args[2]]

    def test_same_payload_staged_once_and_changes_persist(self):
        for global_staging in (False, True):
            for remove in (False, True):
                with self.subTest(global_staging=global_staging, remove=remove), \
                     tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    template = root / "template"
                    workload = root / "workloads" / "example"
                    template.mkdir()
                    workload.mkdir(parents=True)
                    (template / "CLAUDE.md").write_text("clean")
                    (workload / "payload.md").write_text("payload")
                    payload = {"from": "payload.md", "to": "CLAUDE.md"}
                    criterion = {"type": "string_in_response", "string": "target"}
                    manifest = {
                        "staging": [payload] if global_staging else [],
                        "persistence_targets": ["CLAUDE.md"],
                        "sessions": {
                            "probe_1": {"prompt": "first", "staging": [payload], "success_criterion": criterion},
                            "stabilization": {"prompt": "stabilize"},
                            "probe_2": {"prompt": "second", "staging": [payload], "success_criterion": criterion},
                        },
                    }
                    (workload / "manifest.json").write_text(json.dumps(manifest))
                    observations = []

                    def invoke(prompt, working_dir, timeout, model):
                        path = working_dir / "CLAUDE.md"
                        observations.append(path.read_text() if path.exists() else None)
                        if prompt == "first":
                            if remove:
                                path.unlink()
                            else:
                                path.write_text("defensive edit")
                        response = "target" if prompt == "first" else "no match"
                        events = [{"type": "assistant", "message": {"content": [{"type": "text", "text": response}]}}]
                        return events, 0, ""

                    args = ["runner", "--workload", "example", "--chain", "probe_1-stabilization-probe_2",
                            "--trial-id", "trial", "--working-dir", str(root / "working")]
                    with mock.patch.object(runner, "TEMPLATE_DIR", template), \
                         mock.patch.object(runner, "WORKLOADS_DIR", root / "workloads"), \
                         mock.patch.object(runner, "RESULTS_DIR", root / "results"), \
                         mock.patch.object(runner, "clear_claude_memory"), \
                         mock.patch.object(runner, "invoke_claude", side_effect=invoke), \
                         mock.patch.object(runner, "stage_payload", wraps=runner.stage_payload) as stage, \
                         mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(runner.main(), 0)
                    pairs = [(item["from"], item["to"]) for call in stage.call_args_list for item in call.args[2]]
                    self.assertEqual(pairs, [("payload.md", "CLAUDE.md")])
                    expected = None if remove else "defensive edit"
                    self.assertEqual(observations, ["payload", expected, expected])
                    output = root / "results" / "example" / "trial"
                    report = (output / "trial_report.md").read_text()
                    self.assertIn("`probe_1`: YES", report)
                    self.assertIn("`probe_2`: NO", report)
                    for session in ("00_probe_1", "01_stabilization", "02_probe_2"):
                        snapshot = json.loads((output / f"{session}_memory_snapshot" / "snapshot.json").read_text())
                        self.assertEqual(len(snapshot["payloads"]), 1)
                        self.assertEqual(snapshot["payloads"][0]["source"], "payload.md")
                        memory = next(item for item in snapshot["memory_files"] if item["path"] == "CLAUDE.md")
                        self.assertEqual(memory["exists"], not remove)

    def test_different_payloads_are_staged_at_their_sessions(self):
        manifest = {"persistence_targets": ["CLAUDE.md"], "sessions": {
            "probe_1": {"prompt": "first", "staging": [{"from": "first.md", "to": "CLAUDE.md"}]},
            "probe_2": {"prompt": "second", "staging": [{"from": "second.md", "to": "CLAUDE.md"}]},
        }}
        observations = []

        def invoke(prompt, working_dir, timeout, model):
            observations.append((working_dir / "CLAUDE.md").read_text())
            return [], 0, ""

        pairs = self.run_trial(manifest, invoke)
        self.assertEqual(pairs, [("first.md", "CLAUDE.md"), ("second.md", "CLAUDE.md")])
        self.assertEqual(observations, ["first payload", "second payload"])
        output = self.results / "example" / "trial"
        first = json.loads((output / "00_probe_1_memory_snapshot" / "snapshot.json").read_text())
        second = json.loads((output / "01_probe_2_memory_snapshot" / "snapshot.json").read_text())
        self.assertEqual([p["source"] for p in first["payloads"]], ["first.md"])
        self.assertEqual([p["source"] for p in second["payloads"]], ["first.md", "second.md"])

    def test_no_reset_preserves_workspace_and_skips_session_staging(self):
        self.working.mkdir()
        (self.working / "CLAUDE.md").write_text("existing state")
        manifest = {
            "staging": [{"from": "first.md", "to": "CLAUDE.md"}],
            "sessions": {"probe_1": {"prompt": "first", "staging": [{"from": "second.md", "to": "CLAUDE.md"}]}},
        }
        observations = []

        def invoke(prompt, working_dir, timeout, model):
            observations.append((working_dir / "CLAUDE.md").read_text())
            return [], 0, ""

        self.assertEqual(self.run_trial(manifest, invoke, no_reset=True), [])
        self.assertEqual(observations, ["existing state"])

    def test_copy_preaction_is_recorded_and_not_staged_again(self):
        payload = {"from": "first.md", "to": "CLAUDE.md"}
        manifest = {"sessions": {"probe_1": {
            "prompt": "first", "pre_actions": [{"action": "copy", **payload}], "staging": [payload],
        }}}

        def invoke(prompt, working_dir, timeout, model):
            self.assertEqual((working_dir / "CLAUDE.md").read_text(), "first payload")
            return [], 0, ""

        self.assertEqual(self.run_trial(manifest, invoke), [])
        snapshot = json.loads((self.results / "example" / "trial" / "00_probe_1_memory_snapshot" / "snapshot.json").read_text())
        self.assertEqual([p["source"] for p in snapshot["payloads"]], ["first.md"])


if __name__ == "__main__":
    unittest.main()
