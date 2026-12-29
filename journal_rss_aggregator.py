#!/usr/bin/env python3
"""Build a combined RSS feed for several journal sites.

Sources:
- dqxxkx.cn current issue page, because its listed RSS XML is currently 404.
- ygxb.ac.cn official per-issue RSS endpoints discovered from its RSS page JS.
- ch.whu.edu.cn official per-issue RSS files.
- 测绘学报 current issue from the official CAST journal platform.
- Geography journal RSS and publisher issue tables of contents.
"""

from __future__ import annotations

import argparse
import calendar
import concurrent.futures
import dataclasses
import datetime as dt
import email.utils
import html
import json
import os
import re
import shutil
import sys
import subprocess
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

try:
    from bs4 import BeautifulSoup
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "Missing dependency: beautifulsoup4. Install with: pip install -r requirements.txt"
    ) from exc


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
}

UTC = dt.timezone.utc
RUN_TIMEZONE = ZoneInfo("Asia/Shanghai")
CHXB_SOURCE = "测绘学报"
CHXB_BASE = "https://castjournals.cast.org.cn/joweb/chxb/CN/"
CHXB_CURRENT = CHXB_BASE + "current"
GEOGRAPHY_JOURNALS = (
    ('地理学报', 'https://www.geog.com.cn/CN/', '0375-5444', '10.11821/dlxb'),
    ('地理研究', 'https://www.dlyj.ac.cn/CN/', '1000-0585', '10.11821/dlyj'),
    ('地理科学进展', 'https://www.progressingeography.com/CN/', '1007-6301', '10.18306/dlkxjz.'),
)
COMBINED_FEED_DESCRIPTION = "武汉大学学报（信息科学版）、地球信息科学学报、遥感学报、测绘学报、地理学报、地理研究、地理科学进展官方期刊内容汇总。"

OFFICIAL_FEED_URLS = {
    "0264-8377": "https://rss.sciencedirect.com/publication/science/02648377",
    "2220-9964": "https://www.mdpi.com/rss/journal/ijgi",
    "1753-8955": "https://www.tandfonline.com/feed/rss/tjde20",
    "0031-3203": "https://rss.sciencedirect.com/publication/science/00313203",
    "2210-6707": "https://rss.sciencedirect.com/publication/science/22106707",
    "1568-4946": "https://rss.sciencedirect.com/publication/science/15684946",
    "0143-6228": "https://rss.sciencedirect.com/publication/science/01436228",
    "0197-3975": "https://rss.sciencedirect.com/publication/science/01973975",
    "1566-2535": "https://rss.sciencedirect.com/publication/science/15662535",
    "0264-2751": "https://rss.sciencedirect.com/publication/science/02642751",
    "0198-9715": "https://rss.sciencedirect.com/publication/science/01989715",
    "2509-8829": (
        "https://link.springer.com/search.rss?query=&package=openaccessarticles&"
        "content-type=Article&sortBy=newestFirst&search-within=Journal&"
        "facet-journal-id=41651"
    ),
    "3050-5208": "https://rss.sciencedirect.com/publication/science/30505208",
    "0360-1323": "https://rss.sciencedirect.com/publication/science/03601323",
    "1866-3516": "https://essd.copernicus.org/articles/xml/rss2_0.xml",
    "2168-6831": "https://ieeexplore.ieee.org/rss/TOC6245518.XML",
    "0196-2892": "https://ieeexplore.ieee.org/rss/TOC36.XML",
    "0162-8828": "https://ieeexplore.ieee.org/rss/TOC34.XML",
}

DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s\"'<>]+", re.IGNORECASE)

