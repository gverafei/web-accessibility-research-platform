"""Drawings (svg) keep their exact markup when the platform writes a page back.

Beautiful Soup joins the spaces between tags and sorts the attributes. A script that inserts the
drawing of a logo first looks for the same one, character by character; after the rewriting it did
not find it, and the copy showed the logo twice (uaq.mx). The rest of the page is written as before.
"""
from bs4.builder import HTMLTreeBuilder
from bs4.formatter import Formatter


def install():
    if getattr(Formatter, 'keeps_drawings', False):
        return
    HTMLTreeBuilder.DEFAULT_PRESERVE_WHITESPACE_TAGS = {*HTMLTreeBuilder.DEFAULT_PRESERVE_WHITESPACE_TAGS, 'svg'}
    sort = Formatter.attributes

    def attributes(self, tag):
        ordered = sort(self, tag)
        if len(ordered) < 2 or not (tag.name == 'svg' or tag.find_parent('svg')):
            return ordered
        values = dict(ordered)
        return [(name, values[name]) for name in tag.attrs]

    Formatter.attributes = attributes
    Formatter.keeps_drawings = True
