"""Тесты linfix.api: start_tgws / start_zapret."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from linfix import api, tgws, util
from linfix.config import Config


def _cp(stdout: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


class StartTgwsTests(unittest.TestCase):
    def test_starts(self) -> None:
        with patch("linfix.api.util.run", return_value=_cp()) as run:
            code, _ = api.start_tgws(Config())
        self.assertEqual(code, api.EXIT_OK)
        run.assert_called_once_with(
            ["systemctl", "--user", "start", "tgwsproxy"], check=False, timeout=30
        )

    def test_start_error(self) -> None:
        with patch("linfix.api.util.run", return_value=_cp("", 1)):
            code, msg = api.start_tgws(Config())
        self.assertEqual(code, api.EXIT_ERROR)
        self.assertIn("tgwsproxy", msg)


class RotationTests(unittest.TestCase):
    """Источник доменов ротации TgWsProxy: пользовательские или GitHub."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.config = self.root / "config.json"
        tgws.write_default_config(self.config, 1080, "127.0.0.1")
        for name, value in (
            ("find_config_path", self.config),
            ("rotation_file", self.root / "tgws-rotation.json"),
            ("effective_mode", tgws.MODE_CLI),
        ):
            patcher = patch(f"linfix.api.tgws.{name}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch(
            "linfix.api.state.load_state",
            return_value=SimpleNamespace(domains=["one.co.uk", "two.co.uk"]),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_get_user_mode(self) -> None:
        tgws.update_config(self.config, {"cfproxy_user_domain": ["pclead.co.uk"]})
        code, payload = api.get_tgws_rotation()
        self.assertEqual(code, api.EXIT_OK)
        self.assertEqual(payload["mode"], api.ROTATION_USER)
        self.assertEqual(payload["domains"], ["pclead.co.uk"])
        self.assertFalse(payload["auto"])

    def test_get_github_mode(self) -> None:
        code, payload = api.get_tgws_rotation()
        self.assertEqual(code, api.EXIT_OK)
        self.assertEqual(payload["mode"], api.ROTATION_GITHUB)
        self.assertEqual(payload["domains"], ["one.co.uk", "two.co.uk"])
        self.assertTrue(payload["auto"])

    def test_switch_to_github_saves_user_domains_and_restarts(self) -> None:
        tgws.update_config(
            self.config,
            {"cfproxy_user_domain": ["pclead.co.uk", "offshor.co.uk"]},
        )
        with patch("linfix.api.tgws.install_user_unit", return_value=(Path("/tmp/unit"), True)), patch(
            "linfix.api.util.run", return_value=_cp()
        ) as run:
            code, payload = api.set_tgws_rotation(Config(), api.ROTATION_GITHUB)
        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["restarted"])
        self.assertEqual(tgws.load_json_config(self.config)["cfproxy_user_domain"], [])
        self.assertEqual(tgws.load_rotation_domains(), ["pclead.co.uk", "offshor.co.uk"])
        run.assert_any_call(
            ["systemctl", "--user", "restart", "tgwsproxy"], check=False, timeout=60
        )

    def test_switch_to_user_restores_saved_domains(self) -> None:
        tgws.save_rotation_domains(["cakeisalie.co.uk"])
        with patch("linfix.api.tgws.install_user_unit", return_value=(Path("/tmp/unit"), True)), patch(
            "linfix.api.util.run", return_value=_cp()
        ):
            code, payload = api.set_tgws_rotation(Config(), api.ROTATION_USER)
        self.assertEqual(code, api.EXIT_OK)
        self.assertEqual(
            tgws.load_json_config(self.config)["cfproxy_user_domain"], ["cakeisalie.co.uk"]
        )
        self.assertEqual(payload["domains"], ["cakeisalie.co.uk"])

    def test_switch_to_user_without_domains_is_usage_error(self) -> None:
        code, payload = api.set_tgws_rotation(Config(), api.ROTATION_USER)
        self.assertEqual(code, api.EXIT_USAGE)
        self.assertFalse(payload["ok"])


