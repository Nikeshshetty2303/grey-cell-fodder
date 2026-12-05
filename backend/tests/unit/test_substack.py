import json
from unittest import TestCase

import httpx

from backend.sources.substack import parse_profile_publications, publication_feed_url


class SubstackPublicationTest(TestCase):
    def test_looks_up_multiple_publications_and_prefers_custom_domain(self) -> None:
        primary = {
            "name": "Primary",
            "subdomain": "primary",
            "custom_domain": "news.example.com",
        }
        data = {
            "profile": {
                "primaryPublication": primary,
                "publicationUsers": [
                    {"public": True, "publication": primary},
                    {"public": True, "publication": {"name": "Second", "subdomain": "second"}},
                    {"public": False, "publication": {"name": "Hidden", "subdomain": "hidden"}},
                ],
            }
        }
        html = f'<script type="application/json" id="preloads-json">{json.dumps(data)}</script>'
        publications = parse_profile_publications(html)
        self.assertEqual(
            [(item.name, item.url) for item in publications],
            [("Primary", "https://news.example.com/"), ("Second", "https://second.substack.com/")],
        )

    def test_missing_profile_data_is_distinct_from_an_empty_publication_list(self) -> None:
        self.assertEqual(
            parse_profile_publications('<script id="preloads-json">{"profile":{}}</script>'),
            [],
        )
        with self.assertRaises(httpx.DecodingError):
            parse_profile_publications("<html></html>")

    def test_normalizes_homepages_and_rejects_non_publication_addresses(self) -> None:
        self.assertEqual(
            str(publication_feed_url("https://news.example.com")), "https://news.example.com/feed"
        )
        for url in (
            "http://news.example.com/feed",
            "https://127.0.0.1/feed",
            "https://news.example.com:8443/feed",
            "https://substack.com/@writer",
            "https://user@news.example.com/feed",
            "https://news.example.com/other",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                publication_feed_url(url)
