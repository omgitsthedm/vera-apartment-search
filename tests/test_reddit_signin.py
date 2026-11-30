"""Reddit sign-in is optional: with no credentials the sweep reads the anonymous feed, as before."""
import json
import sys
import tempfile
from pathlib import Path
from unittest import TestCase, main

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "scripts"), str(root)]
import discover_listings as discover


class RedditSignIn(TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.missing = self.dir / "missing.json"

    def test_no_credentials_means_the_anonymous_feed(self):
        self.assertIsNone(discover.reddit_credentials({}, self.missing))
        self.assertIsNone(discover.reddit_credentials({"REDDIT_CLIENT_ID": "id", "REDDIT_CLIENT_SECRET": ""}, self.missing))
        self.assertIsNone(discover.reddit_credentials({"REDDIT_CLIENT_ID": "", "REDDIT_CLIENT_SECRET": "secret"}, self.missing))

    def test_environment_credentials_are_trimmed_and_used(self):
        got = discover.reddit_credentials({"REDDIT_CLIENT_ID": " id ", "REDDIT_CLIENT_SECRET": "secret\n"}, self.missing)
        self.assertEqual((got["client_id"], got["client_secret"]), ("id", "secret"))
        self.assertTrue(got["user_agent"])

    def test_a_placeholder_file_is_not_a_credential(self):
        example = json.loads((root / "configs" / "reddit.json.example").read_text())
        path = self.dir / "reddit.json"
        path.write_text(json.dumps(example))
        self.assertIsNone(discover.reddit_credentials({}, path))
        path.write_text("not json")
        self.assertIsNone(discover.reddit_credentials({}, path))

    def test_extra_boards_are_read_only_when_signed_in(self):
        source = {"subreddits": ["NYCapartments"], "subreddits_signed_in": ["jerseycity", "nycapartments", "bad name!", "Hoboken"]}
        self.assertEqual(discover.reddit_subreddits(source, signed_in=False), ["NYCapartments"])
        self.assertEqual(discover.reddit_subreddits(source, signed_in=True), ["NYCapartments", "jerseycity", "Hoboken"])
        self.assertEqual(discover.reddit_subreddits({}, signed_in=True), ["NYCapartments"])

    def test_the_catalog_names_the_coverage_boards(self):
        catalog = json.loads((root / "configs" / "source_catalog.json").read_text())
        reddit = next(s for s in catalog["sources"] if s["source_name"] == "reddit_nycapartments")
        self.assertEqual(reddit["subreddits"], ["NYCapartments"])
        self.assertIn("jerseycity", reddit["subreddits_signed_in"])

    def test_no_secret_value_is_written_into_the_repository(self):
        workflow = (root / ".github" / "workflows" / "sanctioned-cloud-sweep.yml").read_text()
        self.assertIn("secrets.REDDIT_CLIENT_SECRET", workflow)
        self.assertFalse((root / "configs" / "reddit.json").exists() and "PASTE" not in (root / "configs" / "reddit.json").read_text())


if __name__ == "__main__":
    main()