class StartZapretTests(unittest.TestCase):
    def setUp(self) -> None:
        # Не зависим от того, идёт ли blockcheck на машине разработчика.
        for name, value in (("running", {}), ("stray_processes", [])):
            patcher = patch(f"linfix.api.blockcheck.{name}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_restart_fails_when_unit_missing(self) -> None:
        info = SimpleNamespace(found=False, service="zapret")
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run", return_value=_cp("inactive")
        ), patch(
            "linfix.api.util.run_helper", return_value=(5, {"error": "Unit zapret.service not found"})
        ):
            code, msg = api.start_zapret(Config())
        self.assertEqual(code, 5)
        self.assertIn("zapret", msg)

    def test_already_active(self) -> None:
        info = SimpleNamespace(found=True, service="zapret2")
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run", return_value=_cp("active")
        ) as run:
            code, _ = api.start_zapret(Config())
        self.assertEqual(code, api.EXIT_OK)
        run.assert_called_once_with(["systemctl", "is-active", "zapret2"], check=False, timeout=10)

    def test_restart_ok(self) -> None:
        info = SimpleNamespace(found=True, service="zapret2")
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run", return_value=_cp("inactive")
        ), patch(
            "linfix.api.util.run_helper", return_value=(0, {"ok": True})
        ) as run_helper:
            code, _ = api.start_zapret(Config())
        self.assertEqual(code, api.EXIT_OK)
        run_helper.assert_called_once_with("zapret.restart", ["--service", "zapret2"])

    def test_restart_error(self) -> None:
        info = SimpleNamespace(found=True, service="zapret2")
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run", return_value=_cp("inactive")
        ), patch(
            "linfix.api.util.run_helper", return_value=(5, {"ok": False, "error": "no rights"})
        ):
            code, msg = api.start_zapret(Config())
        self.assertEqual(code, 5)
        self.assertEqual(msg, "no rights")

    def test_restart_error_no_rights(self) -> None:
        info = SimpleNamespace(found=True, service="zapret2")
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run", return_value=_cp("inactive")
        ), patch(
            "linfix.api.util.run_helper", side_effect=util.NetfixError("no rights")
        ):
            code, msg = api.start_zapret(Config())
        self.assertEqual(code, api.EXIT_NO_RIGHTS)
        self.assertIn("no rights", msg)


class StopRestartZapretTests(unittest.TestCase):
    def _info(self, **overrides):
        base = dict(
            found=True, service="zapret2", active=True, pid=1234, install_dir="/opt/zapret2"
        )
        base.update(overrides)
        return SimpleNamespace(**base)

    def test_stop_when_already_stopped_is_noop(self) -> None:
        info = self._info(active=False, pid=None)
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run_helper"
        ) as run_helper:
            code, msg = api.stop_zapret(Config())
        self.assertEqual(code, api.EXIT_OK)
        self.assertIn("уже остановлена", msg)
        run_helper.assert_not_called()

    def test_stop_active_uses_helper(self) -> None:
        info = self._info()
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run_helper", return_value=(0, {"ok": True})
        ) as run_helper, patch("linfix.api.util.run", return_value=_cp("inactive")), patch(
            "linfix.api.zapret.find_nfqws_processes", return_value=[]
        ), patch("linfix.api.time.sleep"):
            code, msg = api.stop_zapret(Config())
        self.assertEqual(code, api.EXIT_OK)
        self.assertIn("остановлена", msg)
        run_helper.assert_called_once_with("zapret.stop", ["--service", "zapret2"])

    def test_restart_after_stop_works_via_helper(self) -> None:
        info = self._info(active=False, pid=None)
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run_helper", return_value=(0, {"ok": True})
        ) as run_helper, patch("linfix.api.util.run", return_value=_cp("active")), patch(
            "linfix.api.zapret.find_nfqws_processes", return_value=[(1, ["/opt/zapret2/nfq2/nfqws2"])]
        ):
            code, msg = api.restart_zapret(Config())
        self.assertEqual(code, api.EXIT_OK)
        self.assertIn("restarted zapret2", msg)
        run_helper.assert_called_once_with("zapret.restart", ["--service", "zapret2"])

    def test_restart_not_installed(self) -> None:
        info = self._info(found=False, active=False, pid=None, service="")
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run_helper"
        ) as run_helper:
            code, msg = api.restart_zapret(Config())
        self.assertEqual(code, api.EXIT_NOT_INSTALLED)
        self.assertEqual(msg, "zapret не найден")
        run_helper.assert_not_called()

    def test_restart_helper_error(self) -> None:
        info = self._info(active=False, pid=None)
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run_helper", return_value=(5, {"ok": False, "state": "inactive"})
        ):
            code, msg = api.restart_zapret(Config())
        self.assertEqual(code, 5)
        self.assertEqual(msg, "inactive")


