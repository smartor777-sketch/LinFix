from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from linfix import api, cli, helper, youtube

SAMPLE_CONFIG = (
    "NFQWS2_ENABLE=1\n"
    'NFQWS2_OPT="\n'
    "--filter-tcp=443 --filter-l7=tls --hostlist=/opt/zapret2/ipset/a.txt "
    "--payload=tls_client_hello --lua-desync=multisplit --new\n"
    '"\n'
    "MODE_FILTER=hostlist\n"
)


class YouTubeProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / "config"
        self.config.write_text(SAMPLE_CONFIG, encoding="utf-8")
        self.state = self.root / "youtube-profile"
        self.quic_state = self.root / "youtube-quic-drop"

    def opts(self) -> list[str]:
        text = self.config.read_text(encoding="utf-8")
        block = text.split('NFQWS2_OPT="\n', 1)[1].split('\n"\n', 1)[0]
        return [line for line in block.splitlines() if line.strip()]

    def set(self, profile: str, *, restart: bool = False, quic_drop: bool | None = None) -> dict[str, object]:
        return youtube.set_profile(
            profile,
            config_path=self.config,
            state_path=self.state,
            quic_drop_state_path=self.quic_state,
            quic_drop=quic_drop,
            restart=restart,
        )

    def ensure(self, *, restart: bool = False) -> dict[str, object]:
        return youtube.ensure(
            config_path=self.config,
            state_path=self.state,
            quic_drop_state_path=self.quic_state,
            restart=restart,
        )

    def test_rule_alt9_matches_working_windows_preset(self) -> None:
        rule = youtube.rule_line("alt9")
        self.assertNotIn("\n", rule)
        self.assertIn("--hostlist-domains=youtube.com,", rule)
        self.assertIn("googlevideo.com", rule)
        self.assertIn("hostfakesplit:host=www.google.com", rule)
        self.assertIn("tcp_ts=-1000", rule)
        self.assertIn("repeats=4", rule)
        self.assertIn("ip_id=zero", rule)
        self.assertIn("--new", rule)

    def test_rule_alt11_matches_flowseal_preset(self) -> None:
        rules = youtube.rule_lines("alt11")
        self.assertEqual(len(rules), 2)  # ALT11 + компаньон ALT9 для видео
        rule = rules[0]
        self.assertNotIn("\n", rule)
        self.assertIn("--blob=yt_fake_tls:@/opt/zapret2/files/fake/", rule)
        self.assertIn("fake:blob=yt_fake_tls:tcp_ts=-600000:ip_id=zero:repeats=8", rule)
        self.assertIn("multisplit:pos=1:seqovl=681:seqovl_pattern=yt_fake_tls", rule)
        self.assertNotIn("googlevideo.com", rule)
        self.assertIn("--hostlist-domains=googlevideo.com", rules[1])
        self.assertIn("hostfakesplit:host=www.google.com", rules[1])

    def test_googlevideows_rule_uses_flowseal_wssize_retry(self) -> None:
        rules = youtube.rule_lines("googlevideows")
        self.assertEqual(len(rules), 4)
        self.assertTrue(all("\n" not in line for line in rules))
        self.assertIn("wssize-compensate.lua", rules[0])
        self.assertIn("wssize-retry.lua", rules[1])
        self.assertEqual(rules[2], "--ipcache-hostname=1")
        rule = rules[-1]
        self.assertIn("--name=GooglevideoWS", rule)
        self.assertIn("--filter-tcp=443", rule)
        self.assertIn("--hostlist-domains=googlevideo.com", rule)
        self.assertIn("--payload=all", rule)
        self.assertIn("--in-range=-s1", rule)
        self.assertIn("--lua-desync=wssize_first_retry", rule)
        self.assertIn("--lua-desync=wssize_compensate", rule)
        self.assertIn("--in-range=x", rule)
        self.assertIn("--lua-desync=wssize:wsize=1:scale=1", rule)
        self.assertIn("--payload=tls_client_hello", rule)
        self.assertIn("--lua-desync=multidisorder:pos=1,midsld-1:ip_id=zero", rule)
        self.assertIn("--new", rule)
        self.assertNotIn("yt_fake_tls", rule)
        self.assertTrue(rules[0].startswith("--lua-init=@"))
        self.assertTrue(rules[1].startswith("--lua-init=@"))

    def test_googlevideows_replaces_and_off_removes_support_lines(self) -> None:
        self.set("alt11")
        self.set("googlevideows")
        lines = self.opts()
        self.assertEqual(sum("wssize-compensate.lua" in line for line in lines), 1)
        self.assertEqual(sum("wssize-retry.lua" in line for line in lines), 1)
        self.assertEqual(sum("name=GooglevideoWS" in line for line in lines), 1)
        self.assertFalse(any(youtube.RULE_MARKERS["alt11"] in line for line in lines))

        result = self.set("off")
        self.assertTrue(result["changed"])
        text = self.config.read_text(encoding="utf-8")
        self.assertNotIn("name=GooglevideoWS", text)
        self.assertNotIn("wssize-compensate.lua", text)
        self.assertNotIn("wssize-retry.lua", text)

    def test_quic_drop_rule_is_targeted(self) -> None:
        rule = youtube.quic_drop_rule("alt9")
        self.assertIn("--filter-udp=443 --filter-l7=quic --hostlist-domains=youtube.com,", rule)
        self.assertIn("googlevideo.com", rule)
        self.assertIn("--payload=quic_initial --lua-desync=drop --new", rule)
        rules = youtube.rule_lines("alt9", quic_drop=True)
        self.assertEqual(rules[-1], rule)
        self.assertEqual(len(rules), 2)

    def test_validate_profile(self) -> None:
        self.assertEqual(youtube.validate_profile("on"), "alt9")
        self.assertEqual(youtube.validate_profile(" ALT11 "), "alt11")
        self.assertEqual(youtube.validate_profile("GooglevideoWS"), "googlevideows")
        self.assertEqual(youtube.validate_profile("off"), "off")
        with self.assertRaises(youtube.UnknownProfile):
            youtube.rule_line("g.co")

    def test_enable_inserts_first_rule_once(self) -> None:
        first = self.set("alt9")
        self.assertTrue(first["changed"])
        self.assertEqual(self.state.read_text().strip(), "alt9")
        self.assertEqual(len([line for line in self.opts() if youtube.is_our_rule(line)]), 1)
        self.assertTrue(youtube.is_our_rule(self.opts()[0]))

        second = self.set("alt9")
        self.assertFalse(second["changed"])
        self.assertEqual(len([line for line in self.opts() if youtube.is_our_rule(line)]), 1)

    def test_switch_replaces_rule_not_appends(self) -> None:
        self.set("alt9")
        result = self.set("alt11")
        self.assertTrue(result["changed"])
        lines = self.opts()
        ours = [line for line in lines if youtube.is_our_rule(line)]
        self.assertEqual(len(ours), 2)
        self.assertIn("--blob=yt_fake_tls:@", ours[0])
        self.assertIn("hostfakesplit:host=www.google.com", ours[1])
        self.assertEqual(ours, youtube.rule_lines("alt11"))

    def test_old_broken_alt11_rule_is_replaced(self) -> None:
        broken = SAMPLE_CONFIG.replace(
            "--lua-desync=multisplit",
            youtube.rule_line("alt11").replace("yt_fake_tls:@", "yt_fake_tls@"),
        )
        self.config.write_text(broken)
        self.state.write_text("alt11\n")
        result = self.ensure()
        self.assertTrue(result["changed"])
        lines = [line for line in self.opts() if youtube.is_our_rule(line)]
        self.assertEqual(len(lines), 2)
        self.assertIn("--blob=yt_fake_tls:@", lines[0])
        self.assertIn("hostfakesplit:host=www.google.com", lines[1])
        self.assertNotIn("--blob=yt_fake_tls@/", self.config.read_text())

    def test_config_profile_prefers_alt11_with_alt9_companion(self) -> None:
        text = "\n".join(youtube.rule_lines("alt11"))
        self.assertEqual(youtube.config_profile(text), "alt11")

    def test_off_removes_rule_and_writes_marker(self) -> None:
        self.set("alt9")
        result = self.set("off")
        self.assertTrue(result["changed"])
        self.assertEqual(self.state.read_text().strip(), "off")
        self.assertNotIn(youtube.RULE_MARKERS["alt9"], self.config.read_text())
        self.assertFalse(self.ensure()["changed"])

    def test_current_profile_migrates_from_config(self) -> None:
        self.config.write_text(
            SAMPLE_CONFIG.replace("--lua-desync=multisplit", youtube.rule_line("alt9"))
        )
        self.assertEqual(
            youtube.current_profile(config_path=self.config, state_path=self.state), "alt9"
        )

    def test_ensure_restores_selected_profile_after_zapret_overwrite(self) -> None:
        self.set("alt11")
        self.config.write_text(SAMPLE_CONFIG)  # как install_easy.sh
        result = self.ensure()
        self.assertTrue(result["changed"])
        self.assertIn("--blob=yt_fake_tls:@", self.config.read_text())
        self.assertFalse(self.ensure()["changed"])

    def test_status_detects_drift(self) -> None:
        self.set("alt9")
        with mock.patch.object(youtube.util, "run", return_value=mock.Mock(stdout="active\n")):
            report = youtube.status(config_path=self.config, state_path=self.state)
        self.assertEqual(report["profile"], "alt9")
        self.assertEqual(report["config_profile"], "alt9")
        self.assertTrue(report["active"])
        self.assertFalse(report["needs_restore"])

        self.config.write_text(SAMPLE_CONFIG)
        with mock.patch.object(youtube.util, "run", return_value=mock.Mock(stdout="active\n")):
            report = youtube.status(config_path=self.config, state_path=self.state)
        self.assertEqual(report["config_profile"], "off")
        self.assertTrue(report["needs_restore"])

    def test_helper_and_api(self) -> None:
        self.assertIn("youtube.set_profile", helper.ALLOWED_ACTIONS)
        self.assertIn("youtube.test", helper.ALLOWED_ACTIONS)
        args = mock.Mock(profile="alt11")
        with mock.patch.object(youtube, "set_profile", return_value={"ok": True, "profile": "alt11"}) as call:
            code, payload = helper.action_youtube_profile(args)
        self.assertEqual(code, 0)
        self.assertEqual(payload["profile"], "alt11")
        call.assert_called_once_with("alt11")

        with mock.patch.object(api.util, "run_helper", return_value=(0, {"ok": True})) as call:
            code, result = api.set_youtube_profile("alt11")
        self.assertEqual(code, 0)
        call.assert_called_once_with("youtube.set_profile", ["--profile", "alt11"], timeout=120)

        with mock.patch.object(api.util, "run_helper", return_value=(0, {"ok": True, "best_profile": "alt9"})) as call:
            code, result = api.test_youtube_profiles(timeout=7, apply_best=True)
        self.assertEqual(code, 0)
        self.assertEqual(result["best_profile"], "alt9")
        call.assert_called_once_with(
            "youtube.test",
            ["--profiles", "alt9,alt11,googlevideows", "--timeout", "7", "--apply-best"],
            timeout=180,
        )

    def test_youtube_profiles_can_select_explicit_candidates(self) -> None:
        with mock.patch.object(api.util, "run_helper", return_value=(0, {"ok": True})) as call:
            code, _result = api.test_youtube_profiles(
                timeout=9,
                apply_best=True,
                profiles=["alt9", "googlevideows"],
            )
        self.assertEqual(code, 0)
        call.assert_called_once_with(
            "youtube.test",
            ["--profiles", "alt9,googlevideows", "--timeout", "9", "--apply-best"],
            timeout=180,
        )

    def test_cli_accepts_profiles(self) -> None:
        parser = cli.build_parser()
        for name in ("alt9", "alt11", "googlevideows", "off"):
            args = parser.parse_args(["youtube", name])
            self.assertEqual(args.youtube_command, name)
        args = parser.parse_args(["youtube", "test", "--apply-best", "--timeout", "9"])
        self.assertEqual(args.youtube_command, "test")
        self.assertTrue(args.apply_best)
        self.assertEqual(args.timeout, 9.0)


    def test_helper_youtube_test_picks_best_and_restores(self) -> None:
        args = mock.Mock(profiles="alt9,alt11", timeout=5.0, apply_best=False)
        probes = {
            "alt9": {"ok": True, "status": "ok", "detail": "a", "speed_kbps": 100.0, "first_byte_ms": 50},
            "alt11": {"ok": True, "status": "ok", "detail": "b", "speed_kbps": 200.0, "first_byte_ms": 40},
        }
        current = ["alt9"]

        def fake_set(profile, restart=True):  # noqa: ARG001
            current[0] = profile
            return {"ok": True, "profile": profile, "restarted": True}

        with mock.patch.object(youtube, "current_profile", side_effect=["off", "alt11"]), \
             mock.patch.object(youtube, "set_profile", side_effect=fake_set) as set_call, \
             mock.patch("linfix.videocheck.probe_report", side_effect=lambda timeout=0: dict(probes[current[0]])):
            code, payload = helper.action_youtube_test(args)
        self.assertEqual(code, 0)
        self.assertEqual(payload["best_profile"], "alt11")
        self.assertEqual(payload["final_profile"], "alt11")
        self.assertEqual([c.args[0] for c in set_call.call_args_list], ["alt9", "alt11", "off"])


if __name__ == "__main__":
    unittest.main()
