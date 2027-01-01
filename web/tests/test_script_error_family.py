import unittest

from harness.functional_regression import evaluate


def transport(*errors):
    return {'script_errors': list(errors), 'visible': {}}


def reasons(original, candidate):
    return evaluate([transport(*original)], transport(*candidate), {}, {})['reasons']


class ScriptErrorFamilyTest(unittest.TestCase):
    MUTED = "Cannot read properties of null (reading 'muted')"
    PAUSE = "Cannot read properties of null (reading 'pause')"

    def test_another_property_of_the_same_failure_is_not_new(self):
        self.assertNotIn('script_errors_introduced', reasons([self.MUTED], [self.PAUSE]))

    def test_the_failure_is_new_when_the_original_has_none(self):
        self.assertIn('script_errors_introduced', reasons([], [self.PAUSE]))

    def test_a_different_error_is_still_introduced(self):
        for message in ('this.querySelectorAll is not a function', "Cannot read properties of undefined (reading 'x')"):
            self.assertIn('script_errors_introduced', reasons([self.MUTED], [message]))


    def test_a_challenge_widget_without_network_is_not_an_error_of_the_page(self):
        self.assertNotIn('script_errors_introduced', reasons([], ['reCAPTCHA Timeout (b)']))
        self.assertIn('script_errors_introduced', reasons([], ['reCAPTCHA has already been rendered in this element']))


if __name__ == '__main__':
    unittest.main()
