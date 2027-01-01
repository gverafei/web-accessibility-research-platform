import unittest

from remediation_approaches import APPROACHES
from remediation_patch_safety import rejection_reason

NAV = ('<html><body><nav role="menubar"><div><a role="menuitem" href="/a">A</a></div>'
       '<a role="menuitem" href="/b">B</a><span>Logo</span></nav></body></html>')
REMOVE = {'action': 'remove_attribute', 'selector': 'nav', 'name': 'role'}


class CompositeRoleChildrenTests(unittest.TestCase):
    """ahrefs.com: removing role="menubar" left role="menuitem" links without their parent."""

    def reason(self, operations, operation=REMOVE, document=NAV):
        return rejection_reason(document, operation, APPROACHES[1], 'https://x.test/', {}, operations=operations)

    def test_removing_the_container_role_alone_is_rejected(self):
        reason = self.reason([REMOVE])
        self.assertIn('2 descendants with role menuitem', reason)

    def test_removing_it_with_the_child_roles_is_allowed(self):
        clear = {'action': 'remove_attribute', 'selector': 'a[role="menuitem"]', 'name': 'role'}
        self.assertIsNone(self.reason([REMOVE, clear]))

    def test_nested_owner_children_are_not_counted_twice(self):
        document = ('<html><body><nav role="menubar"><a role="menuitem" href="/a">A</a>'
                    '<ul role="menu"><li role="menuitem">x</li></ul></nav></body></html>')
        clear = {'action': 'remove_attribute', 'selector': 'nav > a', 'name': 'role'}
        self.assertIsNone(self.reason([REMOVE, clear], document=document))

    def test_containers_without_owned_children_are_unaffected(self):
        self.assertIsNone(self.reason([REMOVE], document='<html><body><nav role="menubar"><a href="/a">A</a></nav></body></html>'))


if __name__ == '__main__':
    unittest.main()
