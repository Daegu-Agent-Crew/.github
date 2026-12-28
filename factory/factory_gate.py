#!/usr/bin/env python3
"""Daegu-Agent-Crew factory-gate — 보안·권한·시크릿·워크플로 변경 전용 게이트.

artifact-gate v1.1.1 이 담당하는 제작물 4칸(files · url · freshness · delivery)은
여기서 검사하지 않는다(중복 검사 제외). 이 게이트는 artifact-gate 가 덮지 않는 영역만 본다.

    python3 factory/factory_gate.py --target ../some-repo
    python3 factory/factory_gate.py --target ../some-repo --base origin/main
    python3 factory/factory_gate.py --target ../some-repo --format json

정책: factory/factory-gate.yml (규칙 id 의 block / warn 위치가 심각도)
규칙 원장: factory/rules.json (필수 규칙 목록; 비어 있으면 rule-coverage 는 건너뜀)

종료 코드
    0  통과 (warn 만 있으면 통과)
    1  차단 (block 이 하나 이상)
    2  입력 오류 (정책·규칙 파일·인자 문제)
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:  # layers.yml 해석에 쓰는 검증된 최소 YAML 파서 재사용
    sys.path.insert(0, str(SCRIPTS_DIR))

from update_profile import MiniYamlError, parse_mini_yaml  # noqa: E402

DEFAULT_POLICY = HERE / "factory-gate.yml"
DEFAULT_RULES = HERE / "rules.json"

EXIT_OK = 0
EXIT_BLOCK = 1
EXIT_ERROR = 2

BLOCK = "BLOCK"
WARN = "WARN"

MAX_SCAN_BYTES = 2 * 1024 * 1024
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache"}


class GateInputError(ValueError):
    """정책·규칙 파일이나 인자의 문제 (종료 코드 2)."""


@dataclass
class Finding:
    rule: str
    severity: str
    path: str
    line: int
    message: str


@dataclass
class Context:
    target: Path
    files: List[str]                 # 검사 대상 파일 (--base 면 변경 파일만, 아니면 전체)
    base: Optional[str]
    policy: Dict[str, Any]
    rules: List[Dict[str, Any]]
    severities: Dict[str, str]       # 규칙 id -> BLOCK | WARN


# ---------------------------------------------------------------------------
# 시크릿 패턴 — team-memory bin/memory-secret-scan 패턴을 이식하고 저장소용 토큰 형식을 더했다.
# 맞은 값은 절대 출력하지 않는다(종류만 보고).
# ---------------------------------------------------------------------------

SECRET_PATTERNS: List[Tuple[str, "re.Pattern[str]"]] = [
    ("openai-sk", re.compile(r"sk-[A-Za-z0-9_-]{20,}")),
    ("openai-sk-proj", re.compile(r"sk-proj-[A-Za-z0-9_-]{10,}")),
    ("github-pat", re.compile(r"ghp_[A-Za-z0-9_]{20,}")),
    ("github-oauth", re.compile(r"gh[ou]_[A-Za-z0-9_]{20,}")),
    ("github-fine-grained", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("slack", re.compile(r"xox[baprs]-[A-Za-z0-9-]{20,}")),
    ("aws-access-key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("google-api-key", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    (
        "discord-webhook",
        re.compile(r"https://(?:discord|discordapp)\.com/api/webhooks/\d+/[A-Za-z0-9_-]{20,}"),
    ),
    ("private-key", re.compile(r"BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY")),
    (
        "assign",
        re.compile(
            r"(?:API_KEY|ACCESS_TOKEN|SECRET|PASSWORD|PRIVATE_KEY|TOKEN)\s*=\s*[\"']?[A-Za-z0-9_./+=:-]{12,}"
        ),
    ),
]

# memory-secret-scan 과 같은 줄 단위 예외: 문서·예시·더미·자리표시자는 걸러낸다.
PLACEHOLDER_RE = re.compile(r"\[REDACTED\]|<[^>]+>|\.\.\.|example|dummy|changeme|placeholder", re.I)

CONFLICT_MARKER_RE = re.compile(r"^(?:<{7}[ \t]|>{7}[ \t]|={7}\s*$)")

USES_RE = re.compile(r"^\s*(?:-\s*)?uses:\s*['\"]?([^'\"\s#]+)")
SHA40_RE = re.compile(r"^[0-9a-fA-F]{40}$")
REMOTE_SHELL_RE = re.compile(
    r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:/\S*/)?(?:ba|z|da)?sh\b"
)
REMOTE_SHELL_ALT_RE = re.compile(r"\b(?:ba|z)?sh\b\s+<\(\s*(?:curl|wget)\b")
INJECTION_RE = re.compile(
    r"\$\{\{[^}]*\b(?:github\.event(?:\.|\[)|github\.head_ref|github\.head\.ref)[^}]*\}\}"
)
WRITE_SCOPE_RE = re.compile(r"^\s*[a-z][a-z-]*:\s*write\s*(?:#.*)?$")
WRITE_ALL_RE = re.compile(r"^\s*permissions:\s*write-all\s*(?:#.*)?$")


# ---------------------------------------------------------------------------
# 정책·규칙 읽기
# ---------------------------------------------------------------------------


def load_policy(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise GateInputError("정책 파일이 없습니다: %s" % path)
    try:
        policy = parse_mini_yaml(path.read_text(encoding="utf-8"))
    except MiniYamlError as exc:
        raise GateInputError("정책 YAML 해석 실패 (%s): %s" % (path, exc))
    block = policy.get("block") or {}
    warn = policy.get("warn") or {}
    if not isinstance(block, dict) or not isinstance(warn, dict):
        raise GateInputError("정책의 block / warn 은 '규칙 id: 설명' 맵이어야 합니다")
    overlap = set(block) & set(warn)
    if overlap:
        raise GateInputError("같은 규칙이 block 과 warn 에 동시에 있습니다: %s" % ", ".join(sorted(overlap)))
    unknown = (set(block) | set(warn)) - set(CHECKS)
    if unknown:
        raise GateInputError("검사기가 모르는 규칙 id 가 정책에 있습니다: %s" % ", ".join(sorted(unknown)))
    return policy


def load_rules(path: Optional[Path]) -> List[Dict[str, Any]]:
    if path is None or not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise GateInputError("규칙 원장을 읽을 수 없습니다 (%s): %s" % (path, exc))
    rules = data.get("rules") if isinstance(data, dict) else None
    if rules is None:
        return []
    if not isinstance(rules, list):
        raise GateInputError("%s: rules 는 배열이어야 합니다" % path)
    return [r for r in rules if isinstance(r, dict)]


def severity_of(policy: Dict[str, Any], rule: str) -> str:
    return BLOCK if rule in (policy.get("block") or {}) else WARN


# ---------------------------------------------------------------------------
# 파일 수집·읽기
# ---------------------------------------------------------------------------


def git_changed_files(target: Path, base: str) -> List[str]:
    try:
        res = subprocess.run(
            ["git", "-C", str(target), "diff", "--name-only", "--diff-filter=ACMR", base],
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise GateInputError("git 실행 실패: %s" % exc)
    if res.returncode != 0:
        raise GateInputError("git diff 실패 (base=%s): %s" % (base, res.stderr.strip()))
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def list_files(target: Path, base: Optional[str]) -> List[str]:
    if base:
        return sorted(dict.fromkeys(git_changed_files(target, base)))
    files: List[str] = []
    for root, dirs, names in os.walk(target):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            full = Path(root) / name
            if full.is_file():
                files.append(full.relative_to(target).as_posix())
    return sorted(files)


def read_text(path: Path) -> Optional[str]:
    try:
        if path.stat().st_size > MAX_SCAN_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:8192]:  # 바이너리
        return None
    return data.decode("utf-8", errors="replace")


def is_ignored(rel: str, patterns: Iterable[str]) -> bool:
    base = rel.rsplit("/", 1)[-1]
    for pat in patterns or []:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(base, pat):
            return True
        if pat.startswith("**/") and fnmatch.fnmatch(rel, "*" + pat[3:]):
            return True
    return False


def workflow_files(ctx: Context) -> List[Tuple[str, List[str]]]:
    out: List[Tuple[str, List[str]]] = []
    for rel in ctx.files:
        if rel.startswith(".github/workflows/") and rel.endswith((".yml", ".yaml")):
            text = read_text(ctx.target / rel)
            if text is not None:
                out.append((rel, text.splitlines()))
    return out


def _trigger_text(lines: Sequence[str]) -> str:
    """최상위 `on:` 블록만 잘라 돌려준다."""
    out: List[str] = []
    inside = False
    for line in lines:
        m = re.match(r"^(?:'on'|\"on\"|on)\s*:\s*(.*)$", line)
        if m:
            inside = True
            out.append(m.group(1))
            continue
        if inside:
            if line and not line[0].isspace() and not line.lstrip().startswith("#"):
                break
            out.append(line)
    return "\n".join(out)


def _line_of(lines: Sequence[str], needle: str) -> int:
    for i, line in enumerate(lines, 1):
        if needle in line:
            return i
    return 0


# ---------------------------------------------------------------------------
# 검사들 — 각 함수는 Finding 목록을 돌려준다.
# ---------------------------------------------------------------------------


def _finding(ctx: Context, rule: str, path: str, line: int, message: str) -> Finding:
    return Finding(rule=rule, severity=severity_of(ctx.policy, rule), path=path, line=line, message=message)


def check_secret_pattern(ctx: Context) -> List[Finding]:
    if "secret-pattern" not in ctx.severities:
        return []
    ignores = ((ctx.policy.get("ignore_paths") or {}).get("secret-scan")) or []
    findings: List[Finding] = []
    for rel in ctx.files:
        if is_ignored(rel, ignores):
            continue
        text = read_text(ctx.target / rel)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if PLACEHOLDER_RE.search(line):
                continue
            for kind, rx in SECRET_PATTERNS:
                if rx.search(line):
                    findings.append(
                        _finding(
                            ctx,
                            "secret-pattern",
                            rel,
                            lineno,
                            "시크릿 패턴 '%s' 발견 (값은 출력하지 않음)" % kind,
                        )
                    )
                    break
    return findings


def check_workflow_privileged_trigger(ctx: Context) -> List[Finding]:
    rule = "workflow-privileged-trigger"
    if rule not in ctx.severities:
        return []
    findings: List[Finding] = []
    for rel, lines in workflow_files(ctx):
        if "pull_request_target" in _trigger_text(lines):
            findings.append(
                _finding(ctx, rule, rel, _line_of(lines, "pull_request_target"), "pull_request_target 트리거는 비밀·쓰기 토큰이 붙는 자리입니다")
            )
    return findings


def check_workflow_write_permission(ctx: Context) -> List[Finding]:
    rule = "workflow-write-permission"
    if rule not in ctx.severities:
        return []
    findings: List[Finding] = []
    for rel, lines in workflow_files(ctx):
        trigger = _trigger_text(lines)
        pr_triggered = bool(re.search(r"\bpull_request(?:_target)?\b", trigger))
        for lineno, line in enumerate(lines, 1):
            if WRITE_ALL_RE.match(line):
                findings.append(_finding(ctx, rule, rel, lineno, "permissions: write-all 은 쓰기 권한을 모두 엽니다"))
            elif pr_triggered and WRITE_SCOPE_RE.match(line):
                findings.append(
                    _finding(ctx, rule, rel, lineno, "PR 트리거 워크플로에 쓰기 권한(%s)이 붙었습니다" % line.strip())
                )
    return findings


def check_workflow_unpinned_action(ctx: Context) -> List[Finding]:
    rule = "workflow-unpinned-action"
    if rule not in ctx.severities:
        return []
    findings: List[Finding] = []
    for rel, lines in workflow_files(ctx):
        for lineno, line in enumerate(lines, 1):
            m = USES_RE.match(line)
            if not m:
                continue
            value = m.group(1)
            if value.startswith("./") or value.startswith("../"):
                continue  # 저장소 안 로컬 액션
            if "/.github/workflows/" in value:
                continue  # 재사용 워크플로 호출은 @v1 태그로 부르는 설계(공장 코어)
            if "@" not in value:
                findings.append(_finding(ctx, rule, rel, lineno, "uses: %s 에 커밋 SHA 가 없습니다" % value))
                continue
            ref = value.rsplit("@", 1)[1]
            if not SHA40_RE.match(ref):
                findings.append(
                    _finding(ctx, rule, rel, lineno, "uses: %s — 태그·브랜치 대신 40자리 커밋 SHA로 고정하세요" % value)
                )
    return findings


def check_workflow_remote_shell(ctx: Context) -> List[Finding]:
    rule = "workflow-remote-shell"
    if rule not in ctx.severities:
        return []
    findings: List[Finding] = []
    for rel, lines in workflow_files(ctx):
        for lineno, line in enumerate(lines, 1):
            if REMOTE_SHELL_RE.search(line) or REMOTE_SHELL_ALT_RE.search(line):
                findings.append(_finding(ctx, rule, rel, lineno, "원격 스크립트를 셸로 바로 실행합니다(curl|bash 등)"))
    return findings


def _run_segments(lines: Sequence[str]) -> Iterable[Tuple[int, str]]:
    """`run:` 한 줄과 `run: |` 블록의 본문 줄을 (줄번호, 내용)으로 돌려준다."""
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = re.match(r"^(\s*)(?:-\s*)?run:\s*(.*)$", line)
        if not m:
            i += 1
            continue
        indent = len(m.group(1))
        rest = m.group(2).split("#", 1)[0].strip()
        if rest and rest not in ("|", ">", "|-", ">-", "|+", ">+"):
            yield i + 1, rest
            i += 1
            continue
        i += 1
        while i < n:
            nxt = lines[i]
            if not nxt.strip():
                i += 1
                continue
            cur_indent = len(nxt) - len(nxt.lstrip(" "))
            if cur_indent <= indent:
                break
            yield i + 1, nxt
            i += 1


def check_workflow_script_injection(ctx: Context) -> List[Finding]:
    rule = "workflow-script-injection"
    if rule not in ctx.severities:
        return []
    findings: List[Finding] = []
    for rel, lines in workflow_files(ctx):
        for lineno, text in _run_segments(lines):
            m = INJECTION_RE.search(text)
            if m:
                findings.append(
                    _finding(ctx, rule, rel, lineno, "run: 안에 신뢰할 수 없는 식 %s 를 그대로 넣었습니다" % m.group(0))
                )
    return findings


def _load_manifest(ctx: Context) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    path = ctx.target / ".factory.yml"
    if not path.is_file():
        return None, None
    text = read_text(path)
    if text is None:
        return None, "읽을 수 없음"
    try:
        data = parse_mini_yaml(text)
    except MiniYamlError as exc:
        return None, str(exc)
    return data, None


def check_factory_manifest(ctx: Context) -> List[Finding]:
    rule = "factory-manifest"
    if rule not in ctx.severities:
        return []
    path = ctx.target / ".factory.yml"
    if not path.is_file():
        return [_finding(ctx, rule, ".factory.yml", 0, ".factory.yml 이 없습니다 — 규칙·스타터 연결 상태를 확인할 수 없습니다")]
    _, err = _load_manifest(ctx)
    if err:
        return [_finding(ctx, rule, ".factory.yml", 0, ".factory.yml 해석 실패: %s" % err)]
    return []


def check_rule_coverage(ctx: Context) -> List[Finding]:
    rule = "rule-coverage"
    if rule not in ctx.severities or not ctx.rules:
        return []
    data, err = _load_manifest(ctx)
    if data is None:
        return []  # factory-manifest 가 따로 경고한다
    types = data.get("type")
    if isinstance(types, str):
        types = [types]
    if not types:
        return [_finding(ctx, rule, ".factory.yml", 0, ".factory.yml 에 type 이 없어 필수 규칙을 확인할 수 없습니다")]
    listed = data.get("rules") or []
    if isinstance(listed, str):
        listed = [listed]
    listed_ids = {str(r) for r in listed}
    findings: List[Finding] = []
    for entry in ctx.rules:
        rid = str(entry.get("id") or "")
        if not rid:
            continue
        rtypes = entry.get("type") or []
        if isinstance(rtypes, str):
            rtypes = [rtypes]
        if rtypes and "*" not in rtypes and not (set(str(t) for t in rtypes) & set(str(t) for t in types)):
            continue
        if rid not in listed_ids:
            findings.append(_finding(ctx, rule, ".factory.yml", 0, "필수 규칙 %s 가 rules 목록에 없습니다" % rid))
    return findings


def check_conflict_marker(ctx: Context) -> List[Finding]:
    rule = "conflict-marker"
    if rule not in ctx.severities:
        return []
    ignores = ((ctx.policy.get("ignore_paths") or {}).get("conflict-marker")) or []
    findings: List[Finding] = []
    for rel in ctx.files:
        if is_ignored(rel, ignores):
            continue
        text = read_text(ctx.target / rel)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if CONFLICT_MARKER_RE.match(line):
                findings.append(_finding(ctx, rule, rel, lineno, "병합 충돌 마커가 남아 있습니다"))
    return findings


def check_agents_md(ctx: Context) -> List[Finding]:
    rule = "agents-md"
    if rule not in ctx.severities:
        return []
    if not (ctx.target / "AGENTS.md").is_file():
        return [_finding(ctx, rule, "AGENTS.md", 0, "AGENTS.md 가 없습니다 — 에이전트 작업 규칙을 읽게 할 수 없습니다")]
    return []


# 규칙 id -> 검사 함수. 정책에 적힌 id 만 실행한다(순서도 이 순서).
CHECKS: Dict[str, Any] = {
    "secret-pattern": check_secret_pattern,
    "workflow-privileged-trigger": check_workflow_privileged_trigger,
    "workflow-write-permission": check_workflow_write_permission,
    "workflow-unpinned-action": check_workflow_unpinned_action,
    "workflow-remote-shell": check_workflow_remote_shell,
    "workflow-script-injection": check_workflow_script_injection,
    "factory-manifest": check_factory_manifest,
    "rule-coverage": check_rule_coverage,
    "conflict-marker": check_conflict_marker,
    "agents-md": check_agents_md,
}


# ---------------------------------------------------------------------------
# 실행·출력
# ---------------------------------------------------------------------------


def build_context(target: Path, policy: Dict[str, Any], rules: List[Dict[str, Any]], base: Optional[str]) -> Context:
    severities: Dict[str, str] = {}
    for rid in policy.get("block") or {}:
        severities[rid] = BLOCK
    for rid in policy.get("warn") or {}:
        severities[rid] = WARN
    files = list_files(target, base)
    return Context(target=target, files=files, base=base, policy=policy, rules=rules, severities=severities)


def run_checks(ctx: Context) -> Tuple[List[Finding], List[str], List[str]]:
    findings: List[Finding] = []
    hit_rules: List[str] = []
    passed: List[str] = []
    for rid in CHECKS:
        if rid not in ctx.severities:
            continue
        hits = CHECKS[rid](ctx)
        if hits:
            hit_rules.append(rid)
            findings.extend(hits)
        else:
            passed.append(rid)
    order = {rid: i for i, rid in enumerate(CHECKS)}
    findings.sort(key=lambda f: (0 if f.severity == BLOCK else 1, order.get(f.rule, 99), f.path, f.line))
    return findings, hit_rules, passed


def status_of(findings: Sequence[Finding]) -> Tuple[str, int]:
    if any(f.severity == BLOCK for f in findings):
        return "BLOCK", EXIT_BLOCK
    if any(f.severity == WARN for f in findings):
        return "WARN", EXIT_OK
    return "PASS", EXIT_OK


def render_text(report: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("factory-gate v%s · target=%s" % (report["schema_version"], report["target"]))
    lines.append(
        "검사 범위: 보안·권한·시크릿·워크플로 변경 "
        "(files·url·freshness·delivery 는 artifact-gate v1.1.1 소관 — 검사 안 함)"
    )
    if report.get("base"):
        lines.append("기준: --base %s → 변경 파일 %d개 검사" % (report["base"], report["scanned_files"]))
    else:
        lines.append("대상 파일: %d개 전체 검사" % report["scanned_files"])
    lines.append("")
    for f in report["findings"]:
        loc = f["path"] + ((":%d" % f["line"]) if f.get("line") else "")
        lines.append("[%s] %-28s %s — %s" % (f["severity"], f["rule"], loc, f["message"]))
    if not report["findings"]:
        lines.append("[PASS] 걸린 규칙 없음")
    lines.append("")
    if report["passed"]:
        lines.append("통과: %s" % ", ".join(report["passed"]))
    verdict = {
        "BLOCK": "차단 (exit 1)",
        "WARN": "경고만 있음 → 통과 (exit 0)",
        "PASS": "통과 (exit 0)",
    }[report["status"]]
    lines.append(
        "요약: BLOCK %d · WARN %d · PASS %d → %s"
        % (report["counts"]["block"], report["counts"]["warn"], report["counts"]["pass"], verdict)
    )
    return "\n".join(lines)


def make_report(target: Path, policy: Dict[str, Any], base: Optional[str], ctx: Context, findings: List[Finding], passed: List[str]) -> Dict[str, Any]:
    status, exit_code = status_of(findings)
    return {
        "schema_version": str(policy.get("schema_version") or "1.0"),
        "name": str(policy.get("name") or "factory-gate"),
        "target": str(target),
        "base": base,
        "scanned_files": len(ctx.files),
        "status": status,
        "exit_code": exit_code,
        "counts": {
            "block": sum(1 for f in findings if f.severity == BLOCK),
            "warn": sum(1 for f in findings if f.severity == WARN),
            "pass": len(passed),
        },
        "findings": [asdict(f) for f in findings],
        "passed": passed,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Daegu-Agent-Crew factory-gate (보안·권한·시크릿·워크플로 변경)")
    parser.add_argument("--target", required=True, help="검사할 저장소/디렉터리")
    parser.add_argument("--policy", default=str(DEFAULT_POLICY), help="정책 YAML (기본: factory/factory-gate.yml)")
    parser.add_argument("--rules", default=str(DEFAULT_RULES), help="규칙 원장 JSON (기본: factory/rules.json)")
    parser.add_argument("--base", default=None, help="이 ref 대비 변경 파일만 검사 (git diff --name-only)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    try:
        target = Path(args.target).resolve()
        if not target.is_dir():
            raise GateInputError("대상 디렉터리가 없습니다: %s" % args.target)
        policy = load_policy(Path(args.policy))
        rules = load_rules(Path(args.rules) if args.rules else None)
        ctx = build_context(target, policy, rules, args.base)
        findings, _, passed = run_checks(ctx)
        report = make_report(target, policy, args.base, ctx, findings, passed)
    except GateInputError as exc:
        print("factory-gate: %s" % exc, file=sys.stderr)
        return EXIT_ERROR

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_text(report))
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
