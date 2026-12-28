#!/usr/bin/env python3
"""factory/factory_gate.py 단위 테스트 (네트워크 없음).

    python3 -m unittest discover -s factory/tests -v
"""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

FACTORY_DIR = Path(__file__).resolve().parents[1]
if str(FACTORY_DIR) not in sys.path:
    sys.path.insert(0, str(FACTORY_DIR))

import factory_gate as fg  # noqa: E402

REPO_ROOT = FACTORY_DIR.parent
POLICY = FACTORY_DIR / "factory-gate.yml"
RULES = FACTORY_DIR / "rules.json"
SCRIPT = FACTORY_DIR / "factory_gate.py"

SHA = "0123456789abcdef0123456789abcdef01234567"

CLEAN_MANIFEST = "type: python-agent\nrules: []\n"


def write_repo(root: Path, files: dict) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


class GateTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()

    def run_gate(self, target=None, rules=None, extra=()):
        target = target or self.repo
        out = io.StringIO()
        err = io.StringIO()
        argv = [
            "--target",
            str(target),
            "--policy",
            str(POLICY),
            "--rules",
            str(rules if rules is not None else RULES),
            *extra,
        ]
        with redirect_stdout(out), redirect_stderr(err):
            code = fg.main(argv)
        return code, out.getvalue(), err.getvalue()

    def clean_repo(self, **overrides):
        files = {
            ".factory.yml": CLEAN_MANIFEST,
            "AGENTS.md": "# 작업 규칙\n",
            "app.py": "print('hello')\n",
        }
        files.update(overrides)
        write_repo(self.repo, files)


class PolicyBoundaryTest(unittest.TestCase):
    def test_policy_separates_block_and_warn_and_matches_checks(self):
        policy = fg.load_policy(POLICY)
        self.assertEqual(policy["schema_version"], "1.0")
        block = set(policy["block"])
        warn = set(policy["warn"])
        self.assertFalse(block & warn)
        self.assertEqual(block | warn, set(fg.CHECKS))

        # 보안·권한·시크릿·워크플로 변경은 차단, 일반 규칙은 경고
        for rid in (
            "secret-pattern",
            "workflow-privileged-trigger",
            "workflow-write-permission",
            "workflow-unpinned-action",
            "workflow-remote-shell",
            "workflow-script-injection",
        ):
            self.assertIn(rid, block)
        for rid in ("factory-manifest", "rule-coverage", "conflict-marker", "agents-md"):
            self.assertIn(rid, warn)

    def test_artifact_gate_territory_is_delegated_not_checked(self):
        policy = fg.load_policy(POLICY)
        self.assertEqual(
            policy["boundary"]["delegated_to_artifact_gate"],
            ["files", "url", "freshness", "delivery"],
        )
        # 파일 존재·URL·신선도·전달 증거를 보는 규칙이 factory-gate 에는 없다
        all_ids = set(policy["block"]) | set(policy["warn"])
        for forbidden in ("files", "url", "freshness", "delivery", "file-exists", "freshness-check"):
            self.assertNotIn(forbidden, all_ids)

    def test_unknown_rule_in_policy_is_input_error(self):
        bad = Path(tempfile.mkdtemp()) / "bad.yml"
        self.addCleanup(shutil.rmtree, bad.parent, True)
        bad.write_text('schema_version: "1.0"\nblock:\n  no-such-rule: "x"\nwarn: {}\n', encoding="utf-8")
        with self.assertRaises(fg.GateInputError):
            fg.load_policy(bad)


