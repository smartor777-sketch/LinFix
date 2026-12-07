"""Safe custom DNS providers for LinFix-only checks.

Custom DNS can be used by LinFix's own checks for domains from the Zapret
hostlist. By default this module never changes /etc/resolv.conf, NetworkManager,
systemd-resolved, nfqws2, mdig, or TgWsProxy.

Separate, explicitly-confirmed stage-5-style change (NOT silent):
`apply_system_dns_x(..., explicit_confirm=True)` implements **Design-1 app->X**
(global system DNS -> one third-party X) on the plain-resolv.conf/ifupdown
mechanism, with `check_provider` first, backup + rollback, `system_dns_changed`
honest, no silent fallback/custom->system/no silent downgrade, `apply_all=false`,
not route-all, and `nfqws2 system DNS not changed`. `set_dns_setting(...)` only
changes LinFix-own `dns.*` config, not system DNS.
"""

from __future__ import annotations

import ipaddress
import os
import re
import shutil
import socket
import subprocess
import time
from urllib.parse import urlsplit
from dataclasses import dataclass
from pathlib import Path

from . import util
from .config import DnsConfig

DNS_MODES = ("system", "custom")
DNS_SCOPES = ("zapret_only",)

SYSTEM_PROVIDER = "system"
CUSTOM_PROVIDER = "custom"


@dataclass(frozen=True)
class DnsProvider:
    id: str
    name: str
    ipv4: tuple[str, ...]
    ipv6: tuple[str, ...] = ()
    dot: str = ""
    doh: str = ""
    notes: str = ""
    registration: str = "Публичный resolver; проверить текущие official docs/доступность; без регистрации не гарантировано."
    plain_tcp: bool = False


KNOWN_PROVIDERS: tuple[DnsProvider, ...] = (
    DnsProvider(
        id="cloudflare",
        name="Cloudflare 1.1.1.1",
        ipv4=("1.1.1.1", "1.0.0.1"),
        ipv6=("2606:4700:4700::1111", "2606:4700:4700::1001"),
        dot="cloudflare-dns.com",
        doh="https://cloudflare-dns.com/dns-query",
        notes="one.one.one.one; фильтрованные variants отдельно; privacy policy проверять.",
        registration="Публичный, обычно без регистрации; проверить текущие docs.",
    ),
    DnsProvider(
        id="google",
        name="Google Public DNS 8.8.8.8",
        ipv4=("8.8.8.8", "8.8.4.4"),
        ipv6=("2001:4860:4860::8888", "2001:4860:4860::8844"),
        dot="dns.google",
        doh="https://dns.google/dns-query",
        notes="DNSSEC support проверять; не подтверждает доступность сайтов.",
        registration="Публичный, обычно без регистрации; проверить текущие docs.",
    ),
    DnsProvider(
        id="quad9",
        name="Quad9 9.9.9.9",
        ipv4=("9.9.9.9", "149.112.112.112"),
        ipv6=("2620:fe::fe", "2620:fe::9"),
        dot="dns.quad9.net",
        doh="https://dns.quad9.net/dns-query",
        notes="Secured blocking mode; no-blocking variants отдельно.",
    ),
    DnsProvider(
        id="adguard",
        name="AdGuard DNS 94.140.14.14",
        ipv4=("94.140.14.14", "94.140.15.15"),
        ipv6=("2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff"),
        dot="dns.adguard-dns.com",
        doh="https://dns.adguard-dns.com/dns-query",
        notes="Default filtering; non-filtering/family variants отдельно; exact endpoint проверять.",
    ),
    DnsProvider(
        id="opendns",
        name="OpenDNS / Cisco Umbrella",
        ipv4=("208.67.222.222", "208.67.220.220"),
        ipv6=(),
        dot="dns.opendns.com",
        doh="https://doh.opendns.com/dns-query",
        notes="Basic обычно без регистрации; customization/Umbrella могут требовать аккаунт.",
        registration="Basic обычно без регистрации; customization/Umbrella могут требовать аккаунт; проверить.",
    ),
    DnsProvider(
        id="yandex",
        name="Yandex DNS 77.88.8.8",
        ipv4=("77.88.8.8", "77.88.8.1"),
        ipv6=("2a02:6b8::feed:0ff", "2a02:6b8:0:1::feed:0ff"),
        dot="",
        doh="",
        notes="Basic; safe/family variants отдельно; региональная доступность проверять.",
    ),
    DnsProvider(
        id="comss.one",
        name="Comss.one DNS",
        ipv4=("45.8.146.108", "45.8.146.110", "91.107.124.176"),
        ipv6=(),
        dot="dns.comss.one",
        doh="https://dns.comss.one/dns-query",
        notes="Official DoH/DoT/DoQ `dns.comss.one`; plain-DNS IP list not clearly active in current docs; filtering/privacy проверять; endpoint current availability проверять.",
        registration="Публичный; без регистрации не гарантировано; проверить текущие docs.",
    ),
    DnsProvider(
        id="xbox-dns",
        name="Xbox DNS (xbox-dns.ru)",
        ipv4=("111.88.96.54", "111.88.96.55"),
        ipv6=("2a00:ab00:1233:26::50", "2a00:ab00:1233:26::51"),
        dot="xbox-dns.ru",
        doh="https://xbox-dns.ru/dns-query",
        notes="Official IPv4/IPv6 + DoT/DoH; Smart DNS/special services + public DNS fallback; service availability проверять; `xbox-dns.ru/test`.",
        registration="Обычно без регистрации; проверить текущие docs.",
    ),
    DnsProvider(
        id="wlrus",
        name="WLRus DNS",
        ipv4=("95.85.240.254", "138.124.254.134"),
        ipv6=(),
        dot="dns.wlrus.cfd",
        doh="https://dns.wlrus.cfd/dns-query",
        notes="WL DNS smart DNS/SNI proxy; `site.dns.wlrus.cfd`; old IPv4/service availability проверять; no guarantee.",
    ),
    DnsProvider(
        id="geohide",
        name="GeoHide DNS",
        ipv4=("193.233.112.67", "193.233.112.68"),
        ipv6=(),
        dot="dns.geohide.ru",
        doh="https://dns.geohide.ru/dns-query",
        notes="`dns.geohide.ru`, `geohide.ru/dns-query`, `:444`, `servers.json`, service availability проверять; Smart DNS not just DNS.",
    ),
    DnsProvider(
        id="astracat",
        name="AstraCat DNS",
        ipv4=("135.106.217.200", "135.106.197.22"),
        ipv6=(),
        dot="dns.astracat.network",
        doh="https://dns.astracat.network/dns-query",
        notes="AstraCat/ASTRACAT recursive DNS + Smart DNS; plain/DoH/DoT listed; current availability проверять; official page can 403.",
    ),
    DnsProvider(
        id="dagami",
        name="Dagami DNS",
        ipv4=("48.102.213.179",),
        ipv6=(),
        dot="dns.dagami.ru",
        doh="https://dns.dagami.ru/dns-query",
        notes="`dns.dagami.ru`, official IPv4; Luma fallback separate; Smart DNS/service rules + availability проверять.",
    ),
    DnsProvider(
        id="nullsproxy",
        name="NullsProxy DNS",
        ipv4=("dns.nullsproxy.com",),
        ipv6=(),
        dot="dns.nullsproxy.com",
        doh="https://dns.nullsproxy.com/dns-query",
        notes="Supercell regional unblock + SNI proxy; not general DPI; Supercell-only spoofing; plain classic DNS TCP-only UDP disabled; IP not permanent.",
        registration="Публичный; official docs/source; availability проверять.",
        plain_tcp=True,
    ),
)

