import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from journal_rss_aggregator import (
    CROSSREF_JOURNALS,
    FeedItem,
    OFFICIAL_FEED_URLS,
    crossref_query_params,
    fetch_crossref_journal_items,
    filter_official_duplicates,
    journal_item_limit,
    load_official_mirror_paths,
    parse_official_feed_identity_keys,
    write_rss,
)


class FeedLanguageTests(unittest.TestCase):
    def test_front_matter_does_not_consume_the_journal_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.xml'
            items = [FeedItem(source='Journal', title=title, link='https://test/'+guid, guid=guid)
                     for guid, title in [('toc', 'Table of Contents'), ('paper', 'Review')]]
            written = write_rss(items, path, feed_title='Journal', feed_link='https://test/feed.xml',
                                feed_description='Journal', max_items=1)
            self.assertEqual(written, 1)
            self.assertEqual(ET.parse(path).findtext('./channel/item/guid'), 'paper')

    def test_english_feed_does_not_inherit_chinese_skip_language(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.xml'
            write_rss(
                [FeedItem(source='CEUS', title='An English title', link='https://doi.org/10.1/test', guid='10.1/test')],
                path, feed_title='CEUS', feed_link='https://example.com/rss.xml',
                feed_description='English journal', max_items=10, prefix_item_titles=False, feed_language='en',
            )
            root = ET.parse(path)
            self.assertEqual(root.findtext('./channel/language'), 'en')
            self.assertEqual(root.findtext('./channel/item/guid'), '10.1/test')
            self.assertEqual(root.find('./channel/item/guid').get('isPermaLink'), 'false')

    def test_combined_chinese_feed_keeps_chinese_language(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'feed.xml'
            write_rss([], path, feed_title='Combined', feed_link='https://example.com/rss.xml',
                      feed_description='Chinese journals', max_items=10)
            self.assertEqual(ET.parse(path).findtext('./channel/language'), 'zh-CN')

    def test_journal_specific_limit_caps_large_early_access_feed(self):
        self.assertEqual(journal_item_limit({'max_items': 125}, 500), 125)
        self.assertEqual(journal_item_limit({'max_items': 125}, 50), 50)
        self.assertEqual(journal_item_limit({}, 500), 500)

    def test_jgsa_has_latest_and_current_issue_feeds(self):
        feeds = {item['output']: item for item in CROSSREF_JOURNALS if item['issn'] == '2509-8829'}

        self.assertEqual(set(feeds), {'jgsa.xml', 'jgsa-current-issue.xml'})
        self.assertNotIn('current_issue_only', feeds['jgsa.xml'])
        self.assertEqual(feeds['jgsa-current-issue.xml']['current_issue_only'], 'true')
        self.assertEqual(feeds['jgsa.xml']['from_date'], '2026-06-01')

    def test_tgrs_current_volume_uses_precise_metadata_dates(self):
        feed = next(item for item in CROSSREF_JOURNALS if item['output'] == 'tgrs-current-issue.xml')

        self.assertEqual(feed['date_filter'], 'created')
        self.assertEqual(
            feed['date_fields'],
            'created,deposited,published-online,published-print,published',
        )

    def test_essd_has_latest_and_current_issue_feeds(self):
        feeds = {item['output']: item for item in CROSSREF_JOURNALS if item['issn'] == '1866-3516'}

        self.assertEqual(set(feeds), {'essd.xml', 'essd-current-issue.xml'})
        self.assertEqual(feeds['essd.xml']['from_date'], '2026-06-01')
        self.assertNotIn('current_issue_only', feeds['essd.xml'])
        self.assertEqual(feeds['essd-current-issue.xml']['current_issue_only'], 'true')

    def test_information_geography_has_latest_and_current_issue_feeds(self):
        feeds = {item['output']: item for item in CROSSREF_JOURNALS if item['issn'] == '3050-5208'}

        self.assertEqual(
            set(feeds),
            {'information-geography.xml', 'information-geography-current-issue.xml'},
        )
        self.assertEqual(feeds['information-geography.xml']['from_date'], '2026-06-01')
        self.assertNotIn('current_issue_only', feeds['information-geography.xml'])
        self.assertEqual(
            feeds['information-geography-current-issue.xml']['current_issue_only'],
            'true',
        )

    def test_building_and_environment_has_latest_and_current_issue_feeds(self):
        feeds = {item['output']: item for item in CROSSREF_JOURNALS if item['issn'] == '0360-1323'}

        self.assertEqual(
            set(feeds),
            {'building-and-environment.xml', 'building-and-environment-current-issue.xml'},
        )
        self.assertEqual(feeds['building-and-environment.xml']['from_date'], '2026-06-01')
        self.assertNotIn('current_issue_only', feeds['building-and-environment.xml'])
        self.assertEqual(
            feeds['building-and-environment-current-issue.xml']['current_issue_only'],
            'true',
        )

    def test_retired_journals_are_archived_at_existing_urls(self):
        from official_feed_proxy import load_config
        from rss_read_filter import _active_paths

        root = Path(__file__).resolve().parents[1]
        mirrors = load_config(root / 'official-feed-config.json')
        active = _active_paths(root, ['*.xml', 'journal-feeds/*.xml', 'official-feeds/*.xml'])
        for slug, issn, publisher_slug, mirror_name, current_issue in [
            ('sustainability', '2071-1050', 'sustainability', 'sustainability', True),
            ('buildings', '2075-5309', 'buildings', 'buildings', True),
            ('smart-cities', '2624-6511', 'smartcities', '051-smart-cities', False),
        ]:
            with self.subTest(journal=slug):
                self.assertFalse(any(journal['issn'] == issn for journal in CROSSREF_JOURNALS))
                self.assertFalse(any(mirror['source_url'] == f'https://www.mdpi.com/rss/journal/{publisher_slug}'
                                     for mirror in mirrors))
                archived = {root / path for path in (
                    f'{slug}.xml', f'journal-feeds/{slug}.xml', f'official-feeds/{mirror_name}.xml',
                )}
                if current_issue:
                    archived.add(root / f'{slug}-current-issue.xml')
                for path in archived:
                    self.assertEqual(ET.parse(path).getroot().tag, 'rss')
                self.assertTrue(archived.isdisjoint(active))
        for name in ('nature-sustainability', 'npjus', 'buildings-cities',
                     'building-and-environment', 'energy-and-buildings', 'nature-cities'):
            self.assertIn(root / f'journal-feeds/{name}.xml', active)

    def test_every_custom_journal_has_an_official_feed_for_priority_deduplication(self):
        self.assertEqual(
            {journal['issn'] for journal in CROSSREF_JOURNALS},
            set(OFFICIAL_FEED_URLS),
        )

    def test_official_feed_identities_include_doi_and_normalized_title(self):
        raw = b'''<?xml version="1.0"?><rss><channel><item>
          <title>Mapping cities: A test</title>
          <link>https://example.test/article</link>
          <description>doi:10.1016/J.TEST.2026.100001</description>
        </item></channel></rss>'''

        keys = parse_official_feed_identity_keys(raw)

        self.assertIn('doi:10.1016/j.test.2026.100001', keys)
        self.assertIn('title:mappingcitiesatest', keys)

    def test_official_mirror_paths_are_relative_to_their_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / 'official-feed-config.json'
            config.write_text(json.dumps({'mirrors': [{
                'source_url': 'https://publisher.test/cities.xml',
                'output': 'official-feeds/cities.xml',
            }]}), encoding='utf-8')

            paths = load_official_mirror_paths(config)

            self.assertEqual(
                paths['https://publisher.test/cities.xml'],
                root / 'official-feeds/cities.xml',
            )

    def test_official_duplicates_are_removed_but_missing_articles_remain(self):
        items = [
            FeedItem(
                source='Journal', title='Already official',
                link='https://doi.org/10.1234/official', guid='10.1234/official',
            ),
            FeedItem(
                source='Journal', title='Official by title',
                link='https://doi.org/10.1234/title-match', guid='10.1234/title-match',
            ),
            FeedItem(
                source='Journal', title='Only in custom feed',
                link='https://doi.org/10.1234/missing', guid='10.1234/missing',
            ),
        ]

        filtered = filter_official_duplicates(
            items,
            {'doi:10.1234/official', 'title:officialbytitle'},
        )

        self.assertEqual([item.guid for item in filtered], ['10.1234/title-match', '10.1234/missing'])

    def test_crossref_cursor_query_avoids_unsupported_publication_sort(self):
        params = crossref_query_params(
            from_filter='from-pub-date',
            from_date='2026-06-01',
            until_filter='until-pub-date',
            until_date='2026-09-02',
            cursor='*',
            rows=1000,
            mailto='rss@example.com',
        )

        self.assertEqual(params['cursor'], '*')
        self.assertNotIn('sort', params)
        self.assertNotIn('order', params)

    def test_workflow_publishes_every_crossref_feed(self):
        workflow = Path('.github/workflows/update-feed.yml').read_text(encoding='utf-8')
        import fnmatch
        patterns = workflow.split('file_pattern:', 1)[1].split('\n\n', 1)[0].replace('>-', '').split()
        artifact = workflow.split('- name: Prepare Pages artifact', 1)[1]
        for journal in CROSSREF_JOURNALS:
            with self.subTest(output=journal['output']):
                self.assertTrue(any(fnmatch.fnmatchcase(journal['output'], pattern) for pattern in patterns))
                self.assertIn(journal['output'], artifact)
        self.assertIn('official-feed-seen.json', workflow)

    def test_workflow_generates_conference_artifacts_before_every_pages_deployment(self):
        workflow = Path('.github/workflows/update-feed.yml').read_text(encoding='utf-8')

        self.assertIn('cron: "30 6 * * 1-5"', workflow)
        conference_step = workflow.split('- name: Generate conference feeds', 1)[1].split('- name:', 1)[0]
        self.assertIn("if: steps.mode.outputs.filter_only != 'true'", conference_step)
        restore_step = workflow.split('- name: Restore conference fallback', 1)[1].split('- name:', 1)[0]
        self.assertNotIn('if:', restore_step)
        import zipfile
        with zipfile.ZipFile('conference-feed-fallback.zip') as archive:
            self.assertIn('conference-feeds.opml', archive.namelist())
            self.assertTrue(any(name.startswith('conference-feeds/') for name in archive.namelist()))

    @mock.patch('journal_rss_aggregator.fetch_bytes')
    def test_current_issue_stops_after_all_crossref_records_are_read(self, fetch_bytes):
        response = {
            'message': {
                'total-results': 1,
                'next-cursor': 'another-page',
                'items': [{
                    'DOI': '10.5194/essd-18-6225-2026',
                    'title': ['Test dataset'],
                    'URL': 'https://doi.org/10.5194/essd-18-6225-2026',
                    'volume': '18',
                    'issue': '9',
                    'published': {'date-parts': [[2026, 9, 1]]},
                }],
            },
        }
        fetch_bytes.side_effect = [json.dumps(response).encode(), AssertionError('extra page requested')]

        items = fetch_crossref_journal_items(
            {
                'source': 'Earth System Science Data Current Issue',
                'issn': '1866-3516',
                'homepage': 'https://essd.copernicus.org/articles/volumes.html',
                'from_date': '2025-01-01',
                'current_issue_only': 'true',
            },
            start_year=2020,
            end_year=2026,
            mailto='rss@example.com',
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(fetch_bytes.call_count, 1)


if __name__ == '__main__':
    unittest.main()