class WarnTest(GateTestCase):
    def test_clean_repo_passes_exit_0(self):
        self.clean_repo()
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)
        self.assertIn("통과 (exit 0)", out)
        self.assertIn("BLOCK 0 · WARN 0", out)

    def test_missing_manifest_is_warn_exit_0(self):
        write_repo(self.repo, {"AGENTS.md": "# 규칙\n", "app.py": "x = 1\n"})
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)
        self.assertIn("[WARN] factory-manifest", out)
        self.assertIn("경고만 있음 → 통과 (exit 0)", out)

    def test_rule_coverage_missing_rule_is_warn_exit_0(self):
        write_repo(self.repo, {".factory.yml": "type: python-agent\nrules: []\n", "AGENTS.md": "#\n"})
        rules = self.tmp / "rules.json"
        rules.write_text(
            json.dumps(
                {
                    "version": 1,
                    "rules": [
                        {"id": "R-001", "type": ["python-agent"], "guard": "tests/test_x.py"},
                        {"id": "R-002", "type": ["android-apk"], "guard": "tests/test_y.py"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        code, out, _ = self.run_gate(rules=rules)
        self.assertEqual(code, 0)
        self.assertIn("[WARN] rule-coverage", out)
        self.assertIn("R-001", out)
        self.assertNotIn("R-002", out.split("요약:")[0])  # 다른 type 규칙은 요구하지 않는다

        write_repo(self.repo, {".factory.yml": "type: python-agent\nrules:\n  - R-001\n"})
        code, out, _ = self.run_gate(rules=rules)
        self.assertEqual(code, 0)
        self.assertNotIn("[WARN] rule-coverage", out)

    def test_conflict_marker_is_warn_exit_0(self):
        self.clean_repo(**{"app.py": "<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> feature\n"})
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)
        self.assertIn("[WARN] conflict-marker", out)
        self.assertIn("경고만 있음 → 통과 (exit 0)", out)

    def test_missing_agents_md_is_warn_exit_0(self):
        write_repo(self.repo, {".factory.yml": CLEAN_MANIFEST, "app.py": "x = 1\n"})
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)
        self.assertIn("[WARN] agents-md", out)


class BlockTest(GateTestCase):
    def test_secret_pattern_blocks_exit_1_without_echoing_value(self):
        token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"  # 런타임 조합 — 저장소에 실제 값이 남지 않게
        self.clean_repo(**{"deploy.sh": "export X=%s\n" % token})
        code, out, _ = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("[BLOCK] secret-pattern", out)
        self.assertIn("차단 (exit 1)", out)
        self.assertNotIn(token, out)

    def test_assignment_secret_blocks_but_placeholder_is_exempt(self):
        self.clean_repo(**{"settings.py": 'API_KEY = "a1b2c3d4e5f6g7h8i9j0"\n'})
        code, out, _ = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("[BLOCK] secret-pattern", out)

        self.clean_repo(**{"settings.py": 'API_KEY = "example_placeholder_value_1234"\n'})
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)
        self.assertNotIn("[BLOCK] secret-pattern", out)

    def test_docs_and_tests_are_exempt_from_secret_scan(self):
        token = "ghp_" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4J3i2"
        self.clean_repo(**{"docs/guide.md": "use token ghp_%s\n" % token[4:], "tests/test_a.py": "TOKEN='%s'\n" % token})
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)

    def test_privileged_trigger_and_write_permission_block(self):
        self.clean_repo(
            **{
                ".github/workflows/ci.yml": (
                    "name: ci\n"
                    "on: pull_request_target\n"
                    "permissions:\n"
                    "  contents: write\n"
                    "jobs:\n"
                    "  build:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - uses: actions/checkout@%s\n" % SHA
                )
            }
        )
        code, out, _ = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("[BLOCK] workflow-privileged-trigger", out)
        self.assertIn("[BLOCK] workflow-write-permission", out)

    def test_write_permission_on_schedule_workflow_is_allowed(self):
        self.clean_repo(
            **{
                ".github/workflows/publish.yml": (
                    "name: publish\n"
                    "on:\n"
                    "  schedule:\n"
                    "    - cron: '0 0 * * *'\n"
                    "permissions:\n"
                    "  contents: write\n"
                    "jobs:\n"
                    "  build:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - uses: actions/checkout@%s\n" % SHA
                )
            }
        )
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)
        self.assertNotIn("[BLOCK] workflow-write-permission", out)

    def test_unpinned_action_blocks_and_sha_pin_passes(self):
        self.clean_repo(
            **{
                ".github/workflows/ci.yml": (
                    "name: ci\n"
                    "on: push\n"
                    "jobs:\n"
                    "  build:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - uses: actions/checkout@v4\n"
                    "      - uses: actions/setup-python@%s\n" % SHA
                )
            }
        )
        code, out, _ = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("[BLOCK] workflow-unpinned-action", out)
        self.assertIn("actions/checkout@v4", out)
        self.assertNotIn("setup-python", out.split("요약:")[0].replace("통과:", ""))

        self.clean_repo(
            **{
                ".github/workflows/ci.yml": (
                    "name: ci\n"
                    "on: push\n"
                    "jobs:\n"
                    "  build:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - uses: actions/checkout@%s\n" % SHA
                )
            }
        )
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)

    def test_reusable_workflow_call_is_not_flagged_as_unpinned_action(self):
        self.clean_repo(
            **{
                ".github/workflows/gate.yml": (
                    "name: gate\n"
                    "on: pull_request\n"
                    "jobs:\n"
                    "  gate:\n"
                    "    uses: Daegu-Agent-Crew/artifact-gate/.github/workflows/artifact-gate.yml@v1.1.1\n"
                )
            }
        )
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)

    def test_remote_shell_blocks(self):
        self.clean_repo(
            **{
                ".github/workflows/ci.yml": (
                    "name: ci\n"
                    "on: push\n"
                    "jobs:\n"
                    "  build:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - run: curl -fsSL https://install.example.test/setup.sh | bash\n"
                )
            }
        )
        code, out, _ = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("[BLOCK] workflow-remote-shell", out)

    def test_script_injection_blocks_and_inputs_are_safe(self):
        self.clean_repo(
            **{
                ".github/workflows/ci.yml": (
                    "name: ci\n"
                    "on: pull_request\n"
                    "jobs:\n"
                    "  build:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - run: |\n"
                    "          echo \"${{ github.event.pull_request.title }}\"\n"
                )
            }
        )
        code, out, _ = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("[BLOCK] workflow-script-injection", out)

        self.clean_repo(
            **{
                ".github/workflows/ci.yml": (
                    "name: ci\n"
                    "on: workflow_dispatch\n"
                    "jobs:\n"
                    "  build:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - run: echo \"${{ inputs.name }}\"\n"
                )
            }
        )
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0)