class InstallZapret2Tests(unittest.TestCase):
    def test_already_installed(self) -> None:
        info = SimpleNamespace(
            found=True, service="zapret2", install_dir="/opt/zapret2", active=True
        )
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run_helper"
        ) as run_helper:
            code, payload = api.install_zapret2(Config())
        self.assertEqual(code, api.EXIT_OK)
        run_helper.assert_not_called()
        self.assertTrue(payload["installed"])

    def test_install_via_helper(self) -> None:
        missing = SimpleNamespace(found=False, service="", install_dir="", active=False)
        found = SimpleNamespace(
            found=True, service="zapret2", install_dir="/opt/zapret2", active=True
        )
        with patch(
            "linfix.api.zapret.detect_zapret", side_effect=[missing, found]
        ), patch("linfix.api.util.run_helper", return_value=(0, {"ok": True})) as run_helper:
            code, payload = api.install_zapret2(Config())
        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["installed"])
        self.assertEqual(payload["service"], "zapret2")
        run_helper.assert_called_once_with(
            "zapret.install_easy",
            ["--service", "zapret2", "--git-url", api.ZAPRET2_GIT_URL],
            timeout=1800,
        )

    def test_install_without_rights(self) -> None:
        missing = SimpleNamespace(found=False, service="", install_dir="")
        with patch("linfix.api.zapret.detect_zapret", return_value=missing), patch(
            "linfix.api.util.run_helper", side_effect=util.NetfixError("no rights")
        ):
            code, payload = api.install_zapret2(Config())
        self.assertEqual(code, api.EXIT_NO_RIGHTS)
        self.assertFalse(payload["ok"])
        self.assertIn("no rights", payload["error"])


class EnableAutostartTests(unittest.TestCase):
    def test_enables_tgws_as_user_and_zapret_via_helper(self) -> None:
        info = SimpleNamespace(service="zapret2")
        calls: list[list[str]] = []

        def fake_run(cmd, **_kwargs):
            calls.append(list(cmd))
            return _cp("", 0)

        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run", side_effect=fake_run
        ), patch(
            "linfix.api.util.run_helper", return_value=(0, {"ok": True, "enabled": True})
        ) as run_helper, patch(
            "linfix.api.start_zapret", return_value=(api.EXIT_OK, "ok")
        ) as start_zapret:
            code, payload = api.enable_autostart(Config())

        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["ok"])
        self.assertIn(["systemctl", "--user", "enable", "tgwsproxy"], calls)
        self.assertIn(["systemctl", "--user", "start", "tgwsproxy"], calls)
        run_helper.assert_called_once_with(
            "zapret.set_enabled", ["--service", "zapret2", "--enabled", "on"]
        )
        start_zapret.assert_called_once()
        self.assertIn(["systemctl", "--user", "enable", "linfix-guard.timer"], calls)
        self.assertIn(["systemctl", "--user", "start", "linfix-guard.timer"], calls)

    def test_zapret_error_is_reported(self) -> None:
        info = SimpleNamespace(service="zapret2")

        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run", return_value=_cp("", 0)
        ), patch(
            "linfix.api.util.run_helper", return_value=(5, {"ok": False, "enabled": False})
        ), patch(
            "linfix.api.start_zapret", return_value=(api.EXIT_NO_RIGHTS, "no rights")
        ):
            code, payload = api.enable_autostart(Config())

        self.assertEqual(code, api.EXIT_OK)
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["enabled"]["zapret2"])
        self.assertFalse(payload["started"]["zapret2"])


class MdigDnsDryRunTests(unittest.TestCase):
    def _cfg(self, **dns_kwargs):
        base = dict(mode="custom", provider="cloudflare", custom_servers=(), scope="zapret_only", apply_all=False)
        base.update(dns_kwargs)
        return SimpleNamespace(dns=SimpleNamespace(**base))

    def test_requires_custom_mode(self) -> None:
        code, payload = api.mdig_dns_dry_run(self._cfg(mode="system"), domains=["example.com"])
        self.assertNotEqual(code, api.EXIT_OK)
        self.assertTrue(payload["dry_run"])
        self.assertIn("custom", payload["error"])

    def test_limit_validation(self) -> None:
        code, payload = api.mdig_dns_dry_run(self._cfg(), domains=["example.com"], limit=7)
        self.assertNotEqual(code, api.EXIT_OK)
        self.assertIn("limit", payload["error"])

    def test_arbitrary_domain_list_dry_run_no_system_changes(self) -> None:
        with patch.object(api.dns, "mdig_custom_resolve", return_value={
            "ok": True, "dry_run": True, "results": [], "ipv4": ["1.1.1.1"], "ipv6": [],
            "ipset_preview": ["1.1.1.1"], "system_dns_changed": False, "nfqws2_changed": False,
            "mdig_changed": False, "tgwsproxy_changed": False, "raw_dns_saved": False,
        }) as mocked:
            code, payload = api.mdig_dns_dry_run(
                self._cfg(), domains=["example.com", "foo.example"], limit=5, timeout=3.0
            )
        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["dry_run"])
        self.assertFalse(payload["nfqws2_changed"])
        self.assertFalse(payload["system_dns_changed"])
        self.assertFalse(payload["apply_all"])
        self.assertEqual(payload["scope"], "zapret_only")
        # first cloudflare IPv4 used as explicit raw-DNS server; no system DNS
        self.assertEqual(payload["tested_dns_server"], "1.1.1.1")
        called_domains = mocked.call_args.args[0]
        self.assertEqual(called_domains, ["example.com", "foo.example"])
        self.assertEqual(mocked.call_args.kwargs["server"], "1.1.1.1")


