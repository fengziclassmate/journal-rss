from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from journal_rss_aggregator import CHXB_BASE, FeedItem, parse_chxb_current, refresh_chxb


ISSUE = """
<span class="n-j-q">2026年, 第55卷, 第10期<br>刊出日期：2026-10-10</span>
<li class="noselectrow"><div class="article-l">
  <div class="j-title-1"><a href="/joweb/chxb/CN/123">测绘测试论文</a></div>
  <div class="j-author">甲, 乙</div>
  <span class="j-volumn">测绘学报. 2026, 55(10): 1711-1721.</span>
  <span class="j-doi">doi: 10.11947/j.AGCS.2026.123</span>
</div></li>
"""


class SurveyingIssueTests(TestCase):
    def test_cast_issue_uses_stable_doi_and_verified_issue_date(self):
        article, = parse_chxb_current(ISSUE)
        self.assertEqual(article.source, "测绘学报")
        self.assertEqual(article.link, CHXB_BASE + "123")
        self.assertEqual(article.guid, "doi:10.11947/j.agcs.2026.123")
        self.assertEqual(article.dates["publication"], "2026-10-10")
        self.assertIn("作者：甲, 乙", article.description)

    def test_refresh_retains_previous_issues_on_rollover_and_failure(self):
        previous = FeedItem(source="测绘学报", title="上期文章", link=CHXB_BASE + "100", guid="doi:10.11947/j.agcs.2026.100")
        other = FeedItem(source="遥感学报", title="其他刊文章", link="https://example.test/a")
        with patch("journal_rss_aggregator.read_existing_feed_items", return_value=[previous, other]), \
             patch("journal_rss_aggregator.fetch_text", side_effect=[ISSUE, "<html>Temporary error</html>"]), \
             patch("rss_health.record"):
            self.assertEqual([item.title for item in refresh_chxb(Path("unused.xml"))], ["测绘测试论文", "上期文章"])
            self.assertEqual(refresh_chxb(Path("unused.xml")), [previous])
