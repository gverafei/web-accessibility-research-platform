import unittest
import harness  # noqa: F401
from bs4 import BeautifulSoup


class DrawingMarkupTest(unittest.TestCase):
    def test_a_drawing_keeps_its_spaces_and_the_order_of_its_attributes(self):
        svg = '<svg width="10" class="logo">\n  <defs>\n    <style>\n .a{}</style>\n  </defs>\n  <path d="M0" class="a"></path>\n</svg>'
        html = f'<div>\n\t<a title="t" href="/">{svg}</a></div>'
        self.assertEqual(str(BeautifulSoup(html, 'html.parser')), f'<div>\n<a href="/" title="t">{svg}</a></div>')


if __name__ == '__main__':
    unittest.main()