class Nfqws2MdigDryRunTests(unittest.TestCase):
    def _cfg(self):
        return SimpleNamespace(
            zapret=SimpleNamespace(install_dir="/opt/zapret2"),
            dns=SimpleNamespace(mode="system", provider="cloudflare", custom_servers=(), scope="zapret_only", apply_all=False),
        )

    def test_nfqws2_mdig_safe_dry_run_no_changes(self) -> None:
        with patch.object(api.dns, "find_nfqws2", return_value="/opt/zapret2/nfq2/nfqws2"), \
                patch.object(api.dns, "find_mdig", return_value="/opt/zapret2/mdig/mdig"), \
                patch.object(api, "_nfqws2_dry_run", return_value=(True, "command line parameters verified")) as nfdry, \
                patch.object(api, "_mdig_system_smoke", return_value={"ok": True, "ipv4": ["93.184.216.34"], "ipv6": [], "dns": "system current", "temp_only": True}), \
                patch.object(api, "_audit_80_dns_intercept", return_value={"script_active_in_custom_d": False, "udp_sport_53_rules": False, "nftables_changed": False, "nfqws2_changed": False, "mechanism": "`80-dns-intercept` custom script + `nftables/iptables mangle` → `nfqws2` NFQUEUE `udp sport 53`, queue-bypass"}), \
                patch.object(api, "_read_zapret_qnum", return_value=200):
            code, payload = api.nfqws2_mdig_dry_run(self._cfg(), domains=["example.com", "kws2.telegram.org", "t.me"], limit=5, timeout=3.0)
        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["dry_run"])
        self.assertFalse(payload["nfqws2_changed"])
        self.assertFalse(payload["mdig_changed"])
        self.assertFalse(payload["system_dns_changed"])
        self.assertFalse(payload["tgwsproxy_changed"])
        self.assertFalse(payload["apply_all"])
        self.assertEqual(payload["scope"], "zapret_only")
        self.assertFalse(payload["nfqws2_restart"])
        self.assertFalse(payload["raw_dns_saved"])
        self.assertEqual(payload["domains"], ["example.com"])  # kws2/t.me excluded
        self.assertIn("nfqws2_mdig_smoke", payload)
        self.assertIn("80_dns_intercept", payload)
        self.assertIn("udp53", payload)
        self.assertIn("80-dns-intercept", payload["80_dns_intercept"]["mechanism"])
        self.assertIn("UDP", payload["udp53"]["dns_extraction"])
        # nfqws2 --dry-run called for baseline AND nfqws2+mdig smoke
        self.assertEqual(nfdry.call_count, 2)  # baseline + nfqws2+mdig smoke; `_nfqws2_dry_run` adds --dry-run internally

    def test_limit_and_missing_binaries(self) -> None:
        code, payload = api.nfqws2_mdig_dry_run(self._cfg(), domains=["example.com"], limit=7)
        self.assertNotEqual(code, api.EXIT_OK)
        with patch.object(api.dns, "find_nfqws2", return_value=None), patch.object(api.dns, "find_mdig", return_value="/x/mdig"):
            code2, payload2 = api.nfqws2_mdig_dry_run(self._cfg(), domains=["example.com"], limit=5)
        self.assertEqual(code2, api.EXIT_NOT_INSTALLED)
        self.assertTrue(payload2["dry_run"])
        self.assertFalse(payload2["nfqws2_changed"])


