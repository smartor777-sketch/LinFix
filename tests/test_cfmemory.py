"""P5 per-network CF-domain memory."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from linfix import cfmemory, guard


class CfMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.cache = self.root / "cf-domain-cache.json"
        env = mock.patch.dict(os.environ, {"LINFIX_CF_MEMORY": str(self.cache)}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        self.ctx = cfmemory.make_context(
            "secret-provider-uuid", "secret-resolver", name_hint="Домашний", network_type="wifi"
        )

    def test_remember_recall_and_order(self) -> None:
        entry = cfmemory.remember(
            "Kws2.Pclead.CO.UK".lower().replace("kws2.", ""),
            self.ctx,
            name="Домашний",
            source="test",
            reason="test",
        )
        # use a real CF base domain, not a kws host
        self.assertEqual(entry.cf_domain, "pclead.co.uk")
        recalled = cfmemory.recall(self.ctx)
        self.assertIsNotNone(recalled)
        assert recalled is not None
        self.assertEqual(recalled.cf_domain, "pclead.co.uk")
        self.assertEqual(recalled.name, "Домашний")
        self.assertEqual(
            cfmemory.order_domains(["offshor.co.uk", "pclead.co.uk"], self.ctx),
            ["pclead.co.uk", "offshor.co.uk"],
        )

    def test_domain_is_normalized_and_validated(self) -> None:
        entry = cfmemory.remember("PCLEAD.co.uk.", self.ctx)
        self.assertEqual(entry.cf_domain, "pclead.co.uk")
        with self.assertRaises(cfmemory.CfMemoryError):
            cfmemory.remember("kws2.pclead.co.uk.evil", self.ctx)

    def test_dns_change_is_separate_key_and_invalidation(self) -> None:
        cfmemory.remember("pclead.co.uk", self.ctx, name="Домашний")
        changed_dns = cfmemory.make_context(
            "secret-provider-uuid", "another-resolver", name_hint="Домашний", network_type="wifi"
        )
        self.assertNotEqual(self.ctx.network_key, changed_dns.network_key)
        self.assertIsNone(cfmemory.recall(changed_dns))
        # network id remains stable; only DNS fingerprint changes
        same_network = cfmemory.NetworkContext(
            network_id=self.ctx.network_id,
            dns_fingerprint=changed_dns.dns_fingerprint,
            name_hint="Домашний",
            network_type="wifi",
        )
        self.assertEqual(self.ctx.network_id, same_network.network_id)
        self.assertNotEqual(self.ctx.network_key, same_network.network_key)
        self.assertIsNone(cfmemory.recall(same_network))

    def test_ttl_expiry_and_failed_records_do_not_recall(self) -> None:
        cfmemory.remember("pclead.co.uk", self.ctx, ttl_seconds=10)
        future = datetime.now(timezone.utc) + timedelta(seconds=11)
        self.assertIsNone(cfmemory.recall(self.ctx, now=future))
        raw = json.loads(self.cache.read_text(encoding="utf-8"))
        raw["entries"][self.ctx.network_key]["checked_at"] = datetime.now(timezone.utc).isoformat()
        raw["entries"][self.ctx.network_key]["ok"] = False
        self.cache.write_text(json.dumps(raw), encoding="utf-8")
        self.assertIsNone(cfmemory.recall(self.ctx))

    def test_record_failure_invalidates_recall(self) -> None:
        cfmemory.remember("pclead.co.uk", self.ctx)
        cfmemory.record_failure("pclead.co.uk", self.ctx, reason="probe failed")
        self.assertIsNone(cfmemory.recall(self.ctx))
        raw = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertFalse(raw["entries"][self.ctx.network_key]["ok"])

    def test_privacy_no_raw_network_or_dns_values(self) -> None:
        raw_network = "very-secret-provider-uuid"
        raw_dns = "secret-resolver.internal"
        ctx = cfmemory.make_context(raw_network, raw_dns)
        cfmemory.remember("pclead.co.uk", ctx, name="Кафе")
        text = self.cache.read_text(encoding="utf-8")
        self.assertNotIn(raw_network, text)
        self.assertNotIn(raw_dns, text)
        self.assertNotIn("secret-resolver.internal", text)
        payload = cfmemory.status(ctx)
        self.assertNotIn(raw_network, json.dumps(payload))
        self.assertNotIn(raw_dns, json.dumps(payload))

    def test_user_network_names_and_rename_across_dns(self) -> None:
        cfmemory.remember("pclead.co.uk", self.ctx, name="Кафе")
        # same network id, different DNS key
        other = cfmemory.NetworkContext(
            network_id=self.ctx.network_id,
            dns_fingerprint=cfmemory.make_context("x", "other").dns_fingerprint,
            name_hint=None,
            network_type="wifi",
        )
        touched = cfmemory.rename_network("Мобильный", ctx=self.ctx)
        self.assertGreaterEqual(touched, 1)
        names = [entry.name for entry in cfmemory.list_entries()]
        self.assertIn("Мобильный", names)
        # renaming matches network id, not only current DNS key
        cfmemory.remember("offshor.co.uk", other, name="Мобильный")
        cfmemory.rename_network("Домашний", ctx=self.ctx)
        self.assertTrue(all(entry.name == "Домашний" for entry in cfmemory.list_entries() if entry.network_id == self.ctx.network_id))
        suggestions = cfmemory.name_suggestions(self.ctx)
        for name in ("Домашний", "Мобильный", "Кафе"):
            self.assertIn(name, suggestions)

    def test_selected_network_rename_does_not_rename_current(self) -> None:
        other = cfmemory.make_context("completely-other-network", "other-dns", name_hint="Кафе")
        cfmemory.remember("pclead.co.uk", self.ctx, name="Домашний")
        cfmemory.remember("offshor.co.uk", other, name="Кафе")
        cfmemory.rename_network("Мобильный", ctx=self.ctx, network_key=other.network_key)
        by_key = {entry.network_key: entry.name for entry in cfmemory.list_entries()}
        self.assertEqual(by_key[self.ctx.network_key], "Домашний")
        self.assertEqual(by_key[other.network_key], "Мобильный")
        saved = cfmemory.saved_networks(self.ctx)
        self.assertEqual(len(saved), 2)
        self.assertTrue(any(item["is_current"] for item in saved))

    def test_selected_network_forget_does_not_forget_current(self) -> None:
        other = cfmemory.make_context("completely-other-network", "other-dns")
        cfmemory.remember("pclead.co.uk", self.ctx, name="Домашний")
        cfmemory.remember("offshor.co.uk", other, name="Кафе")
        self.assertTrue(cfmemory.forget(self.ctx, network_key=other.network_key))
        self.assertIsNotNone(cfmemory.recall(self.ctx))
        self.assertIsNone(cfmemory.recall(other))

    def test_name_only_record_cannot_authorize_domain(self) -> None:
        cfmemory.rename_network("Кафе", ctx=self.ctx)
        self.assertIsNone(cfmemory.recall(self.ctx))
        raw = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertIsNone(raw["entries"][self.ctx.network_key]["cf_domain"])

    def test_reset_backs_up_and_writes_empty_versioned_store(self) -> None:
        cfmemory.remember("pclead.co.uk", self.ctx)
        result = cfmemory.reset_memory(all_networks=True)
        self.assertEqual(result["removed"], 1)
        self.assertTrue(result["backups"])
        store = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(store["schema"], cfmemory.SCHEMA)
        self.assertEqual(store["schema_version"], 1)
        self.assertEqual(store["entries"], {})

    def test_reset_current_only(self) -> None:
        other = cfmemory.make_context("other", "dns")
        cfmemory.remember("pclead.co.uk", self.ctx)
        cfmemory.remember("offshor.co.uk", other)
        result = cfmemory.reset_memory(all_networks=False, ctx=self.ctx)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(cfmemory.recall(self.ctx), None)
        self.assertIsNotNone(cfmemory.recall(other))

    def test_forget_current_network_all_dns_variants(self) -> None:
        cfmemory.remember("pclead.co.uk", self.ctx)
        other_dns = cfmemory.NetworkContext(
            network_id=self.ctx.network_id,
            dns_fingerprint=cfmemory.make_context("x", "other").dns_fingerprint,
        )
        cfmemory.remember("offshor.co.uk", other_dns)
        self.assertTrue(cfmemory.forget(self.ctx))
        self.assertEqual(cfmemory.list_entries(), [])

    def test_corrupt_or_unknown_version_is_ignored(self) -> None:
        self.cache.write_text("not json", encoding="utf-8")
        self.assertEqual(cfmemory.list_entries(), [])
        self.cache.write_text(json.dumps({"schema": cfmemory.SCHEMA, "schema_version": 999, "entries": {}}), encoding="utf-8")
        self.assertEqual(cfmemory.list_entries(), [])


class H2MemoryIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.cache = Path(self._tmp.name) / "cf-domain-cache.json"
        env = mock.patch.dict(os.environ, {"LINFIX_CF_MEMORY": str(self.cache)}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        self.ctx = cfmemory.make_context("network", "dns")
        patcher = mock.patch.object(cfmemory, "current_context", return_value=self.ctx)
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def report(domain: str, ok: bool):
        probe = SimpleNamespace(domain=domain, tls_ok=ok, body_ok=ok)
        return SimpleNamespace(probes=[probe], tls_ok=ok, body_ok=ok)

    def test_cached_domain_rechecked_first_and_success_recorded(self) -> None:
        cfmemory.remember("pclead.co.uk", self.ctx)
        seen: list[list[str]] = []

        def check(domains, **kwargs):
            seen.append(list(domains))
            return self.report(domains[0], True)

        with mock.patch("linfix.guard.tgws.find_config_path", return_value=None), \
             mock.patch("linfix.guard.cfprofile.check_profile", side_effect=check):
            self.assertTrue(guard.h2_works_now())
        self.assertEqual(seen[0], ["pclead.co.uk"])
        recalled = cfmemory.recall(self.ctx)
        assert recalled is not None
        self.assertEqual(recalled.source, "h2-check")

    def test_failed_cached_domain_falls_back_to_pool_and_updates(self) -> None:
        cfmemory.remember("pclead.co.uk", self.ctx)
        seen: list[list[str]] = []

        def check(domains, **kwargs):
            seen.append(list(domains))
            # cached domain fails, ordinary pool fallback succeeds
            return self.report(domains[0], len(seen) > 1)

        with mock.patch("linfix.guard.tgws.find_config_path", return_value=None), \
             mock.patch("linfix.guard.cfprofile.check_profile", side_effect=check):
            self.assertTrue(guard.h2_works_now())
        self.assertEqual(seen[0], ["pclead.co.uk"])
        self.assertNotEqual(seen[1], [])  # ordinary pool is checked
        recalled = cfmemory.recall(self.ctx)
        assert recalled is not None
        self.assertTrue(recalled.ok)

    def test_no_cache_memory_persistence_error_does_not_break_networking(self) -> None:
        with mock.patch("linfix.guard.tgws.find_config_path", return_value=None), \
             mock.patch("linfix.guard.cfprofile.check_profile", return_value=self.report("pclead.co.uk", True)), \
             mock.patch("linfix.cfmemory.remember", side_effect=cfmemory.CfMemoryError("read-only")):
            self.assertTrue(guard.h2_works_now())


if __name__ == "__main__":
    unittest.main()
