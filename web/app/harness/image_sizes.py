"""Serve the captured size of a picture that a candidate requests in another size.

The frozen copy holds only the sizes the browser downloaded. A regenerated page may point to another
size of the same picture: the live site shows it and the frozen copy shows it broken (time.com #422,
24 of 28 pictures, all of them available live on 24 Dec 2026). Off unless the run asks for it.

Only the same picture is served, and every substitution is recorded with its kind:
- ``declared``: the original page offers that address as a size of a captured picture;
- ``altered``: same host and path, but the model changed the size, quality or crop. The live site may
  not accept it, so a study can report these apart.
Any other missing address stays missing.
"""
import re
from urllib.parse import parse_qsl, quote, urljoin, urlsplit

from bs4 import BeautifulSoup
from resource_srcset import candidates

VERSION = 'captured-image-sizes-v1'
# Query fields that ask for a rendition of a picture, never for a different picture.
RENDITION = frozenset('w width h height q quality dpr crop fit auto format fm rect ar resize size sz'.split())
CROP = frozenset(('crop', 'rect', 'ar', 'fit'))
CSS_URL = re.compile(r'url\(\s*[\'"]?([^\)\'"]+)[\'"]?\s*\)')


def _absolute(value, origin):
    value = urljoin(origin, value.strip())
    return quote(value, safe="%/:=&?~#+!$,;'@()*[]|") if value.startswith(('http://', 'https://')) else None


def _set(node, origin):
    values = [node.get('src') or '', node.get('data-src') or '']
    for name in ('srcset', 'data-srcset'):
        values += [entry[0] if isinstance(entry, (tuple, list)) else entry for entry in candidates(node.get(name) or '')]
    return [url for url in (_absolute(value, origin) for value in values if value) if url]


def requested(document, origin):
    """Addresses of the pictures a document can request, in order."""
    soup = BeautifulSoup(document, 'html.parser')
    found = [url for node in soup.find_all(['img', 'source']) if node.parent.name not in ('video', 'audio')
             for url in _set(node, origin)]
    styles = [node.get('style') for node in soup.find_all(style=True)] + [node.get_text() for node in soup.find_all('style')]
    found += [_absolute(value, origin) for text in styles for value in CSS_URL.findall(text)]
    return list(dict.fromkeys(url for url in found if url))


def _declared(document, origin):
    """Every address the original offers for a picture, with the other sizes offered beside it."""
    offered = {}
    for image in BeautifulSoup(document, 'html.parser').find_all('img'):
        nodes = [image]
        if image.parent.name == 'picture':
            nodes += image.parent.find_all('source')
        sizes = list(dict.fromkeys(url for node in nodes for url in _set(node, origin)))
        for url in sizes:
            offered.setdefault(url, sizes)
    return offered


def _identity(url):
    """Host, path and the query fields that choose the picture itself."""
    parts = urlsplit(url)
    return parts.scheme, parts.netloc, parts.path, tuple(sorted(
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key.lower() not in RENDITION))


def _width(url):
    for key, value in parse_qsl(urlsplit(url).query):
        if key.lower() in ('w', 'width') and value.isdigit():
            return int(value)
    return 0


def _crop(url):
    # A crop position after the proportion does not change the picture's proportion.
    return tuple(sorted((key.lower(), re.split(r'[,|]', value)[0]) for key, value in parse_qsl(urlsplit(url).query)
                        if key.lower() in CROP))


def _closest(url, options):
    """Same crop first; then the smallest size that is large enough, or else the largest one."""
    wanted = _width(url)
    return min(options, key=lambda option: (_crop(option) != _crop(url), _width(option) < wanted,
                                            abs(_width(option) - wanted), option))


def substitutions(document, original, origin, captured):
    """[{'url', 'served', 'kind'}] for the pictures of ``document`` missing from ``captured`` addresses."""
    captured = set(captured)
    missing = [url for url in requested(document, origin) if url not in captured]
    if not missing:
        return []
    offered = _declared(original, origin)
    same = {}
    for url in captured:
        same.setdefault(_identity(url), []).append(url)
    result = []
    for url in missing:
        options = [size for size in offered.get(url, ()) if size in captured]
        kind = 'declared'
        if not options:
            options = same.get(_identity(url), [])
            kind = 'declared' if url in offered else 'altered'
        if options:
            result.append({'url': url, 'served': _closest(url, options), 'kind': kind})
    return result
