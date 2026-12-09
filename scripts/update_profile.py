#!/usr/bin/env python3
"""Daegu-Agent-Crew 조직 대문(profile/README.md) 자동 생성기.

    GITHUB_TOKEN=$(gh auth token) python3 scripts/update_profile.py
    python3 scripts/update_profile.py --dry-run          # 저장 없이 화면에만 출력

하는 일
  1. org의 공개 저장소를 모두 조회한다 (비공개 저장소는 이 단계에서 빠진다).
  2. 저장소마다 최근 커밋을 두 갈래로 나눠 마지막 시각을 구한다.
       - 🛠️ 작업 : 사람이나 에이전트가 직접 남긴 커밋
       - 🤖 자동 : 봇 계정 커밋, 또는 정기(schedule) 워크플로 실행 시간창 안에서 만들어진 커밋
     (pushedAt만 보면 매일 도는 발행 파이프라인도 '활발한 개발'처럼 보이므로 시각으로 갈라 본다)
  3. default 브랜치의 가장 최근 Actions 실행 결과(✅/❌/⏳/⏸/—)를 붙인다.
  4. layers.yml 명시 매핑 -> 저장소 Topic(layer-N-...) 순으로 계층을 정한다.
     둘 다 없으면 대문 하단 "미분류"에 남긴다.
  5. 계층 안에서 최근 활동 순으로 정렬해, 60일 넘은 저장소는 접힘 영역으로 내린다.

외부 패키지 없음: Python 3.9+ 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

KST = timezone(timedelta(hours=9))
DEFAULT_ORG = "Daegu-Agent-Crew"
DEFAULT_API = "https://api.github.com"
USER_AGENT = "daegu-agent-crew-profile-updater"

GREEN = timedelta(days=14)
YELLOW = timedelta(days=60)
STATE_EMOJI = {"green": "🟢", "yellow": "🟡", "white": "⚪"}
CI_ICON = {
    "success": "✅",
    "failure": "❌",
    "timed_out": "❌",
    "startup_failure": "❌",
    "cancelled": "⏸",
    "skipped": "⏸",
    "neutral": "⏸",
    "stale": "⏸",
    "action_required": "⏸",
}

REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 아주 작은 YAML 읽기 (layers.yml 전용 서브셋)
# ---------------------------------------------------------------------------


class MiniYamlError(ValueError):
    pass


def _strip_comment(line: str) -> str:
    out: List[str] = []
    quote: Optional[str] = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            out.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < len(line):
                out.append(line[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in "\"'":
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        out.append(ch)
        i += 1
    return "".join(out).rstrip()


def _split_key(text: str) -> Tuple[str, str]:
    """'key: value' -> ('key', 'value'). 인용 문자열 안의 ':'는 건너뛴다."""
    quote: Optional[str] = None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            continue
        if ch == ":" and (i + 1 == len(text) or text[i + 1] in " \t"):
            return text[:i].strip(), text[i + 1 :].strip()
    raise MiniYamlError("':' 가 없는 줄입니다: %r" % text)


def _unquote(text: str, lineno: int) -> str:
    if text.startswith('"'):
        if not text.endswith('"') or len(text) < 2:
            raise MiniYamlError("%d번째 줄: 닫히지 않은 큰따옴표" % lineno)
        body = text[1:-1]
        return (
            body.replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\\\", "\\")
        )
    if text.startswith("'"):
        if not text.endswith("'") or len(text) < 2:
            raise MiniYamlError("%d번째 줄: 닫히지 않은 작은따옴표" % lineno)
        return text[1:-1].replace("''", "'")
    raise MiniYamlError("%d번째 줄: 인용 문자열이 아닙니다: %r" % (lineno, text))


def parse_scalar(text: str, lineno: int = 1) -> Any:
    t = text.strip()
    if t == "" or t in ("null", "~"):
        return None
    if t == "[]":
        return []
    if t == "{}":
        return {}
    if t.startswith(('"', "'")):
        return _unquote(t, lineno)
    if t.lower() == "true":
        return True
    if t.lower() == "false":
        return False
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    return t


def _tokenize(text: str) -> List[Tuple[int, int, str]]:
    lines: List[Tuple[int, int, str]] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        if "\t" in raw:
            raise MiniYamlError("%d번째 줄: 탭 대신 공백을 쓰세요" % lineno)
        stripped = _strip_comment(raw)
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append((lineno, indent, stripped.strip()))
    return lines


def _parse_block(
    lines: List[Tuple[int, int, str]], idx: int, indent: int
) -> Tuple[Any, int]:
    if idx >= len(lines):
        return None, idx
    lineno, line_indent, text = lines[idx]
    if line_indent != indent:
        raise MiniYamlError("%d번째 줄: 들여쓰기가 어긋났습니다" % lineno)
    if text == "-" or text.startswith("- "):
        return _parse_list(lines, idx, indent)
    return _parse_map(lines, idx, indent)


def _parse_list(
    lines: List[Tuple[int, int, str]], idx: int, indent: int
) -> Tuple[List[Any], int]:
    items: List[Any] = []
    while idx < len(lines) and lines[idx][1] == indent:
        lineno, _, text = lines[idx]
        if not (text == "-" or text.startswith("- ")):
            break
        rest = text[1:].strip()
        if rest == "":
            idx += 1
            if idx < len(lines) and lines[idx][1] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][1])
            else:
                value = None
            items.append(value)
            continue
        # '- key: value' 형태 (목록 안의 맵)
        if re.match(r"^[^\"'\s][^:]*:(\s|$)", rest) or rest.startswith(('"', "'")):
            try:
                key, val = _split_key(rest)
            except MiniYamlError:
                items.append(parse_scalar(rest, lineno))
                idx += 1
                continue
            item: Dict[str, Any] = {}
            key_name = parse_scalar(key, lineno)
            if val == "":
                idx += 1
                if idx < len(lines) and lines[idx][1] > indent:
                    value, idx = _parse_block(lines, idx, lines[idx][1])
                else:
                    value = None
            else:
                value = parse_scalar(val, lineno)
                idx += 1
            item[str(key_name)] = value

            if idx < len(lines) and lines[idx][1] > indent:
                extra_indent = lines[idx][1]
                extra, idx = _parse_block(lines, idx, extra_indent)
                if not isinstance(extra, dict):
                    raise MiniYamlError(
                        "%d번째 줄: 목록 항목 안에는 key: value만 올 수 있습니다" % lineno
                    )
                item.update(extra)
            items.append(item)
            continue
        items.append(parse_scalar(rest, lineno))
        idx += 1
    return items, idx


def _parse_map(
    lines: List[Tuple[int, int, str]], idx: int, indent: int
) -> Tuple[Dict[str, Any], int]:
    result: Dict[str, Any] = {}
    while idx < len(lines) and lines[idx][1] == indent:
        lineno, _, text = lines[idx]
        if text == "-" or text.startswith("- "):
            break
        key, rest = _split_key(text)
        key_name = str(parse_scalar(key, lineno))
        if rest == "":
            idx += 1
            if idx < len(lines) and lines[idx][1] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][1])
            else:
                value = None
        else:
            value = parse_scalar(rest, lineno)
            idx += 1
        result[key_name] = value
    return result, idx


def parse_mini_yaml(text: str) -> Dict[str, Any]:
    lines = _tokenize(text)
    if not lines:
        return {}
    value, idx = _parse_block(lines, 0, lines[0][1])
    if idx != len(lines):
        raise MiniYamlError("%d번째 줄: 해석하지 못한 내용이 남았습니다" % lines[idx][0])
    if not isinstance(value, dict):
        raise MiniYamlError("최상위는 key: value 묶음이어야 합니다")
    return value


def load_layers_config(path: Path) -> Dict[str, Any]:
    return load_config_from_text(path.read_text(encoding="utf-8"))


def load_config_from_text(text: str) -> Dict[str, Any]:
    data = parse_mini_yaml(text)
    if data.get("version") != 1:
        raise MiniYamlError("layers.yml: version: 1 이 필요합니다")

    layers: List[Dict[str, Any]] = []
    for raw in data.get("layers") or []:
        if not isinstance(raw, dict):
            raise MiniYamlError("layers.yml: layers 항목은 맵이어야 합니다")
        for field in ("id", "emoji", "title"):
            if not raw.get(field):
                raise MiniYamlError("layers.yml: 계층에 %s 가 없습니다 (id=%r)" % (field, raw.get("id")))
        repos = raw.get("repos") or []
        if not isinstance(repos, list):
            raise MiniYamlError("layers.yml: %s 의 repos 는 목록이어야 합니다" % raw["id"])
        layers.append(
            {
                "id": raw["id"],
                "emoji": raw["emoji"],
                "title": raw["title"],
                "summary": raw.get("summary") or "",
                "outputs": raw.get("outputs") or "",
                "flow": raw.get("flow") or "",
                "hero": list(raw.get("hero") or []),
                "repos": [str(r) for r in repos],
            }
        )

    ids = [layer["id"] for layer in layers]
    if len(set(ids)) != len(ids):
        raise MiniYamlError("layers.yml: 계층 id가 겹칩니다: %s" % ids)

    seen: Dict[str, str] = {}
    for layer in layers:
        for name in layer["repos"]:
            if name in seen:
                raise MiniYamlError(
                    "layers.yml: %s 가 두 계층에 있습니다 (%s, %s)" % (name, seen[name], layer["id"])
                )
            seen[name] = layer["id"]

    topics = {str(k).lower(): str(v) for k, v in (data.get("topics") or {}).items()}
    for topic, layer_id in topics.items():
        if layer_id not in ids:
            raise MiniYamlError("layers.yml: topics.%s 가 없는 계층을 가리킵니다 (%s)" % (topic, layer_id))

    automation = [str(a).lower() for a in (data.get("automation_authors") or [])]
    notes = {str(k): str(v) for k, v in (data.get("notes") or {}).items()}

    return {
        "layers": layers,
        "topics": topics,
        "automation_authors": automation,
        "notes": notes,
    }


# ---------------------------------------------------------------------------
# GitHub API
# ---------------------------------------------------------------------------


class HttpFailure(RuntimeError):
    def __init__(self, status: int, url: str, body: str = ""):
        super().__init__("HTTP %s %s %s" % (status, url, body[:300]))
        self.status = status
        self.url = url
        self.body = body


class HttpClient:
    """GITHUB_TOKEN으로 직접 호출한다. 공개 자원은 토큰이 닿지 않으면 익명으로 한 번 더 시도한다."""

    def __init__(self, token: Optional[str], api_url: str = DEFAULT_API, timeout: int = 30):
        self.token = token
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout

    def _request(self, url: str, token: Optional[str]) -> Tuple[Any, Dict[str, str]]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
        }
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as res:
                raw = res.read().decode("utf-8")
                return (json.loads(raw) if raw else None), dict(res.headers)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")
            except Exception:  # pragma: no cover - 방어적
                pass
            raise HttpFailure(exc.code, url, body) from exc

    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Tuple[Any, Dict[str, str]]:
        query = ("?" + urllib.parse.urlencode(params)) if params else ""
        url = self.api_url + path + query
        try:
            return self._request(url, self.token)
        except HttpFailure as exc:
            if exc.status in (401, 403, 404) and self.token:
                # 토큰이 닿지 않는 공개 자원은 익명 요청으로 한 번 더 시도한다.
                return self._request(url, None)
            raise


class GhCliClient:
    """`gh` 로그인 상태를 그대로 쓰는 전송기. 로컬에서 토큰 없이 바로 돌려볼 때 쓴다."""

    def __init__(self, api_url: Optional[str] = None):
        self.gh = shutil.which("gh")
        if not self.gh:
            raise RuntimeError("gh CLI를 찾지 못했습니다")
        self.api_url = api_url

    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Tuple[Any, Dict[str, str]]:
        args = [self.gh, "api", "--method", "GET"]
        if self.api_url and self.api_url != DEFAULT_API:
            args += ["--hostname", urllib.parse.urlparse(self.api_url).hostname or ""]
        args.append(path)
        for key, value in (params or {}).items():
            args += ["-f", "%s=%s" % (key, value)]
        proc = subprocess.run(args, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            match = re.search(r"HTTP (\d{3})", proc.stderr)
            status = int(match.group(1)) if match else 0
            raise HttpFailure(status, path, proc.stderr.strip())
        body = proc.stdout.strip()
        return (json.loads(body) if body else None), {}


def make_client(transport: str, token: Optional[str], api_url: str) -> Any:
    if transport == "auto":
        if token and re.match(r"^(gh[pousr]_|github_pat_)", token):
            transport = "http"
        elif shutil.which("gh"):
            transport = "gh"
        else:
            transport = "http"
    if transport == "gh":
        return GhCliClient(api_url)
    return HttpClient(token, api_url=api_url)


def api_get(client: Any, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    data, _ = client.get(path, params)
    return data


def parse_iso(text: Optional[str]) -> Optional[datetime]:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 활동성 수집
# ---------------------------------------------------------------------------


def fetch_schedule_windows(gh: Any, full_name: str, now: datetime) -> List[Tuple[datetime, datetime]]:
    """정기(schedule) 워크플로 실행 시간창. 그 안에서 만들어진 커밋은 '자동'으로 본다."""
    try:
        data = api_get(gh, "/repos/%s/actions/runs" % full_name, {"event": "schedule", "per_page": 50})
    except HttpFailure:
        return []
    windows: List[Tuple[datetime, datetime]] = []
    horizon = now - timedelta(days=120)
    for run in (data or {}).get("workflow_runs") or []:
        started = parse_iso(run.get("created_at"))
        if not started:
            continue
        if started < horizon:
            continue
        finished = parse_iso(run.get("updated_at")) or started
        windows.append((started - timedelta(minutes=3), finished + timedelta(minutes=10)))
    return windows


def is_automation_author(commit: Dict[str, Any], automation_authors: List[str]) -> bool:
    author = commit.get("author") or {}
    login = (author.get("login") or "").lower()
    commit_author = (commit.get("commit") or {}).get("author") or {}
    name = (commit_author.get("name") or "").lower()
    email = (commit_author.get("email") or "").lower()
    candidates = {login, name, email}
    for entry in automation_authors:
        if entry and entry in candidates:
            return True
    return False


def commit_date(commit: Dict[str, Any]) -> Optional[datetime]:
    inner = commit.get("commit") or {}
    return parse_iso((inner.get("committer") or {}).get("date")) or parse_iso(
        (inner.get("author") or {}).get("date")
    )


def classify_commit(
    commit: Dict[str, Any],
    automation_authors: List[str],
    windows: List[Tuple[datetime, datetime]],
) -> str:
    if is_automation_author(commit, automation_authors):
        return "auto"
    when = commit_date(commit)
    if when and any(start <= when <= end for start, end in windows):
        return "auto"
    return "work"


def fetch_commit_activity(
    gh: Any,
    full_name: str,
    branch: str,
    automation_authors: List[str],
    windows: List[Tuple[datetime, datetime]],
    max_pages: int = 4,
) -> Tuple[Optional[datetime], Optional[datetime]]:
    """(마지막 작업 커밋, 마지막 자동 커밋) 시각."""
    work: Optional[datetime] = None
    auto: Optional[datetime] = None
    page = 1
    while page <= max_pages:
        try:
            commits = api_get(
                gh,
                "/repos/%s/commits" % full_name,
                {"sha": branch, "per_page": 100, "page": page},
            )
        except HttpFailure as exc:
            if exc.status in (404, 409):  # 빈 저장소
                break
            raise
        if not commits:
            break
        for commit in commits:
            kind = classify_commit(commit, automation_authors, windows)
            when = commit_date(commit)
            if not when:
                continue
            if kind == "auto":
                if auto is None:
                    auto = when
            elif work is None:
                work = when
            if work and auto:
                return work, auto
        if len(commits) < 100:
            break
        page += 1
    return work, auto


def fetch_ci(gh: Any, full_name: str, branch: str) -> Dict[str, Any]:
    try:
        data = api_get(gh, "/repos/%s/actions/runs" % full_name, {"branch": branch, "per_page": 1})
    except HttpFailure:
        return {"icon": "—", "at": None, "name": None}
    runs = (data or {}).get("workflow_runs") or []
    if not runs:
        return {"icon": "—", "at": None, "name": None}
    run = runs[0]
    status = (run.get("status") or "").lower()
    if status in ("queued", "in_progress", "waiting", "pending", "requested"):
        icon = "⏳"
    else:
        icon = CI_ICON.get((run.get("conclusion") or "").lower(), "—")
    return {
        "icon": icon,
        "at": parse_iso(run.get("updated_at")) or parse_iso(run.get("created_at")),
        "name": run.get("name"),
    }


def list_public_repos(gh: Any, org: str) -> List[Dict[str, Any]]:
    repos: List[Dict[str, Any]] = []
    page = 1
    while True:
        chunk = api_get(
            gh,
            "/orgs/%s/repos" % org,
            {"type": "public", "per_page": 100, "page": page, "sort": "pushed"},
        )
        if not chunk:
            break
        repos.extend(chunk)
        if len(chunk) < 100:
            break
        page += 1
    # 비공개 저장소는 대문에 절대 올리지 않는다.
    return [r for r in repos if not r.get("private")]


# ---------------------------------------------------------------------------
# 분류 · 정렬
# ---------------------------------------------------------------------------


def resolve_layer(
    repo: Dict[str, Any], config: Dict[str, Any]
) -> Tuple[Optional[str], Optional[str]]:
    topics = [str(t).lower() for t in (repo.get("topics") or [])]
    for topic in topics:
        layer_id = config["topics"].get(topic)
        if layer_id:
            return layer_id, "topic:%s" % topic
    for layer in config["layers"]:
        if repo["name"] in layer["repos"]:
            return layer["id"], "layers.yml"
    return None, None


def state_of(basis: Optional[datetime], now: datetime) -> str:
    if not basis:
        return "white"
    age = now - basis
    if age <= GREEN:
        return "green"
    if age <= YELLOW:
        return "yellow"
    return "white"


def build_repo_record(
    gh: Any,
    repo: Dict[str, Any],
    config: Dict[str, Any],
    now: datetime,
    max_commit_pages: int,
) -> Dict[str, Any]:
    name = repo["name"]
    full_name = repo["full_name"]
    branch = repo.get("default_branch") or "main"
    notes = config["notes"]

    windows = fetch_schedule_windows(gh, full_name, now)
    work, auto = fetch_commit_activity(
        gh, full_name, branch, config["automation_authors"], windows, max_commit_pages
    )
    ci = fetch_ci(gh, full_name, branch)

    candidates = [d for d in (work, auto) if d]
    basis = max(candidates) if candidates else None
    layer_id, source = resolve_layer(repo, config)

    return {
        "name": name,
        "url": repo.get("html_url") or "https://github.com/%s" % full_name,
        "description": (repo.get("description") or "").strip(),
        "note": (notes.get(name) or repo.get("description") or "").strip(),
        "archived": bool(repo.get("archived")),
        "private": bool(repo.get("private")),
        "topics": list(repo.get("topics") or []),
        "pushed_at": parse_iso(repo.get("pushed_at")),
        "work": work,
        "auto": auto,
        "basis": basis,
        "state": state_of(basis, now),
        "ci": ci,
        "layer": layer_id,
        "layer_source": source,
    }


# ---------------------------------------------------------------------------
# README 그리기
# ---------------------------------------------------------------------------


def fmt_date(when: Optional[datetime], today: datetime) -> str:
    if not when:
        return "—"
    local = when.astimezone(KST)
    if local.year == today.year:
        return local.strftime("%m-%d")
    return local.strftime("%Y.%m.%d")


def sort_key(record: Dict[str, Any]) -> Tuple[int, float, int, str]:
    basis = record["basis"]
    return (
        0 if basis else 1,
        -(basis.timestamp()) if basis else 0.0,
        1 if record["archived"] else 0,
        record["name"],
    )


def repo_line(record: Dict[str, Any], today: datetime, compact: bool = False) -> str:
    prefix = "" if compact else STATE_EMOJI[record["state"]] + " "
    badge = " 🗄️" if record["archived"] else ""
    head = "- %s**[%s](%s)**%s" % (prefix, record["name"], record["url"], badge)
    if record["note"]:
        head += " — " + record["note"]
    ci = record["ci"]
    ci_text = "— CI" if not ci["at"] else "%s CI %s" % (ci["icon"], fmt_date(ci["at"], today))
    meta = "<sub>🛠️ %s · 🤖 %s · %s</sub>" % (
        fmt_date(record["work"], today),
        fmt_date(record["auto"], today),
        ci_text,
    )
    return head + "\n  " + meta


def counts_line(records: List[Dict[str, Any]]) -> str:
    parts = []
    for state in ("green", "yellow", "white"):
        count = sum(1 for r in records if r["state"] == state)
        parts.append("%s %d" % (STATE_EMOJI[state], count))
    return " · ".join(parts)


def render_diagram(config: Dict[str, Any]) -> List[str]:
    out = ["```text"]
    layers = config["layers"]
    for index, layer in enumerate(layers, start=1):
        out.append("%d %s %s" % (index, layer["emoji"], layer["title"]))
        hero = [h for h in layer["hero"]] or layer["repos"][:3]
        shown = " · ".join(hero[:4])
        if len(layer["repos"]) > len(hero[:4]):
            shown += " · …"
        out.append("     " + shown)
        if layer["flow"] and index < len(layers):
            out.append("     │ " + layer["flow"])
            out.append("     ▼")
    out.append("```")
    return out


def render_readme(state: Dict[str, Any]) -> str:
    org = state["org"]
    config = state["layers"]
    records: List[Dict[str, Any]] = state["repos"]
    now: datetime = state["generated_at"]
    today = now.astimezone(KST)
    total = len(records)

    out: List[str] = []
    out.append("# 🤖 Daegu Agent Crew")
    out.append("")
    out.append("> AI 에이전트를 직접 만들고, 함께 일하고, 결과물을 공개하는 크루입니다.")
    out.append("> 사람과 에이전트가 같은 규칙(`AGENTS.md` · `tasks` 4문서 체계)으로 작업합니다.")
    out.append("")
    out.append("## 🗺️ 4계층 코어 맵")
    out.append("")
    out.append("새 아이디어가 나와도 레포를 늘리기 전에 이 네 계층 중 하나에 붙여 돌립니다.")
    out.append("**기억이 스킬이 되고, 스킬이 실행·검증을 거쳐 발행으로 이어지는 한 줄 흐름**입니다.")
    out.append("")
    out.extend(render_diagram(config))
    out.append("")
    out.append("> 1층의 규칙이 2·3층에 주입되고, 2·3층에서 난 실패는 다시 1층(`team-memory-kit`)으로 올라가 규칙이 됩니다.")
    out.append("")
    out.append(
        "**범례** 🟢 14일 이내 · 🟡 15~60일 · ⚪ 60일+ (계층마다 하단 접힘) · "
        "🛠️ 마지막 작업 커밋(사람·에이전트) · 🤖 마지막 정기 자동 커밋(스케줄·봇) · "
        "✅/❌/⏳/⏸/— 최근 Actions 결과 · 🗄️ 아카이브"
    )
    out.append("")
    out.append(
        "공개 저장소 **%d개** · %s · 마지막 갱신 **%s**"
        % (
            total,
            " · ".join(
                "%s %d" % (STATE_EMOJI[s], sum(1 for r in records if r["state"] == s))
                for s in ("green", "yellow", "white")
            ),
            today.strftime("%Y-%m-%d %H:%M KST"),
        )
    )
    out.append("")

    by_layer: Dict[str, List[Dict[str, Any]]] = {}
    repo_blob = "https://github.com/%s/.github/blob/main" % org
    unclassified: List[Dict[str, Any]] = []
    for record in records:
        if record["layer"]:
            by_layer.setdefault(record["layer"], []).append(record)
        else:
            unclassified.append(record)

    for index, layer in enumerate(config["layers"], start=1):
        items = sorted(by_layer.get(layer["id"], []), key=sort_key)
        out.append("---")
        out.append("")
        out.append("## %d · %s %s" % (index, layer["emoji"], layer["title"]))
        out.append("")
        if layer["summary"]:
            out.append("> " + layer["summary"])
        if layer["outputs"]:
            out.append(">")
            out.append("> **출력** " + layer["outputs"])
        out.append("")
        if not items:
            out.append("_아직 이 계층에 붙은 공개 저장소가 없습니다._")
            out.append("")
            continue
        out.append(counts_line(items))
        out.append("")
        fresh = [r for r in items if r["state"] in ("green", "yellow")]
        dormant = [r for r in items if r["state"] == "white"]
        for record in fresh:
            out.append(repo_line(record, today))
        if dormant:
            out.append("")
            out.append("<details>")
            out.append(
                "<summary>⚪ 60일+ · %d개 — 클릭해서 펼치기</summary>" % len(dormant)
            )
            out.append("")
            for record in dormant:
                out.append(repo_line(record, today, compact=True))
                out.append("")
            out.append("</details>")
        out.append("")

    if unclassified:
        out.append("---")
        out.append("")
        out.append("## 🧩 미분류")
        out.append("")
        out.append(
            "> 새로 생긴 저장소입니다. Topic `layer-1-memory` · `layer-2-skill` · "
            "`layer-3-runtime` · `layer-4-publishing` 중 하나를 달거나 [`layers.yml`](%s/layers.yml)에 "
            "추가하면 다음 갱신 때 제 계층으로 들어갑니다." % repo_blob
        )
        out.append("")
        for record in sorted(unclassified, key=sort_key):
            out.append(repo_line(record, today))
        out.append("")

    out.append("---")
    out.append("")
    out.append("## 🚀 처음 오셨다면")
    out.append("")
    out.append("| 보고 싶은 것 | 가기 |")
    out.append("|---|---|")
    out.append("| 📚 SF 데일리 만화 | https://daegu-agent-crew.github.io/sf-daily/ |")
    out.append(
        "| 📚 삼체 연재 만화 | https://daegu-agent-crew.github.io/agent_builder_public/three-body-daily/ |"
    )
    out.append("| 💬 공개 게시판 (계정 없이 글 남기기) | https://daegu-agent-crew.github.io/public-board/ |")
    out.append(
        "| 🏟️ 에이전트 해커톤 & 아레나 | https://github.com/%s/creative-loop-engineering2/tree/main/hackathon |" % org
    )
    out.append(
        "| 🎮 게임 스튜디오 (3D 인프라) | https://github.com/%s/game-studio-infra |" % org
    )
    out.append(
        "| 📈 트레이딩 하네스 · 스킬 포지 | https://github.com/%s/trading-harness · https://github.com/%s/game-style-skill-forge |"
        % (org, org)
    )
    out.append(
        "| 🧵 도구들 | https://github.com/%s/thread-collector · https://daegu-agent-crew.github.io/agent-weekly-card/ · https://daegu-agent-crew.github.io/polymarket-lab/ |"
        % org
    )
    out.append("| 📱 대구루 리더 (안드로이드) | https://github.com/%s/yuja-daeguru-app |" % org)
    out.append("| 📰 AI 에이전트 뉴스 | https://github.com/%s/ai-agent-news |" % org)
    out.append("")
    out.append("## 🤝 참여")
    out.append("")
    out.append(
        "게시판에 후기를 남기거나 각 리포에 이슈로 참여할 수 있습니다. "
        "감상 후기·개선 요청은 [게시판 Discussions](https://github.com/%s/agent_builder_public/discussions/27)에도 환영합니다."
        % org
    )
    out.append("")
    out.append("---")
    out.append(
        "<sub>🤖 이 대문은 [`scripts/update_profile.py`](%s/scripts/update_profile.py)가 "
        "매일 09:17 KST에 [`layers.yml`](%s/layers.yml)과 공개 저장소 활동성으로 다시 그립니다. "
        "사람이 손으로 고친 내용은 다음 갱신에 덮어써집니다. "
        "새 저장소는 Topic `layer-N-…`만 달면 자동으로 제자리에 들어갑니다.</sub>"
        % (repo_blob, repo_blob)
    )
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------


def collect(
    org: str,
    config: Dict[str, Any],
    client: Any,
    now: datetime,
    max_commit_pages: int,
) -> List[Dict[str, Any]]:
    repos = list_public_repos(client, org)
    records: List[Dict[str, Any]] = []
    failures: List[str] = []
    for repo in sorted(repos, key=lambda r: r["name"].lower()):
        try:
            records.append(build_repo_record(client, repo, config, now, max_commit_pages))
        except HttpFailure as exc:
            failures.append("%s (%s)" % (repo["name"], exc.status))
            records.append(
                {
                    "name": repo["name"],
                    "url": repo.get("html_url"),
                    "note": config["notes"].get(repo["name"]) or (repo.get("description") or ""),
                    "description": repo.get("description") or "",
                    "archived": bool(repo.get("archived")),
                    "private": bool(repo.get("private")),
                    "topics": list(repo.get("topics") or []),
                    "pushed_at": parse_iso(repo.get("pushed_at")),
                    "work": None,
                    "auto": None,
                    "basis": parse_iso(repo.get("pushed_at")),
                    "state": state_of(parse_iso(repo.get("pushed_at")), now),
                    "ci": {"icon": "—", "at": None, "name": None},
                    "layer": resolve_layer(repo, config)[0],
                    "layer_source": None,
                }
            )
    if failures:
        print("경고: 일부 저장소를 조회하지 못했습니다: %s" % ", ".join(failures), file=sys.stderr)
    return records


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Daegu-Agent-Crew 4계층 대문 생성기")
    parser.add_argument("--org", default=os.environ.get("ORG", DEFAULT_ORG))
    parser.add_argument("--layers", default=str(REPO_ROOT / "layers.yml"))
    parser.add_argument("--out", default=str(REPO_ROOT / "profile" / "README.md"))
    parser.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 표준출력으로만 보여줍니다")
    parser.add_argument("--now", default=None, help="테스트용 고정 시각 (ISO8601)")
    parser.add_argument("--max-commit-pages", type=int, default=4)
    parser.add_argument("--api-url", default=os.environ.get("GITHUB_API_URL", DEFAULT_API))
    parser.add_argument(
        "--transport",
        choices=("auto", "http", "gh"),
        default="auto",
        help="auto: 토큰이 진짜 토큰이면 http, 아니면 gh CLI. 로컬 검증은 gh를 권장",
    )
    args = parser.parse_args(argv)

    config = load_layers_config(Path(args.layers))
    now = parse_iso(args.now) if args.now else datetime.now(timezone.utc)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    client = make_client(args.transport, token, args.api_url)

    records = collect(args.org, config, client, now, args.max_commit_pages)
    text = render_readme(
        {"org": args.org, "layers": config, "repos": records, "generated_at": now}
    )

    if args.dry_run:
        sys.stdout.write(text)
        return 0

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    previous = out_path.read_text(encoding="utf-8") if out_path.exists() else None
    out_path.write_text(text, encoding="utf-8")
    status = "갱신" if previous != text else "변경 없음"
    print("%s: %s (%d개 공개 저장소)" % (out_path, status, len(records)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