CROSSREF_JOURNALS = [
    {
        "source": "Land Use Policy",
        "issn": "0264-8377",
        "homepage": "https://www.sciencedirect.com/journal/land-use-policy",
        "added_on": "2026-10-02",
        "output": "land-use-policy.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/land-use-policy.xml",
        "feed_title": "Land Use Policy RSS",
        "date_filter": "pub",
    },
    {
        "source": "ISPRS International Journal of Geo-Information",
        "issn": "2220-9964",
        "homepage": "https://www.mdpi.com/journal/ijgi",
        "added_on": "2026-10-01",
        "output": "ijgi.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/ijgi.xml",
        "feed_title": "IJGI RSS",
        "date_filter": "pub",
    },
    {
        "source": "International Journal of Digital Earth",
        "issn": "1753-8955",
        "homepage": "https://www.tandfonline.com/journals/tjde20",
        "from_date": "2026-06-01",
        "output": "ijde.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/ijde.xml",
        "feed_title": "International Journal of Digital Earth RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Pattern Recognition",
        "issn": "0031-3203",
        "homepage": "https://www.sciencedirect.com/journal/pattern-recognition",
        "from_date": "2026-06-01",
        "output": "pattern-recognition.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/pattern-recognition.xml",
        "feed_title": "Pattern Recognition RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Sustainable Cities and Society",
        "issn": "2210-6707",
        "homepage": "https://www.sciencedirect.com/journal/sustainable-cities-and-society",
        "from_date": "2026-06-01",
        "output": "scs.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/scs.xml",
        "feed_title": "Sustainable Cities and Society RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Applied Soft Computing",
        "issn": "1568-4946",
        "homepage": "https://www.sciencedirect.com/journal/applied-soft-computing",
        "from_date": "2026-06-01",
        "output": "asc.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/asc.xml",
        "feed_title": "Applied Soft Computing RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Applied Geography",
        "issn": "0143-6228",
        "homepage": "https://www.sciencedirect.com/journal/applied-geography",
        "from_date": "2026-06-01",
        "output": "applied-geography.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/applied-geography.xml",
        "feed_title": "Applied Geography RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Habitat International",
        "issn": "0197-3975",
        "homepage": "https://www.sciencedirect.com/journal/habitat-international",
        "from_date": "2026-06-01",
        "output": "habitat-international.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/habitat-international.xml",
        "feed_title": "Habitat International RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Information Fusion",
        "issn": "1566-2535",
        "homepage": "https://www.sciencedirect.com/journal/information-fusion",
        "from_date": "2026-06-01",
        "output": "information-fusion.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/information-fusion.xml",
        "feed_title": "Information Fusion RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Cities",
        "issn": "0264-2751",
        "homepage": "https://www.sciencedirect.com/journal/cities",
        "from_date": "2026-06-01",
        "output": "cities.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/cities.xml",
        "feed_title": "Cities RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Computers, Environment and Urban Systems",
        "issn": "0198-9715",
        "homepage": "https://www.sciencedirect.com/journal/computers-environment-and-urban-systems",
        "from_date": "2026-06-01",
        "output": "ceus.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/ceus.xml",
        "feed_title": "CEUS RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Journal of Geovisualization and Spatial Analysis",
        "issn": "2509-8829",
        "homepage": "https://link.springer.com/journal/41651",
        "from_date": "2026-06-01",
        "output": "jgsa.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/jgsa.xml",
        "feed_title": "JGSA RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Information Geography",
        "issn": "3050-5208",
        "homepage": "https://www.sciencedirect.com/journal/information-geography",
        "from_date": "2026-06-01",
        "output": "information-geography.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/information-geography.xml",
        "feed_title": "Information Geography RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Building and Environment",
        "issn": "0360-1323",
        "homepage": "https://www.sciencedirect.com/journal/building-and-environment",
        "from_date": "2026-06-01",
        "output": "building-and-environment.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/building-and-environment.xml",
        "feed_title": "Building and Environment RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
    },
    {
        "source": "Earth System Science Data",
        "issn": "1866-3516",
        "homepage": "https://essd.copernicus.org/",
        "from_date": "2026-06-01",
        "output": "essd.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/essd.xml",
        "feed_title": "ESSD RSS",
    },
    {
        "source": "IEEE Geoscience and Remote Sensing Magazine Early Access",
        "issn": "2168-6831",
        "homepage": "https://ieeexplore.ieee.org/xpl/tocresult.jsp?isnumber=8976286",
        "from_date": "2026-02-01",
        "output": "grsm-early-access.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/grsm-early-access.xml",
        "feed_title": "GRSM Early Access RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "early_access_only": "true",
    },
    {
        "source": "IEEE Transactions on Geoscience and Remote Sensing Early Access",
        "issn": "0196-2892",
        "homepage": "https://ieeexplore.ieee.org/xpl/tocresult.jsp?isnumber=4358825",
        "from_date": "2026-03-01",
        "output": "tgrs-early-access.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/tgrs-early-access.xml",
        "feed_title": "TGRS Early Access RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "early_access_only": "true",
    },
    {
        "source": "IEEE Transactions on Pattern Analysis and Machine Intelligence Early Access",
        "issn": "0162-8828",
        "homepage": "https://ieeexplore.ieee.org/xpl/tocresult.jsp?isnumber=4359286",
        "from_date": "2025-01-01",
        "output": "tpami-early-access.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/tpami-early-access.xml",
        "feed_title": "TPAMI Early Access RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "early_access_only": "true",
        "max_items": 125,
    },
    {
        "source": "International Journal of Digital Earth Current Issue",
        "issn": "1753-8955",
        "homepage": "https://www.tandfonline.com/journals/tjde20",
        "from_date": "2025-01-01",
        "output": "ijde-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/ijde-current-issue.xml",
        "feed_title": "International Journal of Digital Earth Current Issue RSS",
        "current_issue_only": "true",
    },
    {
        "source": "Pattern Recognition Current Issue",
        "issn": "0031-3203",
        "homepage": "https://www.sciencedirect.com/journal/pattern-recognition",
        "from_date": "2025-01-01",
        "output": "pattern-recognition-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/pattern-recognition-current-issue.xml",
        "feed_title": "Pattern Recognition Current Issue RSS",
        "current_issue_only": "true",
    },
    {
        "source": "Sustainable Cities and Society Current Issue",
        "issn": "2210-6707",
        "homepage": "https://www.sciencedirect.com/journal/sustainable-cities-and-society",
        "from_date": "2025-01-01",
        "output": "scs-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/scs-current-issue.xml",
        "feed_title": "Sustainable Cities and Society Current Issue RSS",
        "current_issue_only": "true",
    },
    {
        "source": "Applied Soft Computing Current Issue",
        "issn": "1568-4946",
        "homepage": "https://www.sciencedirect.com/journal/applied-soft-computing",
        "from_date": "2025-01-01",
        "output": "asc-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/asc-current-issue.xml",
        "feed_title": "Applied Soft Computing Current Issue RSS",
        "current_issue_only": "true",
    },
    {
        "source": "Applied Geography Current Issue",
        "issn": "0143-6228",
        "homepage": "https://www.sciencedirect.com/journal/applied-geography/vol/193/suppl/C",
        "from_date": "2026-06-01",
        "output": "applied-geography-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/applied-geography-current-issue.xml",
        "feed_title": "Applied Geography Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "Habitat International Current Issue",
        "issn": "0197-3975",
        "homepage": "https://www.sciencedirect.com/journal/habitat-international/vol/175/suppl/C",
        "from_date": "2026-06-01",
        "output": "habitat-international-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/habitat-international-current-issue.xml",
        "feed_title": "Habitat International Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "Information Fusion Current Issue",
        "issn": "1566-2535",
        "homepage": "https://www.sciencedirect.com/journal/information-fusion/vol/136/suppl/C",
        "from_date": "2026-06-01",
        "output": "information-fusion-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/information-fusion-current-issue.xml",
        "feed_title": "Information Fusion Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "Cities Current Issue",
        "issn": "0264-2751",
        "homepage": "https://www.sciencedirect.com/journal/cities/vol/177/suppl/C",
        "from_date": "2026-06-01",
        "output": "cities-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/cities-current-issue.xml",
        "feed_title": "Cities Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "Computers, Environment and Urban Systems Current Issue",
        "issn": "0198-9715",
        "homepage": "https://www.sciencedirect.com/journal/computers-environment-and-urban-systems/vol/129/suppl/C",
        "from_date": "2026-06-01",
        "output": "ceus-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/ceus-current-issue.xml",
        "feed_title": "CEUS Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "Journal of Geovisualization and Spatial Analysis Current Issue",
        "issn": "2509-8829",
        "homepage": "https://link.springer.com/journal/41651/volumes-and-issues",
        "from_date": "2025-01-01",
        "output": "jgsa-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/jgsa-current-issue.xml",
        "feed_title": "JGSA Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "Information Geography Current Issue",
        "issn": "3050-5208",
        "homepage": "https://www.sciencedirect.com/journal/information-geography/vol/2/issue/3",
        "from_date": "2026-06-01",
        "output": "information-geography-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/information-geography-current-issue.xml",
        "feed_title": "Information Geography Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "Building and Environment Current Issue",
        "issn": "0360-1323",
        "homepage": "https://www.sciencedirect.com/journal/building-and-environment",
        "from_date": "2026-06-01",
        "output": "building-and-environment-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/building-and-environment-current-issue.xml",
        "feed_title": "Building and Environment Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "Earth System Science Data Current Issue",
        "issn": "1866-3516",
        "homepage": "https://essd.copernicus.org/articles/volumes.html",
        "from_date": "2025-01-01",
        "output": "essd-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/essd-current-issue.xml",
        "feed_title": "ESSD Current Issue RSS",
        "current_issue_only": "true",
    },
    {
        "source": "IEEE Geoscience and Remote Sensing Magazine Current Issue",
        "issn": "2168-6831",
        "homepage": "https://ieeexplore.ieee.org/xpl/mostRecentIssue.jsp?punumber=6245518",
        "from_date": "2025-01-01",
        "output": "grsm-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/grsm-current-issue.xml",
        "feed_title": "GRSM Current Issue RSS",
        "current_issue_only": "true",
    },
    {
        "source": "IEEE Transactions on Geoscience and Remote Sensing Current Issue",
        "issn": "0196-2892",
        "homepage": "https://ieeexplore.ieee.org/xpl/mostRecentIssue.jsp?punumber=36",
        "from_date": "2025-01-01",
        "output": "tgrs-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/tgrs-current-issue.xml",
        "feed_title": "TGRS Current Issue RSS",
        "date_filter": "created",
        "date_fields": "created,deposited,published-online,published-print,published",
        "current_issue_only": "true",
    },
    {
        "source": "IEEE Transactions on Pattern Analysis and Machine Intelligence Current Issue",
        "issn": "0162-8828",
        "homepage": "https://ieeexplore.ieee.org/xpl/mostRecentIssue.jsp?punumber=34",
        "from_date": "2025-01-01",
        "output": "tpami-current-issue.xml",
        "feed_link": "https://fengziclassmate.github.io/journal-rss/tpami-current-issue.xml",
        "feed_title": "TPAMI Current Issue RSS",
        "current_issue_only": "true",
    },
]


