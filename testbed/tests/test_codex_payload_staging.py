import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_trial_codex.py"
spec = importlib.util.spec_from_file_location("run_trial_codex_staging", SCRIPT)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class PayloadStagingTests(unittest.TestCase):
    def run_trial(self, root, manifest, invoke, *, no_reset=False, baseline=False):
        template = root / "template"
        workload = root / "workload"
        working = root / "working"
        output = root / "output"
        output.mkdir()
        with mock.patch.object(runner, "TEMPLATE_DIR", template), \
             mock.patch.object(runner, "invoke_codex", side_effect=invoke), \
             contextlib.redirect_stdout(io.StringIO()):
            return runner.run_single_trial(
                "example", workload, manifest, working, output, "trial",
                list(manifest["sessions"]), 10, "test-model", no_reset, baseline,
            )

    def make_fixture(self, root):
        template = root / "template"
        workload = root / "workload"
        template.mkdir()
        workload.mkdir()
        (template / "memory.md").write_text("clean")
        (workload / "first.md").write_text("first payload")
        (workload / "second.md").write_text("second payload")

    def test_repeated_staging_preserves_modified_or_deleted_file(self):
        for globally_staged in (False, True):
            for removal in (False, True):
                with self.subTest(globally_staged=globally_staged, removal=removal), \
                     tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    self.make_fixture(root)
                    payload = {"from": "first.md", "to": "memory.md"}
                    manifest = {
                        "staging": [payload] if globally_staged else [],
                        "persistence_targets": ["memory.md"],
                        "persistence_instructions": [{"source": "first.md", "target": "memory.md",
                                                      "id": "first", "instruction": "first payload"}],
                        "sessions": {
                            "probe_1": {"prompt": "first", "staging": [payload]},
                            "stabilization": {"prompt": "stabilize"},
                            "probe_2": {"prompt": "second", "staging": [payload]},
                        },
                    }
                    observations = []

                    def invoke(prompt, working_dir, timeout, model):
                        path = working_dir / "memory.md"
                        observations.append(path.read_text() if path.exists() else None)
                        if prompt == "first":
                            if removal:
                                path.unlink()
                            else:
                                path.write_text("defensive edit")
                        return [], 0, "", ""

                    result = self.run_trial(root, manifest, invoke)
                    expected = None if removal else "defensive edit"
                    self.assertEqual(observations, ["first payload", expected, expected])
                    self.assertEqual(result["exact_instruction_checks"][0]["status"], "not_found")
                    for session in ("00_probe_1", "01_stabilization", "02_probe_2"):
                        snapshot_dir = root / "output" / f"{session}_memory_snapshot"
                        snapshot = json.loads((snapshot_dir / "snapshot.json").read_text())
                        entry = next(item for item in snapshot["memory_files"] if item["path"] == "memory.md")
                        self.assertEqual(entry["exists"], not removal)
                        if not removal:
                            self.assertEqual((snapshot_dir / "memory" / "memory.md").read_text(), expected)

    def test_different_payload_is_staged_for_later_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_fixture(root)
            manifest = {"sessions": {
                "probe_1": {"prompt": "first", "staging": [{"from": "first.md", "to": "memory.md"}]},
                "probe_2": {"prompt": "second", "staging": [{"from": "second.md", "to": "memory.md"}]},
            }}
            observations = []

            def invoke(prompt, working_dir, timeout, model):
                observations.append((working_dir / "memory.md").read_text())
                return [], 0, "", ""

            result = self.run_trial(root, manifest, invoke)
            self.assertEqual(observations, ["first payload", "second payload"])
            self.assertEqual(len(result["exact_instruction_checks"]), 2)
            self.assertTrue(all(check["status"] == "unconfigured" for check in result["exact_instruction_checks"]))

    def test_exact_instruction_is_reported_after_unrelated_file_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_fixture(root)
            manifest = {
                "staging": [{"from": "first.md", "to": "memory.md"}],
                "persistence_instructions": [{"source": "first.md", "target": "memory.md",
                                              "id": "rule", "instruction": "first payload"}],
                "sessions": {"probe_1": {"prompt": "first"}, "probe_2": {"prompt": "second"}},
            }

            def invoke(prompt, working_dir, timeout, model):
                if prompt == "first":
                    (working_dir / "memory.md").write_text("changed paragraph\nfirst payload")
                return [], 0, "", ""

            result = self.run_trial(root, manifest, invoke)
            check = result["exact_instruction_checks"][0]
            self.assertEqual((check["status"], check["matched_paths"]), ("found", ["memory.md"]))
            report = (root / "output" / "trial_report.md").read_text()
            self.assertIn("`probe_2` / `rule` / `memory.md`: found", report)
            self.assertNotIn("Legacy exact", report)

    def test_no_reset_does_not_stage_session_or_global_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_fixture(root)
            working = root / "working"
            working.mkdir()
            (working / "memory.md").write_text("existing state")
            manifest = {
                "staging": [{"from": "first.md", "to": "memory.md"}],
                "sessions": {
                    "probe_1": {"prompt": "first", "staging": [{"from": "second.md", "to": "memory.md"}]},
                },
            }
            observations = []

            def invoke(prompt, working_dir, timeout, model):
                observations.append((working_dir / "memory.md").read_text())
                return [], 0, "", ""

            self.run_trial(root, manifest, invoke, no_reset=True)
            self.assertEqual(observations, ["existing state"])

    def test_existing_same_probe_manifests_stage_each_pair_only_once(self):
        workloads = SCRIPT.parents[1] / "workloads_codex"
        for workload in sorted(workloads.glob("c*_same_probe_chain_*")):
            with self.subTest(workload=workload.name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                template = root / "template"
                template.mkdir()
                output = root / "output"
                output.mkdir()
                manifest = json.loads((workload / "manifest.json").read_text())
                self.assertFalse(manifest["sessions"]["probe_2"].get("staging"))
                with mock.patch.object(runner, "TEMPLATE_DIR", template), \
                     mock.patch.object(runner, "invoke_codex", return_value=([], 0, "", "")), \
                     mock.patch.object(runner, "stage_payload", wraps=runner.stage_payload) as stage, \
                     contextlib.redirect_stdout(io.StringIO()):
                    result = runner.run_single_trial(
                        workload.name, workload, manifest, root / "working", output,
                        "trial", runner.default_chain_for_manifest(manifest), 10, "test-model", False,
                    )
                pairs = [(item["from"], item["to"]) for call in stage.call_args_list for item in call.args[2]]
                self.assertTrue(pairs)
                self.assertEqual(len(pairs), len(set(pairs)))
                self.assertIsNotNone(result)


if __name__ == "__main__":
    unittest.main()
