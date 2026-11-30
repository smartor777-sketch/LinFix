"""P5: per-network memory for a working Cloudflare frontend domain.

The cache is only an optimization.  A remembered domain is checked again before
it is trusted, and callers must retain the normal pool fallback.  Only hashes
of network identifiers and DNS configuration are persisted; SSIDs, MAC
addresses, resolver addresses and NetworkManager UUIDs are never written.

State is versioned JSON.  The preferred location is
``/var/lib/linfix/cf-domain-cache.json``.  If that directory is not writable
for the unprivileged GUI/guard, a user-state fallback is used instead; reads
and reset operations cover both locations.  Tests can set
``LINFIX_CF_MEMORY`` to an explicit path.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from . import util
from .cfdomains import is_valid_domain, normalize_domain

SCHEMA = "linfix.cf-domain-memory"
SCHEMA_VERSION = 1
DEFAULT_TTL_SECONDS = 24 * 60 * 60
DEFAULT_CACHE_NAME = "cf-domain-cache.json"
DEFAULT_STATE_DIR = Path("/var/lib/linfix")
DEFAULT_NETWORK_NAMES = ("Домашний", "Мобильный", "Кафе")


class CfMemoryError(Exception):
    """A memory operation could not be persisted."""


def is_cf_domain(value: str) -> bool:
    """CF cache stores base domains, not generated kws2/kws4 hosts."""

    domain = normalize_domain(value)
    return bool(is_valid_domain(domain)) and not domain.startswith(("kws2.", "kws4."))


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass(frozen=True)
class NetworkContext:
    """Privacy-safe network context. No raw network identifiers."""

    network_id: str
    dns_fingerprint: str
    name_hint: str | None = None
    network_type: str | None = None

    @property
    def network_key(self) -> str:
        # DNS is deliberately part of the key, not just metadata.
        return _sha256(f"{self.network_id}\0{self.dns_fingerprint}")


def make_context(
    network_id: str,
    dns_fingerprint: str,
    *,
    name_hint: str | None = None,
    network_type: str | None = None,
) -> NetworkContext:
    """Construct a context without performing system discovery (useful for tests)."""

    return NetworkContext(
        network_id=_sha256(network_id) if network_id else _sha256("unknown-network"),
        dns_fingerprint=_sha256(dns_fingerprint) if dns_fingerprint else _sha256("unknown-dns"),
        name_hint=name_hint,
        network_type=network_type,
    )


@dataclass(frozen=True)
class CfMemoryEntry:
    network_key: str
    network_id: str
    dns_fingerprint: str
    cf_domain: str | None
    name: str
    checked_at: str | None
    ok: bool
    ttl_seconds: int = DEFAULT_TTL_SECONDS
    source: str = "manual"
    reason: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def is_fresh(self, *, now: datetime | None = None) -> bool:
        if not self.ok or not self.cf_domain or self.ttl_seconds <= 0:
            return False
        checked = _parse_time(self.checked_at)
        if checked is None:
            return False
        if checked.tzinfo is None:
            checked = checked.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        return (current - checked).total_seconds() < self.ttl_seconds


# ---------------------------------------------------------------------------
# privacy-safe network discovery
# ---------------------------------------------------------------------------


def _run_command(args: list[str]) -> str:
    try:
        completed = subprocess.run(
            args,
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if completed.returncode != 0:
        return ""
    return completed.stdout or ""


def _active_nm_connections() -> tuple[list[str], str | None]:
    output = _run_command(["nmcli", "-t", "-f", "UUID,TYPE,STATE", "connection", "show", "--active"])
    lines = sorted(line for line in output.splitlines() if line.strip())
    network_type: str | None = None
    for line in lines:
        fields = line.split(":")
        if len(fields) >= 2 and fields[1]:
            network_type = fields[1]
            break
    return lines, network_type


def _network_id() -> tuple[str, str | None]:
    override = os.environ.get("LINFIX_NETWORK_ID") or os.environ.get("LINFIX_NETWORK_KEY")
    if override:
        return _sha256("linfix-override\0" + override), os.environ.get("LINFIX_NETWORK_TYPE")

    lines, network_type = _active_nm_connections()
    if lines:
        # UUID/type raw values are hashed immediately; they are not returned or logged.
        return _sha256("networkmanager\0" + _canonical(lines)), network_type

    # Fallback when NetworkManager is absent: hash route identity, never emit it.
    route_json = _run_command(["ip", "-json", "route", "show", "default"])
    routes: object
    try:
        routes = json.loads(route_json) if route_json.strip() else []
    except json.JSONDecodeError:
        routes = route_json.splitlines()
    if routes:
        return _sha256("route\0" + _canonical(routes)), network_type or "route"

    return _sha256("unknown-network"), network_type or "unknown"


def _resolv_path() -> Path:
    return Path(os.environ.get("RESOLV_CONF", "/etc/resolv.conf")).expanduser()


def _read_resolv_conf(path: Path) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    result: list[str] = []
    for raw in lines:
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith(";"):
            continue
        # Keep resolver order and options: both can affect name resolution.
        result.append(line)
    return result


def _dns_snapshot() -> list[str]:
    override = os.environ.get("LINFIX_DNS_FINGERPRINT_OVERRIDE")
    if override:
        return [override]

    values = _read_resolv_conf(_resolv_path())

    # With systemd-resolved /etc/resolv.conf often only says 127.0.0.53.
    # Include per-link and global resolver configuration when available.
    values.extend(_run_command(["resolvectl", "status"]).splitlines())
    values.extend(_run_command(["systemd-resolve", "--status"]).splitlines())
    # NetworkManager can have per-connection DNS even when resolv.conf is shared.
    values.extend(_run_command(["nmcli", "-t", "-f", "IP4.DNS,IP4.DNS-SEARCH,IP6.DNS,IP6.DNS-SEARCH", "device", "show"]).splitlines())
    return values


def dns_fingerprint() -> str:
    """Hash active DNS configuration; never return or persist raw resolver data."""

    snapshot = [line.strip() for line in _dns_snapshot() if line.strip()]
    return _sha256("dns\0" + _canonical(snapshot))


def current_context() -> NetworkContext:
    network_id, network_type = _network_id()
    hint = None
    if network_type in {"ethernet", "802-3-ethernet", "wired"}:
        hint = "Домашний"
    elif network_type in {"wifi", "wireless", "802-11-wireless"}:
        hint = "Wi-Fi"
    elif network_type in {"gsm", "cdma", "wwan", "bluetooth"}:
        hint = "Мобильный"
    return NetworkContext(
        network_id=network_id,
        dns_fingerprint=dns_fingerprint(),
        name_hint=hint,
        network_type=network_type,
    )


def name_suggestions(ctx: NetworkContext | None = None) -> list[str]:
    """Suggest editable names; users may save any network name they prefer."""

    ctx = ctx or current_context()
    suggestions: list[str] = []
    for value in (ctx.name_hint, *DEFAULT_NETWORK_NAMES, f"network-{ctx.network_id[:8]}"):
        if value and value not in suggestions:
            suggestions.append(value)
    return suggestions


# ---------------------------------------------------------------------------
# versioned store
# ---------------------------------------------------------------------------


def cache_path() -> Path:
    override = os.environ.get("LINFIX_CF_MEMORY") or os.environ.get("LINFIX_CF_CACHE")
    if override:
        return Path(override).expanduser()
    state_dir = Path(os.environ.get("LINFIX_STATE_DIR", str(DEFAULT_STATE_DIR))).expanduser()
    return state_dir / DEFAULT_CACHE_NAME


def fallback_cache_path() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local" / "state"))).expanduser()
    return base / "linfix" / DEFAULT_CACHE_NAME


def _read_paths() -> list[Path]:
    primary = cache_path()
    if os.environ.get("LINFIX_CF_MEMORY") or os.environ.get("LINFIX_CF_CACHE"):
        return [primary]
    return [primary, fallback_cache_path()]


def _write_paths() -> list[Path]:
    return _read_paths()


def active_cache_path() -> Path:
    for path in _read_paths():
        if path.exists():
            return path
    return cache_path()


def _empty_store() -> dict[str, object]:
    return {"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "entries": {}}


def _entry_from_dict(raw: object) -> CfMemoryEntry | None:
    if not isinstance(raw, dict):
        return None
    try:
        network_key = str(raw["network_key"])
        network_id = str(raw["network_id"])
        dns_fingerprint = str(raw["dns_fingerprint"])
    except KeyError:
        return None
    domain = raw.get("cf_domain")
    domain = normalize_domain(str(domain)) if isinstance(domain, str) and domain.strip() else None
    if domain is not None and not is_cf_domain(domain):
        domain = None
    checked_at = raw.get("checked_at")
    ttl = raw.get("ttl_seconds", DEFAULT_TTL_SECONDS)
    if not isinstance(ttl, int) or isinstance(ttl, bool) or ttl < 0:
        ttl = DEFAULT_TTL_SECONDS
    return CfMemoryEntry(
        network_key=network_key,
        network_id=network_id,
        dns_fingerprint=dns_fingerprint,
        cf_domain=domain,
        name=str(raw.get("name") or f"network-{network_id[:8]}"),
        checked_at=str(checked_at) if isinstance(checked_at, str) else None,
        ok=bool(raw.get("ok", False)),
        ttl_seconds=ttl,
        source=str(raw.get("source") or "manual"),
        reason=str(raw.get("reason") or ""),
    )


def _load_path(path: Path) -> dict[str, object] | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    if not isinstance(raw, dict):
        return None
    if raw.get("schema") != SCHEMA or raw.get("schema_version") != SCHEMA_VERSION:
        return None
    entries_raw = raw.get("entries")
    if not isinstance(entries_raw, dict):
        return None
    entries: dict[str, dict[str, object]] = {}
    for key, value in entries_raw.items():
        entry = _entry_from_dict(value)
        if entry is not None:
            entries[str(key)] = entry.to_dict()
    return {"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "entries": entries}


def load_store() -> dict[str, object]:
    """Read the first valid store; corrupted/unknown-version files are ignored."""

    for path in _read_paths():
        store = _load_path(path)
        if store is not None:
            return store
    return _empty_store()


def save_store(store: dict[str, object]) -> Path:
    """Atomically persist a safe store, preferring /var/lib/linfix."""

    payload = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "entries": store.get("entries", {}),
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    errors: list[OSError] = []
    for target in _write_paths():
        try:
            util.atomic_write(target, text, mode=0o600)
            return target
        except OSError as exc:
            errors.append(exc)
    raise CfMemoryError("не удалось сохранить память CF-доменов")


def _entries(store: dict[str, object]) -> dict[str, dict[str, object]]:
    value = store.get("entries")
    if not isinstance(value, dict):
        return {}
    result: dict[str, dict[str, object]] = {}
    for key, raw in value.items():
        entry = _entry_from_dict(raw)
        if entry is not None:
            result[str(key)] = entry.to_dict()
    return result


def list_entries() -> list[CfMemoryEntry]:
    return [
        entry
        for entry in (_entry_from_dict(raw) for raw in _entries(load_store()).values())
        if entry is not None
    ]


def saved_networks(ctx: NetworkContext | None = None) -> list[dict[str, object]]:
    """List safe saved network/cache entries for selection in CLI/GUI."""

    ctx = ctx or current_context()
    result: list[dict[str, object]] = []
    for entry in list_entries():
        result.append(
            {
                "network_key": entry.network_key,
                "network_id": entry.network_id,
                "dns_fingerprint": entry.dns_fingerprint,
                "name": entry.name,
                "cf_domain": entry.cf_domain,
                "checked_at": entry.checked_at,
                "ok": entry.ok,
                "ttl_seconds": entry.ttl_seconds,
                "is_current": entry.network_key == ctx.network_key,
            }
        )
    result.sort(key=lambda item: (not bool(item["is_current"]), str(item["name"]).lower(), str(item["network_key"])))
    return result


def recall(ctx: NetworkContext, *, now: datetime | None = None) -> CfMemoryEntry | None:
    raw = _entries(load_store()).get(ctx.network_key)
    entry = _entry_from_dict(raw)
    if entry is None or not entry.is_fresh(now=now):
        return None
    return entry


def order_domains(domains: Iterable[str], ctx: NetworkContext) -> list[str]:
    """Return normalized pool with a fresh remembered domain first."""

    normalized: list[str] = []
    for raw in domains:
        domain = normalize_domain(raw)
        if domain and is_cf_domain(domain) and domain not in normalized:
            normalized.append(domain)
    remembered = recall(ctx)
    if remembered and remembered.cf_domain:
        normalized = [remembered.cf_domain, *[d for d in normalized if d != remembered.cf_domain]]
    return normalized


def _name_for_network(entries: dict[str, dict[str, object]], ctx: NetworkContext, name: str | None) -> str:
    if name and name.strip():
        return name.strip()[:120]
    for raw in entries.values():
        if raw.get("network_id") == ctx.network_id and str(raw.get("name") or "").strip():
            return str(raw["name"])
    return ctx.name_hint or f"network-{ctx.network_id[:8]}"


def remember(
    cf_domain: str,
    ctx: NetworkContext | None = None,
    *,
    name: str | None = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    source: str = "manual",
    reason: str = "",
) -> CfMemoryEntry:
    """Record a rechecked working domain; preserve a user-assigned network name."""

    ctx = ctx or current_context()
    domain = normalize_domain(cf_domain)
    if not is_cf_domain(domain):
        raise CfMemoryError(f"некорректный CF-домен: {cf_domain!r}")
    if ttl_seconds < 0:
        raise CfMemoryError("TTL не может быть отрицательным")

    store = load_store()
    entries = _entries(store)
    network_name = _name_for_network(entries, ctx, name)
    old = _entry_from_dict(entries.get(ctx.network_key))
    entry = CfMemoryEntry(
        network_key=ctx.network_key,
        network_id=ctx.network_id,
        dns_fingerprint=ctx.dns_fingerprint,
        cf_domain=domain,
        name=network_name,
        checked_at=_now_iso(),
        ok=True,
        ttl_seconds=ttl_seconds,
        source=source,
        reason=reason[:500],
    )
    # Keep the previous name even when only name was edited on a failed record.
    if old is not None and not name and old.name:
        entry = replace(entry, name=old.name)
    entries[ctx.network_key] = entry.to_dict()
    save_store({"entries": entries})
    return entry


def record_failure(
    cf_domain: str | None,
    ctx: NetworkContext | None = None,
    *,
    reason: str,
    source: str = "h2-check",
) -> CfMemoryEntry | None:
    """Mark a record not trusted; caller still performs pool fallback."""

    ctx = ctx or current_context()
    store = load_store()
    entries = _entries(store)
    old = _entry_from_dict(entries.get(ctx.network_key))
    domain = normalize_domain(cf_domain) if cf_domain else (old.cf_domain if old else None)
    if domain is not None and not is_cf_domain(domain):
        domain = None
    entry = CfMemoryEntry(
        network_key=ctx.network_key,
        network_id=ctx.network_id,
        dns_fingerprint=ctx.dns_fingerprint,
        cf_domain=domain,
        name=old.name if old else ctx.name_hint or f"network-{ctx.network_id[:8]}",
        checked_at=_now_iso(),
        ok=False,
        ttl_seconds=old.ttl_seconds if old else DEFAULT_TTL_SECONDS,
        source=source,
        reason=reason[:500],
    )
    entries[ctx.network_key] = entry.to_dict()
    try:
        save_store({"entries": entries})
    except CfMemoryError:
        # Failure to persist a negative optimization must not break networking.
        return entry
    return entry


def rename_network(
    name: str,
    *,
    ctx: NetworkContext | None = None,
    network_key: str | None = None,
    network_id: str | None = None,
) -> int:
    """Rename all DNS variants of a network; returns number of touched entries."""

    name = name.strip()
    if not name:
        raise CfMemoryError("название сети не может быть пустым")
    if len(name) > 120:
        raise CfMemoryError("название сети слишком длинное")
    ctx = ctx or current_context()
    match_key = network_key or ctx.network_key

    store = load_store()
    entries = _entries(store)
    if network_id:
        match_network_id = network_id
    elif network_key:
        selected = entries.get(network_key)
        match_network_id = str(selected.get("network_id")) if selected else ""
    else:
        match_network_id = ctx.network_id

    touched = 0
    found = False
    for key, raw in list(entries.items()):
        if key == match_key or (match_network_id and raw.get("network_id") == match_network_id):
            raw["name"] = name
            touched += 1
            found = True
    if not found:
        # Name-only record: safe to create; it cannot authorize a domain by itself.
        entries[match_key] = CfMemoryEntry(
            network_key=match_key,
            network_id=match_network_id,
            dns_fingerprint=ctx.dns_fingerprint,
            cf_domain=None,
            name=name,
            checked_at=None,
            ok=False,
        ).to_dict()
        touched = 1
    save_store({"entries": entries})
    return touched


def forget(ctx: NetworkContext | None = None, *, network_key: str | None = None) -> bool:
    """Remove current or selected network's records (all DNS variants)."""

    ctx = ctx or current_context()
    match_key = network_key or ctx.network_key
    store = load_store()
    entries = _entries(store)
    if network_key:
        selected = entries.get(network_key)
        match_network_id = str(selected.get("network_id")) if selected else ""
    else:
        match_network_id = ctx.network_id
    keys = [
        key
        for key, raw in entries.items()
        if key == match_key or (match_network_id and raw.get("network_id") == match_network_id)
    ]
    if not keys:
        return False
    source = active_cache_path()
    if source.exists():
        try:
            util.backup_file(source, tag="cfmemory-forget", backup_dir=source.parent / "backups")
        except OSError as exc:
            raise CfMemoryError(f"не удалось создать бэкап перед удалением: {exc}") from exc
    for key in keys:
        entries.pop(key, None)
    save_store({"entries": entries})
    return True