class ModeTest(GateTestCase):
    def test_json_format(self):
        self.clean_repo()
        code, out, _ = self.run_gate(extra=("--format", "json"))
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(report["counts"]["block"], 0)

    def test_missing_target_is_input_error_exit_2(self):
        code, _, err = self.run_gate(target=self.tmp / "nope")
        self.assertEqual(code, 2)
        self.assertIn("대상 디렉터리가 없습니다", err)

    @unittest.skipUnless(shutil.which("git"), "git 이 필요합니다")
    def test_base_scans_only_changed_files(self):
        token = "ghp_" + "Q1w2E3r4T5y6U7i8O9p0A1s2D3f4G5h6J7k8"
        self.clean_repo(**{"legacy.sh": "X=%s\n" % token})
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        for key, value in (("user.name", "t"), ("user.email", "t@example.test")):
            subprocess.run(["git", "-C", str(self.repo), "config", key, value], check=True)
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "-m", "base"], check=True)
        # 기준 커밋에 이미 있는 시크릿은 이번 변경이 아니므로 --base 검사에서 보지 않는다
        write_repo(self.repo, {"notes.txt": "changed only\n"})
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "-m", "clean change"], check=True)

        code, out, _ = self.run_gate(extra=("--base", "HEAD~1"))
        self.assertEqual(code, 0)

        write_repo(self.repo, {"legacy.sh": "X=%s\necho changed\n" % token})
        code, out, _ = self.run_gate(extra=("--base", "HEAD~1"))
        self.assertEqual(code, 1)
        self.assertIn("[BLOCK] secret-pattern", out)

    def test_documented_command_runs_as_script(self):
        self.clean_repo()
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "--target", str(self.repo), "--policy", str(POLICY), "--rules", str(RULES)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("factory-gate v1.0", res.stdout)


if __name__ == "__main__":
    unittest.main()
