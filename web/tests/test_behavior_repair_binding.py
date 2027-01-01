import unittest

from bs4 import BeautifulSoup

from harness.html_tools import apply_repair_plan, bind_declared_element

PAGE = '<html><body><div class="tab" tabindex="0">A</div></body></html>'


class BehaviorRepairBindingTests(unittest.TestCase):
    """immortalproxy.com: `element is not defined` discarded the best candidate."""

    def test_element_names_each_node_of_the_declared_selector(self):
        script = "element.addEventListener('keydown', function(event) { if (event.key === 'Enter') element.click(); });"
        page, result = apply_repair_plan(PAGE, {'operations': [
            {'action': 'append_javascript', 'selector': 'div[class="tab"]', 'javascript': script}]})
        self.assertEqual(len(result['applied']), 1)
        text = BeautifulSoup(page, 'html.parser').script.string
        self.assertTrue(text.startswith('document.querySelectorAll("div[class=\\"tab\\"]").forEach(function (element) {'))
        self.assertIn(script, text)

    def test_scripts_that_declare_or_do_not_use_the_name_are_untouched(self):
        for script in ("const element = document.querySelector('.tab'); element.focus();",
                       "document.querySelectorAll('.tab').forEach(element => element.focus());",
                       "document.querySelectorAll('.tab').forEach((element, i) => element.focus());",
                       "document.querySelectorAll('.tab').forEach(function (element) { element.focus(); });",
                       "for (const element of document.querySelectorAll('.tab')) element.focus();",
                       "document.querySelector('.element').focus();"):
            self.assertEqual(bind_declared_element(script, '.tab'), script)
