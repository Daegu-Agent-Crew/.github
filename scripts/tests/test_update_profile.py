#!/usr/bin/env python3
"""scripts/update_profile.py 단위 테스트 (네트워크 없음).

    python3 -m unittest discover -s scripts/tests -v
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import io
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import update_profile as u  # noqa: E402

NOW = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[2]


def fake_record(name, days_ago, state=None, archived=False, layer="layer-1", note="설명"):
    basis = NOW - timedelta(days=days_ago) if days_ago is not None else None
    return {
        "name": name,
        "url": "https://github.com/Daegu-Agent-Crew/%s" % name,
        "description": note,
        "note": note,
        "archived": archived,
        "private": False,
        "topics": [],
        "pushed_at": basis,
        "work": basis,
        "auto": None,
        "basis": basis,
        "state": state or u.state_of(basis, NOW),
        "ci": {"icon": "✅", "at": basis, "name": "ci"},
        "layer": layer,
        "layer_source": "layers.yml",
    }


class MiniYamlTest(unittest.TestCase):
    def test_scalars_lists_and_nested_maps(self):
        text = """
        version: 1
        topics:
          layer-1-memory: layer-1   # 주석
        authors:
          - "github-actions[bot]"
          - plain
        layers:
          - id: layer-1
            title: "기억 · 규칙"
            repos:
              - team-memory-kit
              - ".github"
          - id: layer-2
            title: 스킬
            repos: []
        """
        data = u.parse_mini_yaml(text)
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["topics"], {"layer-1-memory": "layer-1"})
        self.assertEqual(data["authors"], ["github-actions[bot]", "plain"])
        self.assertEqual([layer["id"] for layer in data["layers"]], ["layer-1", "layer-2"])
        self.assertEqual(data["layers"][0]["title"], "기억 · 규칙")
        self.assertEqual(data["layers"][0]["repos"], ["team-memory-kit", ".github"])
        self.assertEqual(data["layers"][1]["repos"], [])

    def test_comment_inside_quotes_is_kept(self):
        data = u.parse_mini_yaml('title: "a # b"\n')
        self.assertEqual(data["title"], "a # b")

    def test_tab_indent_is_rejected(self):
        with self.assertRaises(u.MiniYamlError):
            u.parse_mini_yaml("a:\n\tb: 1\n")

    def test_unclosed_quote_is_rejected(self):
        with self.assertRaises(u.MiniYamlError):
            u.parse_mini_yaml('a: "열린 따옴표\n')


class LayersConfigTest(unittest.TestCase):
    def setUp(self):
        self.config = u.load_layers_config(ROOT / "layers.yml")

    def test_all_layers_have_required_fields(self):
        ids = [layer["id"] for layer in self.config["layers"]]
        self.assertEqual(ids, ["layer-1", "layer-2", "layer-3", "layer-4"])
        for layer in self.config["layers"]:
            self.assertTrue(layer["title"])
            self.assertTrue(layer["emoji"])

    def test_topic_names_are_the_documented_ones(self):
        self.assertEqual(
            self.config["topics"],
            {
                "layer-1-memory": "layer-1",
                "layer-2-skill": "layer-2",
                "layer-3-runtime": "layer-3",
                "layer-4-publishing": "layer-4",
            },
        )

    def test_every_repo_appears_once(self):
        names = [name for layer in self.config["layers"] for name in layer["repos"]]
        self.assertEqual(len(names), len(set(names)))

    def test_known_repos_are_in_expected_layers(self):
        where = {
            name: layer["id"]
            for layer in self.config["layers"]
            for name in layer["repos"]
        }
        self.assertEqual(where["team-memory-kit"], "layer-1")
        self.assertEqual(where["game-style-skill-forge"], "layer-2")
        self.assertEqual(where["game-studio-infra"], "layer-3")
        self.assertEqual(where["trading-harness"], "layer-3")
        for name in ("comic-studio", "agent-lab", "agent-weekly-card", "thread-collector"):
            self.assertEqual(where[name], "layer-4")

    def test_duplicate_repo_is_rejected(self):
        text = (
            "version: 1\n"
            "layers:\n"
            "  - id: a\n"
            "    emoji: '1'\n"
            "    title: A\n"
            "    repos:\n"
            "      - x\n"
            "  - id: b\n"
            "    emoji: '2'\n"
            "    title: B\n"
            "    repos:\n"
            "      - x\n"
        )
        with self.assertRaises(u.MiniYamlError):
            u.load_config_from_text(text)


class ResolveLayerTest(unittest.TestCase):
    def setUp(self):
        self.config = u.load_layers_config(ROOT / "layers.yml")

    def test_topic_beats_explicit_map(self):
        repo = {"name": "team-memory-kit", "topics": ["layer-3-runtime"]}
        layer_id, source = u.resolve_layer(repo, self.config)
        self.assertEqual(layer_id, "layer-3")
        self.assertEqual(source, "topic:layer-3-runtime")

    def test_explicit_map_is_used_without_topic(self):
        repo = {"name": "game-studio-infra", "topics": []}
        self.assertEqual(u.resolve_layer(repo, self.config), ("layer-3", "layers.yml"))

    def test_unknown_repo_is_unclassified(self):
        repo = {"name": "brand-new-repo", "topics": ["misc"]}
        self.assertEqual(u.resolve_layer(repo, self.config), (None, None))


class StateTest(unittest.TestCase):
    def test_boundaries(self):
        def state(days):
            return u.state_of(NOW - timedelta(days=days), NOW)

        self.assertEqual(state(0), "green")
        self.assertEqual(state(14), "green")
        self.assertEqual(state(15), "yellow")
        self.assertEqual(state(60), "yellow")
        self.assertEqual(state(61), "white")
        self.assertEqual(u.state_of(None, NOW), "white")


class CommitClassifyTest(unittest.TestCase):
    def commit(self, when, login=None, name="someone", email="a@b.c"):
        return {
            "author": {"login": login} if login else None,
            "commit": {
                "author": {"name": name, "email": email},
                "committer": {"date": when.strftime("%Y-%m-%dT%H:%M:%SZ")},
            },
        }

    def test_bot_account_is_auto(self):
        c = self.commit(NOW, login="github-actions[bot]", name="github-actions[bot]")
        self.assertEqual(u.classify_commit(c, ["github-actions[bot]"], []), "auto")

    def test_bot_name_without_login_is_auto(self):
        c = self.commit(NOW, name="polymarket-lab-bot", email="actions@users.noreply.github.com")
        self.assertEqual(u.classify_commit(c, ["polymarket-lab-bot"], []), "auto")

    def test_commit_inside_schedule_window_is_auto(self):
        window = (NOW - timedelta(minutes=20), NOW + timedelta(minutes=5))
        c = self.commit(NOW, login="someagent")
        self.assertEqual(u.classify_commit(c, [], [window]), "auto")

    def test_commit_outside_windows_is_work(self):
        window = (NOW - timedelta(hours=5), NOW - timedelta(hours=4))
        c = self.commit(NOW, login="sfex11")
        self.assertEqual(u.classify_commit(c, [], [window]), "work")


class RenderTest(unittest.TestCase):
    def build(self, records):
        config = u.load_layers_config(ROOT / "layers.yml")
        return u.render_readme(
            {"org": "Daegu-Agent-Crew", "layers": config, "repos": records, "generated_at": NOW}
        )

    def test_every_public_repo_is_rendered_once(self):
        records = [
            fake_record("team-memory-kit", 1, layer="layer-1"),
            fake_record("game-style-skill-forge", 2, layer="layer-2"),
            fake_record("sf-daily", 3, layer="layer-4"),
            fake_record("mystery-repo", 5, layer=None),
        ]
        text = self.build(records)
        for record in records:
            self.assertEqual(text.count("[%s](" % record["name"]), 1, record["name"])
        self.assertIn("미분류", text)

    def test_dormant_repos_go_into_details_block(self):
        records = [
            fake_record("old-repo", 120, layer="layer-1"),
            fake_record("fresh-repo", 2, layer="layer-1"),
        ]
        text = self.build(records)
        details = text.split("<details>")[1].split("</details>")[0]
        self.assertIn("[old-repo]", details)
        self.assertNotIn("[fresh-repo]", details)
        self.assertIn("⚪ 60일+ · 1개", details)

    def test_sorting_is_by_activity_descending(self):
        records = [
            fake_record("mid", 30, layer="layer-1"),
            fake_record("fresh", 1, layer="layer-1"),
            fake_record("old", 90, layer="layer-1"),
        ]
        text = self.build(records)
        self.assertLess(text.index("[fresh]"), text.index("[mid]"))
        self.assertLess(text.index("[mid]"), text.index("[old]"))

    def test_archived_repo_gets_badge_and_stays(self):
        records = [fake_record("cle33", 400, layer="layer-4", archived=True)]
        text = self.build(records)
        self.assertIn("🗄️", text)
        self.assertIn("[cle33]", text)

    def test_render_is_idempotent(self):
        records = [fake_record("sf-daily", 1, layer="layer-4")]
        self.assertEqual(self.build(records), self.build(records))

    def test_absent_activity_is_shown_as_dash(self):
        records = [fake_record("empty-repo", None, layer="layer-1")]
        text = self.build(records)
        self.assertIn("🛠️ — · 🤖 —", text)


class FakeResponse:
    def __init__(self, body, headers=None):
        self._body = body.encode("utf-8")
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class HttpClientTest(unittest.TestCase):
    """Actions에서 쓰는 HTTP 전송기 — 실제로는 GITHUB_TOKEN으로 나가는 경로."""

    def test_sends_bearer_token_and_parses_json(self):
        seen = {}

        def fake_urlopen(req, timeout=0):
            seen["auth"] = req.get_header("Authorization")
            seen["accept"] = req.get_header("Accept")
            seen["url"] = req.full_url
            return FakeResponse('[{"id": 1}]')

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            data, _ = u.HttpClient("tok", api_url="https://api.github.com").get(
                "/orgs/x/repos", {"per_page": 2}
            )
        self.assertEqual(data, [{"id": 1}])
        self.assertEqual(seen["auth"], "Bearer tok")
        self.assertEqual(seen["url"], "https://api.github.com/orgs/x/repos?per_page=2")

    def test_falls_back_to_anonymous_on_403(self):
        calls = []

        def fake_urlopen(req, timeout=0):
            calls.append(req.get_header("Authorization"))
            if len(calls) == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 403, "Forbidden", {}, io.BytesIO(b'{"message":"nope"}')
                )
            return FakeResponse('{"ok": true}')

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            data, _ = u.HttpClient("tok").get("/repos/x/y/actions/runs")
        self.assertEqual(data, {"ok": True})
        self.assertEqual(calls, ["Bearer tok", None])

    def test_http_error_without_token_is_raised(self):
        def fake_urlopen(req, timeout=0):
            raise urllib.error.HTTPError(
                req.full_url, 404, "Not Found", {}, io.BytesIO(b'{"message":"gone"}')
            )

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            with self.assertRaises(u.HttpFailure) as ctx:
                u.HttpClient(None).get("/missing")
        self.assertEqual(ctx.exception.status, 404)


class FakeClient:
    def __init__(self, payloads):
        self.payloads = payloads
        self.calls = []

    def get(self, path, params=None):
        self.calls.append((path, params))
        for key, value in self.payloads.items():
            if path.startswith(key):
                return value, {}
        return [], {}


class ListReposTest(unittest.TestCase):
    def test_private_repos_are_dropped(self):
        client = FakeClient(
            {
                "/orgs/x/repos": [
                    {"name": "public-one", "private": False, "full_name": "x/public-one"},
                    {"name": "secret-one", "private": True, "full_name": "x/secret-one"},
                ]
            }
        )
        repos = u.list_public_repos(client, "x")
        self.assertEqual([r["name"] for r in repos], ["public-one"])

    def test_ci_icon_mapping(self):
        client = FakeClient(
            {
                "/repos/x/y/actions/runs": {
                    "workflow_runs": [
                        {
                            "status": "completed",
                            "conclusion": "failure",
                            "updated_at": "2026-12-08T10:00:00Z",
                            "name": "ci",
                        }
                    ]
                }
            }
        )
        ci = u.fetch_ci(client, "x/y", "main")
        self.assertEqual(ci["icon"], "❌")

    def test_ci_missing_is_dash(self):
        client = FakeClient({})
        self.assertEqual(u.fetch_ci(client, "x/y", "main")["icon"], "—")


class CommitActivityTest(unittest.TestCase):
    def test_pages_until_work_commit_found(self):
        page_one = [
            {
                "author": {"login": "github-actions[bot]"},
                "commit": {
                    "author": {"name": "bot"},
                    "committer": {"date": "2026-12-09T10:00:00Z"},
                },
            }
        ] * 100
        page_two = [
            {
                "author": {"login": "sfex11"},
                "commit": {
                    "author": {"name": "sfex11"},
                    "committer": {"date": "2026-12-01T10:00:00Z"},
                },
            }
        ]
        pages = {1: page_one, 2: page_two}

        class PagedClient:
            def get(self, path, params=None):
                if "actions/runs" in path:
                    return {"workflow_runs": []}, {}
                return pages.get((params or {}).get("page"), []), {}

        work, auto = u.fetch_commit_activity(PagedClient(), "x/y", "main", ["github-actions[bot]"], [])
        self.assertEqual(auto, u.datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc))
        self.assertEqual(work, u.datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
