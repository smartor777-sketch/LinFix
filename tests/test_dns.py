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
        for provider_id in ("wlrus", "geohide", "astracat", "dagami", "nullsproxy"):
            self.assertIn(provider_id, ids)
        self.assertNotIn("supersell", ids)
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

    def test_check_provider_rejects_bad_protocol_and_domain(self) -> None:
        with self.assertRaises(ValueError):
            dns.check_provider("cloudflare", protocol="plain-dns", test_domain="example.com")
        with self.assertRaises(ValueError):
            dns.check_provider("cloudflare", protocol="plain", test_domain="https://example.com")

    def test_check_provider_plain_structured_failure_no_fallback(self) -> None:
        result = dns.check_provider("custom", protocol="plain", test_domain="example.com", custom_servers=["1.2.3.4"], timeout=1)
        self.assertEqual(result["provider"], "custom")
        self.assertEqual(result["dns_server"], "1.2.3.4")
        self.assertEqual(result["dns_protocol"], "plain")
        self.assertEqual(result["tested_domain"], "example.com")
        self.assertFalse(result["system_dns_changed"])
        self.assertFalse(result["nfqws2_changed"])
        self.assertFalse(result["tgwsproxy_changed"])

    def test_check_provider_dot_doh_require_endpoints(self) -> None:
        result = dns.check_provider("cloudflare", protocol="dot", test_domain="example.com", timeout=1)
        self.assertEqual(result["dns_server"], "1.1.1.1")
        self.assertEqual(result["dns_protocol"], "dot")
        self.assertIn("tls://1.1.1.1:853", result["endpoint"])
        self.assertIn("cloudflare-dns.com", result["endpoint"])
        with self.assertRaises(ValueError):
            dns.check_provider("custom", protocol="doh", test_domain="example.com", custom_servers=["1.1.1.1"])


class MdigCustomResolveTests(unittest.TestCase):
    def test_clean_domain_rules(self) -> None:
        self.assertEqual(dns._clean_domain(" Example.COM. "), "example.com")
        for bad in ("", "*", "*.example.com", "1.1.1.1", "no space", "nodot"):
            with self.assertRaises(ValueError, msg=bad):
                dns._clean_domain(bad)

    def test_requires_ip_server_no_system_fallback(self) -> None:
        result = dns.mdig_custom_resolve(["example.com"], server="dns.example.com")
        self.assertFalse(result["ok"])
        self.assertIn("IP", result["error"])
        self.assertFalse(result["system_dns_changed"])
        self.assertFalse(result["nfqws2_changed"])
        self.assertFalse(result["raw_dns_saved"])

    def test_resolution_aggregation_with_mocked_channel(self) -> None:
        from unittest import mock

        def fake_make(mdig, domain, family, timeout):
            return b"query-" + domain.encode() + b"-" + family.encode()

        def fake_send(query, server, *, timeout, tcp, port=53):
            return query

        def fake_parse(mdig, answer, timeout):
            # family 4 → IPv4, family 6 → IPv6
            if answer.endswith(b"-4"):
                return ["93.184.216.34"]
            if answer.endswith(b"-6"):
                return ["2606:2800:220:1:248:1893:25c8:1946"]
            return []

        with mock.patch.object(dns, "find_mdig", return_value="/opt/zapret2/mdig/mdig"), \
                mock.patch.object(dns, "_mdig_make_query", side_effect=fake_make), \
                mock.patch.object(dns, "_send_plain_dns", side_effect=fake_send), \
                mock.patch.object(dns, "_mdig_parse_query", side_effect=fake_parse):
            result = dns.mdig_custom_resolve(
                ["example.com", "EXAMPLE.com.", "bad domain", "*.wild.com", "1.2.3.4"],
                server="1.1.1.1",
            )
        self.assertTrue(result["ok"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["domains_total"], 1)
        self.assertEqual(result["results"][0]["domain"], "example.com")
        self.assertEqual(result["ipv4"], ["93.184.216.34"])
        self.assertEqual(result["ipv6"], ["2606:2800:220:1:248:1893:25c8:1946"])
        self.assertEqual(result["ipset_preview"], ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"])
        self.assertTrue(result["skipped"])  # invalid/wildcard/IP inputs reported
        self.assertFalse(result["system_dns_changed"])
        self.assertFalse(result["nfqws2_changed"])
        self.assertFalse(result["mdig_changed"])
        self.assertFalse(result["tgwsproxy_changed"])
        self.assertFalse(result["apply_all"])
        self.assertEqual(result["scope"], "zapret_only")
        self.assertNotIn(b"query-", repr(result).encode())  # no raw DNS leakage

    def test_max_domains_cap(self) -> None:
        from unittest import mock

        domains = [f"h{i}.example.com" for i in range(30)]
        with mock.patch.object(dns, "find_mdig", return_value="/x/mdig"), \
                mock.patch.object(dns, "_mdig_make_query", return_value=b"q"), \
                mock.patch.object(dns, "_send_plain_dns", return_value=b"a"), \
                mock.patch.object(dns, "_mdig_parse_query", return_value=["1.1.1.1"]):
            result = dns.mdig_custom_resolve(domains, server="9.9.9.9", max_domains=5)
        self.assertEqual(result["domains_total"], 5)
        self.assertTrue(any("лимит" in s["reason"] for s in result["skipped"]))

    def test_no_mdig_structured_failure(self) -> None:
        from unittest import mock

        with mock.patch.object(dns, "find_mdig", return_value=None):
            result = dns.mdig_custom_resolve(["example.com"], server="1.1.1.1")
        self.assertFalse(result["ok"])
        self.assertIn("mdig", result["error"])
        self.assertFalse(result["nfqws2_changed"])

    @unittest.skipUnless(dns.find_mdig(), "mdig not installed")
    def test_mdig_binary_make_query_format(self) -> None:
        mdig = dns.find_mdig()
        self.assertIsNotNone(mdig)
        query = dns._mdig_make_query(mdig, "example.com", "4", 5.0)
        self.assertGreater(len(query), 12)  # DNS header + question
        self.assertEqual(query[12:], b"\x07example\x03com\x00\x00\x01\x00\x01")


if __name__ == "__main__":
    unittest.main()