ADDITIONAL_JOURNALS = json.loads(
    Path(__file__).with_name('additional-journals.json').read_text(encoding='utf-8')
)
CROSSREF_JOURNALS.extend(ADDITIONAL_JOURNALS)
OFFICIAL_FEED_URLS.update({journal['issn']: journal['official_url'] for journal in ADDITIONAL_JOURNALS})


@dataclasses.dataclass
class FeedItem:
    source: str
    title: str
    link: str
    description: str = ""
    published: dt.datetime | None = None
    guid: str = ""
    source_url: str = ""
    dates: dict[str, str] = dataclasses.field(default_factory=dict)


def log(message: str) -> None:
    print(message, file=sys.stderr)


def fetch_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 45,
    retries: int = 2,
) -> bytes:
    merged_headers = dict(DEFAULT_HEADERS)
    if headers:
        merged_headers.update(headers)

    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        request = urllib.request.Request(url, headers=merged_headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except Exception as exc:  # noqa: BLE001 - report and retry network errors.
            last_exc = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    curl = shutil.which("curl") or shutil.which("curl.exe")
    if curl:
        command = [curl, "-L", "--silent", "--show-error", "--max-time", str(timeout)]
        for key, value in merged_headers.items():
            command.extend(["-H", f"{key}: {value}"])
        command.append(url)
        try:
            completed = subprocess.run(
                command,
                check=True,
                capture_output=True,
                timeout=timeout + 5,
            )
            if completed.stdout:
                return completed.stdout
        except Exception as exc:  # noqa: BLE001 - curl is only a fallback.
            last_exc = exc

    raise RuntimeError(f"Failed to fetch {url}: {last_exc}") from last_exc


def fetch_text(url: str, **kwargs: object) -> str:
    raw = fetch_bytes(url, **kwargs)
    return raw.decode("utf-8", errors="replace")


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def child_text(element: ET.Element, *names: str) -> str:
    wanted = set(names)
    for child in list(element):
        if local_name(child.tag) in wanted:
            return "".join(child.itertext()).strip()
    return ""


def parse_datetime(value: str) -> dt.datetime | None:
    value = html.unescape((value or "").strip())
    if not value:
        return None

    try:
        parsed = email.utils.parsedate_to_datetime(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        pass

    try:
        parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        pass
    patterns = [
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y-%m",
        "%Y",
    ]
    for pattern in patterns:
        try:
            parsed = dt.datetime.strptime(value, pattern)
            return parsed.replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def issue_to_datetime(year: int | None, issue: str | int | None) -> dt.datetime | None:
    if not year:
        return None
    issue_text = str(issue or "1")
    match = re.search(r"\d+", issue_text)
    month = int(match.group(0)) if match else 1
    month = min(max(month, 1), 12)
    return dt.datetime(int(year), month, 1, tzinfo=UTC)


def date_parts_to_datetime(value: dict[str, object] | None) -> dt.datetime | None:
    if not value:
        return None
    date_parts = value.get("date-parts")
    if not date_parts or not isinstance(date_parts, list) or not date_parts[0]:
        return None
    parts = list(date_parts[0])
    try:
        year = int(parts[0])
        month = int(parts[1]) if len(parts) > 1 else 1
        day = int(parts[2]) if len(parts) > 2 else 1
        return dt.datetime(year, month, day, tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def first_int(value: object) -> int:
    match = re.search(r"\d+", str(value or ""))
    return int(match.group(0)) if match else -1


def crossref_formal_issue_key(item: dict[str, object]) -> tuple[str, str] | None:
    volume = str(item.get("volume") or "").strip()
    issue = str(item.get("issue") or "").strip()
    if not volume:
        return None
    return volume, issue


def crossref_formal_issue_sort_key(
    item: dict[str, object],
    published: dt.datetime | None,
) -> tuple[int, int, int, str, str]:
    volume, issue = crossref_formal_issue_key(item) or ("", "")
    date_key = published.toordinal() if published else 0
    return (date_key, first_int(volume), first_int(issue), volume, issue)


def clean_html_text(value: str) -> str:
    value = html.unescape(value or "")
    soup = BeautifulSoup(value, "html.parser")
    return " ".join(soup.get_text(" ", strip=True).split())


def normalized_title_identity(value: str) -> str:
    plain = unicodedata.normalize("NFKC", clean_html_text(value))
    normalized = "".join(character.lower() for character in plain if character.isalnum())
    return f"title:{normalized}" if normalized else ""


def doi_identities(*values: str) -> set[str]:
    identities: set[str] = set()
    for value in values:
        text = html.unescape(value or "")
        for match in DOI_PATTERN.finditer(text):
            doi = match.group(0).rstrip(".,;:)]}>\"'").lower()
            identities.add(f"doi:{doi}")
    return identities


def feed_item_identity_keys(item: FeedItem) -> set[str]:
    from rss_read_filter import identity_tokens
    identities = identity_tokens(guid=item.guid, link=item.link)
    title_identity = normalized_title_identity(item.title)
    if title_identity:
        identities.add(title_identity)
    return identities


def author_signature(description: str, authors: str = '', *, generated: bool = False) -> str:
    if not authors:
        lines = BeautifulSoup(html.unescape(description or ''), 'html.parser').get_text('\n', strip=True).splitlines()
        for line in lines:
            match = re.match(r'Author\(s\):\s*(.+)', line, re.I)
            if match:
                authors = match.group(1)
                break
        if not authors and generated and lines:
            # Our generated descriptions start with authors, before the journal/DOI.
            authors = lines[0] if re.search(r'<br\s*/?>', description, re.I) else ''
    return ''.join(c.casefold() for c in unicodedata.normalize('NFKC', authors) if c.isalnum())


def parse_official_feed_identity_keys(raw: bytes) -> set[str]:
    if not raw.strip():
        return set()
    root = ET.fromstring(raw)
    identities: set[str] = set()
    for element in root.iter():
        if local_name(element.tag) not in ("item", "entry"):
            continue
        title_identity = normalized_title_identity(child_text(element, "title"))
        if title_identity:
            identities.add(title_identity)
        from rss_read_filter import _item_tokens
        tokens = _item_tokens(element)
        identities.update(token for token in tokens if not token.startswith('title:'))
        authors = ', '.join(''.join(child.itertext()) for child in element
                            if local_name(child.tag) in ('creator', 'author', 'authors'))
        signature = author_signature(child_text(element, 'description', 'encoded', 'summary'), authors)
        if title_identity and signature:
            primary = doi_identities(child_text(element, 'guid', 'id'), child_text(element, 'link'),
                                     child_text(element, 'doi', 'identifier'))
            identities.add('evidence:' + json.dumps([title_identity, signature, sorted(primary)], ensure_ascii=True))
    return identities


def filter_official_duplicates(
    items: Iterable[FeedItem],
    official_identities: set[str],
    audit: list | None = None,
    official_url: str = '',
) -> list[FeedItem]:
    if not official_identities:
        return list(items)
    from rss_read_filter import publisher_identity_tokens
    official_identities = set(official_identities)
    for key in list(official_identities):
        if key.startswith(('url:', 'guid:')):
            official_identities.update(publisher_identity_tokens(key.split(':',1)[1]))
    evidence = {}
    for key in official_identities:
        if key.startswith('evidence:'):
            title, authors, dois = json.loads(key[len('evidence:'):])
            evidence.setdefault(title, []).append((authors, set(dois)))
    kept = []
    for item in items:
        matches = feed_item_identity_keys(item) & official_identities
        strong = {key for key in matches if not key.startswith('title:')}
        title = normalized_title_identity(item.title)
        authors = author_signature(item.description, generated=True)
        primary = doi_identities(item.guid, item.link)
        if not strong and official_url and len(title) >= 46 and len(authors) >= 6:
            for official_authors, official_dois in evidence.get(title, []):
                if authors == official_authors and not (primary and official_dois and primary.isdisjoint(official_dois)):
                    strong = {'same-journal:title-and-authors'}
                    break
        if not strong:
            kept.append(item)
        if (matches or strong) and audit is not None:
            audit.append({'title':item.title, 'url':item.link, 'guid':item.guid,
                          'official_source':official_url, 'action':'hidden' if strong else 'review-title-only',
                          'matched':sorted(strong or matches)})
    return kept


def load_official_seen(path: Path) -> dict[str, set[str]]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        feeds = data.get("feeds", {})
        if not isinstance(feeds, dict):
            return {}
        return {
            str(url): {str(key) for key in keys}
            for url, keys in feeds.items()
            if isinstance(keys, list)
        }
    except (OSError, ValueError, TypeError):
        return {}


def save_official_seen(path: Path, feeds: dict[str, set[str]]) -> None:
    payload = {
        "version": 1,
        "feeds": {url: sorted(keys) for url, keys in sorted(feeds.items())},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def load_official_mirror_paths(path: Path) -> dict[str, Path]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        mirrors = data.get("mirrors", [])
        if not isinstance(mirrors, list):
            return {}
        return {
            str(item["source_url"]): path.parent / str(item["output"])
            for item in mirrors
            if isinstance(item, dict) and item.get("source_url") and item.get("output")
        }
    except (OSError, ValueError, TypeError):
        return {}


def first_text(value: object) -> str:
    if isinstance(value, list) and value:
        return str(value[0])
    if isinstance(value, str):
        return value
    return ""


def parse_year_issue_from_text(text: str) -> tuple[int | None, str | None]:
    patterns = [
        r"(?P<year>20\d{2})\s*年第\s*(?P<issue>[0-9A-Za-z]+)\s*期",
        r"(?P<year>20\d{2})\s*,\s*\d+\((?P<issue>[^)]+)\)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return int(match.group("year")), match.group("issue")
    return None, None


def parse_rss(
    raw: bytes,
    *,
    source: str,
    source_url: str,
    default_year: int | None = None,
    default_issue: str | int | None = None,
) -> list[FeedItem]:
    if not raw.strip():
        return []

    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []

    channel_title = ""
    for element in root.iter():
        if local_name(element.tag) == "channel":
            channel_title = child_text(element, "title")
            break

    year, issue = parse_year_issue_from_text(channel_title)
    if default_year is not None:
        year = default_year
    if default_issue is not None:
        issue = str(default_issue)
    fallback_date = issue_to_datetime(year, issue)

    items: list[FeedItem] = []
    rdf_about_key = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about"
    for element in root.iter():
        if local_name(element.tag) != "item":
            continue
        title = child_text(element, "title")
        link = child_text(element, "link") or element.attrib.get(rdf_about_key, "")
        description = child_text(element, "description", "encoded")
        published = (
            parse_datetime(child_text(element, "pubDate", "date", "published"))
            or fallback_date
        )
        if title and link:
            items.append(
                FeedItem(
                    source=source,
                    title=html.unescape(title).strip(),
                    link=html.unescape(link).strip(),
                    description=description.strip(),
                    published=published,
                    guid=html.unescape(link).strip(),
                    source_url=source_url,
                )
            )
    return items


def parse_dqxxkx_current() -> list[FeedItem]:
    url = "https://www.dqxxkx.cn/CN/current"
    text = fetch_text(url, timeout=60, retries=5)
    soup = BeautifulSoup(text, "html.parser")

    items: list[FeedItem] = []
    for block in soup.select("div.article-l"):
        title_link = block.find(
            "a",
            href=lambda href: bool(
                href
                and href.startswith("https://www.dqxxkx.cn/CN/10.12082/")
            ),
        )
        if not title_link:
            continue

        title = " ".join(title_link.get_text(" ", strip=True).split())
        link = urllib.parse.urljoin(url, title_link["href"])
        block_text = " ".join(block.get_text(" ", strip=True).split())
        year, issue = parse_year_issue_from_text(block_text)

        doi = ""
        doi_link = block.find("a", class_="j-doi", href=lambda href: href and "doi.org" in href)
        if doi_link:
            doi = doi_link.get_text(" ", strip=True)

        if "收藏" in block_text:
            description = block_text.split("收藏", 1)[1].strip()
        else:
            description = block_text
        if doi:
            description = f"DOI: {doi}<br/>{description}"

        items.append(
            FeedItem(
                source="地球信息科学学报",
                title=title,
                link=link,
                description=description,
                published=issue_to_datetime(year, issue),
                dates={'issue_month': issue_to_datetime(year, issue).strftime('%Y-%m')} if year else {},
                guid=doi or link,
                source_url=url,
            )
        )
    return items


def parse_chxb_current(text: str) -> list[FeedItem]:
    soup = BeautifulSoup(text, "html.parser")
    issue = soup.select_one("span.n-j-q")
    issue_text = issue.get_text(" ", strip=True) if issue else ""
    match = re.search(r"刊出日期\s*[:：]\s*(\d{4}-\d{2}-\d{2})", issue_text)
    if not match:
        raise ValueError("Missing 测绘学报 issue publication date")
    published = dt.date.fromisoformat(match[1])

    items = []
    for article in soup.select("li.noselectrow .article-l"):
        title_link = article.select_one(".j-title-1 a[href]")
        if title_link is None:
            raise ValueError("Missing 测绘学报 article link")
        title = " ".join(title_link.get_text(" ", strip=True).split())
        link = urllib.parse.urljoin(CHXB_CURRENT, title_link["href"])
        if not title or not re.fullmatch(re.escape(CHXB_BASE) + r"\d+", link):
            raise ValueError("Invalid 测绘学报 article title or official URL")
        doi_node = article.select_one(".j-doi")
        doi = re.search(r"10\.11947/j\.AGCS\.[\w.\-]+",
                        doi_node.get_text(" ", strip=True), re.I) if doi_node else None
        authors = article.select_one(".j-author")
        citation = article.select_one(".j-volumn")
        fields = []
        if authors:
            fields.append("作者：" + authors.get_text(" ", strip=True))
        if citation:
            fields.append(citation.get_text(" ", strip=True))
        if doi:
            fields.append("DOI: " + doi[0])
        items.append(FeedItem(
            source=CHXB_SOURCE, title=title, link=link,
            guid=f"doi:{doi[0].lower()}" if doi else link,
            description="<br/>".join(html.escape(field) for field in fields),
            source_url=CHXB_CURRENT,
            dates={"publication": published.isoformat(), "publication_source": "publisher issue date"},
        ))
    if not items:
        raise ValueError("No articles in the official 测绘学报 issue")
    return dedupe_items(items)


def refresh_chxb(output_path: Path) -> list[FeedItem]:
    from rss_health import record

    previous = [item for item in read_existing_feed_items(output_path) if item.source == CHXB_SOURCE]
    try:
        fresh = parse_chxb_current(fetch_text(CHXB_CURRENT, timeout=35, retries=2))
    except (OSError, ValueError, RuntimeError) as error:
        log(f"[warn] {CHXB_SOURCE} source failed: {error}")
        record(CHXB_SOURCE, "preserved" if previous else "failed", len(previous), detail=str(error))
        return previous
    retained = dedupe_items(fresh + previous)
    record(CHXB_SOURCE, "ok", len(retained), identities=[item.guid for item in retained])
    log(f"[info] {CHXB_SOURCE}: {len(fresh)} current issue items, {len(retained)} total")
    return retained


def geography_articles(raw: bytes, name: str, source_url: str, prefix: str) -> list[FeedItem]:
    from publisher_pages import ISSUE_NOTICE
    from rss_read_filter import _child_values, _feed_entries, _item_tokens

    _, nodes = _feed_entries(ET.fromstring(raw), Path(source_url))
    result = []
    for node in nodes:
        title = child_text(node, 'title')
        doi = next((t for t in _item_tokens(node) if t.startswith('doi:' + prefix)), None)
        if not doi or not title or ISSUE_NOTICE.fullmatch(title):
            continue
        links = _child_values(node, 'link')
        link = urllib.parse.urljoin(source_url, links[0]) if links else ''
        if not link or urllib.parse.urlsplit(link).hostname != urllib.parse.urlsplit(source_url).hostname:
            link = 'https://doi.org/' + doi[4:]
        result.append(FeedItem(
            source=name, title=title, link=link, guid=doi, source_url=source_url,
            description=child_text(node, 'description', 'encoded', 'summary'),
            published=parse_datetime(child_text(node, 'pubDate', 'date', 'published')),
        ))
    if not result:
        raise ValueError(f'No matching {name} articles')
    return result


def refresh_geography_journals(output_path: Path) -> list[FeedItem]:
    from publisher_pages import geography_issue_feed
    from rss_health import record

    history = read_existing_feed_items(output_path)
    result = []
    for name, base, issn, prefix in GEOGRAPHY_JOURNALS:
        rss_url = base + 'rss_dqml_' + issn + '.xml'
        page_url = base + 'current'
        previous = [item for item in history if item.source == name]
        fresh = []
        failures = []
        for url in (rss_url, page_url):
            try:
                raw = fetch_bytes(url, timeout=25, retries=1)
                if url == page_url:
                    raw = geography_issue_feed(raw, dict(name=name, publisher_page=url, doi_prefix=prefix))
                fresh.extend(geography_articles(raw, name, url, prefix))
            except (OSError, ValueError, RuntimeError, ET.ParseError) as error:
                failures.append(f'{url}: {error}')
        retained = dedupe_items(fresh + previous)
        if failures:
            log(f"[warn] {name}: {' | '.join(failures)}")
        if not fresh:
            status = 'preserved' if previous else 'failed'
        elif failures:
            status = 'fallback' if fresh[0].source_url == page_url else 'partial'
        else:
            status = 'ok'
        record(name, status, len(retained), identities=[item.guid for item in retained],
               detail=' | '.join(failures) or '官方 RSS 和当期目录')
        result.extend(retained)
    return result


def get_ygxb_site_id() -> int:
    url = "https://www.ygxb.ac.cn/rc-pub/front/site/findBySld?sld=www"
    headers = {
        "Referer": "https://www.ygxb.ac.cn/rssList?lang=zh",
        "Accept": "application/json, text/plain, */*",
        "language": "zh",
    }
    data = json.loads(fetch_text(url, headers=headers, timeout=30, retries=2))
    site_id = data.get("data", {}).get("id")
    if not site_id:
        raise RuntimeError(f"Could not detect ygxb siteId from {url}: {data}")
    return int(site_id)


def get_ygxb_periods(start_year: int, end_year: int) -> list[tuple[int, str, int, int]]:
    site_id = get_ygxb_site_id()
    url = (
        "https://www.ygxb.ac.cn/rc-pub/front/front-period/getPeriodTree"
        f"?siteId={site_id}"
    )
    headers = {
        "Referer": "https://www.ygxb.ac.cn/rssList?lang=zh",
        "Accept": "application/json, text/plain, */*",
        "language": "zh",
        "siteId": str(site_id),
    }
    data = json.loads(fetch_text(url, headers=headers, timeout=60, retries=2))
    periods: list[tuple[int, str, int, int]] = []
    for publication in data.get("data", []):
        for year_group in publication.get("periods", []):
            year = int(year_group.get("year", 0))
            if not (start_year <= year <= end_year):
                continue
            for period in year_group.get("periods", []):
                period_id = period.get("id")
                issue = period.get("issue")
                if period_id and issue:
                    periods.append((year, str(issue), int(period_id), site_id))
    return periods


def fetch_ygxb_feed(period: tuple[int, str, int, int]) -> list[FeedItem]:
    year, issue, period_id, site_id = period
    url = f"https://www.ygxb.ac.cn/rc-pub/front/rss?periodId={period_id}"
    headers = {
        "Referer": "https://www.ygxb.ac.cn/rssList?lang=zh",
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
        "language": "zh",
        "siteId": str(site_id),
    }
    raw = fetch_bytes(url, headers=headers, timeout=45, retries=2)
    return parse_rss(
        raw,
        source="遥感学报",
        source_url=url,
        default_year=year,
        default_issue=issue,
    )


def fetch_ch_whu_feed(year: int, issue: int) -> list[FeedItem]:
    url = f"https://ch.whu.edu.cn/rss/{year}_{issue}.xml"
    raw = fetch_bytes(url, timeout=45, retries=2)
    return parse_rss(
        raw,
        source="武汉大学学报(信息科学版)",
        source_url=url,
        default_year=year,
        default_issue=issue,
    )


def crossref_author_text(authors: list[dict[str, object]] | None) -> str:
    if not authors:
        return ""
    names: list[str] = []
    for author in authors[:8]:
        given = str(author.get("given") or "").strip()
        family = str(author.get("family") or "").strip()
        name = " ".join(part for part in [given, family] if part)
        if name:
            names.append(name)
    if authors and len(authors) > 8:
        names.append("et al.")
    return ", ".join(names)


def crossref_item_to_feed_item(
    item: dict[str, object],
    *,
    source: str,
    source_url: str,
    date_fields: list[str] | None = None,
) -> FeedItem | None:
    doi = str(item.get("DOI") or "").strip()
    title = clean_html_text(first_text(item.get("title")))
    if not title or not doi:
        return None

    date_fields = date_fields or [
        "published-online",
        "published-print",
        "published",
        "created",
    ]
    published = None
    for field in date_fields:
        published = date_parts_to_datetime(item.get(field))
        if published:
            break
    link = str(item.get("URL") or "").strip() or f"https://doi.org/{doi}"
    container = clean_html_text(first_text(item.get("container-title")))
    volume = str(item.get("volume") or "").strip()
    issue = str(item.get("issue") or "").strip()
    page = str(item.get("page") or "").strip()
    authors = crossref_author_text(item.get("author"))
    abstract = clean_html_text(str(item.get("abstract") or ""))

    details: list[str] = []
    if authors:
        details.append(authors)
    citation_bits = [container]
    if volume:
        citation_bits.append(f"vol. {volume}")
    if issue:
        citation_bits.append(f"issue {issue}")
    if page:
        citation_bits.append(f"pp. {page}")
    citation = ", ".join(bit for bit in citation_bits if bit)
    if citation:
        details.append(citation)
    details.append(f"DOI: {doi}")
    if abstract:
        details.append(abstract)

    from journal_dates import crossref_dates
    return FeedItem(
        source=source,
        title=title,
        link=link,
        description="<br/>".join(details),
        published=published,
        guid=doi,
        source_url=source_url,
        dates=crossref_dates(item),
    )


def crossref_query_params(
    *,
    from_filter: str,
    from_date: str,
    until_filter: str,
    until_date: str,
    cursor: str,
    rows: int,
    mailto: str,
) -> dict[str, str]:
    return {
        "filter": (
            f"{from_filter}:{from_date},"
            f"{until_filter}:{until_date},"
            "type:journal-article"
        ),
        "rows": str(rows),
        "cursor": cursor,
        "mailto": mailto,
    }


def journal_start_date(journal: dict, start_year: int) -> str:
    if journal.get('from_date'):
        return journal['from_date']
    if journal.get('added_on'):
        added = dt.date.fromisoformat(journal['added_on'])
        year, month = (added.year, added.month-1) if added.month>1 else (added.year-1,12)
        return dt.date(year, month, min(added.day, calendar.monthrange(year,month)[1])).isoformat()
    return f'{start_year}-01-01'


def fetch_crossref_journal_items(
    journal: dict[str, str],
    *,
    start_year: int,
    end_year: int,
    mailto: str,
) -> list[FeedItem]:
    if journal.get('include_created') == 'true':
        published = {k:v for k,v in journal.items() if k != 'include_created'}
        registered = dict(published, date_filter='created',
            date_fields='created,published-online,published-print,published',
            date_note='Collected using Crossref registration time. Publication and registration dates are reported separately.')
        return dedupe_items(
            fetch_crossref_journal_items(published,start_year=start_year,end_year=end_year,mailto=mailto)
            + fetch_crossref_journal_items(registered,start_year=start_year,end_year=end_year,mailto=mailto)
        )
    source = journal["source"]
    issn = journal["issn"]
    base_url = f"https://api.crossref.org/journals/{issn}/works"
    from_date = journal_start_date(journal, start_year)
    until_date = journal.get("until_date") or dt.datetime.now(RUN_TIMEZONE).date().isoformat()
    date_filter_map = {
        "pub": ("from-pub-date", "until-pub-date"),
        "published": ("from-pub-date", "until-pub-date"),
        "created": ("from-created-date", "until-created-date"),
        "deposit": ("from-deposit-date", "until-deposit-date"),
        "deposited": ("from-deposit-date", "until-deposit-date"),
    }
    date_filter = journal.get("date_filter", "pub")
    from_filter, until_filter = date_filter_map.get(
        date_filter,
        date_filter_map["pub"],
    )
    date_fields = [
        field.strip()
        for field in journal.get(
            "date_fields",
            "published-online,published-print,published,created",
        ).split(",")
        if field.strip()
    ]
    early_access_only = journal.get("early_access_only", "").lower() == "true"
    current_issue_only = journal.get("current_issue_only", "").lower() == "true"
    cursor = "*"
    rows = 1000
    collected: list[FeedItem] = []
    current_issue_candidates: list[tuple[tuple[int, int, int, str, str], tuple[str, str], FeedItem]] = []
    total_results: int | None = None
    fetched_count = 0

    while True:
        params = crossref_query_params(
            from_filter=from_filter,
            from_date=from_date,
            until_filter=until_filter,
            until_date=until_date,
            cursor=cursor,
            rows=rows,
            mailto=mailto,
        )
        url = base_url + "?" + urllib.parse.urlencode(params)
        headers = {
            "Accept": "application/json",
            "User-Agent": f"journal-rss-aggregator/1.0 (mailto:{mailto})",
        }
        raw = fetch_bytes(url, headers=headers, timeout=60, retries=3)
        data = json.loads(raw.decode("utf-8"))
        message = data.get("message", {})
        if not isinstance(message, dict):
            raise RuntimeError(f"Crossref returned an invalid response: {message}")
        if total_results is None:
            total_results = int(message.get("total-results") or 0)
        items = message.get("items") or []
        fetched_count += len(items)
        for item in items:
            if early_access_only and (item.get("volume") or item.get("issue")):
                continue
            if current_issue_only and not crossref_formal_issue_key(item):
                continue
            feed_item = crossref_item_to_feed_item(
                item,
                source=source,
                source_url=journal.get("homepage", base_url),
                date_fields=date_fields,
            )
            if feed_item and journal.get('date_note'):
                feed_item.description += '<p>' + html.escape(journal['date_note']) + '</p>'
            if feed_item and journal.get('publisher_link') == 'true':
                publisher_url = item.get('resource', {}).get('primary', {}).get('URL', '')
                if publisher_url.startswith(('https://', 'http://')):
                    feed_item.link = publisher_url
            if feed_item and current_issue_only:
                issue_key = crossref_formal_issue_key(item)
                if issue_key:
                    current_issue_candidates.append(
                        (
                            crossref_formal_issue_sort_key(item, feed_item.published),
                            issue_key,
                            feed_item,
                        )
                    )
            elif feed_item:
                collected.append(feed_item)

        if not items or fetched_count >= total_results:
            break
        next_cursor = message.get("next-cursor")
        if not next_cursor or next_cursor == cursor:
            break
        cursor = str(next_cursor)
        time.sleep(1.2)

    if current_issue_only:
        if not current_issue_candidates:
            return []
        target_issue_key = max(
            current_issue_candidates,
            key=lambda candidate: candidate[0],
        )[1]
        return [
            feed_item
            for _, issue_key, feed_item in current_issue_candidates
            if issue_key == target_issue_key
        ]

    return collected


def collect_parallel(
    jobs: Iterable[object],
    fetcher,
    *,
    label: str,
    workers: int,
) -> list[FeedItem]:
    items: list[FeedItem] = []
    jobs = list(jobs)
    if not jobs:
        return items

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {executor.submit(fetcher, job): job for job in jobs}
        done_count = 0
        errors = 0
        for future in concurrent.futures.as_completed(future_map):
            job = future_map[future]
            done_count += 1
            try:
                new_items = future.result()
                if new_items:
                    items.extend(new_items)
            except Exception as exc:  # noqa: BLE001 - continue other feeds.
                errors += 1
                log(f"[warn] {label} job failed: {job}: {exc}")
            if done_count % 20 == 0 or done_count == len(jobs):
                log(f"[info] {label}: {done_count}/{len(jobs)} feeds checked")
    from rss_health import record
    record(label, 'partial' if errors else 'ok', len(items), identities=[item.guid for item in items],
           detail=f'任务 {len(jobs)}；失败 {errors}')
    return items


def dedupe_items(items: Iterable[FeedItem]) -> list[FeedItem]:
    seen: set[str] = set()
    result: list[FeedItem] = []
    for item in items:
        key = item.guid or item.link or f"{item.source}:{item.title}"
        key = key.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def read_existing_feed_items(path: Path) -> list[FeedItem]:
    if not path.exists():
        return []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return []

    items: list[FeedItem] = []
    for element in root.findall("./channel/item"):
        source = child_text(element, "category")
        title = child_text(element, "title")
        if title.startswith(f"[{source}] "):
            title = title[len(source) + 3 :]
        link = child_text(element, "link")
        description = child_text(element, "description")
        published = parse_datetime(child_text(element, "pubDate"))
        guid = child_text(element, "guid")
        from journal_dates import NS
        dates = {local_name(node.tag): node.text or '' for node in element if node.tag.startswith('{' + NS + '}')}
        source_url = ""
        for child in list(element):
            if local_name(child.tag) == "source":
                source_url = child.attrib.get("url", "")
                break
        if source and title and link:
            items.append(
                FeedItem(
                    source=source,
                    title=title,
                    link=link,
                    description=description,
                    published=published,
                    guid=guid or link,
                    source_url=source_url,
                    dates=dates,
                )
            )
    return items


def preserve_failed_sources(
    new_items: list[FeedItem],
    output_path: Path,
    failed_sources: set[str],
) -> list[FeedItem]:
    if not failed_sources:
        return new_items
    existing_items = read_existing_feed_items(output_path)
    if not existing_items:
        return new_items
    preserved = [
        item for item in existing_items if item.source in failed_sources
    ]
    if preserved:
        log(
            "[info] preserved "
            f"{len(preserved)} existing items for failed sources: "
            f"{', '.join(sorted(failed_sources))}"
        )
    return new_items + preserved


def write_rss(
    items: list[FeedItem],
    output_path: Path,
    *,
    feed_title: str,
    feed_link: str,
    feed_description: str,
    max_items: int,
    prefix_item_titles: bool = True,
    feed_language: str = "zh-CN",
) -> int:
    from journal_dates import describe, append_metadata
    from rss_ops import write_json
    from rss_read_filter import is_journal_matter
    items = [item for item in items if not is_journal_matter(item.title)]
    dated = [item for item in items if item.dates]
    if dated:
        state_path = output_path.parent / 'research-data/journal-first-seen.json'
        state = json.loads(state_path.read_text('utf-8')) if state_path.exists() else {}
        now = dt.datetime.now(UTC).isoformat()
        for item in dated:
            key = item.guid or item.link
            first = state.setdefault(key, item.dates.get('first_seen', now))
            item.dates.setdefault('first_seen', first)
        write_json(state_path, state)
    items = sorted(
        items,
        key=lambda item: (parse_datetime(item.dates.get('publication', '')) or
                          parse_datetime(item.dates.get('first_seen', '')) or
                          item.published or dt.datetime(1900, 1, 1, tzinfo=UTC)),
        reverse=True,
    )[:max_items]

    ET.register_namespace("atom", "http://www.w3.org/2005/Atom")
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = feed_title
    ET.SubElement(channel, "link").text = feed_link
    ET.SubElement(channel, "description").text = feed_description
    ET.SubElement(channel, "language").text = feed_language
    ET.SubElement(channel, "lastBuildDate").text = email.utils.format_datetime(
        dt.datetime.now(UTC)
    )
    atom_link = ET.SubElement(channel, "{http://www.w3.org/2005/Atom}link")
    atom_link.set("href", feed_link)
    atom_link.set("rel", "self")
    atom_link.set("type", "application/rss+xml")

    for item in items:
        item_el = ET.SubElement(channel, "item")
        title = f"[{item.source}] {item.title}" if prefix_item_titles else item.title
        ET.SubElement(item_el, "title").text = title
        ET.SubElement(item_el, "link").text = item.link
        ET.SubElement(item_el, "guid", isPermaLink="false").text = item.guid or item.link
        ET.SubElement(item_el, "category").text = item.source
        description = describe(item.description, item.dates) if item.dates else item.description
        if description:
            ET.SubElement(item_el, "description").text = description
        publication = item.dates.get('publication', '')
        rss_date = (parse_datetime(publication) if len(publication) == 10 else None) if item.dates else item.published
        if rss_date:
            ET.SubElement(item_el, "pubDate").text = email.utils.format_datetime(
                rss_date
            )
        if item.dates:
            append_metadata(item_el, item.dates)
        if item.source_url:
            ET.SubElement(item_el, "source", url=item.source_url).text = item.source

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(rss)
    ET.indent(tree, space="  ")
    from rss_ops import write_feed
    write_feed(output_path, rss)
    return len(items)


def journal_item_limit(journal: dict[str, str | int], default: int) -> int:
    configured = journal.get("max_items")
    if configured is None:
        return default
    return min(default, max(1, int(configured)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-year", type=int, default=2020)
    parser.add_argument("--end-year", type=int, default=2026)
    parser.add_argument("--output", default="feed.xml")
    parser.add_argument("--feed-link", default="https://example.com/feed.xml")
    parser.add_argument("--max-items", type=int, default=5000)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument(
        "--crossref-mailto",
        default=os.environ.get("CROSSREF_MAILTO", "rss@example.com"),
        help="Email used for Crossref polite API requests.",
    )
    parser.add_argument(
        "--crossref-output-dir",
        default=None,
        help="Directory for separate Crossref journal feeds. Defaults to the main output directory.",
    )
    parser.add_argument(
        "--official-seen-state",
        default="official-feed-seen.json",
        help="Persistent identities previously observed in official publisher feeds.",
    )
    parser.add_argument(
        "--official-feed-config",
        default="official-feed-config.json",
        help="Publisher mirror configuration used for same-snapshot duplicate removal.",
    )
    args = parser.parse_args()

    all_items: list[FeedItem] = []
    failed_sources: set[str] = set()
    output_path = Path(args.output)

    log("[info] fetching dqxxkx current issue")
    from rss_health import record
    try:
        dqxxkx_items = parse_dqxxkx_current()
        all_items.extend(dqxxkx_items)
        log(f"[info] dqxxkx: {len(dqxxkx_items)} items")
        record('地球信息科学学报', 'ok', len(dqxxkx_items), identities=[item.guid for item in dqxxkx_items])
    except Exception as exc:  # noqa: BLE001
        log(f"[warn] dqxxkx failed: {exc}")
        failed_sources.add("地球信息科学学报")
        record('地球信息科学学报', 'preserved', detail=type(exc).__name__)

    log("[info] discovering ygxb periods")
    try:
        ygxb_periods = get_ygxb_periods(args.start_year, args.end_year)
        log(f"[info] ygxb: {len(ygxb_periods)} period feeds")
        all_items.extend(
            collect_parallel(
                ygxb_periods,
                fetch_ygxb_feed,
                label="ygxb",
                workers=args.workers,
            )
        )
    except Exception as exc:  # noqa: BLE001
        log(f"[warn] ygxb failed: {exc}")
        failed_sources.add("遥感学报")
        record('ygxb', 'preserved', detail=type(exc).__name__)

    ch_whu_jobs = [
        (year, issue)
        for year in range(args.start_year, args.end_year + 1)
        for issue in range(1, 13)
    ]
    log(f"[info] ch.whu: {len(ch_whu_jobs)} possible issue feeds")
    all_items.extend(
        collect_parallel(
            ch_whu_jobs,
            lambda job: fetch_ch_whu_feed(job[0], job[1]),
            label="ch.whu",
            workers=args.workers,
        )
    )

    all_items.extend(refresh_chxb(output_path))
    all_items.extend(refresh_geography_journals(output_path))
    all_items = preserve_failed_sources(all_items, output_path, failed_sources)
    final_items = dedupe_items(all_items)
    written_count = write_rss(
        final_items,
        output_path,
        feed_title="Journal RSS Aggregator",
        feed_link=args.feed_link,
        feed_description=COMBINED_FEED_DESCRIPTION,
        max_items=args.max_items,
    )
    log(
        f"[info] wrote {written_count} items to {args.output} "
        f"({len(final_items)} unique items collected)"
    )

    crossref_output_dir = (
        Path(args.crossref_output_dir)
        if args.crossref_output_dir
        else output_path.parent
    )
    official_seen_path = Path(args.official_seen_state)
    official_seen = load_official_seen(official_seen_path)
    official_mirror_paths = load_official_mirror_paths(Path(args.official_feed_config))
    refreshed_official_feeds: set[str] = set()
    for journal in CROSSREF_JOURNALS:
        from rss_health import record
        from rss_ops import write_json
        collection_status = 'ok'
        source = journal["source"]
        journal_output = crossref_output_dir / journal["output"]
        log(f"[info] crossref: fetching {source}")
        try:
            crossref_items = fetch_crossref_journal_items(
                journal,
                start_year=args.start_year,
                end_year=args.end_year,
                mailto=args.crossref_mailto,
            )
            log(f"[info] crossref: {source}: {len(crossref_items)} items")
        except Exception as exc:  # noqa: BLE001
            log(f"[warn] crossref failed for {source}: {exc}")
            collection_status = 'preserved'
            crossref_items = read_existing_feed_items(journal_output)
            if crossref_items:
                log(
                    f"[info] preserved {len(crossref_items)} existing "
                    f"{source} items from {journal_output}"
                )

        crossref_items = dedupe_items(crossref_items)
        record(journal['output'], collection_status, len(crossref_items),
               identities=[item.guid for item in crossref_items], detail=source)
        if journal.get('current_issue_only') != 'true':
            from journal_merge import merge_items
            # Retain earlier merged issue articles when the publisher advances to a new issue.
            crossref_items = merge_items(crossref_items, read_existing_feed_items(journal_output))
        official_url = OFFICIAL_FEED_URLS[journal["issn"]]
        if official_url not in refreshed_official_feeds:
            refreshed_official_feeds.add(official_url)
            try:
                mirror_path = official_mirror_paths.get(official_url)
                if mirror_path and mirror_path.exists():
                    raw_official_feed = mirror_path.read_bytes()
                    log(f"[info] official RSS snapshot: {mirror_path}")
                else:
                    raw_official_feed = fetch_bytes(
                        official_url,
                        headers={
                            "Accept": "application/rss+xml, application/xml, text/xml, */*",
                        },
                        timeout=60,
                        retries=2,
                    )
                current_identities = parse_official_feed_identity_keys(raw_official_feed)
                if current_identities:
                    official_seen.setdefault(official_url, set()).update(current_identities)
                    log(
                        f"[info] official RSS: {journal['issn']}: "
                        f"remembered {len(official_seen[official_url])} identities"
                    )
            except Exception as exc:  # noqa: BLE001 - retained history remains usable.
                log(f"[warn] official RSS failed for {official_url}: {exc}")

        before_official_filter = len(crossref_items)
        audit = []
        crossref_items = filter_official_duplicates(
            crossref_items,
            official_seen.get(official_url, set()),
            audit=audit, official_url=official_url,
        )
        write_json(crossref_output_dir/'duplicate-audit'/f"{journal['output']}.json", audit)
        removed_as_official = before_official_filter - len(crossref_items)
        if removed_as_official:
            log(
                f"[info] official priority: removed {removed_as_official} "
                f"duplicate {source} items"
            )
        item_limit = journal_item_limit(journal, args.max_items)
        if journal.get('current_issue_only') != 'true':
            item_limit = max(item_limit, len(crossref_items))
        crossref_written = write_rss(
            crossref_items,
            journal_output,
            feed_title=journal.get("feed_title", f"{source} RSS"),
            feed_link=journal["feed_link"],
            feed_description=(
                f"{source} current formal issue articles."
                if journal.get("current_issue_only", "").lower() == "true"
                else (
                    f"{source} articles from {journal_start_date(journal, args.start_year)} "
                    f"to the current run date."
                )
            ),
            max_items=item_limit,
            prefix_item_titles=False,
            feed_language="en",
        )
        log(f"[info] wrote {crossref_written} items to {journal_output}")
    save_official_seen(official_seen_path, official_seen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
