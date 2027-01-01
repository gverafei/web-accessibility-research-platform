"""Does a whole-document regeneration (P3, P4) fit what a model writes?

A regeneration must write every text item, link and image of the page again. On large portals
the model summarizes instead, far below its output limit, and the safeguards reject the
candidate for lost content (taobao kept 127 of 2,181 words, sohu 14 % of its text, qq 14 %),
while the attempt consumed the run's time budget. The estimate below is the number of output
tokens needed only to carry the source content; markup comes on top.

Calibration (Luna light, Dec 2026): lencr.org needed ~2,100 tokens and kept 99.5 % of its text;
every page from ~9,800 tokens up lost most of it (hostinger 9,800: 43 %; qq 29,000: 14 %;
aol 33,000: 35 %; sohu 51,000: 14 %; taobao 75,000: 4 %). P3 and P4 are offered only below
MAX_CONTENT_TOKENS, set between the last success and the first failure; recalibrate as
regenerations by the strongest worker are measured.
"""
import re
from bs4 import BeautifulSoup

VERSION = 'regeneration-size-v1'
MAX_CONTENT_TOKENS = 6000
CJK = re.compile(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]')


def estimate(html):
    soup = BeautifulSoup(html or '', 'html.parser')
    for node in soup(['script', 'style', 'noscript', 'template', 'svg']):
        node.decompose()
    text = soup.get_text(' ', strip=True)
    cjk = len(CJK.findall(text))
    links = {a['href'] for a in soup.find_all('a', href=True)
             if not a['href'].startswith(('#', 'javascript:'))}
    images = {img.get('src') for img in soup.find_all('img') if img.get('src')}
    # About 4 characters per token for alphabetic text, one per CJK character; a link costs
    # its URL (about 3 characters per token) plus its anchor markup; an image its tag.
    tokens = round((len(text) - cjk) / 4 + cjk + sum(len(u) for u in links) / 3 + len(links) * 8 + len(images) * 30)
    return {'version': VERSION, 'estimated_content_tokens': tokens, 'limit': MAX_CONTENT_TOKENS,
            'fits': tokens <= MAX_CONTENT_TOKENS, 'text_characters': len(text), 'cjk_characters': cjk,
            'links': len(links), 'images': len(images)}
