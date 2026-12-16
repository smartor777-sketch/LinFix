"""Тесты read-only GGC-диагностики."""

from __future__ import annotations

import unittest
from unittest import mock

from linfix import ggc


def _mapping(cluster: str = "lclgaa-ah") -> ggc.Mapping:
    return ggc.Mapping(
        public_ip="31.77.15.162",
        cluster=cluster,
        subnet="31.77.15.128/26",
        raw=f"31.77.15.162 => {cluster} (31.77.15.128/26)",
    )


def _node(
    rr: int = 1,
    *,
    status: str = ggc.STATUS_TLS_OK,
    host: str = "rr1---sn-x.googlevideo.com",
) -> ggc.NodeResult:
    return ggc.NodeResult(
        rr=rr,
        host=host,
        candidates=(host,),
        addresses=("1.2.3.4",),
        dns_system=("1.2.3.4",),
        dns_doh=(),
        used_ip="1.2.3.4",
        tcp_ok=status in {ggc.STATUS_TLS_OK, ggc.STATUS_TCP_ONLY},
        tls_ok=status == ggc.STATUS_TLS_OK,
        tcp_ms=10,
        tls_ms=25 if status == ggc.STATUS_TLS_OK else None,
        status=status,
        error="",
    )


class ParseMappingTests(unittest.TestCase):
    def test_plain_format(self) -> None:
        mapping = ggc.parse_mapping(
            "31.77.15.162 => lclgaa-ah (31.77.15.128/26)"
        )
        self.assertEqual(mapping.public_ip, "31.77.15.162")
        self.assertEqual(mapping.cluster, "lclgaa-ah")
        self.assertEqual(mapping.subnet, "31.77.15.128/26")

    def test_html_escaped_arrow(self) -> None:
        mapping = ggc.parse_mapping(
            "31.77.15.162 =&gt; lclgaa-ah (31.77.15.128/26)"
        )
        self.assertEqual(mapping.cluster, "lclgaa-ah")

    def test_without_ip(self) -> None:
        mapping = ggc.parse_mapping("  =>  lga25s86  ")
        self.assertEqual(mapping.public_ip, "")
        self.assertEqual(mapping.cluster, "lga25s86")
        self.assertIsNone(mapping.subnet)

    def test_extra_whitespace(self) -> None:
        mapping = ggc.parse_mapping("1.2.3.4   =>    lclgaa-ah   (10.0.0.0/8)")
        self.assertEqual(mapping.cluster, "lclgaa-ah")
        self.assertEqual(mapping.subnet, "10.0.0.0/8")

    def test_invalid_responses(self) -> None:
        for text in ("", "no separator", "1.2.3.4 =>", "1.2.3.4 => UPPER"):
            with self.subTest(text=text):
                with self.assertRaises(ggc.GgcError):
                    ggc.parse_mapping(text)

    def test_not_a_string(self) -> None:
        with self.assertRaises(ggc.GgcError):
            ggc.parse_mapping(b"1.2.3.4 => lclgaa-ah")  # type: ignore[arg-type]


class ClusterConversionTests(unittest.TestCase):
    def test_isp_gcc_format(self) -> None:
        self.assertEqual(ggc.cluster_to_sn("lclgaa-ah"), "ajab55-5i")

    def test_iata_format(self) -> None:
        self.assertEqual(ggc.cluster_to_sn("lga25s86"), "ab5l6nrd")
        self.assertEqual(ggc.cluster_to_sn("svo25s12"), "n8vl6nel")

    def test_unknown_formats(self) -> None:
        for cluster in ("unknown", "lclgaa-", "-ah", "lga25s8", ""):
            with self.subTest(cluster=cluster):
                self.assertIsNone(ggc.cluster_to_sn(cluster))


class NodeCandidatesTests(unittest.TestCase):
    def test_prefers_sn_name(self) -> None:
        hosts = ggc.node_candidates(3, _mapping(), "ajab55-5i")
        self.assertEqual(
            hosts,
            (
                "rr3---sn-ajab55-5i.googlevideo.com",
                "rr3.lclgaa-ah.googlevideo.com",
            ),
        )

    def test_without_sn_name(self) -> None:
        hosts = ggc.node_candidates(3, _mapping(), None)
        self.assertEqual(hosts, ("rr3.lclgaa-ah.googlevideo.com",))