class Nfqws2MdigBackupPreviewTests(unittest.TestCase):
    def _cfg(self):
        return SimpleNamespace(zapret=SimpleNamespace(install_dir="/opt/zapret2"))

    def test_backup_preview_readonly_no_changes(self) -> None:
        with patch.object(api.dns, "find_nfqws2", return_value="/opt/zapret2/nfq2/nfqws2"), \
                patch.object(api.dns, "find_mdig", return_value="/opt/zapret2/mdig/mdig"), \
                patch.object(api, "_nfqws2_dry_run", return_value=(True, "command line parameters verified")), \
                patch.object(api, "_audit_80_dns_intercept", return_value={"nftables_changed": False, "nfqws2_changed": False, "script_active_in_custom_d": False, "udp_sport_53_rules": False}), \
                patch.object(api, "_read_zapret_qnum", return_value=200):
            code, payload = api.nfqws2_mdig_backup_preview(self._cfg())
        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["dry_run"])
        self.assertTrue(payload["nothing_applied"])
        self.assertFalse(payload["nfqws2_changed"])
        self.assertFalse(payload["nftables_changed"])
        self.assertFalse(payload["nfqws2_restart"])
        self.assertFalse(payload["apply_all"])
        self.assertEqual(payload["scope"], "zapret_only")
        self.assertTrue(payload["no_silent_system_dns_fallback"])
        self.assertTrue(payload["no_secrets"])
        self.assertTrue(payload["backup_targets"])
        self.assertTrue(payload["rollback_plan"])
        self.assertTrue(payload["apply_gates"])
        names = {t["name"] for t in payload["backup_targets"]}
        for needed in ("nfqws2_config", "mdig", "hostlists", "ipset_nftables", "nftables_ruleset", "80_dns_intercept", "systemd_resolved", "networkmanager", "system_resolv_conf", "linfix_config"):
            self.assertIn(needed, names)


class Nfqws2MdigApplyTests(unittest.TestCase):
    def _cfg(self, mode="system"):
        return SimpleNamespace(
            zapret=SimpleNamespace(install_dir=__import__("tempfile").mkdtemp()),
            dns=SimpleNamespace(mode=mode, provider="cloudflare", custom_servers=(), scope="zapret_only", apply_all=False),
        )

    def test_apply_requires_explicit_confirmation(self) -> None:
        code, payload = api.nfqws2_mdig_apply(self._cfg(), domains=["example.com"], explicit_confirm=False)
        self.assertNotEqual(code, api.EXIT_OK)
        self.assertFalse(payload["nfqws2_changed"])
        self.assertIn("explicit", payload["error"])

    def test_apply_success_backup_smoke_changed_true(self) -> None:
        cfg = self._cfg()
        with patch.object(api.dns, "find_nfqws2", return_value="/opt/zapret2/nfq2/nfqws2"), \
                patch.object(api.dns, "find_mdig", return_value="/opt/zapret2/mdig/mdig"), \
                patch.object(api, "nfqws2_mdig_dry_run", return_value=(0, {"ok": True})), \
                patch.object(api, "nfqws2_mdig_backup_preview", return_value=(0, {"backup_dir": __import__("tempfile").mkdtemp()})), patch.object(api, "nfqws2_mdig_apply_readiness", return_value=(0, {"ok": True})), \
                patch.object(api, "_nfqws2_dry_run", return_value=(True, "command line parameters verified")), \
                patch.object(api, "_audit_80_dns_intercept", return_value={"udp_sport_53_rules": False, "nftables_changed": False}), \
                patch.object(api, "_read_zapret_qnum", return_value=200), \
                patch.object(api, "_service_is_active", return_value=True), \
                patch.object(api.util, "run", return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")), \
                patch.object(api.util, "which", return_value=None), \
                patch.object(api.dns, "mdig_custom_resolve", return_value={"ok": True, "ipv4": ["93.184.216.34"], "ipv6": []}):
            code, payload = api.nfqws2_mdig_apply(cfg, domains=["example.com", "kws2.telegram.org"], limit=5, explicit_confirm=True, restart=False)
        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["nfqws2_changed"])
        self.assertTrue(payload["rollback_available"])
        self.assertFalse(payload["apply_all"])
        self.assertEqual(payload["scope"], "zapret_only")
        self.assertEqual(payload["domains"], ["example.com"])  # kws2 excluded
        self.assertEqual(payload["domains"], ["example.com"])  # kws2 excluded
        self.assertFalse(payload["system_dns_changed"])
        self.assertFalse(payload["nftables_changed"])
        self.assertTrue(payload["nfqws2_dry_run_applied"])

    def test_apply_failure_rolls_back_changed_false(self) -> None:
        cfg = self._cfg()
        with patch.object(api.dns, "find_nfqws2", return_value="/opt/zapret2/nfq2/nfqws2"), \
                patch.object(api.dns, "find_mdig", return_value="/opt/zapret2/mdig/mdig"), \
                patch.object(api, "nfqws2_mdig_dry_run", return_value=(0, {"ok": True})), \
                patch.object(api, "nfqws2_mdig_backup_preview", return_value=(0, {"backup_dir": __import__("tempfile").mkdtemp()})), patch.object(api, "nfqws2_mdig_apply_readiness", return_value=(0, {"ok": True})), \
                patch.object(api, "_nfqws2_dry_run", side_effect=[(True, "ok"), (False, "boom"), (True, "ok")]), \
                patch.object(api, "_read_zapret_qnum", return_value=200), \
                patch.object(api, "_service_is_active", return_value=False), \
                patch.object(api.util, "which", return_value=None), \
                patch.object(api.util, "run", return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")):
            code, payload = api.nfqws2_mdig_apply(cfg, domains=["example.com"], limit=5, explicit_confirm=True)
        self.assertNotEqual(code, api.EXIT_OK)
        self.assertFalse(payload["nfqws2_changed"])
        self.assertTrue(payload["rollback_executed"])


class Nfqws2MdigApplyReadinessTests(unittest.TestCase):
    def _cfg(self):
        return SimpleNamespace(zapret=SimpleNamespace(install_dir="/opt/zapret2"), dns=SimpleNamespace(mode="system", provider="cloudflare", custom_servers=(), scope="zapret_only", apply_all=False))

    def test_readiness_readonly(self) -> None:
        with patch.object(api.dns, "find_nfqws2", return_value="/opt/zapret2/nfq2/nfqws2"), \
                patch.object(api.dns, "find_mdig", return_value="/opt/zapret2/mdig/mdig"), \
                patch.object(api, "nfqws2_mdig_dry_run", return_value=(0, {"ok": True, "qnum": 200, "nfqws2_baseline_dry_run": {"ok": True}, "nfqws2_mdig_smoke": {"ok": True}})), \
                patch.object(api, "nfqws2_mdig_backup_preview", return_value=(0, {"ok": True, "backup_dir": "/var/lib/linfix/backups/nfqws2-mdig", "backup_targets": [1], "nothing_applied": True})), \
                patch.object(api, "_service_is_active", return_value=True):
            code, payload = api.nfqws2_mdig_apply_readiness(self._cfg(), domains=["example.com"], limit=5, explicit_confirm=None) if False else api.nfqws2_mdig_apply_readiness(self._cfg(), domains=["example.com"], limit=5)
        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["read_only"]); self.assertTrue(payload["nothing_applied"]); self.assertFalse(payload["nfqws2_changed"]); self.assertFalse(payload["apply_all"]); self.assertEqual(payload["scope"], "zapret_only")
        self.assertTrue(payload["nfqws2_mdig_dry_run"]["nfqws2_mdig_smoke"]); self.assertTrue(payload["backup_prep"]["ok"]); self.assertTrue(payload["nfqws2_mdig_apply"]["not_executed"])
        self.assertIn("explicit_confirm=true", payload["nfqws2_mdig_apply"]["requires"])


