import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock


SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import collect_reddit
import collect_web_mentions
import collect_youtube
import run_pipeline
from generate_weekly_report import generate_report
from persistence import get_db_path
from score_mentions import score_and_save


class CollectorPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self.temp_dir.name)
        (self.base_dir / "data" / "raw").mkdir(parents=True)
        (self.base_dir / "data" / "processed").mkdir(parents=True)
        (self.base_dir / "data" / "competitors.json").write_text(
            json.dumps({"competitors": {"sena": {"brand_name": "Sena", "search_keywords": {"en": ["Sena helmet"]}}}}),
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_pipeline_cli_passes_days_and_web_file_options(self):
        results_file = self.base_dir / "results.json"
        with mock.patch.object(sys, "argv", [
            "run_pipeline.py", "weekly", "--days", "12", "--web-source", "file",
            "--search-results-file", str(results_file), "--base-dir", str(self.base_dir),
        ]), mock.patch.object(run_pipeline, "make_run_id", return_value="cli-run"), \
             mock.patch.object(run_pipeline, "run_weekly") as weekly:
            run_pipeline.main()

        weekly.assert_called_once_with(
            self.base_dir.resolve(), days=12, web_source="file",
            search_results_file=str(results_file), run_id="cli-run"
        )

    def test_run_persist_passes_base_dir_to_all_persistence_calls(self):
        scored = {"run_id": "persist-run", "mentions": [{"content_hash": "abc"}]}
        with mock.patch.object(run_pipeline, "SQLITE_AVAILABLE", True), \
             mock.patch.object(run_pipeline, "init_db") as init_db, \
             mock.patch.object(run_pipeline, "upsert_mentions") as upsert, \
             mock.patch.object(run_pipeline, "record_run") as record, \
             mock.patch.object(run_pipeline, "save_trend_snapshot") as snapshot:
            run_pipeline.run_persist(self.base_dir, scored, "weekly")

        init_db.assert_called_once_with(self.base_dir)
        upsert.assert_called_once_with(scored["mentions"], "persist-run", self.base_dir)
        record.assert_called_once_with("persist-run", "weekly", scored, self.base_dir)
        snapshot.assert_called_once_with(scored["mentions"], self.base_dir)

    def test_fourteen_day_window_aligns_score_report_summary_and_db(self):
        raw_path = self.base_dir / "data" / "raw" / "window_reddit.jsonl"
        raw_path.write_text("\n".join(json.dumps(record) for record in [
            {
                "source": "reddit", "platform": "r/cycling", "query": "Lumos helmet",
                "source_url": "https://reddit.com/r/cycling/comments/current", "title": "Lumos current",
                "content_excerpt": "Lumos helmet is great", "published_at": "2026-07-10T12:00:00+00:00",
                "captured_at": "2026-07-10T13:00:00+00:00", "content_hash": "current", "brand_scope": "lumos",
                "confidence": "medium", "score": 1, "num_comments": 1,
            },
            {
                "source": "reddit", "platform": "r/cycling", "query": "Lumos helmet",
                "source_url": "https://reddit.com/r/cycling/comments/old", "title": "Lumos old",
                "content_excerpt": "Lumos helmet is old", "published_at": "2026-06-20T12:00:00+00:00",
                "captured_at": "2026-06-20T13:00:00+00:00", "content_hash": "old", "brand_scope": "lumos",
                "confidence": "medium", "score": 1, "num_comments": 1,
            },
        ]) + "\n", encoding="utf-8")
        now = datetime(2026, 7, 12, 12, 0, tzinfo=timezone.utc)

        scored = score_and_save(self.base_dir, days=14, now=now)
        report = generate_report(self.base_dir, days=14, now=now)
        run_pipeline.run_persist(self.base_dir, scored, "weekly")
        summary = run_pipeline.write_run_summary(self.base_dir, scored["run_id"], "weekly", 14, {
            "reddit": {"attempts": [], "status": "success", "fresh_count": 1, "last_success_at": now.isoformat(), "error": None},
        })

        self.assertEqual(scored["total"], 1)
        self.assertEqual(scored["raw_count"], 1)
        self.assertEqual(report["total"], 1)
        window_start = datetime.fromisoformat(summary["window_start"])
        window_end = datetime.fromisoformat(summary["window_end"])
        self.assertEqual(window_end - window_start, timedelta(days=14))
        import sqlite3
        with sqlite3.connect(get_db_path(self.base_dir)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM mentions").fetchone()[0], 1)

    def test_summary_records_empty_and_skipped_sources(self):
        summary = run_pipeline.write_run_summary(
            self.base_dir,
            "run-123",
            "weekly",
            7,
            {
                "reddit": {"attempts": [{"method": "arctic_shift"}], "status": "failed", "fresh_count": 0,
                           "last_success_at": None, "error": "network unavailable"},
                "youtube": {"attempts": [{"method": "youtube_search"}], "status": "empty", "fresh_count": 0,
                            "last_success_at": None, "error": None},
                "web": {"attempts": [{"method": "none"}], "status": "skipped", "fresh_count": 0,
                        "last_success_at": None, "error": "web source disabled"},
            },
        )

        saved = json.loads((self.base_dir / "data" / "processed" / "latest_run_summary.json").read_text())
        self.assertEqual(saved["run_id"], "run-123")
        self.assertEqual(saved["sources"]["reddit"]["status"], "failed")
        self.assertEqual(saved["sources"]["youtube"]["fresh_count"], 0)
        self.assertEqual(summary["sources"]["web"]["status"], "skipped")
        self.assertTrue(saved["quality_warnings"])

    def test_youtube_competitor_scope_and_comment_snippets_use_real_quota_budget(self):
        video = {
            "id": {"videoId": "abc"},
            "snippet": {"title": "Sena helmet review", "description": "A smart helmet test", "channelId": "channel"},
        }
        comments = [{"snippet": {"topLevelComment": {"snippet": {"textDisplay": "Great visibility"}}}}]
        with mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"}, clear=False), \
             mock.patch.object(collect_youtube, "SEARCH_QUERIES", ["Sena helmet review"]), \
             mock.patch.object(collect_youtube, "check_youtube_reachable", return_value=True), \
             mock.patch.object(collect_youtube, "search_videos", return_value=[video]), \
             mock.patch.object(collect_youtube, "get_video_stats", return_value={"viewCount": "9", "commentCount": "6"}), \
             mock.patch.object(collect_youtube, "get_video_comments", return_value=comments) as get_comments:
            mentions = collect_youtube.collect(self.base_dir, days=3, run_id="youtube-run")

        self.assertEqual(mentions[0]["brand_scope"], "competitor")
        self.assertEqual(mentions[0]["comment_snippets"], ["Great visibility"])
        get_comments.assert_called_once()
        self.assertEqual(collect_youtube.get_last_collection_status()["fresh_count"], 1)

    def test_youtube_request_is_mocked_offline(self):
        response = mock.Mock(status_code=200)
        response.json.return_value = {"items": []}
        with mock.patch.object(collect_youtube.requests, "get", return_value=response) as get:
            self.assertEqual(collect_youtube.search_videos("test-key", "Lumos helmet"), [])
        get.assert_called_once()

    def test_youtube_mention_preserves_public_channel_identity_for_kol_review(self):
        video = {
            "id": {"videoId": "video-1"},
            "snippet": {
                "title": "Lumos helmet review",
                "description": "A public review",
                "publishedAt": "2026-07-20T10:00:00Z",
                "channelId": "UC_PUBLIC_123",
                "channelTitle": "Public Cycling Reviewer",
            },
        }

        mention = collect_youtube.extract_mention(video, "Lumos review", "run-1", self.base_dir)

        self.assertEqual(mention["author_name"], "Public Cycling Reviewer")
        self.assertEqual(mention["author_id"], "UC_PUBLIC_123")
        self.assertEqual(
            mention["author_profile_url"],
            "https://www.youtube.com/channel/UC_PUBLIC_123",
        )

    def test_web_import_preserves_explicit_public_author_identity(self):
        output = collect_web_mentions.save_web_results(
            self.base_dir,
            [{
                "url": "https://www.youtube.com/watch?v=public-evidence",
                "title": "Lumos review",
                "snippet": "Public creator review",
                "platform": "youtube",
                "author": "Review Channel",
                "channel_url": "https://www.youtube.com/@reviewchannel",
            }],
            run_id="web-author",
        )

        mention = json.loads(output.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(mention["author_name"], "Review Channel")
        self.assertEqual(
            mention["author_profile_url"],
            "https://www.youtube.com/@reviewchannel",
        )

    def test_reddit_empty_and_failed_are_not_reported_as_success(self):
        with mock.patch.object(collect_reddit, "collect_arctic_shift", return_value=[]), \
             mock.patch.object(collect_reddit, "collect_unauthenticated", return_value=[]):
            self.assertEqual(collect_reddit.collect(self.base_dir, run_id="empty-run"), [])
        empty_status = collect_reddit.get_last_collection_status()
        self.assertEqual(empty_status["status"], "empty")
        self.assertEqual(empty_status["fresh_count"], 0)
        self.assertIsNone(empty_status["last_success_at"])

        with mock.patch.object(collect_reddit, "collect_arctic_shift", side_effect=RuntimeError("arctic down")), \
             mock.patch.object(collect_reddit, "collect_unauthenticated", side_effect=RuntimeError("reddit down")):
            self.assertEqual(collect_reddit.collect(self.base_dir, run_id="failed-run"), [])
        failed_status = collect_reddit.get_last_collection_status()
        self.assertEqual(failed_status["status"], "failed")
        self.assertIn("arctic down", failed_status["error"])

    def test_reddit_successful_arctic_primary_skips_unauthenticated_fallback(self):
        arctic_mention = {
            "source_url": "https://www.reddit.com/r/cycling/comments/example",
            "content_hash": "arctic-success",
            "title": "Lumos discussion",
            "content_excerpt": "Useful public discussion",
        }
        with mock.patch.object(collect_reddit, "collect_arctic_shift", return_value=[arctic_mention]), \
             mock.patch.object(collect_reddit, "collect_unauthenticated") as unauthenticated:
            mentions = collect_reddit.collect(self.base_dir, run_id="arctic-success-run")

        self.assertEqual(mentions, [arctic_mention])
        unauthenticated.assert_not_called()
        status = collect_reddit.get_last_collection_status()
        self.assertEqual(status["status"], "success")
        self.assertEqual(status["fresh_count"], 1)
        self.assertEqual(status["attempts"][0]["method"], "arctic_shift")

    def test_reddit_partial_primary_preserves_error_status(self):
        mention = {"source_url": "https://reddit.test/1", "content_hash": "partial"}

        def partial_result(*args, **kwargs):
            collect_reddit._COLLECTION_DIAGNOSTICS["arctic_errors"].append("one endpoint timed out")
            return [mention]

        with mock.patch.object(collect_reddit, "collect_arctic_shift", side_effect=partial_result), \
             mock.patch.object(collect_reddit, "collect_unauthenticated") as fallback:
            self.assertEqual(collect_reddit.collect(self.base_dir, run_id="partial-run"), [mention])

        status = collect_reddit.get_last_collection_status()
        self.assertEqual(status["status"], "partial")
        self.assertIn("timed out", status["error"])
        fallback.assert_not_called()

    def test_youtube_api_error_is_failed_not_empty(self):
        response = mock.Mock(status_code=403)
        with mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "configured"}, clear=False), \
             mock.patch.object(collect_youtube, "SEARCH_QUERIES", ["Lumos helmet"]), \
             mock.patch.object(collect_youtube, "check_youtube_reachable", return_value=True), \
             mock.patch.object(collect_youtube.requests, "get", return_value=response):
            self.assertEqual(collect_youtube.collect(self.base_dir, run_id="youtube-error"), [])

        status = collect_youtube.get_last_collection_status()
        self.assertEqual(status["status"], "failed")
        self.assertIn("quota", status["error"].lower())

    def test_invalid_web_import_is_failed_not_empty(self):
        source = self.base_dir / "invalid.json"
        source.write_text("{not-json", encoding="utf-8")

        self.assertEqual(
            collect_web_mentions.collect(
                self.base_dir, mode="file", search_results_file=source, run_id="bad-import"
            ),
            [],
        )
        status = collect_web_mentions.get_last_collection_status()
        self.assertEqual(status["status"], "failed")
        self.assertIn("invalid.json", status["error"])

    def test_web_file_import_and_last30days_json_evidence_are_explicit(self):
        results_file = self.base_dir / "results.json"
        results_file.write_text(json.dumps([{
            "url": "https://example.com/review", "title": "Lumos review", "snippet": "Useful details",
            "brand_scope": "lumos",
        }]), encoding="utf-8")
        results = collect_web_mentions.collect(
            self.base_dir, mode="file", search_results_file=results_file, run_id="web-file"
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(collect_web_mentions.get_last_collection_status()["status"], "success")
        self.assertTrue((self.base_dir / "data" / "raw" / "web-file_websearch.jsonl").exists())

        evidence_file = self.base_dir / "last30days.json"
        evidence_file.write_text(json.dumps({
            "topic": "Lumos helmet research",
            "items_by_source": {
                "web": [{"url": "https://example.com/news", "title": "Lumos news", "published_at": "2026-07-12"}],
                "reddit": [{"url": "https://reddit.com/r/cycling/comments/1", "title": "Sena feedback", "engagement": {"upvotes": 7, "comments": 2}}],
                "youtube": [{"url": "https://youtube.com/watch?v=1", "title": "Lumos review", "engagement": {"views": 99, "comments": 3}}],
            },
        }), encoding="utf-8")
        runner = mock.Mock(return_value=evidence_file)
        with mock.patch.object(collect_web_mentions, "_get_last30days_runner", return_value=runner):
            results = collect_web_mentions.collect(self.base_dir, mode="auto", days=12, run_id="web-auto")
        self.assertEqual(len(results), 3)
        self.assertEqual(collect_web_mentions.get_last_collection_status()["status"], "success")
        self.assertEqual({result["platform"] for result in results}, {"web", "reddit", "youtube"})
        self.assertEqual(results[1]["source_provenance"]["source"], "reddit")
        saved_mentions = [json.loads(line) for line in (
            self.base_dir / "data" / "raw" / "web-auto_websearch.jsonl"
        ).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(saved_mentions[1]["source_provenance"]["source"], "reddit")
        runner.assert_called_once()


if __name__ == "__main__":
    unittest.main()