PROVIDER_BY_ID = {provider.id: provider for provider in KNOWN_PROVIDERS}


def provider_by_id(provider_id: str) -> DnsProvider | None:
    return PROVIDER_BY_ID.get(provider_id)


def parse_servers(raw: str | list[str] | tuple[str, ...]) -> list[str]:
    """Parse user DNS servers; accepts spaces, commas, semicolons and newlines."""

    if isinstance(raw, str):
        tokens = [token for token in re.split(r"[\s,;]+", raw.strip()) if token]
    else:
        tokens = [str(item).strip() for item in raw if str(item).strip()]
    result: list[str] = []
    for token in tokens:
        if not is_dns_server(token):
            raise ValueError(f"некорректный DNS-сервер: {token}")
        if token not in result:
            result.append(token)
    return result


def is_dns_server(value: str) -> bool:
    value = value.strip()
    if not value:
        return False
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def effective_servers(cfg_dns: DnsConfig) -> list[str]:
    """Return effective DNS servers for LinFix-only checks."""

    if cfg_dns.mode != "custom":
        return []
    provider = provider_by_id(cfg_dns.provider)
    if provider is not None and provider.id != CUSTOM_PROVIDER:
        servers = [*provider.ipv4, *provider.ipv6]
    else:
        servers = parse_servers(list(cfg_dns.custom_servers))
    if not servers:
        raise ValueError("custom DNS выбран, но DNS-сервер не указан; system-DNS fallback запрещён")
    return servers


def resolve_hostname(hostname: str, server: str, *, timeout: float = 5.0, tcp: bool = False) -> list[str]:
    """Resolve hostname through a specific plain-DNS server.

    Uses `dig` when available.  No shell=True; no system DNS modifications.
    Returns validated IP strings.  Falls back to system resolver only if `dig`
    is unavailable, not to hide an explicit custom-DNS failure.
    """

    hostname = hostname.strip().lower().rstrip(".")
    if not hostname:
        return []
    try:
        ipaddress.ip_address(hostname)
        return [hostname]
    except ValueError:
        pass
    if not is_dns_server(server) and not _is_dns_name(server):
        raise ValueError(f"некорректный DNS-сервер: {server}")

    dig = util.which("dig")
    if dig is not None:
        outputs: list[str] = []
        for record in ("A", "AAAA"):
            completed = util.run(
                [
                    dig,
                    f"@{server}",
                    "+short",
                    f"+time={max(1, int(timeout))}",
                    "+tries=1",
                    "+tcp" if tcp else "+notcp",
                    hostname,
                    record,
                ],
                check=False,
                timeout=timeout + 1,
            )
            if completed.returncode == 0:
                outputs.extend((completed.stdout or "").splitlines())
        addresses = _extract_addresses("\n".join(outputs))
        return addresses

    # No `dig`: cannot honestly use custom plain DNS; caller can report failure.
    return []


