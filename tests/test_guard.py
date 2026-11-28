from __future__ import annotations

import unittest
from unittest import mock

from linfix import config, guard, proxyprobe


class GuardTests(unittest.TestCase):
    def test_count(self) -> None:
        lines = [
            "2026-11-20 CF proxy failed for DC2",
            "cf proxy FAILED for DC4",
            "WS pool unavailable",
            "no fallback",
        ]
        self.assertEqual(guard.count_cf_failures(lines), 2)

    def test_trip_only_when_tls_broken(self) -> None:
        self.assertTrue(guard.should_trip(20, 20, tls_ok=False))
        self.assertFalse(guard.should_trip(20, 20, tls_ok=True))
        self.assertFalse(guard.should_trip(19, 20, tls_ok=False))
        self.assertFalse(guard.should_trip(100, 0, tls_ok=False))

    def test_evaluate_disabled(self) -> None:
        state = guard.evaluate(
            ["CF proxy failed"] * 30,
            threshold=20,
            tls_ok=False,
            enabled=False,
        )
        self.assertEqual(state.failures, 30)
        self.assertFalse(state.tripped)

    def test_evaluate_trips(self) -> None:
        state = guard.evaluate(
            ["CF proxy failed"] * 21,
            threshold=20,
            tls_ok=False,
            window_seconds=60,
        )
        self.assertTrue(state.tripped)
        self.assertEqual(state.window_seconds, 60)


    def test_watchdog_restarts_after_two_failures(self) -> None:
        cfg = config.Config(guard=config.GuardConfig(enabled=True, tgws_watchdog=True))
        event = {"tgws_watchdog": {"network_signature": guard._network_signature(), "failures": 1, "restart_times": []}}
        probe = mock.Mock(return_value=proxyprobe.ProxyProbe(False, "timeout", 100, "таймаут"))
        restart = mock.Mock(return_value=mock.Mock(returncode=0))
        with mock.patch.object(guard, "load_event", return_value=event),              mock.patch.object(guard, "_save_event"),              mock.patch.object(guard, "_tgws_user_active", return_value=True),              mock.patch.object(guard, "tgws") as tgws_mock:
            tgws_mock.UNIT_NAME = "tgwsproxy"
            report, extra = guard._check_tgws_watchdog(cfg, home="/tmp", event=event, probe_fn=probe, restart_fn=restart)
        self.assertIsNotNone(report)
        self.assertTrue(report.watchdog_restarted)
        self.assertEqual(extra["tgws_watchdog"]["failures"], 0)
        restart.assert_called_once()

    def test_watchdog_respects_restart_limit(self) -> None:
        cfg = config.Config(guard=config.GuardConfig(enabled=True, tgws_watchdog=True))
        now = 1000.0
        event = {"tgws_watchdog": {"network_signature": guard._network_signature(), "failures": 1, "restart_times": [900.0, 950.0, 980.0]}}
        probe = mock.Mock(return_value=proxyprobe.ProxyProbe(False, "timeout", 100, "таймаут"))
        restart = mock.Mock(return_value=mock.Mock(returncode=0))
        with mock.patch.object(guard.time, "time", return_value=now),              mock.patch.object(guard, "_tgws_user_active", return_value=True),              mock.patch.object(guard, "tgws") as tgws_mock:
            tgws_mock.UNIT_NAME = "tgwsproxy"
            report, _extra = guard._check_tgws_watchdog(cfg, home="/tmp", event=event, probe_fn=probe, restart_fn=restart)
        self.assertIsNotNone(report)
        self.assertFalse(report.watchdog_restarted)
        self.assertIn("лимит", report.detail)
        restart.assert_not_called()


if __name__ == "__main__":
    unittest.main()
