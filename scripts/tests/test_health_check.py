#!/usr/bin/env python3
"""scripts/health_check.py 단위 테스트 (네트워크 없음).

    python3 -m unittest discover -s scripts/tests -v
"""

import io
import json
import os
import sys
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import health_check as h  # noqa: E402
import update_profile as u  # noqa: E402

NOW = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)  # 수요일 23:00 KST

LAYERS_YML = Path(__file__).resolve().parents[2] / "layers.yml"


class FakeClient:
    """경로별 응답을 그대로 돌려주는 가짜 전송기."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def get(self, path, params=None):
        key = path
        self.calls.append((path, dict(params or {})))
        value = self.responses.get(key)
        if isinstance(value, Exception):
            raise value
        if callable(value):
            return value(params), {}
        return value, {}


def run(status="completed", conclusion="success", when=None, url="https://example/run", name="ci"):
    return {
        "status": status,
        "conclusion": conclusion,
        "created_at": (when or NOW).isoformat().replace("+00:00", "Z"),
        "updated_at": (when or NOW).isoformat().replace("+00:00", "Z"),
        "html_url": url,
        "name": name,
    }


def repo(name, archived=False, default_branch="main", topics=None, description=""):
    return {
        "name": name,
        "full_name": "Daegu-Agent-Crew/%s" % name,
        "html_url": "https://github.com/Daegu-Agent-Crew/%s" % name,
        "archived": archived,
        "private": False,
        "default_branch": default_branch,
        "topics": topics or [],
        "description": description,
    }


def config():
    return u.load_layers_config(LAYERS_YML)


class ConsecutiveFailuresTest(unittest.TestCase):
    def test_two_or_more_failures_are_counted(self):
        runs = [run(conclusion="failure"), run(conclusion="timed_out"), run(conclusion="success")]
        count, head = h.consecutive_failures(runs)
        self.assertEqual(count, 2)
        self.assertEqual(head["html_url"], "https://example/run")

    def test_success_at_head_stops_the_chain(self):
        runs = [run(conclusion="success"), run(conclusion="failure")]
        self.assertEqual(h.consecutive_failures(runs), (0, None))

    def test_in_progress_run_is_skipped_not_counted(self):
        runs = [run(status="in_progress", conclusion=None), run(conclusion="failure"), run(conclusion="failure")]
        count, _ = h.consecutive_failures(runs)
        self.assertEqual(count, 2)

    def test_cancelled_run_breaks_the_chain(self):
        runs = [run(conclusion="cancelled"), run(conclusion="failure"), run(conclusion="failure")]
        self.assertEqual(h.consecutive_failures(runs)[0], 0)

    def test_empty_list(self):
        self.assertEqual(h.consecutive_failures([]), (0, None))


class DailyTest(unittest.TestCase):
    def client(self, commit_iso=None, run_iso=None, commit_error=None):
        responses = {
            "/repos/Daegu-Agent-Crew/sf-daily/commits": (
                commit_error
                if commit_error
                else [{"commit": {"committer": {"date": commit_iso}}}]
            ),
            "/repos/Daegu-Agent-Crew/sf-daily/actions/runs": (
                [] if run_iso is None else {"workflow_runs": [{"created_at": run_iso}]}
            ),
        }
        return FakeClient(responses)

    def test_fresh_commit_is_not_stale(self):
        when = (NOW - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
        rows = h.check_daily(self.client(commit_iso=when), "Daegu-Agent-Crew", ["sf-daily"], NOW)
        self.assertFalse(rows[0]["stale"])
        self.assertIsNone(rows[0]["error"])

    def test_commit_over_48_hours_is_stale(self):
        when = (NOW - timedelta(hours=49)).isoformat().replace("+00:00", "Z")
        rows = h.check_daily(self.client(commit_iso=when), "Daegu-Agent-Crew", ["sf-daily"], NOW)
        self.assertTrue(rows[0]["stale"])

    def test_recent_run_counts_as_activity_even_if_commit_is_old(self):
        commit = (NOW - timedelta(hours=80)).isoformat().replace("+00:00", "Z")
        recent = (NOW - timedelta(hours=5)).isoformat().replace("+00:00", "Z")
        rows = h.check_daily(
            self.client(commit_iso=commit, run_iso=recent), "Daegu-Agent-Crew", ["sf-daily"], NOW
        )
        self.assertFalse(rows[0]["stale"])
        self.assertEqual(rows[0]["last"], NOW - timedelta(hours=5))

    def test_no_record_at_all_is_stale(self):
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/sf-daily/commits": [],
                "/repos/Daegu-Agent-Crew/sf-daily/actions/runs": {"workflow_runs": []},
            }
        )
        rows = h.check_daily(client, "Daegu-Agent-Crew", ["sf-daily"], NOW)
        self.assertTrue(rows[0]["stale"])

    def test_api_error_is_reported_as_warning_not_stale(self):
        client = self.client(commit_error=u.HttpFailure(403, "x", "forbidden"))
        rows = h.check_daily(client, "Daegu-Agent-Crew", ["sf-daily"], NOW)
        self.assertFalse(rows[0]["stale"])
        self.assertEqual(rows[0]["error"], "HTTP 403")


class DailyTargetsTest(unittest.TestCase):
    def test_sf_daily_is_excluded_from_default_daily_targets(self):
        # 2026-12-27 사용자 요청: 직접 중지한 sf-daily는 48시간+ 중단 경고에서 뺀다
        self.assertNotIn("sf-daily", h.DEFAULT_DAILY_REPOS)
        self.assertIn("ai-agent-news", h.DEFAULT_DAILY_REPOS)
        self.assertIn("agent_builder_public", h.DEFAULT_DAILY_REPOS)

    def test_default_run_does_not_query_or_report_sf_daily(self):
        recent = (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/ai-agent-news/commits": [
                    {"commit": {"committer": {"date": recent}}}
                ],
                "/repos/Daegu-Agent-Crew/ai-agent-news/actions/runs": {"workflow_runs": []},
                "/repos/Daegu-Agent-Crew/agent_builder_public/commits": [
                    {"commit": {"committer": {"date": recent}}}
                ],
                "/repos/Daegu-Agent-Crew/agent_builder_public/actions/runs": {"workflow_runs": []},
            }
        )
        out = io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != "DAILY_REPOS"}
        env["DISCORD_WEBHOOK_URL"] = ""
        with mock.patch("health_check.make_client", return_value=client), mock.patch(
            "health_check.list_public_repos", return_value=[]
        ), mock.patch.dict(os.environ, env, clear=True), mock.patch("sys.stdout", out):
            code = h.main(["--dry-run", "--now", NOW.isoformat()])
        self.assertEqual(code, 0)
        paths = [path for path, _ in client.calls]
        self.assertNotIn("/repos/Daegu-Agent-Crew/sf-daily/commits", paths)
        self.assertNotIn("/repos/Daegu-Agent-Crew/sf-daily/actions/runs", paths)
        self.assertIn("/repos/Daegu-Agent-Crew/ai-agent-news/commits", paths)
        self.assertIn("/repos/Daegu-Agent-Crew/agent_builder_public/commits", paths)
        self.assertNotIn("sf-daily", out.getvalue())
        self.assertIn("이상 없음", out.getvalue())


class CiCheckTest(unittest.TestCase):
    def test_two_consecutive_failures_are_flagged(self):
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/game-studio-infra/actions/runs": {
                    "workflow_runs": [
                        run(conclusion="failure"),
                        run(conclusion="failure"),
                        run(conclusion="success"),
                    ]
                }
            }
        )
        problems, warnings = h.check_ci(
            client, config(), [repo("game-studio-infra")]
        )
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0]["name"], "game-studio-infra")
        self.assertEqual(problems[0]["count"], 2)
        self.assertEqual(warnings, [])

    def test_single_failure_is_not_flagged(self):
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/trading-harness/actions/runs": {
                    "workflow_runs": [run(conclusion="failure"), run(conclusion="success")]
                }
            }
        )
        problems, _ = h.check_ci(client, config(), [repo("trading-harness")])
        self.assertEqual(problems, [])

    def test_archived_repo_is_skipped(self):
        client = FakeClient({})
        problems, warnings = h.check_ci(
            client, config(), [repo("ai-nft-agent", archived=True)]
        )
        self.assertEqual((problems, warnings), ([], []))
        self.assertEqual(client.calls, [])

    def test_unclassified_repo_is_skipped_here(self):
        client = FakeClient({})
        problems, warnings = h.check_ci(client, config(), [repo("no-such-repo")])
        self.assertEqual((problems, warnings), ([], []))
        self.assertEqual(client.calls, [])

    def test_http_failure_becomes_a_warning(self):
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/trading-harness/actions/runs": u.HttpFailure(
                    403, "x", "forbidden"
                )
            }
        )
        problems, warnings = h.check_ci(client, config(), [repo("trading-harness")])
        self.assertEqual(problems, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("trading-harness", warnings[0])


class UnclassifiedTest(unittest.TestCase):
    def test_repo_without_layer_or_topic_is_listed(self):
        found = h.check_unclassified([repo("brand-new", description="새 레포")], config())
        self.assertEqual([r["name"] for r in found], ["brand-new"])
        self.assertFalse(found[0]["archived"])

    def test_topic_assigns_a_layer(self):
        found = h.check_unclassified([repo("t", topics=["layer-3-runtime"])], config())
        self.assertEqual(found, [])

    def test_archived_flag_is_kept(self):
        found = h.check_unclassified([repo("old", archived=True)], config())
        self.assertTrue(found[0]["archived"])


class ReportTest(unittest.TestCase):
    def base(self, daily=None, ci=None, unclassified=None, warnings=None, weekly=False):
        return h.render_report(
            "Daegu-Agent-Crew",
            NOW,
            daily or [],
            ci or [],
            unclassified or [],
            warnings or [],
            weekly,
            total_public=20,
            ci_checked=12,
        )

    def test_healthy_report_says_no_anomaly_and_hides_org_scale(self):
        daily = [
            {
                "name": "sf-daily",
                "url": "https://github.com/Daegu-Agent-Crew/sf-daily",
                "commit_at": NOW - timedelta(hours=2),
                "run_at": None,
                "last": NOW - timedelta(hours=2),
                "error": None,
                "stale": False,
            }
        ]
        text = self.base(daily=daily)
        self.assertIn("이상 없음", text)
        self.assertIn("`sf-daily`", text)
        self.assertNotIn("조직 현황", text)

    def test_anomalies_are_counted_in_the_title(self):
        daily = [
            {
                "name": "sf-daily",
                "url": "u",
                "commit_at": None,
                "run_at": None,
                "last": NOW - timedelta(days=3),
                "error": None,
                "stale": True,
            }
        ]
        ci = [
            {
                "name": "game-studio-infra",
                "url": "https://example/run",
                "branch": "main",
                "count": 3,
                "title": "CI",
                "at": NOW,
                "layer": "layer-3",
            }
        ]
        unclassified = [
            {"name": "brand-new", "url": "u2", "archived": False, "description": "새 레포"}
        ]
        text = self.base(daily=daily, ci=ci, unclassified=unclassified)
        self.assertIn("이상 3건", text)
        self.assertIn("48시간+ 중단", text)
        self.assertIn("3회 연속 실패", text)
        self.assertIn("brand-new", text)

    def test_archived_unclassified_only_is_not_an_anomaly(self):
        unclassified = [{"name": "old", "url": "u", "archived": True, "description": ""}]
        text = self.base(unclassified=unclassified)
        self.assertIn("이상 없음", text)
        self.assertIn("아카이브된 레포만", text)

    def test_weekly_report_shows_org_scale(self):
        text = self.base(weekly=True)
        self.assertIn("주간 건강 요약", text)
        self.assertIn("조직 현황", text)
        self.assertIn("공개 저장소 20개", text)

    def test_korean_weekday_label(self):
        text = self.base()
        self.assertIn("(수)", text)


class DiscordTest(unittest.TestCase):
    def test_short_text_is_one_chunk(self):
        self.assertEqual(h.split_for_discord("hello"), ["hello"])

    def test_long_text_is_split_under_the_limit(self):
        text = "\n".join("줄 %03d %s" % (i, "x" * 80) for i in range(60))
        chunks = h.split_for_discord(text, limit=500)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 500)
        joined = "\n".join(chunks)
        self.assertEqual(joined.count("\n"), text.count("\n"))

    def test_single_line_over_limit_is_hard_split(self):
        chunks = h.split_for_discord("y" * 120, limit=50)
        self.assertEqual([len(c) for c in chunks], [50, 50, 20])

    def test_post_sends_json_payload(self):
        sent = []

        class Response:
            def read(self):
                return b""

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=0):
            sent.append((request.get_full_url(), json.loads(request.data.decode("utf-8"))))
            return Response()

        with mock.patch("health_check.urllib.request.urlopen", fake_urlopen):
            count = h.post_discord("https://discord.example/hook", "본문")

        self.assertEqual(count, 1)
        self.assertEqual(sent[0][0], "https://discord.example/hook")
        self.assertEqual(sent[0][1]["content"], "본문")
        self.assertEqual(sent[0][1]["allowed_mentions"], {"parse": []})

    def test_post_raises_on_http_error(self):
        def fake_urlopen(request, timeout=0):
            raise urllib.error.HTTPError("u", 404, "not found", {}, io.BytesIO(b"unknown webhook"))

        with mock.patch("health_check.urllib.request.urlopen", fake_urlopen):
            with self.assertRaises(RuntimeError):
                h.post_discord("https://discord.example/hook", "본문")


class MainTest(unittest.TestCase):
    def fake_env(self, responses, now=NOW):
        client = FakeClient(responses)
        public = [repo("sf-daily"), repo("game-studio-infra"), repo("brand-new")]
        return client, public

    def test_dry_run_prints_report_and_exits_zero(self):
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/sf-daily/commits": [
                    {"commit": {"committer": {"date": (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z")}}}
                ],
                "/repos/Daegu-Agent-Crew/sf-daily/actions/runs": {"workflow_runs": []},
                "/repos/Daegu-Agent-Crew/game-studio-infra/actions/runs": {
                    "workflow_runs": [run(conclusion="success")]
                },
            }
        )
        public = [repo("sf-daily"), repo("game-studio-infra"), repo("brand-new")]
        out = io.StringIO()
        with mock.patch("health_check.make_client", return_value=client), mock.patch(
            "health_check.list_public_repos", return_value=public
        ), mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": ""}), mock.patch(
            "sys.stdout", out
        ):
            code = h.main(["--dry-run", "--daily", "sf-daily", "--now", NOW.isoformat()])
        self.assertEqual(code, 0)
        self.assertIn("건강 점검", out.getvalue())
        self.assertIn("brand-new", out.getvalue())

    def test_quiet_day_sends_nothing(self):
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/sf-daily/commits": [
                    {"commit": {"committer": {"date": (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z")}}}
                ],
                "/repos/Daegu-Agent-Crew/sf-daily/actions/runs": {"workflow_runs": []},
                "/repos/Daegu-Agent-Crew/game-studio-infra/actions/runs": {
                    "workflow_runs": [run(conclusion="success")]
                },
            }
        )
        public = [repo("sf-daily"), repo("game-studio-infra")]
        with mock.patch("health_check.make_client", return_value=client), mock.patch(
            "health_check.list_public_repos", return_value=public
        ), mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": "https://discord.example/hook"}), mock.patch(
            "health_check.post_discord"
        ) as poster, mock.patch("sys.stdout", io.StringIO()):
            code = h.main(["--daily", "sf-daily", "--now", NOW.isoformat()])
        self.assertEqual(code, 0)
        poster.assert_not_called()

    def test_monday_sends_weekly_even_when_healthy(self):
        monday = datetime(2026, 12, 14, 1, 0, tzinfo=timezone.utc)  # 월 10:00 KST
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/sf-daily/commits": [
                    {"commit": {"committer": {"date": (monday - timedelta(hours=1)).isoformat().replace("+00:00", "Z")}}}
                ],
                "/repos/Daegu-Agent-Crew/sf-daily/actions/runs": {"workflow_runs": []},
                "/repos/Daegu-Agent-Crew/game-studio-infra/actions/runs": {
                    "workflow_runs": [run(conclusion="success")]
                },
            }
        )
        public = [repo("sf-daily"), repo("game-studio-infra")]
        with mock.patch("health_check.make_client", return_value=client), mock.patch(
            "health_check.list_public_repos", return_value=public
        ), mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": "https://discord.example/hook"}), mock.patch(
            "health_check.post_discord", return_value=1
        ) as poster, mock.patch("sys.stdout", io.StringIO()):
            code = h.main(["--daily", "sf-daily", "--now", monday.isoformat()])
        self.assertEqual(code, 0)
        poster.assert_called_once()
        self.assertIn("주간 건강 요약", poster.call_args[0][1])

    def test_webhook_failure_returns_two(self):
        client = FakeClient(
            {
                "/repos/Daegu-Agent-Crew/game-studio-infra/actions/runs": {
                    "workflow_runs": [run(conclusion="failure"), run(conclusion="failure")]
                }
            }
        )
        public = [repo("game-studio-infra")]
        with mock.patch("health_check.make_client", return_value=client), mock.patch(
            "health_check.list_public_repos", return_value=public
        ), mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": "https://discord.example/hook"}), mock.patch(
            "health_check.post_discord", side_effect=RuntimeError("boom")
        ):
            code = h.main(["--daily", "sf-daily", "--now", NOW.isoformat()])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
