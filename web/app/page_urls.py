"""URL resolution for text found in real pages.

The standard urljoin raises on a malformed host, and one such string in an
inline script stopped the whole remediation of physgun.com ("Invalid IPv6 URL"). Here the
malformed text stays recognizable and the result can always be split.
"""
from urllib.parse import quote, urljoin as _urljoin, urlsplit


def urljoin(base, url, allow_fragments=True):
    try:
        return _urljoin(base, url, allow_fragments)
    except ValueError:
        pass
    try:
        joined = _urljoin(base, str(url).replace('[', '%5B').replace(']', '%5D'), allow_fragments)
        urlsplit(joined)
        return joined
    except ValueError:
        return 'invalid:' + quote(str(url), safe='')
