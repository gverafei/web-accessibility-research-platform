import unittest

from remediation_patch_safety import rejection_reason

DOC = ('<nav><ul class="m" role="menubar"><li role="none" class="i"><a href="/a">A</a></li>'
       '<li role="none" class="i"><a href="/b">B</a></li></ul></nav>')
REMOVE = {'action': 'remove_attribute', 'selector': '.m', 'name': 'role'}


class ListRoleChildrenTest(unittest.TestCase):
    def reason(self, operations):
        return rejection_reason(DOC, REMOVE, {}, 'https://x.test/', '{}', operations=operations)

    def test_children_left_with_role_none_reject_the_removal(self):
        self.assertIn('role="none"', self.reason([REMOVE]))

    def test_children_cleared_in_the_same_patch_are_accepted(self):
        clear = {'action': 'remove_attribute', 'selector': '.m > li', 'name': 'role'}
        self.assertIsNone(self.reason([REMOVE, clear]))

    def test_children_set_to_listitem_are_accepted(self):
        clear = {'action': 'set_attribute', 'selector': '.i', 'name': 'role', 'value': 'listitem'}
        self.assertIsNone(self.reason([REMOVE, clear]))

    def test_plain_children_need_nothing(self):
        doc = '<ul class="m" role="menubar"><li><a href="/a">A</a></li></ul>'
        self.assertIsNone(rejection_reason(doc, REMOVE, {}, 'https://x.test/', '{}', operations=[REMOVE]))


if __name__ == '__main__':
    unittest.main()