class ProbeNodeTests(unittest.TestCase):
    def test_tls_ok(self) -> None:
        with mock.patch.object(ggc, "_system_addresses", return_value=("1.2.3.4",)), \
             mock.patch.object(
                 ggc,
                 "_connect_probe",
                 return_value=(True, True, 10, 25, "1.2.3.4", "TLSv1.3"),
             ):
            node = ggc.probe_node(1, _mapping(), "ajab55-5i", timeout=1.0)
        self.assertEqual(node.status, ggc.STATUS_TLS_OK)
        self.assertTrue(node.tls_ok)
        self.assertEqual(node.used_ip, "1.2.3.4")

    def test_tcp_only(self) -> None:
        with mock.patch.object(ggc, "_system_addresses", return_value=("1.2.3.4",)), \
             mock.patch.object(
                 ggc,
                 "_connect_probe",
                 return_value=(True, False, 10, None, "1.2.3.4", "TLS reset"),
             ):
            node = ggc.probe_node(1, _mapping(), "ajab55-5i", timeout=1.0)
        self.assertEqual(node.status, ggc.STATUS_TCP_ONLY)
        self.assertTrue(node.tcp_ok)
        self.assertFalse(node.tls_ok)

    def test_dns_only(self) -> None:
        with mock.patch.object(ggc, "_system_addresses", return_value=("1.2.3.4",)), \
             mock.patch.object(
                 ggc,
                 "_connect_probe",
                 return_value=(False, False, None, None, None, "TCP timeout"),
             ):
            node = ggc.probe_node(1, _mapping(), "ajab55-5i", timeout=1.0)
        self.assertEqual(node.status, ggc.STATUS_DNS_ONLY)

    def test_no_dns(self) -> None:
        with mock.patch.object(ggc, "_system_addresses", return_value=()), \
             mock.patch.object(ggc, "_doh_addresses", return_value=()), \
             mock.patch.object(ggc, "_connect_probe") as connect:
            node = ggc.probe_node(1, _mapping(), "ajab55-5i", timeout=1.0)
        self.assertEqual(node.status, ggc.STATUS_NO_DNS)
        connect.assert_not_called()

    def test_falls_back_to_cluster_name_when_sn_does_not_resolve(self) -> None:
        def fake_system(host: str) -> tuple[str, ...]:
            return () if "---sn-" in host else ("5.6.7.8",)

        with mock.patch.object(ggc, "_system_addresses", side_effect=fake_system), \
             mock.patch.object(ggc, "_doh_addresses", return_value=()), \
             mock.patch.object(
                 ggc,
                 "_connect_probe",
                 return_value=(True, True, 10, 20, "5.6.7.8", "TLSv1.3"),
             ):
            node = ggc.probe_node(1, _mapping(), "ajab55-5i", timeout=1.0)

        self.assertEqual(node.host, "rr1.lclgaa-ah.googlevideo.com")
        self.assertEqual(node.status, ggc.STATUS_TLS_OK)
        self.assertEqual(len(node.candidates), 2)


class ProbeReportTests(unittest.TestCase):
    def test_report_counts(self) -> None:
        nodes = [
            _node(1, status=ggc.STATUS_TLS_OK),
            _node(2, status=ggc.STATUS_DNS_ONLY),
            _node(3, status=ggc.STATUS_NO_DNS),
        ]
        by_rr = {node.rr: node for node in nodes}

        def fake_probe(
            rr: int, mapping: ggc.Mapping, sn: str | None, timeout: float
        ) -> ggc.NodeResult:
            return by_rr[rr]

        with mock.patch.object(ggc, "fetch_mapping", return_value=_mapping()), \
             mock.patch.object(ggc, "probe_node", side_effect=fake_probe):
            report = ggc.probe_report(timeout=1.0, nodes=3)

        self.assertTrue(report["ok"])
        self.assertEqual(report["total"], 3)
        self.assertEqual(report["reachable"], 1)
        self.assertEqual(report["dns_ok"], 2)
        self.assertFalse(report["applied"])
        self.assertFalse(report["changed"])
        self.assertTrue(report["read_only"])
        self.assertEqual(report["mapping"]["cluster"], "lclgaa-ah")
        self.assertEqual(report["mapping"]["sn"], "ajab55-5i")

    def test_mapping_error_is_reported_without_raising(self) -> None:
        with mock.patch.object(
            ggc, "fetch_mapping", side_effect=ggc.GgcError("redirector недоступен")
        ):
            report = ggc.probe_report(timeout=1.0)

        self.assertFalse(report["ok"])
        self.assertEqual(report["nodes"], [])
        self.assertEqual(report["total"], 0)
        self.assertIn("redirector", str(report["error"]))
        self.assertFalse(report["applied"])

    def test_node_count_is_clamped(self) -> None:
        with mock.patch.object(ggc, "fetch_mapping", return_value=_mapping()), \
             mock.patch.object(ggc, "probe_node", return_value=_node()) as probe:
            report = ggc.probe_report(timeout=1.0, nodes=0)

        self.assertEqual(report["total"], 1)
        probe.assert_called_once()


if __name__ == "__main__":
    unittest.main()
