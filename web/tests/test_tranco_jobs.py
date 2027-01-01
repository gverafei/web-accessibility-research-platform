"""Tranco studies in the harness worker (ported from SoftwareX test_jobs)."""
import unittest
from unittest.mock import Mock, patch

from jobs import advance_tranco_recovery, begin_tranco_attempt, finish_tranco_attempt


class TrancoRecoveryTests(unittest.TestCase):
    def full_top_stratum(self, retries):
        from tranco_sampling import sample_tranco
        ranking = [(rank, f"site-{rank}.example") for rank in range(1, 501)]
        candidates, strata = sample_tranco(ranking, "TEST123", "census", {"rank_1_1000": 500}, 500)
        for item in candidates:
            item["retry_count"] = retries
        failures = [{"id": i + 1, "url": item["url"], "error_message": "DNS failure"}
                    for i, item in enumerate(candidates[300:])]
        cursor = Mock()
        cursor.fetchone.return_value = {"candidates": candidates, "strata": strata,
                                       "list_id": "TEST123", "sampling_seed": "census"}
        cursor.fetchall.return_value = failures
        experiment = {"id": 71, "source_type": "tranco",
                      "urls": "\n".join(item["url"] for item in candidates)}
        return cursor, experiment

    def test_full_stratum_failed_candidates_get_one_controlled_retry(self):
        cursor, experiment = self.full_top_stratum(retries=0)
        with patch("jobs.fetch_pinned_standard_list") as fetch:
            self.assertTrue(advance_tranco_recovery(cursor, experiment))
        fetch.assert_not_called()
        deletes = [call.args[1][0] for call in cursor.execute.call_args_list
                   if call.args[0].startswith("DELETE FROM experiment_results")]
        self.assertEqual(deletes, list(range(1, 201)))
        self.assertTrue(any("status='queued'" in call.args[0]
                            for call in cursor.execute.call_args_list))

    def test_exhausted_full_stratum_keeps_failures_and_does_not_requeue(self):
        cursor, experiment = self.full_top_stratum(retries=1)
        original_urls = experiment["urls"]
        with patch("jobs.fetch_pinned_standard_list") as fetch:
            self.assertFalse(advance_tranco_recovery(cursor, experiment))
        fetch.assert_not_called()
        self.assertEqual(experiment["urls"], original_urls)
        self.assertFalse(any(call.args[0].lstrip().startswith(("DELETE", "UPDATE"))
                             for call in cursor.execute.call_args_list))

    def test_tranco_attempt_start_is_persisted_before_evaluation(self):
        cursor = Mock(lastrowid=77)
        cursor.fetchone.return_value = {"number": 2}
        self.assertEqual(begin_tranco_attempt(cursor, 130, "https://example.com/", "start"), 77)
        self.assertEqual(cursor.execute.call_count, 2)
        self.assertEqual(cursor.execute.call_args.args[1],
                         (130, "https://example.com/", 3, "start"))

    def test_failed_tranco_attempt_keeps_time_and_error(self):
        cursor = Mock()
        finish_tranco_attempt(cursor, 77, {
            "status": "failed", "error": "net::ERR_NAME_NOT_RESOLVED",
            "execution_seconds": 12.0,
        }, 14.5, "end")
        params = cursor.execute.call_args.args[1]
        self.assertEqual(params[0], "failed")
        self.assertEqual(params[2:5], (14.5, 12.0, "dns_resolution"))
        self.assertEqual(params[-1], 77)


if __name__ == "__main__":
    unittest.main()
