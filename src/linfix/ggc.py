"""Диагностика GGC-кластера Google (prototype, read-only).

Идея взята из внешнего Windows-скрипта ``ggc_scan_fixed.bat``:

1. спросить у ``redirector.googlevideo.com/report_mapping``, какой кеш-кластер
   Google назначен текущему IP;
2. по коду кластера построить имена узлов ``rrN---sn-<label>.googlevideo.com``
   и запасные ``rrN.<cluster>.googlevideo.com``;
3. проверить, что имена резолвятся и что до узлов реально доходит TLS.

Отличия от исходного скрипта:

* проверяется не ICMP и не «есть ли IP в выводе ping», а DNS + TCP 443 +
  TLS-хендшейк с правильным SNI;
* DNS: системный резолвер, а при пустом ответе — DoH Cloudflare (A и AAAA);
* ничего не меняется в системе: модуль только читает и возвращает отчёт.

Алгоритм sn-метки повторяет ``tools/conv.py`` из проекта
lennylxx/ipv6-hosts (MIT): https://github.com/lennylxx/ipv6-hosts
"""

from __future__ import annotations

import concurrent.futures
import json
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

ENDPOINT = "https://redirector.googlevideo.com/report_mapping?di=no"
DEFAULT_NODES = 10
DEFAULT_TIMEOUT = 8.0
MAX_RESPONSE_BYTES = 65536
USER_AGENT = "LinFix/1.0.16 (GGC diagnostics)"

STATUS_TLS_OK = "tls_ok"
STATUS_TCP_ONLY = "tcp_only"
STATUS_DNS_ONLY = "dns_only"
STATUS_NO_DNS = "no_dns"

STATUS_LABELS = {
    STATUS_TLS_OK: "TLS OK",
    STATUS_TCP_ONLY: "только TCP",
    STATUS_DNS_ONLY: "только DNS",
    STATUS_NO_DNS: "нет DNS",
}

#: Таблица из lennylxx/ipv6-hosts (tools/conv.py, MIT).
_TABLE = "1023456789abcdefghijklmnopqrstuvwxyz"
_CLUSTER_RE = re.compile(r"^[a-z0-9-]+$")
_SUBNET_RE = re.compile(r"\(([^)]+)\)")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_IATA_RE = re.compile(r"[a-z]{3}[0-9]{2}[a-z][0-9]{2}")


class GgcError(RuntimeError):
    """Не удалось получить или разобрать ответ redirector."""


@dataclass(frozen=True)
class Mapping:
    """Ответ redirector: IP, код кластера и подсеть."""

    public_ip: str
    cluster: str
    subnet: str | None
    raw: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class NodeResult:
    """Результат проверки одного rrN-узла."""

    rr: int
    host: str
    candidates: tuple[str, ...]
    addresses: tuple[str, ...]
    dns_system: tuple[str, ...]
    dns_doh: tuple[str, ...]
    used_ip: str | None
    tcp_ok: bool
    tls_ok: bool
    tcp_ms: int | None
    tls_ms: int | None
    status: str
    error: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Разбор ответа redirector
# ---------------------------------------------------------------------------


def parse_mapping(text: str) -> Mapping:
    """Разобрать ответ вида ``31.77.15.162 => lclgaa-ah (31.77.15.128/26)``.

    Формат намеренно разбирается так же мягко, как в исходном скрипте: берём
    всё после первого ``=``, снимаем ``>`` или HTML-сущность ``&gt;`` и
    считаем первым словом код кластера. Это переживает лишние пробелы и
    отсутствие IP в ответе.
    """

    if not isinstance(text, str):
        raise GgcError("ответ redirector не является строкой")
    raw = text.strip()
    if not raw:
        raise GgcError("пустой ответ redirector")

    index = raw.find("=")
    if index < 0:
        raise GgcError("в ответе redirector нет разделителя '='")

    left = raw[:index].strip()
    rest = raw[index + 1 :].strip()
    if rest.startswith("&gt;"):
        rest = rest[4:].strip()
    elif rest.startswith(">"):
        rest = rest[1:].strip()
    if not rest:
        raise GgcError("в ответе redirector нет кода кластера")

    cluster = rest.split()[0]
    if not _CLUSTER_RE.fullmatch(cluster):
        raise GgcError(f"некорректный код кластера: {cluster!r}")

    subnet_match = _SUBNET_RE.search(rest)
    subnet = subnet_match.group(1).strip() if subnet_match else None
    ip_match = _IPV4_RE.search(left)
    public_ip = ip_match.group(0) if ip_match else ""

    return Mapping(public_ip=public_ip, cluster=cluster, subnet=subnet, raw=raw)


