#!/usr/bin/env python3
"""Daegu-Agent-Crew 조직 건강 점검 스크립트.

    python3 scripts/health_check.py                    # 웹훅이 있으면 이상 시 Discord 전송
    python3 scripts/health_check.py --dry-run          # 웹훅 없이 표준출력으로만
    python3 scripts/health_check.py --now 2026-12-14T00:00:00+00:00

점검 항목 (3가지)
  1. 데일리 레포(`ai-agent-news`, `agent_builder_public`)의 마지막 활동이
     48시간을 넘겼는지. 활동 = 마지막 커밋과 마지막 Actions 실행 중 더 최근 것.
     (`sf-daily`는 2026-12-27 사용자 요청으로 제외 — 직접 중지한 파이프라인)
  2. `layers.yml`에 등록된 활성(비아카이브) 레포의 default 브랜치 CI가 최근 2회 이상
     연속 실패(failure·timed_out)인지.
  3. `layers.yml` 어디에도 분류되지 않은 공개 레포가 있는지.

알림 정책
  - 이상이 있을 때만 Discord 웹훅으로 보낸다. 없으면 조용히 끝난다(매일 도는 점검이
    매일 소음을 만들지 않도록).
  - 월요일(KST)에는 이상이 없어도 주간 건강 요약을 보낸다.
  - `DISCORD_WEBHOOK_URL`이 비어 있으면 표준출력으로만 리포트하고 정상 종료(0)한다.

의도적으로 넣지 않은 것
  - 21일 이상 무활동 레포의 아카이브 알림
  - WIP 개수 초과 시 신규 생성 보류
  아카이브 강제와 생성 제한 대신, 활동성 기반 자동 정렬(대문)과 이상 감지만 한다.

외부 패키지 없음: Python 3.9+ 표준 라이브러리만 쓴다. 분류표 해석과 GitHub 호출은
`scripts/update_profile.py`의 검증된 구현을 그대로 가져다 쓴다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # 스크립트로 직접 실행할 때도 update_profile을 찾는다
    sys.path.insert(0, str(HERE))

from update_profile import (  # noqa: E402
    DEFAULT_API,
    KST,
    HttpFailure,
    api_get,
    list_public_repos,
    load_layers_config,
    make_client,
    parse_iso,
    resolve_layer,
)

REPO_ROOT = HERE.parent

# 기본 데일리 점검 대상.
# `sf-daily`는 2026-12-27 사용자 요청("sf 데일리 내가 중지 시켰어")으로 제외한다.
# 의도적으로 멈춘 파이프라인이라 48시간+ 중단 경고를 띄우지 않는다.
# 다시 가동하면 여기에 `sf-daily`를 되돌리거나 워크플로 env `DAILY_REPOS`로 덮어쓴다.
DEFAULT_DAILY_REPOS = ("ai-agent-news", "agent_builder_public")
DAILY_STALE_HOURS = 48
CI_FAILURE_CONCLUSIONS = ("failure", "timed_out")
CI_CONSECUTIVE_LIMIT = 2   # 이 횟수 이상 연속 실패면 알린다
CI_SAMPLE = 10             # 최근 몇 개 실행을 볼지
DISCORD_LIMIT = 1900       # Discord content 2000자 제한보다 여유 있게

WEEKDAY_KO = ("월", "화", "수", "목", "금", "토", "일")


# ---------------------------------------------------------------------------
# 조회
# ---------------------------------------------------------------------------


def latest_commit_time(gh: Any, full_name: str) -> Optional[datetime]:
    """default 브랜치의 가장 최근 커밋 시각(작성자 무관)."""
    try:
        commits = api_get(gh, "/repos/%s/commits" % full_name, {"per_page": 1})
    except HttpFailure as exc:
        if exc.status in (404, 409):  # 빈 저장소·접근 불가
            return None
        raise
    for commit in commits or []:
        inner = commit.get("commit") or {}
        when = parse_iso((inner.get("committer") or {}).get("date")) or parse_iso(
            (inner.get("author") or {}).get("date")
        )
        if when:
            return when
    return None


def latest_run_time(gh: Any, full_name: str) -> Optional[datetime]:
    """가장 최근 Actions 실행이 시작된 시각(성공·실패 무관)."""
    try:
        data = api_get(gh, "/repos/%s/actions/runs" % full_name, {"per_page": 1})
    except HttpFailure as exc:
        if exc.status == 404:
            return None
        raise
    runs = (data or {}).get("workflow_runs") or []
    if not runs:
        return None
    run = runs[0]
    return parse_iso(run.get("created_at")) or parse_iso(run.get("updated_at"))


def recent_runs(gh: Any, full_name: str, branch: str, per_page: int = CI_SAMPLE) -> List[Dict[str, Any]]:
    data = api_get(
        gh,
        "/repos/%s/actions/runs" % full_name,
        {"branch": branch, "per_page": per_page},
    )
    return list((data or {}).get("workflow_runs") or [])


def consecutive_failures(runs: Iterable[Dict[str, Any]]) -> Tuple[int, Optional[Dict[str, Any]]]:
    """최신 실행부터 세어, 연속 실패 횟수와 그 최신 실행을 돌려준다.

    최신 목록은 started_at 내림차순으로 온다. 아직 끝나지 않은 실행은 건너뛰고,
    실패가 아닌 완료 실행(성공·건너뜀·취소 등)을 만나면 끊는다.
    """
    count = 0
    head: Optional[Dict[str, Any]] = None
    for run in runs:
        if (run.get("status") or "").lower() != "completed":
            continue
        conclusion = (run.get("conclusion") or "").lower()
        if conclusion in CI_FAILURE_CONCLUSIONS:
            count += 1
            if head is None:
                head = run
            continue
        break
    return count, head


# ---------------------------------------------------------------------------
# 점검
# ---------------------------------------------------------------------------


def check_daily(
    gh: Any,
    org: str,
    names: Iterable[str],
    now: datetime,
    stale_hours: int = DAILY_STALE_HOURS,
) -> List[Dict[str, Any]]:
    """데일리 레포가 stale_hours 이상 멈췄는지."""
    stale_after = timedelta(hours=stale_hours)
    rows: List[Dict[str, Any]] = []
    for name in names:
        full_name = "%s/%s" % (org, name)
        row: Dict[str, Any] = {
            "name": name,
            "url": "https://github.com/%s" % full_name,
            "commit_at": None,
            "run_at": None,
            "last": None,
            "error": None,
            "stale": False,
        }
        try:
            row["commit_at"] = latest_commit_time(gh, full_name)
            row["run_at"] = latest_run_time(gh, full_name)
        except HttpFailure as exc:
            row["error"] = "HTTP %s" % exc.status
        candidates = [d for d in (row["commit_at"], row["run_at"]) if d]
        row["last"] = max(candidates) if candidates else None
        if row["error"] is None:
            row["stale"] = row["last"] is None or (now - row["last"]) > stale_after
        rows.append(row)
    return rows


def check_ci(
    gh: Any,
    config: Dict[str, Any],
    public_repos: Iterable[Dict[str, Any]],
    min_consecutive: int = CI_CONSECUTIVE_LIMIT,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """layers.yml 등록 활성 레포의 default 브랜치 CI 연속 실패."""
    problems: List[Dict[str, Any]] = []
    warnings: List[str] = []
    for repo in sorted(public_repos, key=lambda r: str(r.get("name", "")).lower()):
        name = repo.get("name") or ""
        if repo.get("archived"):
            continue
        layer_id, _ = resolve_layer(repo, config)
        if not layer_id:  # 미분류는 별도 점검에서 다룬다
            continue
        branch = repo.get("default_branch") or "main"
        full_name = repo.get("full_name") or name
        try:
            runs = recent_runs(gh, full_name, branch)
        except HttpFailure as exc:
            warnings.append("%s CI 조회 실패 (HTTP %s)" % (name, exc.status))
            continue
        count, head = consecutive_failures(runs)
        if count >= min_consecutive and head:
            problems.append(
                {
                    "name": name,
                    "url": head.get("html_url")
                    or "https://github.com/%s/actions" % full_name,
                    "branch": branch,
                    "count": count,
                    "title": head.get("name") or "",
                    "at": parse_iso(head.get("updated_at")) or parse_iso(head.get("created_at")),
                    "layer": layer_id,
                }
            )
    problems.sort(key=lambda p: (-p["count"], p["name"]))
    return problems, warnings


def check_unclassified(
    public_repos: Iterable[Dict[str, Any]], config: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """layers.yml·Topic 어디에도 안 걸린 공개 레포."""
    out: List[Dict[str, Any]] = []
    for repo in sorted(public_repos, key=lambda r: str(r.get("name", "")).lower()):
        layer_id, _ = resolve_layer(repo, config)
        if layer_id:
            continue
        name = repo.get("name") or ""
        out.append(
            {
                "name": name,
                "url": repo.get("html_url") or "https://github.com/%s" % name,
                "archived": bool(repo.get("archived")),
                "description": (repo.get("description") or "").strip(),
            }
        )
    return out


def count_checked_ci(public_repos: Iterable[Dict[str, Any]], config: Dict[str, Any]) -> int:
    return sum(
        1
        for repo in public_repos
        if not repo.get("archived") and resolve_layer(repo, config)[0]
    )


# ---------------------------------------------------------------------------
# 리포트
# ---------------------------------------------------------------------------


def _ago(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    if seconds < 0:
        seconds = 0
    if seconds < 3600:
        return "%d분" % (seconds // 60)
    if seconds < 86400:
        return "%d시간" % (seconds // 3600)
    days, rest = divmod(seconds, 86400)
    if rest >= 3600:
        return "%d일 %d시간" % (days, rest // 3600)
    return "%d일" % days


def _stamp(when: Optional[datetime], now: datetime) -> str:
    if not when:
        return "기록 없음"
    return "%s 전 (%s)" % (_ago(now - when), when.astimezone(KST).strftime("%m-%d %H:%M"))


def render_report(
    org: str,
    now: datetime,
    daily: List[Dict[str, Any]],
    ci_problems: List[Dict[str, Any]],
    unclassified: List[Dict[str, Any]],
    warnings: List[str],
    weekly: bool,
    stale_hours: int = DAILY_STALE_HOURS,
    total_public: Optional[int] = None,
    ci_checked: Optional[int] = None,
) -> str:
    """Discord(또는 표준출력)용 마크다운 리포트."""
    local = now.astimezone(KST)
    stale_daily = [r for r in daily if r["stale"]]
    live_unclassified = [r for r in unclassified if not r["archived"]]
    anomalies = len(stale_daily) + len(ci_problems) + len(live_unclassified)

    title = "주간 건강 요약" if weekly else "건강 점검"
    if anomalies:
        head = "**🏛️ 대구 에이전트 크루 %s · 이상 %d건**" % (title, anomalies)
    else:
        head = "**🏛️ 대구 에이전트 크루 %s · 이상 없음 ✅**" % title
    what = "주간 종합" if weekly else ("이상이 있을 때만 보내는 알림")
    lines = [
        head,
        "<sub>%s %s(%s) · %s</sub>" % (
            local.strftime("%Y-%m-%d %H:%M"),
            "KST",
            WEEKDAY_KO[local.weekday()],
            what,
        ),
        "",
    ]

    # 1) 데일리 파이프라인
    lines.append("**🩺 데일리 파이프라인**")
    for row in daily:
        if row["error"]:
            lines.append("- `%s` — 조회 실패 (%s)" % (row["name"], row["error"]))
            continue
        icon = "❌ %d시간+ 중단" % stale_hours if row["stale"] else "✅ 정상"
        detail = _stamp(row["last"], now)
        if row["last"] is None:
            detail = "커밋·실행 기록 없음"
        lines.append("- [`%s`](%s) — %s · 마지막 활동 %s" % (row["name"], row["url"], icon, detail))
    if not daily:
        lines.append("- (점검 대상 없음)")
    lines.append("")

    # 주간 요약에서만 조직 규모를 덧붙인다 (매일 알림에는 소음)
    if weekly:
        parts = []
        if total_public is not None:
            parts.append("공개 저장소 %d개" % total_public)
        if ci_checked is not None:
            parts.append("CI 점검 %d개" % ci_checked)
        parts.append("미분류 %d개" % len(live_unclassified))
        lines.append("**🗂️ 조직 현황** — " + " · ".join(parts))
        lines.append("")

    # 2) CI
    lines.append("**⚙️ main CI 연속 실패**")
    if ci_problems:
        for problem in ci_problems:
            lines.append(
                "- [`%s`](%s) — `%s` %d회 연속 실패 · [마지막 실행](%s)%s"
                % (
                    problem["name"],
                    "https://github.com/%s/%s" % (org, problem["name"]),
                    problem["branch"],
                    problem["count"],
                    problem["url"],
                    (" · " + problem["title"]) if problem["title"] else "",
                )
            )
    else:
        lines.append("- 없음 ✅")
    lines.append("")

    # 3) 미분류
    lines.append("**🧩 layers.yml 미분류 공개 레포**")
    if unclassified:
        for repo in unclassified:
            tail = " (아카이브)" if repo["archived"] else ""
            note = (" — " + repo["description"]) if repo["description"] else ""
            lines.append("- [`%s`](%s)%s%s" % (repo["name"], repo["url"], tail, note))
        if all(r["archived"] for r in unclassified):
            lines.append("> 아카이브된 레포만 남았습니다. 정리는 필요 없습니다.")
        else:
            lines.append("> Topic `layer-1-memory`~`layer-4-publishing` 중 하나를 달거나 `layers.yml`에 추가하세요.")
    else:
        lines.append("- 없음 ✅")
    lines.append("")

    if warnings:
        lines.append("**⚠️ 조회 경고**")
        for warning in warnings:
            lines.append("- " + warning)
        lines.append("")

    if not anomalies:
        lines.append("> 이상이 없으면 매일 알림을 보내지 않습니다. 월요일에만 이 요약이 옵니다.")
        lines.append("")

    lines.append(
        "<sub>점검: 데일리 %d시간 중단 · CI %d회 연속 실패 · layers.yml 미분류. "
        "[`scripts/health_check.py`](https://github.com/%s/.github/blob/main/scripts/health_check.py)</sub>"
        % (stale_hours, CI_CONSECUTIVE_LIMIT, org)
    )
    return "\n".join(line for line in lines if line is not None) + "\n"


def split_for_discord(text: str, limit: int = DISCORD_LIMIT) -> List[str]:
    """Discord content 한도에 맞춰 줄 단위로 자른다."""
    chunks: List[str] = []
    current = ""
    for line in text.splitlines():
        candidate = line if not current else current + "\n" + line
        if len(candidate) > limit and current:
            chunks.append(current)
            current = line
        else:
            current = candidate
        while len(current) > limit:  # 한 줄이 한도를 넘는 경우
            chunks.append(current[:limit])
            current = current[limit:]
    if current.strip():
        chunks.append(current)
    return chunks or [text[:limit]]


def post_discord(webhook_url: str, text: str, timeout: int = 20) -> int:
    """웹훅으로 리포트를 보낸다. 보낸 메시지 수를 돌려준다."""
    sent = 0
    for chunk in split_for_discord(text):
        payload = json.dumps(
            {"content": chunk, "allowed_mentions": {"parse": []}}
        ).encode("utf-8")
        request = urllib.request.Request(
            webhook_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "daegu-agent-crew-health-check",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                response.read()
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")[:200]
            except Exception:  # pragma: no cover - 방어적
                pass
            raise RuntimeError("Discord 웹훅 실패: HTTP %s %s" % (exc.code, body)) from exc
        sent += 1
    return sent


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Daegu-Agent-Crew 조직 건강 점검")
    parser.add_argument("--org", default=os.environ.get("ORG", "Daegu-Agent-Crew"))
    parser.add_argument("--layers", default=str(REPO_ROOT / "layers.yml"))
    parser.add_argument(
        "--daily",
        default=os.environ.get("DAILY_REPOS", ",".join(DEFAULT_DAILY_REPOS)),
        help="쉼표로 구분한 데일리 레포 이름",
    )
    parser.add_argument("--stale-hours", type=int, default=DAILY_STALE_HOURS)
    parser.add_argument("--now", default=None, help="테스트용 고정 시각 (ISO8601)")
    parser.add_argument("--dry-run", action="store_true", help="웹훅을 쓰지 않고 표준출력으로만")
    parser.add_argument("--api-url", default=os.environ.get("GITHUB_API_URL", DEFAULT_API))
    parser.add_argument(
        "--transport",
        choices=("auto", "http", "gh"),
        default="auto",
        help="auto: 진짜 토큰이면 http, 아니면 gh CLI",
    )
    args = parser.parse_args(argv)

    config = load_layers_config(Path(args.layers))
    now = parse_iso(args.now) if args.now else datetime.now(timezone.utc)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    client = make_client(args.transport, token, args.api_url)

    daily_names = [name.strip() for name in args.daily.split(",") if name.strip()]
    try:
        public_repos = list_public_repos(client, args.org)
    except HttpFailure as exc:
        print("치명: 공개 저장소 목록을 가져오지 못했습니다 (HTTP %s)" % exc.status, file=sys.stderr)
        return 1

    daily = check_daily(client, args.org, daily_names, now, args.stale_hours)
    ci_problems, warnings = check_ci(client, config, public_repos)
    unclassified = check_unclassified(public_repos, config)

    stale_daily = [row for row in daily if row["stale"]]
    live_unclassified = [repo for repo in unclassified if not repo["archived"]]
    anomalies = len(stale_daily) + len(ci_problems) + len(live_unclassified)
    weekly = now.astimezone(KST).weekday() == 0

    report = render_report(
        args.org,
        now,
        daily,
        ci_problems,
        unclassified,
        warnings,
        weekly,
        args.stale_hours,
        total_public=len(public_repos),
        ci_checked=count_checked_ci(public_repos, config),
    )

    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if args.dry_run or not webhook:
        sys.stdout.write(report)
        if not webhook and not args.dry_run:
            print(
                "\n(DISCORD_WEBHOOK_URL 미설정 — 웹훅 대신 표준출력으로만 보고했습니다)",
                file=sys.stderr,
            )
        return 0

    if not anomalies and not weekly:
        print(
            "이상 없음 (공개 저장소 %d개 · 데일리 %d개 · CI 점검 %d개) — Discord 알림을 보내지 않았습니다."
            % (len(public_repos), len(daily_names), count_checked_ci(public_repos, config))
        )
        return 0

    try:
        sent = post_discord(webhook, report)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(
        "Discord 전송 완료 — %d개 메시지 · 이상 %d건%s"
        % (sent, anomalies, " · 월요일 주간 요약" if weekly else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
