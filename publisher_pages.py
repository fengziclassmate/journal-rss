"""Recover publisher articles from verified semantic homepage metadata."""
import datetime as dt
import email.utils
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup

from journal_dates import DC, append_metadata
from source_response import SourceResponseError, validate_response

ISSUE_NOTICE = re.compile(r'《[^》]+》\d{4}年总目录|关于图件规范')


def geography_issue_feed(raw, spec):
    """Read the common issue template used by the four geography journals."""
    page = spec['publisher_page']
    validate_response(raw, page)
    soup = BeautifulSoup(raw, 'html.parser', from_encoding='utf-8')
    name = spec.get('publisher_title', spec['name'])
    issue = soup.select_one('.n-j-q')
    if not soup.title or name not in soup.title.get_text(strip=True) or not issue:
        raise SourceResponseError(f'Unexpected issue page for {name}')
    heading = ' '.join(issue.stripped_strings)
    date = re.search(r'刊出日期\s*[:：]\s*(\d{4}-\d{2}-\d{2})', heading)
    if date:
        published = dt.date.fromisoformat(date[1])
    else:
        date = re.search(r'Published:\s*(\d{1,2} [A-Za-z]+ \d{4})', heading)
        if not date:
            raise SourceResponseError(f'Missing issue date for {name}')
        published = dt.datetime.strptime(date[1], '%d %B %Y').date()

    rss = ET.Element('rss', version='2.0')
    channel = ET.SubElement(rss, 'channel')
    ET.SubElement(channel, 'title').text = name
    ET.SubElement(channel, 'link').text = page
    ET.SubElement(channel, 'description').text = heading
    seen = set()
    for block in soup.select('li.noselectrow .article-l'):
        anchor = block.select_one('.j-title-1 a[href]')
        if not anchor:
            raise SourceResponseError(f'Missing article link for {name}')
        title = ' '.join(anchor.get_text(' ', strip=True).split())
        if ISSUE_NOTICE.fullmatch(title):
            continue
        url = urllib.parse.urljoin(page, anchor['href'])
        if not title or urllib.parse.urlsplit(url).hostname != urllib.parse.urlsplit(page).hostname:
            raise SourceResponseError(f'Unexpected article in {name}')
        # These pages may also list CSTR identifiers. Use the article DOI only.
        text = ' '.join([url] + [n.get_text(strip=True) for n in block.select('.j-doi')])
        match = re.search(re.escape(spec['doi_prefix']) + r'[\w.-]+', text, re.I)
        if not match:
            raise SourceResponseError(f'Unverified DOI for {name}: {title}')
        doi = match[0].lower().rstrip('.')
        if doi in seen:
            continue
        seen.add(doi)
        item = ET.SubElement(channel, 'item')
        ET.SubElement(item, 'title').text = title
        ET.SubElement(item, 'link').text = url
        ET.SubElement(item, 'guid', isPermaLink='false').text = 'doi:' + doi
        ET.SubElement(item, '{'+DC+'}identifier').text = 'doi:' + doi
        parts = []
        for selector in ('.j-author', '.j-volumn', '.j-abstract'):
            node = block.select_one(selector)
            if node:
                value = ' '.join(node.get_text(' ', strip=True).split())
                parts.append(html.escape(value))
                if selector == '.j-author':
                    for author in value.split(','):
                        if author.strip():
                            ET.SubElement(item, '{'+DC+'}creator').text = author.strip()
        parts.append('DOI: ' + doi)
        ET.SubElement(item, 'description').text = '<br/>'.join(parts)
        append_metadata(item, {'publication': published.isoformat(), 'publication_source': 'publisher issue date'})
        ET.SubElement(item, 'source', url=page).text = name
    if not seen:
        raise SourceResponseError(f'No articles on the {name} issue page')
    return ET.tostring(rss, encoding='utf-8', xml_declaration=True)


def buildings_cities_feed(raw, spec):
    url = spec['publisher_page']
    validate_response(raw, url)
    soup = BeautifulSoup(raw, 'html.parser', from_encoding='utf-8')
    if (not soup.title or not re.search(r'Buildings\s*(?:&|and)\s*Cities', soup.title.get_text(), re.I)
            or '2632-6655' not in soup.get_text()):
        raise SourceResponseError('Unexpected Buildings & Cities publisher page')
    rss = ET.Element('rss', version='2.0')
    channel = ET.SubElement(rss, 'channel')
    ET.SubElement(channel, 'title').text = spec['name']
    ET.SubElement(channel, 'link').text = url
    ET.SubElement(channel, 'description').text = 'Articles and publication dates from the official journal homepage.'
    seen = set()
    for anchor in soup.find_all('a', href=True):
        link = urllib.parse.urlsplit(urllib.parse.urljoin(url, anchor['href']))
        match = re.fullmatch(r'/(?:en/)?articles/(10\.5334/bc\.\d+)/?', link.path)
        if link.hostname != 'journal-buildingscities.org' or not match or match[1] in seen:
            continue
        title = ' '.join(anchor.get_text(' ', strip=True).split())
        if not title:
            continue
        row = anchor.parent
        while row is not None and row.find('time') is None:
            row = row.parent
        if row is None:
            continue
        article_ids = {a.get('href') for a in row.find_all('a', href=True)
                       if re.search(r'/articles/10\.5334/bc\.\d+', a['href'])}
        if len(article_ids) != 1:
            continue
        dates = {time.get('datetime') for time in row.find_all('time')}
        if len(dates) != 1:
            raise SourceResponseError('Ambiguous publisher article date')
        try:
            value = dates.pop()
            published = dt.date.fromisoformat(value) if len(value) == 10 else dt.datetime.fromisoformat(value).date()
        except (TypeError, ValueError) as error:
            raise SourceResponseError('Invalid publisher article publication date') from error
        if spec.get('crossref_from') and published < dt.date.fromisoformat(spec['crossref_from']):
            continue
        item = ET.SubElement(channel, 'item')
        ET.SubElement(item, 'title').text = title
        ET.SubElement(item, 'link').text = urllib.parse.urlunsplit(link)
        ET.SubElement(item, 'guid', isPermaLink='false').text = 'doi:' + match[1]
        ET.SubElement(item, '{'+DC+'}identifier').text = 'doi:' + match[1]
        address = row.find('address')
        if address:
            for author in address.get_text(' ', strip=True).split(','):
                if author.strip():
                    ET.SubElement(item, '{'+DC+'}creator').text = author.strip()
        append_metadata(item, {'publication': published.isoformat(), 'publication_source': 'publisher-page'})
        ET.SubElement(item, 'pubDate').text = email.utils.format_datetime(
            dt.datetime.combine(published, dt.time(), tzinfo=dt.timezone.utc))
        ET.SubElement(item, 'source', url=url).text = 'Buildings & Cities official homepage'
        seen.add(match[1])
    if not seen:
        raise SourceResponseError('Publisher homepage has no valid article rows')
    return ET.tostring(rss, encoding='utf-8', xml_declaration=True)