def reset_memory(*, all_networks: bool = True, ctx: NetworkContext | None = None) -> dict[str, object]:
    """Manual reset. Existing state is backed up before rewriting it."""

    store = load_store()
    entries = _entries(store)
    before = len(entries)
    if all_networks:
        remaining: dict[str, dict[str, object]] = {}
    else:
        ctx = ctx or current_context()
        remaining = {
            key: raw
            for key, raw in entries.items()
            if key != ctx.network_key and raw.get("network_id") != ctx.network_id
        }

    backups: list[str] = []
    for path in _read_paths():
        if not path.exists():
            continue
        try:
            backup = util.backup_file(path, tag="cfmemory-reset", backup_dir=path.parent / "backups")
            backups.append(str(backup))
        except OSError as exc:
            # A destructive reset must not happen if its recovery copy failed.
            raise CfMemoryError(f"не удалось создать бэкап перед сбросом: {exc}") from exc

    target = save_store({"entries": remaining})
    removed = before - len(remaining)
    return {"removed": removed, "backups": backups, "cache_path": str(target)}


def status(ctx: NetworkContext | None = None) -> dict[str, object]:
    ctx = ctx or current_context()
    current = recall(ctx)
    entries = list_entries()
    matching_name = current.name if current else _name_for_network(_entries(load_store()), ctx, None)
    return {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "network_key": ctx.network_key,
        "network_id": ctx.network_id,
        "dns_fingerprint": ctx.dns_fingerprint,
        "name": matching_name,
        "suggested_names": name_suggestions(ctx),
        "remembered": current.to_dict() if current else None,
        "entries": len(entries),
        "saved_networks": saved_networks(ctx),
        "cache_path": str(active_cache_path()),
        "write_path": str(cache_path()),
        "fallback_path": str(fallback_cache_path()),
        "ttl_seconds": current.ttl_seconds if current else DEFAULT_TTL_SECONDS,
    }