class Nfqws2MdigApplyHelperTests(unittest.TestCase):
    def _cfg(self):
        return SimpleNamespace(zapret=SimpleNamespace(install_dir="/opt/zapret2"), dns=SimpleNamespace(mode="system", provider="cloudflare", custom_servers=(), scope="zapret_only", apply_all=False))

    def test_helper_requires_explicit_and_readiness_and_root(self) -> None:
        with patch.object(api, "nfqws2_mdig_apply_readiness", return_value=(0, {"ok": True})):
            code, p = api.nfqws2_mdig_apply_helper(self._cfg(), explicit_confirm=False)
        self.assertNotEqual(code, api.EXIT_OK); self.assertFalse(p["nfqws2_changed"])
        with patch.object(api, "nfqws2_mdig_apply_readiness", return_value=(0, {"ok": False, "blockers": ["x"]})):
            code, p = api.nfqws2_mdig_apply_helper(self._cfg(), explicit_confirm=True)
        self.assertNotEqual(code, api.EXIT_OK); self.assertFalse(p["nfqws2_changed"]); self.assertIn("readiness", p)
        with patch.object(api, "nfqws2_mdig_apply_readiness", return_value=(0, {"ok": True})), patch.object(api.util, "is_root", return_value=False):
            code, p = api.nfqws2_mdig_apply_helper(self._cfg(), explicit_confirm=True)
        self.assertEqual(code, api.EXIT_NO_RIGHTS); self.assertFalse(p["nfqws2_changed"]); self.assertTrue(p["helper_required"])


