from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from linfix import dns
from linfix.config import Config, DnsConfig, load_config


class DnsTests(unittest.TestCase):
    def test_known_providers(self) -> None:
        ids = {p.id for p in dns.KNOWN_PROVIDERS}
        self.assertIn("cloudflare", ids)
        self.assertIn("google", ids)
        self.assertIn("quad9", ids)
        self.assertIn("adguard", ids)
        self.assertIn("opendns", ids)
        self.assertIn("yandex", ids)
        self.assertIn("comss.one", ids)
        self.assertIn("xbox-dns", ids)
        cloudflare = dns.provider_by_id("cloudflare")
        self.assertIn("1.1.1.1", cloudflare.ipv4)
        google = dns.provider_by_id("google")
        self.assertIn("8.8.8.8", google.ipv4)
        self.assertIn("8.8.4.4", google.ipv4)
        adguard = dns.provider_by_id("adguard")
        self.assertIn("94.140.14.14", adguard.ipv4)
        self.assertIn("94.140.15.15", adguard.ipv4)
        opendns = dns.provider_by_id("opendns")
        self.assertIn("208.67.222.222", opendns.ipv4)
        comss = dns.provider_by_id("comss.one")
        self.assertIn("dns.comss.one", comss.dot)
        self.assertIn("https://dns.comss.one/dns-query", comss.doh)
        xbox = dns.provider_by_id("xbox-dns")
        self.assertIn("111.88.96.54", xbox.ipv4)
        self.assertIn("111.88.96.55", xbox.ipv4)
        self.assertIn("2a00:ab00:1233:26::50", xbox.ipv6)
        self.assertIn("xbox-dns.ru", xbox.dot)
        self.assertIn("https://xbox-dns.ru/dns-query", xbox.doh)

    def test_parse_servers(self) -> None:
        self.assertEqual(
            dns.parse_servers("1.1.1.1, 8.8.8.8\n9.9.9.9;149.112.112.112 1.1.1.1"),
            ["1.1.1.1", "8.8.8.8", "9.9.9.9", "149.112.112.112"],
        )
        self.assertEqual(dns.parse_servers("::1"), ["::1"])
        with self.assertRaises(ValueError):
            dns.parse_servers("not-an-ip")
        with self.assertRaises(ValueError):
            dns.parse_servers("999.999.999.999")
        with self.assertRaises(ValueError):
            dns.parse_servers("2.8.67.222.222")

    def test_effective_servers_system_custom_provider_custom(self) -> None:
        self.assertEqual(dns.effective_servers(DnsConfig()), [])
        self.assertEqual(
            dns.effective_servers(DnsConfig(mode="custom", provider="cloudflare")),
            ["1.1.1.1", "1.0.0.1", "2606:4700:4700::1111", "2606:4700:4700::1001"],
        )
        self.assertEqual(
            dns.effective_servers(DnsConfig(mode="custom", provider="custom", custom_servers=("9.9.9.9",))),
            ["9.9.9.9"],
        )
        with self.assertRaises(ValueError):
            dns.effective_servers(DnsConfig(mode="custom", provider="custom", custom_servers=()))

    def test_config_roundtrip_and_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                "\n".join([
                    "[dns]",
                    'mode = "custom"',
                    'provider = "custom"',
                    'custom_servers = ["1.1.1.1", "8.8.8.8"]',
                    'scope = "zapret_only"',
                    "apply_all = false",
                    "unknown = 1",
                ]),
                encoding="utf-8",
            )
            cfg = load_config(path)
            self.assertEqual(cfg.dns.mode, "custom")
            self.assertEqual(cfg.dns.provider, "custom")
            self.assertEqual(cfg.dns.custom_servers, ("1.1.1.1", "8.8.8.8"))
            self.assertFalse(cfg.dns.apply_all)
            self.assertTrue(any("[dns] unknown" in w for w in cfg.warnings))

    def test_a1_does_not_change_system(self) -> None:
        self.assertIn("zapret_only", dns.DNS_SCOPES)
        self.assertNotIn("system_all", dns.DNS_SCOPES)


if __name__ == "__main__":
    unittest.main()