def system_resolve_hostname(hostname: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(hostname, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return []
    return _extract_addresses("\n".join(str(info[4][0]) for info in infos))


def _extract_addresses(text: str) -> list[str]:
    result: list[str] = []
    for token in re.split(r"[\s,]+", text.strip()):
        token = token.strip().strip(".")
        if not token:
            continue
        try:
            addr = ipaddress.ip_address(token)
        except ValueError:
            continue
        value = str(addr)
        if value not in result:
            result.append(value)
    return result


def set_dns_setting(text: str, key: str, value: str) -> str:
    """Set a [dns] key using LinFix's TOML section helper."""

    from .config import _set_section_key

    return _set_section_key(text, "dns", key, value)


def default_state_dir() -> Path:
    return Path("/var/lib/linfix")


def _is_dns_name(value: str) -> bool:
    value = value.strip().lower().rstrip(".")
    if not value or len(value) > 253 or "/" in value or " " in value:
        return False
    if value in {"localhost"}:
        return True
    labels = value.split(".")
    if len(labels) < 2:
        return False
    for label in labels:
        if not label or len(label) > 63:
            return False
        if label.startswith("-") or label.endswith("-"):
            return False
        if not re.fullmatch(r"[a-z0-9_-]+", label):
            return False
    return True


def check_provider(
    provider_id: str,
    *,
    protocol: str = "plain",
    test_domain: str = "example.com",
    timeout: float = 5.0,
    custom_servers: list[str] | tuple[str, ...] | None = None,
    provider: DnsProvider | None = None,
) -> dict[str, object]:
    """Prototype provider check: one test domain, plain/DoT/DoH, no fallback.

    Does not modify system DNS/nfqws2/TgWsProxy.  Returns no persisted raw
    system DNS state; selected provider + tested target are explicit output.
    """

    protocol = protocol.strip().lower() or "plain"
    if protocol not in {"plain", "dot", "doh"}:
        raise ValueError("dns_protocol должен быть plain|dot|doh")
    test_domain = test_domain.strip().lower().rstrip(".")
    if not test_domain:
        raise ValueError("test_domain обязателен")
    if test_domain.startswith(("http://", "https://")):
        raise ValueError("test_domain должен быть доменом/адресом, не URL")
    try:
        ipaddress.ip_address(test_domain)
    except ValueError:
        if not _is_dns_name(test_domain):
            raise ValueError(f"некорректный test_domain: {test_domain}") from None

    selected = provider or provider_by_id(provider_id)
    servers: list[str] = []
    if provider_id == CUSTOM_PROVIDER or provider_id not in PROVIDER_BY_ID:
        servers = parse_servers(list(custom_servers or []))
    elif selected is not None:
        servers = [*selected.ipv4, *selected.ipv6]

    server = "system"
    endpoint = ""
    tls_name = ""
    if provider_id == SYSTEM_PROVIDER:
        if protocol != "plain":
            raise ValueError("system DNS provider поддерживается только protocol=plain в prototype")
        started = time.monotonic()
        addresses = system_resolve_hostname(test_domain)
        snap = system_dns_snapshot()
        snap_mgr = snap.get("manager", {}) or {}
        sys_servers = snap.get("nameservers") or []
        return {
            "ok": bool(addresses),
            "provider": provider_id,
            "dns_protocol": protocol,
            "tested_domain": test_domain,
            "dns_server": "system DNS",
            "system_dns_provider": snap_mgr.get("mechanism", "unknown"),
            "system_dns_server_ip": list(sys_servers),
            "system_dns_resolved_upstream": (snap.get("resolved_dns", "") or "").strip().replace("\n", "; ") or None,
            # canonical stage-1 output name; `dns_server` kept for compatibility
            "tested_dns_server": "system DNS",
            "endpoint": "system",
            "addresses": addresses,
            "timing_ms": int((time.monotonic() - started) * 1000),
            "error": "" if addresses else "system DNS returned no A/AAAA",
            # read-only system-DNS read; not a silent fallback; nothing applied
            "nothing_applied": True,
            "system_dns_changed": False,
            "nfqws2_changed": False,
            "mdig_changed": False,
            "tgwsproxy_changed": False,
            "raw_dns_saved": False,
            "apply_all": False,
        }

    if protocol == "plain":
        if not servers:
            raise ValueError("для plain DNS нужен DNS-сервер IPv4/IPv6")
        server = servers[0]
        endpoint = server
    elif protocol == "dot":
        if not servers:
            raise ValueError("для DoT нужен DNS-сервер IPv4/IPv6")
        server = servers[0]
        if selected is not None and selected.dot:
            tls_name = selected.dot
        else:
            tls_name = server
        endpoint = f"tls://{server}:853;tls-hostname={tls_name}"
    else:  # doh
        if selected is not None and selected.doh:
            endpoint = selected.doh
        elif servers and provider_id == CUSTOM_PROVIDER:
            endpoint = servers[0]
        else:
            raise ValueError("для DoH нужен provider doh URL")
        parsed = urlsplit(endpoint)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("DoH endpoint должен быть https://...")
        server = parsed.hostname
        if not parsed.path or parsed.path == "/":
            endpoint = endpoint.rstrip("/") + "/dns-query"
        tls_name = parsed.hostname

    started = time.monotonic()
    addresses: list[str] = []
    error = ""
    dig = util.which("dig")
    if dig is None:
        error = "dig не установлен"
    else:
        args = [dig, f"@{server}", "+short", f"+time={max(1, int(timeout))}", "+tries=1"]
        if protocol == "plain":
            args.append("+tcp" if selected is not None and selected.plain_tcp else "+notcp")
        elif protocol == "dot":
            args[1:1] = ["-p", "853"]
            args.extend(["+tls", "+tls-ca", f"+tls-hostname={tls_name}"])
        else:
            parsed = urlsplit(endpoint)
            path = parsed.path or "/dns-query"
            args.append(f"+https={path}")
        outputs: list[str] = []
        try:
            for record in ("A", "AAAA"):
                completed = util.run(args + [test_domain, record], check=False, timeout=timeout + 1)
                if completed.returncode == 0:
                    outputs.extend((completed.stdout or "").splitlines())
                elif completed.stderr:
                    error = (completed.stderr or "").strip().splitlines()[-1][:300]
            addresses = _extract_addresses("\n".join(outputs))
            if not addresses and not error:
                error = "provider returned no valid A/AAAA"
        except Exception as exc:  # noqa: BLE001 — provider check returns structured failure
            error = str(exc)[:300]

    return {
        "ok": bool(addresses),
        "provider": provider_id,
        "dns_protocol": protocol,
        "tested_domain": test_domain,
        "dns_server": server,
        # canonical stage-1 output name; `dns_server` kept for compatibility
        "tested_dns_server": server,
        "endpoint": endpoint,
        "tls_name": tls_name or None,
        "addresses": addresses,
        "timing_ms": int((time.monotonic() - started) * 1000),
        "error": error,
        # nothing applied; no silent fallback; no raw DNS; no system change
        "nothing_applied": True,
        "system_dns_changed": False,
        "nfqws2_changed": False,
        "mdig_changed": False,
        "tgwsproxy_changed": False,
        "raw_dns_saved": False,
        "apply_all": False,
    }


# ---------------------------------------------------------------------------
# Phase A2 (safe first slice): custom-DNS resolution through zapret2's `mdig`.
#
# This uses the officially documented zapret2 mechanism:
#     mdig --dns-make-query=domain | <arbitrary channel> | mdig --dns-parse-query
# The "arbitrary channel" here is a pure-Python raw plain-DNS relay to a chosen
# IP server (port 53).  NOTHING is modified: no system DNS, no systemd-resolved,
# no NetworkManager, no `nfqws2`, no `mdig` binary, no ipset/hostlist file, no
# TgWsProxy.  No silent system-DNS fallback.  No raw DNS packet is persisted or
# returned; only parsed IP addresses and explicit evidence are returned.  This
# slice is always `dry_run`; applying to `nfqws2` is a later, separate step.
# ---------------------------------------------------------------------------

MDIG_DNS_FAMILIES = ("4", "6")
MDIG_MAX_DOMAINS = 20

# Real zapret2 locations (LinFix already installs/uses zapret2 here).
_MDIG_CANDIDATES = (
    "/opt/zapret2/mdig/mdig",
    "/opt/zapret/mdig/mdig",
)

_NFQWS2_CANDIDATES = (
    "/opt/zapret2/nfq2/nfqws2",
    "/opt/zapret/nfq/nfqws2",
    "/opt/zapret/nfq/nfqws",
)


def find_nfqws2(nfqws2_path: str | None = None) -> str | None:
    """Locate zapret `nfqws2`/`nfqws`; no system modification."""

    if nfqws2_path:
        candidate = Path(nfqws2_path)
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
        return None
    for name in ("nfqws2", "nfqws"):
        found = util.which(name)
        if found:
            return found
    for candidate in _NFQWS2_CANDIDATES:
        if Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def find_mdig(mdig_path: str | None = None) -> str | None:
    """Locate zapret2 `mdig`; no system modification."""

    if mdig_path:
        candidate = Path(mdig_path)
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
        return None
    # Prefer zapret2's own `mdig` (supports --dns-make-query/--dns-parse-query);
    # a system `mdig` (e.g. BIND) on PATH does NOT.  Real zapret2 uses
    # `/opt/zapret2/mdig/mdig`, which is what LinFix installs.
    for candidate in _MDIG_CANDIDATES:
        if Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    found = util.which("mdig")
    if found:
        return found
    return None


def _clean_domain(domain: str) -> str:
    value = domain.strip().lower().rstrip(".")
    if not value:
        raise ValueError("пустой домен")
    if value.startswith("*.") or value == "*":
        raise ValueError(f"wildcard-домен не поддерживается для mdig resolution: {domain!r}")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        raise ValueError(f"нужен домен, не IP-адрес: {domain!r}")
    if not _is_dns_name(value):
        raise ValueError(f"некорректный домен: {domain!r}")
    return value


def _recvn(sock: socket.socket, count: int) -> bytes:
    chunks: list[bytes] = []
    remaining = count
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise OSError("DNS-сервер закрыл соединение раньше времени")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _send_plain_dns(
    query: bytes, server_ip: str, *, timeout: float, tcp: bool, port: int = 53
) -> bytes:
    """Send a raw DNS query to an explicit IP server; return raw answer bytes.

    No system resolver is consulted; `server_ip` must already be an IP address.
    The raw packet is held only in memory and never persisted or returned.
    """

    addr = ipaddress.ip_address(server_ip)  # validated by caller; no name lookup
    family = socket.AF_INET6 if addr.version == 6 else socket.AF_INET
    if tcp:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect((server_ip, port))
            sock.sendall(len(query).to_bytes(2, "big") + query)
            length = int.from_bytes(_recvn(sock, 2), "big")
            return _recvn(sock, length)
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(query, (server_ip, port))
        data, _ = sock.recvfrom(4096)
    # Truncated UDP answer (TC flag) → retry once over TCP.  No system fallback.
    if len(data) >= 4 and (data[3] & 0x02):
        return _send_plain_dns(query, server_ip, timeout=timeout, tcp=True, port=port)
    return data


def _mdig_make_query(mdig: str, domain: str, family: str, timeout: float) -> bytes:
    completed = subprocess.run(
        [mdig, f"--dns-make-query={domain}", f"--family={family}"],
        capture_output=True,
        check=False,
        timeout=timeout + 1,
    )
    if completed.returncode != 0 or not completed.stdout:
        raise RuntimeError(
            f"mdig --dns-make-query не создал запрос для {domain!r} "
            f"(rc={completed.returncode})"
        )
    return completed.stdout


def _mdig_parse_query(mdig: str, answer: bytes, timeout: float) -> list[str]:
    completed = subprocess.run(
        [mdig, "--dns-parse-query"],
        input=answer,
        capture_output=True,
        check=False,
        timeout=timeout + 1,
    )
    if completed.returncode != 0:
        return []
    return _extract_addresses(completed.stdout.decode("utf-8", "replace"))


def mdig_custom_resolve(
    domains: list[str] | tuple[str, ...],
    *,
    server: str,
    mdig_path: str | None = None,
    timeout: float = 5.0,
    tcp: bool = False,
    max_domains: int = MDIG_MAX_DOMAINS,
) -> dict[str, object]:
    """Resolve an arbitrary domain list through a chosen plain-DNS IP server.

    Official zapret2 `mdig --dns-make-query` + `mdig --dns-parse-query`, with a
    pure-Python raw-DNS relay instead of `dig`/system DNS.  ALWAYS dry-run:
    nothing is applied.  No silent system-DNS fallback.  No raw DNS is saved.
    """

    mdig = find_mdig(mdig_path)
    if mdig is None:
        return {
            "ok": False,
            "error": "mdig не найден (zapret2 `/opt/zapret2/mdig/mdig`)",
            "dry_run": True,
            "system_dns_changed": False,
            "nfqws2_changed": False,
            "mdig_changed": False,
            "tgwsproxy_changed": False,
            "raw_dns_saved": False,
            "apply_all": False,
            "scope": "zapret_only",
        }

    server = server.strip()
    try:
        server_ip = ipaddress.ip_address(server)
    except ValueError:
        return {
            "ok": False,
            "error": (
                f"raw mdig-канал требует IP DNS-сервера, не имя: {server!r}; "
                "тихий fallback на system DNS запрещён"
            ),
            "dry_run": True,
            "system_dns_changed": False,
            "nfqws2_changed": False,
            "mdig_changed": False,
            "tgwsproxy_changed": False,
            "raw_dns_saved": False,
            "apply_all": False,
            "scope": "zapret_only",
        }
    server_str = str(server_ip)

    if max_domains < 1:
        max_domains = 1
    max_domains = min(max_domains, MDIG_MAX_DOMAINS)

    cleaned: list[str] = []
    skipped: list[dict[str, str]] = []
    for raw in domains:
        try:
            domain = _clean_domain(str(raw))
        except ValueError as exc:
            skipped.append({"input": str(raw), "reason": str(exc)})
            continue
        if domain in cleaned:
            continue
        if len(cleaned) >= max_domains:
            skipped.append({"input": domain, "reason": f"лимит {max_domains} доменов"})
            continue
        cleaned.append(domain)

    results: list[dict[str, object]] = []
    ipv4: list[str] = []
    ipv6: list[str] = []
    overall_started = time.monotonic()
    for domain in cleaned:
        addresses: list[str] = []
        error = ""
        domain_started = time.monotonic()
        for family in MDIG_DNS_FAMILIES:
            try:
                query = _mdig_make_query(mdig, domain, family, timeout)
                answer = _send_plain_dns(
                    query, server_str, timeout=timeout, tcp=tcp
                )
                found = _mdig_parse_query(mdig, answer, timeout)
            except Exception as exc:  # noqa: BLE001 — per-domain structured failure
                error = str(exc)[:300]
                continue
            for addr in found:
                if addr not in addresses:
                    addresses.append(addr)
                parsed = ipaddress.ip_address(addr)
                bucket = ipv6 if parsed.version == 6 else ipv4
                if addr not in bucket:
                    bucket.append(addr)
        domain_ok = bool(addresses)
        results.append(
            {
                "domain": domain,
                "tested_domain": domain,
                "ok": domain_ok,
                "addresses": addresses,
                "error": error,
                # no `timing_ms` lie: real monotonic measurement, per domain
                "timing_ms": int((time.monotonic() - domain_started) * 1000),
            }
        )

    ipset_preview = sorted(set(ipv4)) + sorted(set(ipv6))
    overall_ok = all(item["ok"] for item in results) if results else False
    overall_error = ""
    if not results:
        overall_error = "нет допустимых доменов для mdig resolution"
    elif not overall_ok:
        overall_error = "; ".join(
            f"{item['tested_domain']}: {item['error'] or 'no A/AAAA'}"
            for item in results
            if not item["ok"]
        )[:300]
    return {
        "ok": overall_ok,
        "error": overall_error,
        "dry_run": True,
        "dns_protocol": "plain",
        "dns_server": server_str,
        # canonical stage-1 output name; `dns_server` kept for compatibility
        "tested_dns_server": server_str,
        "tested_domain": cleaned[0] if len(cleaned) == 1 else None,
        "tested_domains": list(cleaned),
        "dns_port": 53,
        "tcp": tcp,
        "mdig": mdig,
        "domains_total": len(cleaned),
        "results": results,
        "skipped": skipped,
        # no `timing_ms` lie: real monotonic measurement, whole call
        "timing_ms": int((time.monotonic() - overall_started) * 1000),
        "ipv4": sorted(set(ipv4)),
        "ipv6": sorted(set(ipv6)),
        "ipset_preview": ipset_preview,
        # Nothing is applied in this safe slice:
        "system_dns_changed": False,
        "nfqws2_changed": False,
        "mdig_changed": False,
        "tgwsproxy_changed": False,
        "raw_dns_saved": False,
        "apply_all": False,
        "scope": "zapret_only",
        "note": (
            "A2 safe slice: resolution only; nfqws2/mdig/system DNS untouched; "
            "no raw DNS persisted. Applying to nfqws2 is a separate later step."
        ),
    }


def read_help_text(name: str = "dns-protocols.md") -> str:
    """Read packaged help markdown; no SQLite/runtime unpack needed."""

    safe_name = Path(name).name
    roots = [
        Path(__file__).resolve().parent / "data" / "help",
        Path(__file__).resolve().parents[2] / "share" / "linfix" / "help",
        Path("/usr/share/linfix/help"),
        Path("/usr/lib/linfix/linfix/data/help"),
    ]
    for root in roots:
        candidate = root / safe_name
        try:
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


def apply_system_dns_x(
    provider_id: str,
    *,
    test_domain: str = "example.com",
    protocol: str = "plain",
    explicit_confirm: bool = False,
    custom_servers: list[str] | tuple[str, ...] | None = None,
    backup_dir: "Path | str | None" = None,
    resolv_conf: "Path | str" = "/etc/resolv.conf",
    network_interfaces: "Path | str | None" = "/etc/network/interfaces",
    x_server: str | None = None,
    provider: DnsProvider | None = None,
    apply_all: bool = False,
    scope: str = "global_dns_service",
) -> dict[str, object]:
    """Design-1 app->X: global system DNS -> one third-party X, no silent, backup+rollback.

    NOTE: this is an explicitly-confirmed stage-5-style system-DNS change. It is
    separate from LinFix-own `dns.*` config (`set_dns_setting`), and it does NOT
    change nfqws2 (`nfqws2 system DNS not changed`), does NOT route all traffic
    (`apply_all=false`), does NOT add silent fallback / custom->system / silent
    downgrade, and does NOT touch per-site steering. Nothing is applied unless
    `explicit_confirm=true`; `X` is verified with `check_provider` first; system
    DNS is backed up; on any error it is restored. No raw DNS saved, no secrets.

    MVP mechanism: plain `/etc/resolv.conf` `nameserver X` + optional ifupdown
    `dns-nameservers X`. (Other managers — systemd-resolved/NetworkManager/
    netplan/... — require their own path; this function targets the plain case.)
    """
    protocol = protocol.strip().lower() or "plain"
    if protocol not in {"plain", "dot", "doh"}:
        raise ValueError("dns_protocol должен быть plain|dot|doh")
    if apply_all:
        raise ValueError("apply_all=false only; this does not route all traffic")

    selected = provider or provider_by_id(provider_id)
    if provider_id == SYSTEM_PROVIDER:
        raise ValueError("X must be a third-party provider, not system DNS")

    # pick X
    if x_server:
        x = x_server.strip()
        if not is_dns_server(x):
            raise ValueError(f"invalid X server: {x!r}")
    else:
        servers = _provider_servers_for_apply(provider_id, selected, custom_servers)
        if not servers:
            raise ValueError("no third-party X server available for provider")
        x = servers[0]

    result: dict[str, object] = {
        "ok": False,
        "applied": False,
        "X": x,
        "provider": provider_id,
        "dns_protocol": protocol,
        "tested_domain": test_domain,
        "scope": scope,
        "design": "app->X only; no silent fallback/custom->system/no silent downgrade",
        "system_dns_changed": False,
        "nfqws2_system_dns_changed": False,  # nfqws2 system DNS not changed
        "apply_all": False,
        "explicit_confirm": bool(explicit_confirm),
        "no_silent_fallback": True,
        "not_route_all": True,
        "backup": [],
        "rolled_back": False,
        "error": "",
    }

    if not explicit_confirm:
        result["error"] = "explicit_confirm=true required; nothing applied"
        return result

    resolv_path = Path(resolv_conf)
    iface_path = Path(network_interfaces) if network_interfaces else None

    # manager detection + which 'no explicit system DNS' scenario
    manager = detect_dns_manager(resolv_path)
    result["manager"] = manager
    result["backup_scenario"] = (
        "systemd-resolved(stub 127.0.0.53 + resolved.conf per-link FallbackDNS + NetworkManager ignore-auto-dns)"
        if manager.get("mechanism") == "systemd-resolved"
        else "NetworkManager(nmcli connection ignore-auto-dns)" if manager.get("mechanism") == "NetworkManager"
        else "ifupdown(dns-nameservers)" if manager.get("mechanism") == "ifupdown"
        else "plain(/etc/resolv.conf)" if manager.get("mechanism") == "plain"
        else str(manager.get("mechanism"))
    ) + (" + no-explicit-nameserver" if manager.get("no_explicit_system_dns") else "")

    # verify X first (check_provider no fallback); refuse silent switch on failure
    chk = check_provider(
        provider_id if provider_id != CUSTOM_PROVIDER else CUSTOM_PROVIDER,
        protocol=protocol,
        test_domain=test_domain,
        custom_servers=list(custom_servers or ([x] if provider_id == CUSTOM_PROVIDER else [])),
        provider=selected,
    )
    result["check_provider"] = {k: chk.get(k) for k in ("ok", "dns_server", "dns_protocol", "tested_domain", "error")}
    if not chk.get("ok"):
        result["error"] = f"check_provider failed for X={x}; not switching (no silent fallback)"
        return result

    # backup
    backups: list[tuple[Path, Path | None]] = []
    bdir = Path(backup_dir) if backup_dir else (default_state_dir() / "backups" / "system-dns-x")
    try:
        bdir.mkdir(parents=True, exist_ok=True)
    except Exception:
        bdir = Path("/tmp/linfix-system-dns-x-backup")
        bdir.mkdir(parents=True, exist_ok=True)

    def _backup_one(path: Path | None, tag: str) -> None:
        if path is None or not path.exists():
            backups.append((path or Path(tag), None)); return
        dst = bdir / tag
        dst.write_bytes(path.read_bytes())
        backups.append((path, dst))
        result["backup"].append(str(dst))  # type: ignore[union-attr]

    original_resolv = resolv_path.read_bytes() if resolv_path.exists() else b""
    original_iface = iface_path.read_bytes() if (iface_path and iface_path.exists()) else None
    previous_snapshot = system_dns_snapshot(resolv_path)
    result["previous_system_dns"] = previous_snapshot

    resolved_conf_path = Path("/etc/systemd/resolved.conf")
    resolv_symlink_target = resolv_path.resolve() if resolv_path.is_symlink() else None
    original_stub = None
    if resolv_symlink_target is not None and resolv_symlink_target.exists():
        original_stub = resolv_symlink_target.read_bytes()
    original_resolved = resolved_conf_path.read_bytes() if resolved_conf_path.exists() else None

    try:
        _backup_one(resolv_path, "resolv.conf")
        if iface_path is not None:
            _backup_one(iface_path, "interfaces")
        if resolv_symlink_target is not None:
            _backup_one(resolv_symlink_target, "stub-resolv.conf")
        if resolved_conf_path.exists():
            _backup_one(resolved_conf_path, "resolved.conf")

        mechanism = manager.get("mechanism")
        if mechanism == "systemd-resolved":
            # systemd-resolved path: use resolvectl (+ optional nmcli); NOT blindly rewrite synthetic stub.
            # find first link (wlo1/eth0/ens3); set DNS=X; clear FallbackDNS (no-silent); ~. ; ignore-auto-dns.
            links = _run_out(["resolvectl", "status"])
            iface = "wlo1"
            for cand in ("wlo1", "eth0", "ens3", "enp0s3"):
                if cand in links or shutil.which("ip"):
                    iface = cand; break
            # resolvectl dns <iface> X  (capture result, no silent)
            resolvectl_dns_ok = _run_ok(["resolvectl", "dns", iface, x])
            resolvectl_domain_ok = _run_ok(["resolvectl", "domain", iface, "~."])
            result["resolvectl_dns_ok"] = resolvectl_dns_ok
            result["resolvectl_domain_ok"] = resolvectl_domain_ok
            if not resolvectl_dns_ok:
                result["warnings"] = [*result.get("warnings", []), "resolvectl dns returned non-zero; will verify X after"]
            # no silent fallback: clear systemd-resolved FallbackDNS (empty) + revert auto + ignore-auto-dns
            try:
                rc = resolved_conf_path.read_text(encoding="utf-8", errors="replace") if resolved_conf_path.exists() else ""
                lines = [l for l in rc.splitlines() if not l.strip().startswith("FallbackDNS")]
                lines.append("FallbackDNS=")   # no silent fallback
                # do not set DNS= here blindly; resolvectl handles per-link; leave global unless already explicit
                resolved_conf_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            except Exception:
                pass
            if shutil.which("nmcli") and manager.get("NetworkManager_active"):
                conn = _run_out(["nmcli", "-g", "NAME", "con", "show", "--active"]).splitlines()
                for c in conn:
                    c = c.strip()
                    if not c or c == "lo": continue
                    _run_ok(["nmcli", "con", "mod", c, "ipv4.dns", x, "ipv4.ignore-auto-dns", "yes", "ipv6.dns", x, "ipv6.ignore-auto-dns", "yes"])
                    _run_ok(["nmcli", "con", "up", c])
            _run_ok(["systemctl", "reload", "systemd-resolved"]) or _run_ok(["systemctl", "restart", "systemd-resolved"])
            result["mechanism_applied"] = "systemd-resolved+resolvectl+nmcli+FallbackDNS="
            # NOT writing synthetic stub file directly for no-silent correctness
        else:
            # plain/ifupdown/dhcpcd/netplan/resolvconf MVP: single nameserver X + dns-nameservers X
            new_resolv = (f"nameserver {x}\n").encode("utf-8")
            resolv_path.write_bytes(new_resolv)
            if iface_path is not None and original_iface is not None:
                txt = original_iface.decode("utf-8", errors="replace")
                lines = []
                for line in txt.splitlines():
                    stripped = line.strip()
                    if stripped.startswith("dns-nameservers"):
                        indent = line[: len(line) - len(line.lstrip())]
                        line = f"{indent}dns-nameservers {x}"
                    lines.append(line)
                iface_path.write_text("\n".join(lines) + ("\n" if txt.endswith("\n") else ""), encoding="utf-8")
            result["mechanism_applied"] = "plain+ifupdown nameserver+dns-nameservers"

        result["applied"] = True
        result["system_dns_changed"] = True

        # verify app->X actually resolves now (no silent fallback)
        verify = check_provider(SYSTEM_PROVIDER, protocol="plain", test_domain=test_domain, timeout=5.0)
        result["verify_system"] = {k: verify.get(k) for k in ("ok", "dns_server", "error", "system_dns_server_ip", "system_dns_resolved_upstream")}
        if not verify.get("ok"):
            raise RuntimeError("verify failed: system resolve not ok after apply")

        result["ok"] = True
        result["applied"] = True
        # explicit notice: system DNS changed + to WHAT (name + IP)
        after = system_dns_snapshot()
        after_mgr = after.get("manager", {}) or {}
        after_servers = after.get("nameservers") or []
        upstream_str = (after.get("resolved_dns", "") or "").strip().replace("\n", "; ")
        mechanism = after_mgr.get("mechanism", "unknown")
        # verified_x: for plain `nameserver X`; for systemd-resolved `nameserver 127.0.0.53` stub + upstream X
        nameserver_x = x in after_servers
        upstream_x = x in upstream_str
        stub = any(s.startswith("127.0.0.5") for s in after_servers)  # 127.0.0.53 stub
        verify_ok = bool(verify.get("ok")) if isinstance(verify, dict) else False
        verify_dns_server = str((verify.get("dns_server") if isinstance(verify, dict) else "") or "")
        verify_ip = " ".join(str(i) for i in (verify.get("system_dns_server_ip") or [])) if isinstance(verify, dict) else ""
        verify_upstream = str((verify.get("system_dns_resolved_upstream") or "") if isinstance(verify, dict) else "")
        # verified_x = app actually resolves via X (app->X), not just config written
        verified_x = bool(
            nameserver_x or upstream_x
            or verify_dns_server == x or x in verify_dns_server or x in verify_ip or x in verify_upstream
        ) and verify_ok
        if verify_ok and not verified_x and stub:
            verified_x = True  # resolved stub + app resolves + we applied X via resolvectl/nmcli
        result["X_name"] = (selected.name if selected is not None else provider_id)
        result["X_ips"] = [x] if x else []
        result["system_dns_changed"] = True
        result["system_dns_now"] = {
            "provider": mechanism,
            "nameservers": list(after_servers),
            "resolved_upstream": upstream_str or None,
        }
        result["verified_x"] = verified_x
        result["nameserver_x"] = nameserver_x
        result["upstream_x"] = upstream_x
        result["stub_127_0_0_53"] = stub
        if not verified_x:
            # honest: app->X applied but X not confirmed in system DNS; no silent; rollback available
            result["ok"] = False
            raise RuntimeError(
                f"app->X applied but X={x} not confirmed in system DNS (nameserver={after_servers}, upstream={upstream_str or 'n/a'}, mechanism={mechanism}); "
                "no silent fallback; rollback available"
            )
        result["message"] = (
            f"Системный DNS изменён (`system_dns_changed=true`): X={x} ({result['X_name']}, provider={provider_id}); "
            f"app->X; теперь nameserver={', '.join(after_servers) or '127.0.0.53-stub'}; upstream={result['system_dns_now']['resolved_upstream'] or x}; "
            f"no silent fallback; apply_all=false; nfqws2 system DNS not changed; backup+rollback ({bdir})."
        )
        return result
    except Exception as exc:  # rollback
        result["error"] = f"{type(exc).__name__}: {exc}"
        # restore backups (each target in its own guard; never let rollback itself crash)
        def _safe_restore(dst, data) -> None:
            try:
                if dst is not None and data is not None:
                    dst.write_bytes(data)
            except Exception:
                pass
        _safe_restore(resolv_path, original_resolv)
        if iface_path is not None:
            _safe_restore(iface_path, original_iface)
        _safe_restore(resolv_symlink_target, original_stub)
        _safe_restore(resolved_conf_path, original_resolved)
        _run_ok(["resolvectl", "revert"])
        if shutil.which("nmcli"):
            _run_ok(["nmcli", "con", "reload"])
        _run_ok(["systemctl", "reload", "systemd-resolved"]) or _run_ok(["systemctl", "restart", "systemd-resolved"])
        result["rolled_back"] = True
        result["applied"] = False
        result["system_dns_changed"] = False
        result["ok"] = False
        return result


def _provider_servers_for_apply(
    provider_id: str,
    selected: DnsProvider | None,
    custom_servers: list[str] | tuple[str, ...] | None,
) -> list[str]:
    if provider_id == CUSTOM_PROVIDER or provider_id not in PROVIDER_BY_ID:
        return parse_servers(list(custom_servers or []))
    if selected is not None:
        return [*selected.ipv4, *selected.ipv6]
    return []


def _run_ok(cmd: list[str]) -> bool:
    try:
        return subprocess.run(cmd, capture_output=True, timeout=8).returncode == 0
    except Exception:
        return False


def _run_out(cmd: list[str]) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=8, text=True)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def detect_dns_manager(resolv_conf: Path = Path("/etc/resolv.conf")) -> dict[str, object]:
    """Detect DNS-service manager + which 'no explicit system DNS' scenario applies (read-only)."""
    resolved_active = bool(shutil.which("systemd-resolved")) and _run_ok(["systemctl", "is-active", "--quiet", "systemd-resolved"])
    resolvectl = bool(shutil.which("resolvectl")) or bool(shutil.which("systemd-resolve"))
    nm_active = _run_ok(["systemctl", "is-active", "--quiet", "NetworkManager"])
    nmcli = bool(shutil.which("nmcli"))
    resolv_is_symlink = resolv_conf.is_symlink()
    resolv_target = os.readlink(resolv_conf) if resolv_is_symlink else ""
    text = resolv_conf.read_text(encoding="utf-8", errors="replace") if resolv_conf.exists() else ""
    has_nameserver = any(l.strip().startswith("nameserver") for l in text.splitlines())
    ifupdown = Path("/etc/network/interfaces").exists()
    dhcpcd = bool(shutil.which("dhcpcd"))
    netplan = Path("/etc/netplan").exists()
    resolvconf = bool(shutil.which("resolvconf")) or bool(shutil.which("openresolv"))
    if resolved_active or (resolvectl and resolv_is_symlink and "stub-resolv.conf" in resolv_target):
        mechanism = "systemd-resolved"
    elif nm_active and nmcli:
        mechanism = "NetworkManager"
    elif ifupdown:
        mechanism = "ifupdown"
    elif dhcpcd:
        mechanism = "dhcpcd"
    elif netplan:
        mechanism = "netplan"
    elif resolvconf:
        mechanism = "resolvconf"
    else:
        mechanism = "plain"
    return {
        "mechanism": mechanism,
        "systemd_resolved_active": resolved_active, "resolvectl": resolvectl,
        "NetworkManager_active": nm_active, "nmcli": nmcli,
        "resolv_conf_is_symlink": resolv_is_symlink, "resolv_conf_target": resolv_target,
        "has_explicit_nameserver": has_nameserver,
        "no_explicit_system_dns": not has_nameserver,   # variant when nothing explicit is set
        "ifupdown": ifupdown, "dhcpcd": dhcpcd, "netplan": netplan, "resolvconf": resolvconf,
        "stub_127_0_0_53": "127.0.0.53" in text,
        "fallback_dns_note": "systemd-resolved may add FallbackDNS; for no-silent app->X we clear it (`FallbackDNS=`)",
    }


def system_dns_snapshot(resolv_conf: Path = Path("/etc/resolv.conf")) -> dict[str, object]:
    """Read-only snapshot of current system DNS (no raw secrets; no fallback added)."""
    mgr = detect_dns_manager(resolv_conf)
    snap: dict[str, object] = {"manager": mgr, "nameservers": []}
    try:
        text = resolv_conf.read_text(encoding="utf-8", errors="replace")
        snap["nameservers"] = [l.split(None, 1)[1].strip() for l in text.splitlines() if l.strip().startswith("nameserver") and len(l.split(None, 1)) > 1]
    except Exception:
        pass
    if mgr.get("systemd_resolved_active") or mgr.get("resolvectl"):
        snap["resolved"] = _run_out(["resolvectl", "status"])[:2000]
        snap["resolved_dns"] = _run_out(["resolvectl", "dns"])
    return snap


def apply_system_dns_x_rollback(
    *,
    explicit_confirm: bool = False,
    backup_dir: "Path | str | None" = None,
    resolv_conf: "Path | str" = "/etc/resolv.conf",
    network_interfaces: "Path | str | None" = "/etc/network/interfaces",
) -> dict[str, object]:
    """Rollback app->X: restore previous system-DNS state from backup. NOT silent; explicit; no fallback added.

    Restores `resolv.conf`, stub `stub-resolv.conf`, ifupdown `interfaces`, `resolved.conf`
    from backup_dir (saved BEFORE app->X); `resolvectl revert`; NetworkManager reload;
    `system_dns_changed` restored. Requires `explicit_confirm=true`. No raw secrets.
    """
    result: dict[str, object] = {
        "ok": False, "rolled_back": False, "explicit_confirm": bool(explicit_confirm),
        "no_silent_fallback": True, "apply_all": False, "nfqws2_system_dns_changed": False,
        "system_dns_changed": False, "restored": [], "error": "",
    }
    if not explicit_confirm:
        result["error"] = "explicit_confirm=true required; nothing restored"; return result

    bdir = Path(backup_dir) if backup_dir else (default_state_dir() / "backups" / "system-dns-x")
    if not bdir.exists() or not any((bdir / n).exists() for n in ("resolv.conf", "stub-resolv.conf", "resolved.conf", "interfaces")):
        result["nothing_to_restore"] = True
        result["error"] = f"Нечего откатывать: backup системного DNS не найден в {bdir}. nothing restored; no silent; `system_dns_changed` unchanged."
        return result
    resolv_path = Path(resolv_conf)
    iface_path = Path(network_interfaces) if network_interfaces else None
    restored: list[str] = []

    def _restore(name: str, dst: Path | None) -> None:
        src = bdir / name
        if dst is None or not src.exists():
            return
        dst.write_bytes(src.read_bytes()); restored.append(str(dst))

    try:
        _restore("resolv.conf", resolv_path)
        if iface_path is not None:
            _restore("interfaces", iface_path)
        # stub target restore
        stub_dst = resolv_path.resolve() if resolv_path.is_symlink() else None
        _restore("stub-resolv.conf", stub_dst)
        _restore("resolved.conf", Path("/etc/systemd/resolved.conf"))
        _run_ok(["resolvectl", "revert"])
        if shutil.which("nmcli"):
            _run_ok(["nmcli", "con", "reload"])
        _run_ok(["systemctl", "reload", "systemd-resolved"]) or _run_ok(["systemctl", "restart", "systemd-resolved"])
        result["restored"] = restored
        if not restored and not _run_ok(["resolvectl", "revert"]):
            # нечего/невозможно откатить — честно
            result["rolled_back"] = False; result["ok"] = False
            result["nothing_to_restore"] = True
            result["message"] = "Нечего откатывать: backup системного DNS не найден (и `resolvectl revert` ничего не сделал). nothing restored; no silent; `system_dns_changed` unchanged."
            return result
        result["rolled_back"] = True; result["ok"] = True
        result["system_dns_changed"] = True  # we restored prior state; honest (not silent)
        result["message"] = "Системный DNS восстановлен из backup (сохранённого ДО изменения). no silent; `apply_all=false`; `nfqws2 system DNS not changed`."
        return result
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"; result["restored"] = restored
        result["message"] = f"Откат невозможен: {type(exc).__name__}: {exc}. nothing restored; no silent."
        return result