class Nfqws2MdigApplyDryApplyTests(unittest.TestCase):
    def _cfg(self):
        return SimpleNamespace(zapret=SimpleNamespace(install_dir="/opt/zapret2"), dns=SimpleNamespace(mode="system", provider="cloudflare", custom_servers=(), scope="zapret_only", apply_all=False))

    def test_dry_apply_no_changes(self) -> None:
        import subprocess as sp
        with patch.object(api.dns, "find_nfqws2", return_value="/opt/zapret2/nfq2/nfqws2"), \
                patch.object(api.dns, "find_mdig", return_value="/opt/zapret2/mdig/mdig"), \
                patch.object(api, "nfqws2_mdig_apply_readiness", return_value=(0, {"ok": True})), \
                patch.object(api, "nfqws2_mdig_dry_run", return_value=(0, {"ok": True})), \
                patch.object(api, "nfqws2_mdig_backup_preview", return_value=(0, {"ok": True, "nothing_applied": True})), \
                patch.object(api, "_nfqws2_dry_run", return_value=(True, "ok")), \
                patch.object(api, "_read_zapret_qnum", return_value=200), \
                patch.object(api.util, "run", return_value=sp.CompletedProcess(args=[], returncode=0, stdout="93.184.216.34\n", stderr="")):
            code, payload = api.nfqws2_mdig_apply_dry_apply(self._cfg(), domains=["example.com", "kws2.x"], limit=5)
        self.assertEqual(code, api.EXIT_OK); self.assertTrue(payload["ok"]); self.assertTrue(payload["nothing_applied"]); self.assertFalse(payload["nfqws2_changed"]); self.assertFalse(payload["nfqws2_restart"]); self.assertFalse(payload["nftables_changed"]); self.assertFalse(payload["would_restart"]); self.assertFalse(payload["would_change_nftables"]); self.assertFalse(payload["would_enable_80_dns_intercept"]); self.assertTrue(payload["temp_candidate_ok"]); self.assertEqual(payload["domains"], ["example.com"])


if __name__ == "__main__":
    unittest.main()


class CfDomainsTests(unittest.TestCase):
    def test_reads_state_domains(self) -> None:
        from linfix import state as state_mod

        state_info = SimpleNamespace(domains=("a.co.uk", "b.co.uk"), domains_updated_at="now")
        with patch("linfix.api.state.load_state", return_value=state_info), patch(
            "linfix.api.hostlist_path", return_value="/tmp/hl.txt"
        ), patch("linfix.hostlist.cf_domains", return_value=["a.co.uk"]):
            code, payload = api.get_cf_domains(Config())
        self.assertEqual(code, api.EXIT_OK)
        self.assertEqual(payload["domains"], ["a.co.uk", "b.co.uk"])
        self.assertEqual(payload["missing"], ["b.co.uk"])
        self.assertEqual(payload["in_hostlist"], 1)


class CfPathCheckTests(unittest.TestCase):
    def test_check_cf_path_counts_alive(self) -> None:
        fake = [("kws2.a.co.uk", True, "ok"), ("kws4.a.co.uk", False, "timeout")]
        with patch("linfix.api.cfdomains.test_domains", return_value=fake):
            result = api.check_cf_path(limit=1)
        self.assertEqual(result["ok"], 1)
        self.assertEqual(result["total"], 2)

    def test_check_cf_path_survives_exception(self) -> None:
        with patch("linfix.api.cfdomains.test_domains", side_effect=OSError("boom")):
            result = api.check_cf_path()
        self.assertEqual(result["ok"], 0)
        self.assertIn("boom", result["error"])

    def test_rolls_back_when_worse(self) -> None:
        cfg = Config()
        info = SimpleNamespace(service="zapret2", install_dir="/opt/zapret2")
        better = {"ok": 4, "total": 4}
        worse = {"ok": 0, "total": 4}
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.check_cf_path", side_effect=[better, worse]
        ), patch(
            "linfix.api.util.run_helper",
            side_effect=[(0, {"ok": True, "changed": True, "backup": "/tmp/bak"}),
                         (0, {"ok": True})],
        ) as helper, patch("linfix.api.util.run"):
            code, payload = api.neutralize_zapret_hostlist_args(cfg)

        self.assertEqual(code, api.EXIT_CHECK_FAILED)
        self.assertTrue(payload["rolled_back"])
        self.assertFalse(payload["ok"])
        # второй вызов — восстановление из бэкапа
        self.assertEqual(helper.call_args_list[1].args[0], "zapret.restore_config")

    def test_keeps_change_when_not_worse(self) -> None:
        cfg = Config()
        info = SimpleNamespace(service="zapret2", install_dir="/opt/zapret2")
        same = {"ok": 4, "total": 4}
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.check_cf_path", side_effect=[same, same]
        ), patch(
            "linfix.api.util.run_helper",
            return_value=(0, {"ok": True, "changed": True, "backup": "/tmp/bak"}),
        ), patch("linfix.api.util.run"):
            code, payload = api.neutralize_zapret_hostlist_args(cfg)
        self.assertEqual(code, api.EXIT_OK)
        self.assertTrue(payload["ok"])
        self.assertFalse(payload.get("rolled_back", False))