def fetch_mapping(timeout: float = DEFAULT_TIMEOUT) -> Mapping:
    """Запросить у Google назначенный GGC-кластер."""

    request = urllib.request.Request(
        ENDPOINT,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/plain",
            "Connection": "close",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            payload = response.read(MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GgcError(f"redirector недоступен: {exc}") from exc

    if len(payload) > MAX_RESPONSE_BYTES:
        raise GgcError("ответ redirector слишком большой")
    return parse_mapping(payload.decode("utf-8", errors="replace"))


# ---------------------------------------------------------------------------
# sn-метка (порт tools/conv.py, MIT)
# ---------------------------------------------------------------------------


def _iata2sn(value: str) -> str:
    result = ""
    for char in value:
        if char in _TABLE:
            result += _TABLE[((ord(char) - ord("a")) * 7 + 5) % 36]
        else:
            result += char
    return result


def _num2code(value: str) -> str:
    result = ""
    for char in value:
        if char in _TABLE:
            result += _TABLE[((ord(char) - ord("0") + 1) * 7) % 36]
        else:
            result += char
    return result


def cluster_to_sn(cluster: str) -> str | None:
    """Перевести код кластера в sn-метку; ``None`` — формат не распознан.

    Поддерживаются два варианта из ``conv.py``:

    * ``lclgaa-ah`` — ISP/GGC: ``iata2sn(isp) + '-' + iata2sn(loc[:3]) + num2code(loc[3:])``;
    * ``lga25s86`` — IATA/sn: ``iata2sn(0:3) + num2code(3:5) + 'n' + num2code(6:8)``.
    """

    if "-" in cluster:
        head, tail = cluster.split("-", 1)
        if not head or not tail:
            return None
        return _iata2sn(head) + "-" + _iata2sn(tail[:3]) + _num2code(tail[3:])
    if _IATA_RE.fullmatch(cluster):
        return (
            _iata2sn(cluster[:3])
            + _num2code(cluster[3:5])
            + "n"
            + _num2code(cluster[6:8])
        )
    return None


def node_candidates(rr: int, mapping: Mapping, sn: str | None) -> tuple[str, ...]:
    """Имена, которые пробуются для узла rrN: сначала sn, затем кластер."""

    hosts: list[str] = []
    if sn:
        hosts.append(f"rr{rr}---sn-{sn}.googlevideo.com")
    hosts.append(f"rr{rr}.{mapping.cluster}.googlevideo.com")
    return tuple(hosts)


# ---------------------------------------------------------------------------
# DNS и TLS
# ---------------------------------------------------------------------------


def _system_addresses(host: str) -> tuple[str, ...]:
    """A/AAAA-адреса от системного резолвера."""

    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return ()
    return tuple(dict.fromkeys(str(info[4][0]) for info in infos))


def _doh_addresses(host: str, timeout: float) -> tuple[str, ...]:
    """A/AAAA-адреса через DoH Cloudflare (JSON API)."""

    addresses: list[str] = []
    for record_type, answer_type in (("A", 1), ("AAAA", 28)):
        url = (
            "https://1.1.1.1/dns-query?name="
            + urllib.parse.quote(host, safe="")
            + f"&type={record_type}"
        )
        request = urllib.request.Request(url, headers={"accept": "application/dns-json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                data = json.loads(response.read().decode("utf-8", errors="replace"))
        except Exception:  # noqa: BLE001 — DoH не обязателен для работы проверки
            continue
        for item in data.get("Answer", []) if isinstance(data, dict) else []:
            if not isinstance(item, dict) or item.get("type") != answer_type:
                continue
            value = item.get("data")
            if isinstance(value, str) and value:
                addresses.append(value)
    return tuple(dict.fromkeys(addresses))


def _connect_probe(
    addresses: tuple[str, ...], host: str, timeout: float
) -> tuple[bool, bool, int | None, int | None, str | None, str]:
    """TCP + TLS до одного из адресов; SNI — исходное имя узла."""

    context = ssl.create_default_context()
    last_error = ""
    last_tcp_ms: int | None = None
    last_address: str | None = None
    tcp_ok = False
    for address in addresses:
        started = time.monotonic()
        sock = None
        try:
            sock = socket.create_connection((address, 443), timeout=timeout)
            tcp_ms = int((time.monotonic() - started) * 1000)
        except (socket.timeout, TimeoutError, OSError) as exc:
            last_error = f"TCP {address}: {exc}"
            continue

        tcp_ok = True
        last_tcp_ms = tcp_ms
        last_address = address
        tls_started = time.monotonic()
        try:
            with context.wrap_socket(sock, server_hostname=host) as tls:
                tls_ms = int((time.monotonic() - tls_started) * 1000)
                version = tls.version() or "TLS"
                return True, True, tcp_ms, tls_ms, address, version
        except (ssl.SSLError, socket.timeout, TimeoutError, OSError) as exc:
            last_error = f"TLS {address}: {exc}"
        finally:
            try:
                sock.close()
            except OSError:
                pass
    return tcp_ok, False, last_tcp_ms, None, last_address, last_error or "TCP не удался"


def probe_node(rr: int, mapping: Mapping, sn: str | None, timeout: float) -> NodeResult:
    """Проверить один rrN: DNS, затем TCP/TLS. Запасное имя — только при отказе DNS."""

    candidates = node_candidates(rr, mapping, sn)
    last: NodeResult | None = None
    for host in candidates:
        system = _system_addresses(host)
        doh = () if system else _doh_addresses(host, timeout)
        addresses = system or doh
        if not addresses:
            last = NodeResult(
                rr=rr,
                host=host,
                candidates=candidates,
                addresses=(),
                dns_system=system,
                dns_doh=doh,
                used_ip=None,
                tcp_ok=False,
                tls_ok=False,
                tcp_ms=None,
                tls_ms=None,
                status=STATUS_NO_DNS,
                error="имя не резолвится ни системным DNS, ни через DoH",
            )
            continue

        tcp_ok, tls_ok, tcp_ms, tls_ms, used_ip, error = _connect_probe(
            addresses, host, timeout
        )
        status = STATUS_TLS_OK if tls_ok else (STATUS_TCP_ONLY if tcp_ok else STATUS_DNS_ONLY)
        return NodeResult(
            rr=rr,
            host=host,
            candidates=candidates,
            addresses=addresses,
            dns_system=system,
            dns_doh=doh,
            used_ip=used_ip,
            tcp_ok=tcp_ok,
            tls_ok=tls_ok,
            tcp_ms=tcp_ms,
            tls_ms=tls_ms,
            status=status,
            error=error,
        )

    if last is not None:
        return last
    return NodeResult(
        rr=rr,
        host=candidates[0],
        candidates=candidates,
        addresses=(),
        dns_system=(),
        dns_doh=(),
        used_ip=None,
        tcp_ok=False,
        tls_ok=False,
        tcp_ms=None,
        tls_ms=None,
        status=STATUS_NO_DNS,
        error="нет имён для проверки",
    )


# ---------------------------------------------------------------------------
# Отчёт
# ---------------------------------------------------------------------------


def probe_report(
    *, timeout: float = DEFAULT_TIMEOUT, nodes: int = DEFAULT_NODES
) -> dict[str, object]:
    """Полный read-only отчёт: mapping + состояние узлов rr1..rrN."""

    checked_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    node_count = max(1, min(int(nodes), 50))
    base: dict[str, object] = {
        "checked_at": checked_at,
        "applied": False,
        "changed": False,
        "system_dns_changed": False,
        "read_only": True,
    }

    try:
        mapping = fetch_mapping(timeout)
    except GgcError as exc:
        return {
            **base,
            "ok": False,
            "error": str(exc),
            "mapping": None,
            "nodes": [],
            "total": 0,
            "reachable": 0,
            "dns_ok": 0,
        }

    sn = cluster_to_sn(mapping.cluster)
    numbers = list(range(1, node_count + 1))
    workers = min(8, len(numbers))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(
            pool.map(
                lambda rr: probe_node(rr, mapping, sn, timeout),
                numbers,
            )
        )

    reachable = sum(1 for node in results if node.status == STATUS_TLS_OK)
    dns_ok = sum(1 for node in results if node.status != STATUS_NO_DNS)
    return {
        **base,
        "ok": True,
        "mapping": {
            "cluster": mapping.cluster,
            "subnet": mapping.subnet,
            "sn": sn,
        },
        "nodes": [node.to_dict() for node in results],
        "total": len(results),
        "reachable": reachable,
        "dns_ok": dns_ok,
    }
