import unittest

from verify_live import metrics_in


class MetricsIn(unittest.TestCase):
    def test_a_histogram_and_a_counter_are_read_by_their_family(self):
        expr = 'histogram_quantile(0.95, sum by (le) (rate(server_requests_duration_bucket{namespace=~"x"}[5m])))'
        self.assertEqual(metrics_in(expr), {"server_requests_duration"})
        self.assertEqual(metrics_in('rate(lg_api_http_requests_total{namespace=~"x"}[5m])'), {"lg_api_http_requests_total"})

    def test_a_name_pattern_is_kept_whole(self):
        self.assertEqual(metrics_in('increase({__name__=~"langsmith_(a|b)_total",namespace=~"x"}[1h])'), {"~langsmith_(a|b)_total"})

    def test_mixed_case_names_are_read(self):
        self.assertEqual(metrics_in('max(ClickHouseAsyncMetrics_MaxPartCountForPartition{namespace=~"x"})'), {"ClickHouseAsyncMetrics_MaxPartCountForPartition"})


if __name__ == "__main__":
    unittest.main()