class BlockcheckGuardTests(unittest.TestCase):
    """Пока идёт подбор стратегии, zapret поднимать нельзя."""

    def setUp(self) -> None:
        patcher = patch("linfix.api.blockcheck.stray_processes", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_start_zapret_refuses_during_scan(self) -> None:
        with patch("linfix.api.blockcheck.running", return_value={"pid": 123}), patch(
            "linfix.api.blockcheck.stray_processes", return_value=[]
        ), patch("linfix.api.zapret.detect_zapret") as detect, patch(
            "linfix.api.util.run_helper"
        ) as helper:
            code, msg = api.start_zapret(Config())
        self.assertEqual(code, api.EXIT_BLOCKED)
        self.assertIn("подбор стратегии", msg)
        detect.assert_not_called()
        helper.assert_not_called()

    def test_start_zapret_refuses_with_stray_processes(self) -> None:
        info = SimpleNamespace(found=True, service="zapret2", active=False, install_dir="/opt/zapret2")
        with patch("linfix.api.blockcheck.running", return_value={}), patch(
            "linfix.api.blockcheck.stray_processes", return_value=[4242]
        ), patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.util.run", return_value=_cp("inactive")
        ), patch("linfix.api.util.run_helper") as helper:
            code, msg = api.start_zapret(Config())
        self.assertEqual(code, api.EXIT_BLOCKED)
        self.assertIn("blockcheck2", msg)
        helper.assert_not_called()

    def test_ensure_does_not_restart_during_scan(self) -> None:
        with patch("linfix.api.blockcheck.running", return_value={"pid": 123}), patch(
            "linfix.api.blockcheck.stray_processes", return_value=[]
        ), patch("linfix.api.zapret.detect_zapret") as detect, patch(
            "linfix.api.util.run_helper"
        ) as helper:
            api._ensure_zapret_running(Config(), True)
        detect.assert_not_called()
        helper.assert_not_called()


class StrategySafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        for name, value in (("running", {}), ("stray_processes", [])):
            patcher = patch(f"linfix.api.blockcheck.{name}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_restores_zapret_after_helper_failure(self) -> None:
        """Если helper убит по таймауту, zapret должен вернуться в работу."""

        info = SimpleNamespace(service="zapret2", install_dir="/opt/zapret2", active=True)
        inactive = SimpleNamespace(service="zapret2", install_dir="/opt/zapret2", active=False)
        with patch("linfix.api.zapret.detect_zapret", side_effect=[info, inactive]), patch(
            "linfix.api.blockcheck.running", return_value={}
        ), patch("linfix.api.blockcheck.stray_processes", return_value=[]), patch(
            "linfix.api.util.run_helper", side_effect=util.NetfixError("timeout")
        ) as helper:
            code, payload = api.pick_strategy(Config(), level="quick", timeout=10)

        self.assertEqual(code, api.EXIT_NO_RIGHTS)
        self.assertFalse(payload["ok"])
        # Последний вызов helper — восстановление службы.
        self.assertEqual(helper.call_args_list[-1].args[0], "zapret.restart")

    def test_does_not_touch_zapret_if_it_was_stopped(self) -> None:
        info = SimpleNamespace(service="zapret2", install_dir="/opt/zapret2", active=False)
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.blockcheck.running", return_value={}
        ), patch("linfix.api.blockcheck.stray_processes", return_value=[]), patch(
            "linfix.api.util.run_helper",
            side_effect=util.NetfixError("boom"),
        ) as helper:
            api.pick_strategy(Config(), level="quick", timeout=10)
        actions = [call.args[0] for call in helper.call_args_list]
        self.assertNotIn("zapret.restart", actions)

    def test_does_not_restart_while_scan_still_running(self) -> None:
        """Внешний таймаут GUI не должен поднимать zapret посреди замеров."""

        info = SimpleNamespace(service="zapret2", install_dir="/opt/zapret2", active=True)
        with patch("linfix.api.zapret.detect_zapret", return_value=info), patch(
            "linfix.api.blockcheck.running", return_value={"pid": 123}
        ), patch("linfix.api.blockcheck.stray_processes", return_value=[]), patch(
            "linfix.api.util.run_helper", side_effect=util.NetfixError("timeout")
        ) as helper:
            code, _ = api.pick_strategy(Config(), level="quick", timeout=10)

        self.assertEqual(code, api.EXIT_NO_RIGHTS)
        actions = [call.args[0] for call in helper.call_args_list]
        self.assertNotIn("zapret.restart", actions)
