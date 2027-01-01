import unittest
from unittest import mock

import cost_history


class CostHistoryTest(unittest.TestCase):
    def history(self, rows):
        cursor = mock.Mock(fetchall=mock.Mock(return_value=rows))
        connection = mock.Mock(cursor=mock.Mock(return_value=cursor))
        with mock.patch.object(cost_history, 'get_connection', return_value=connection):
            return cost_history.policy_history(), cursor

    def test_groups_mean_cost_and_time_by_policy_and_model(self):
        history, cursor = self.history([
            {'policy': 'P2', 'model': 'openai/gpt-6-luna', 'runs': 3, 'cost': 0.04567, 'seconds': 312.4},
            {'policy': 'P0', 'model': 'openai/gpt-6-luna', 'runs': 1, 'cost': 0.01, 'seconds': 60},
        ])
        self.assertEqual(history['P2']['openai/gpt-6-luna'], {'runs': 3, 'cost': 0.0457, 'seconds': 312})
        self.assertIn('P0', history)
        sql = cursor.execute.call_args[0][0]
        self.assertIn('total_cost_usd > 0', sql)  # cache-served runs would understate the cost
        self.assertIn('stopped', cursor.execute.call_args[0][1])

    def test_skips_rows_without_policy_or_model(self):
        history, _ = self.history([{'policy': 'null', 'model': 'm', 'runs': 1, 'cost': 1, 'seconds': 1},
                                   {'policy': 'P1', 'model': None, 'runs': 1, 'cost': 1, 'seconds': 1}])
        self.assertEqual(history, {})


if __name__ == '__main__':
    unittest.main()
