"""Packaged safe `mdig` custom-DNS wrapper (LinFix stage 2).

Official zapret2 `mdig` channel:

    mdig --dns-make-query=<domain> [--family=4|6] | <custom transport> | mdig --dns-parse-query

This packaged wrapper makes **no** system change, no silent system-DNS
fallback, no arbitrary shell from config, no `MDIG` change, no raw DNS
persisted, no secrets.  `nothing applied`, `nfqws2_changed=false`,
`mdig_changed=false`, `system_dns_changed=false`, `apply_all=false`,
`scope=zapret_only`.  `nfqws2_changed=true` only real `nfqws2_mdig_apply`
(stage 4.1), separate.  No `nfqws2` restart.

It is a **packaged** entry point (`linfix-mdig-wrapper` /
`python3 -m linfix.mdig_wrapper`); custom `MDIG` is **not** set and is only
honored if a service explicitly uses it (LinFix does not).

Exposed safe pieces: `mdig_make_query`, `mdig_parse_query`, `send_plain_dns`,
`mdig_custom_resolve`.  `dns.check_provider(plain|dot|doh, no fallback)` is a
separate safe provider check; **not** silently combined.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import dns

MDIG_WRAPPER_SCHEMA = "linfix-mdig-wrapper/v1"


def mdig_make_query(mdig: str, domain: str, family: str = "4", timeout: float = 5.0) -> bytes:
    """Official `mdig --dns-make-query` (binary DNS query on stdout). No system change."""

    return dns._mdig_make_query(mdig, domain, family, timeout)


def mdig_parse_query(mdig: str, answer: bytes, timeout: float = 5.0) -> list[str]:
    """Official `mdig --dns-parse-query` (raw DNS answer on stdin → A/AAAA). No raw DNS persisted."""

    return dns._mdig_parse_query(mdig, answer, timeout)


def send_plain_dns(query: bytes, server_ip: str, *, timeout: float = 5.0, tcp: bool = False, port: int = 53) -> bytes:
    """Custom pure-Python raw plain-DNS transport to explicit IP server. No system resolver. No persistence."""

    return dns._send_plain_dns(query, server_ip, timeout=timeout, tcp=tcp, port=port)


def mdig_custom_resolve(*args, **kwargs):  # noqa: ANN002, ANN003 — re-export safe stage-1
    """Re-export `dns.mdig_custom_resolve` (safe stage-1 + stage-2). Nothing applied."""

    return dns.mdig_custom_resolve(*args, **kwargs)


def check_provider(*args, **kwargs):  # noqa: ANN002, ANN003 — re-export safe provider check
    """Re-export `dns.check_provider` (`plain|dot|doh`, no fallback). Nothing applied."""

    return dns.check_provider(*args, **kwargs)


def _collect_domains(values: list[str], domain_file: str | None, stdin_text: str | None) -> list[str]:
    out: list[str] = []
    for chunk in values:
        for piece in chunk.replace(",", " ").split():
            if piece.strip():
                out.append(piece.strip())
    if domain_file:
        text = sys.stdin.read() if domain_file == "-" else Path(domain_file).read_text(encoding="utf-8")
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # hostlist-style lines: first token; ignore address parts; arbitrary domains (not apps)
            out.append(line.split()[0])
    if stdin_text:
        for line in stdin_text.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                out.append(line.split()[0])
    # no `all`; safe cap handled in `mdig_custom_resolve`
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="linfix-mdig-wrapper",
        description="Packaged safe `mdig` custom-DNS wrapper. NOTHING applied; no silent system-DNS fallback; no raw DNS saved.",
    )
    parser.add_argument("domains", nargs="*", help="arbitrary valid domains (not apps; no `all`); kws2/kws4 etc. not auto-excluded here")
    parser.add_argument("-f", "--file", "--domains-file", dest="domain_file", help="domain list file (`-f`/stdin `-`); hostlist-style first token; no `all`")
    parser.add_argument("--server", default="", help="explicit IP DNS server; required for resolution; no system-DNS fallback")
    parser.add_argument("--mdig", default=None, help="path to zapret2 `mdig`; NOT `MDIG` env change")
    parser.add_argument("--tcp", action="store_true", help="`mdig` raw `+tcp`; no silent downgrade")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--max-domains", type=int, default=dns.MDIG_MAX_DOMAINS, help="safe cap ≤20; no `all`")
    parser.add_argument("--schema", action="store_true", help="print schema and exit")
    args = parser.parse_args(argv)

    if args.schema:
        print(json.dumps({"schema": MDIG_WRAPPER_SCHEMA}, ensure_ascii=False))
        return 0

    if not args.server.strip():
        print(json.dumps({"ok": False, "error": "--server (explicit IP DNS server) required; no silent system-DNS fallback", "nothing_applied": True, "nfqws2_changed": False, "mdig_changed": False, "system_dns_changed": False, "raw_dns_saved": False, "apply_all": False}, ensure_ascii=False))
        return 2

    mdig = dns.find_mdig(args.mdig)
    if mdig is None:
        print(json.dumps({"ok": False, "error": "mdig не найден (`/opt/zapret2/mdig/mdig`); nothing applied", "nfqws2_changed": False, "mdig_changed": False, "system_dns_changed": False, "nothing_applied": True, "raw_dns_saved": False, "apply_all": False}, ensure_ascii=False))
        return 127

    # `@server`-style `mdig` transport uses explicit IP only; no silent system-DNS fallback.
    server = args.server.strip().lstrip("@")
    domains = _collect_domains(list(args.domains), args.domain_file, None)
    if not domains and not args.domain_file:
        # read stdin if no explicit list/file
        domains = _collect_domains([], None, sys.stdin.read())

    try:
        max_domains = min(max(1, int(args.max_domains)), dns.MDIG_MAX_DOMAINS)
    except ValueError:
        max_domains = dns.MDIG_MAX_DOMAINS

    try:
        result = dns.mdig_custom_resolve(
            domains,
            server=server,
            mdig_path=mdig,
            timeout=args.timeout,
            tcp=bool(args.tcp),
            max_domains=max_domains,
        )
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:300], "nothing_applied": True, "nfqws2_changed": False, "mdig_changed": False, "system_dns_changed": False, "raw_dns_saved": False, "apply_all": False}, ensure_ascii=False))
        return 2

    # schema + safe flags; nothing applied
    payload = {
        "schema": MDIG_WRAPPER_SCHEMA,
        **result,
        "wrapper": "linfix-mdig-wrapper",
        "mdig_wrapper_packaged": True,
        "mdig_make_query": "mdig --dns-make-query=<domain> [--family=4|6]",
        "mdig_parse_query": "mdig --dns-parse-query",
        "custom_transport": "pure-python raw plain-DNS relay to explicit IP server; no `dig`/system DNS; no silent fallback",
        "custom_dig_dot_doh": "not silently combined; `dns.check_provider(plain|dot|doh, no fallback)` is separate",
        "MDIG": "not set; custom `MDIG` only if a service explicitly uses it (LinFix does not)",
        "no_arbitrary_shell": True,
        "nothing_applied": True,
        "no_raw_dns_persisted": True,
        "raw_dns_saved": False,
        "no_silent_system_dns_fallback": True,
        "nfqws2_changed": False,
        "mdig_changed": False,
        "system_dns_changed": False,
        "tgwsproxy_changed": False,
        "apply_all": False,
        "scope": "zapret_only",
        "nfqws2_restart": False,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
