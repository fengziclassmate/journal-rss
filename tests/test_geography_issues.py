import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from journal_rss_aggregator import FeedItem, geography_articles, refresh_geography_journals
from official_feed_proxy import mirror_one
from publisher_pages import geography_issue_feed


JOURNAL = ('地理研究', 'https://www.dlyj.ac.cn/CN/', '1000-0585', '10.11821/dlyj')
PAGE = JOURNAL[1] + 'current'
DOI = '10.11821/dlyj020261375'


def issue(name, date, link, title='有空间分析内容的代序'):
    return f'''<title>{name}</title><span class="n-j-q">{date}</span>
        <li class="noselectrow"><div class="article-l">
        <div class="j-title-1"><a href="{link}">{title}</a></div>
        <div class="j-author">甲, 乙</div><span class="j-doi">CSTR: 32071.14.test</span>
        <span class="j-volumn">2026, 45(12)</span><div class="j-abstract">示例摘要</div>
        </div></li>'''.encode()


class GeographyIssueTests(unittest.TestCase):
    def test_chinese_issue_keeps_doi_and_publisher_date_and_excludes_notices(self):
        spec = dict(name=JOURNAL[0], publisher_page=PAGE, doi_prefix=JOURNAL[3])
        doc = issue('地理研究', '刊出日期：2026-12-10', '/CN/'+DOI)
        for label in ['关于图件规范', '《地理研究》2026年总目录']:
            doc += issue('地理研究', '刊出日期：2026-12-10', '/CN/Y2026/V45/I12/1', label)
        raw = geography_issue_feed(doc, spec)
        article, = geography_articles(raw, '地理研究', PAGE, JOURNAL[3])
        self.assertEqual(article.guid, 'doi:'+DOI)
        self.assertEqual(article.published.date().isoformat(), '2026-12-10')
        self.assertIn('示例摘要', article.description)
        self.assertIn('甲, 乙', article.description)
        with self.assertRaises(ValueError):
            geography_issue_feed(issue('地理学报', '刊出日期：2026-12-10', '/CN/'+DOI), spec)

    def test_merge_preserves_history_and_one_entry_per_doi_during_outages(self):
        page = issue('地理研究', '刊出日期：2026-12-10', '/CN/'+DOI)
        rss = f'''<rss><channel><item><title>官源题名</title>
            <link>https://doi.org/{DOI.upper()}</link></item></channel></rss>'''.encode()
        old = FeedItem(source='地理研究', title='上期', link=JOURNAL[1]+'10.11821/dlyj01', guid='doi:10.11821/dlyj01')
        broken = b'<html><title>404</title></html>'
        for responses, status, expected in [
            ([rss, page], 'ok', ['官源题名','上期']),
            ([broken, page], 'fallback', ['有空间分析内容的代序','上期']),
            ([rss, broken], 'partial', ['官源题名','上期']),
            ([broken, broken], 'preserved', ['上期']),
        ]:
            with self.subTest(status=status), patch('journal_rss_aggregator.GEOGRAPHY_JOURNALS', [JOURNAL]), \
                    patch('journal_rss_aggregator.read_existing_feed_items',return_value=[old]), \
                    patch('journal_rss_aggregator.fetch_bytes',side_effect=responses), patch('rss_health.record') as record:
                rows = refresh_geography_journals(Path('feed.xml'))
                self.assertEqual([r.title for r in rows], expected)
                self.assertEqual(record.call_args.args[1], status)

    def test_jgs_rejects_unrelated_rss_and_falls_back_to_current_issue(self):
        spec = next(m for m in json.loads(Path('official-feed-config.json').read_bytes())['mirrors'] if m['name']=='JGS')
        page = issue('Journal of Geographical Sciences','Published: 25 December 2026',
                     '/EN/10.1007/s11442-026-2568-8','A geography article')
        other = b'<rss><channel><item><title>Another journal</title><guid>doi:10.1234/x</guid></item></channel></rss>'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for _ in range(2):
                result = mirror_one(spec, root, lambda url: page if url==spec['publisher_page'] else other)
                self.assertTrue(result.status.startswith('publisher-page-fallback'))
                node, = ET.parse(root/spec['output']).findall('./channel/item')
                self.assertEqual(node.findtext('guid'), 'doi:10.1007/s11442-026-2568-8')
                self.assertEqual(node.findtext('{http://purl.org/dc/elements/1.1/}date'), '2026-12-25')
