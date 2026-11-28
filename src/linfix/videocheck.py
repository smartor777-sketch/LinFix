"""Проверка реального видеопотока YouTube.

Сайт может открываться, а видео — не идти. Эта проверка закрывает разрыв:
запрашивает ссылку на поток через YouTube player API, скачивает небольшой
кусок реального видео и измеряет первый байт и скорость. При неудаче пробует
запасной видеосервер из параметров ссылки.
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

DEFAULT_VIDEO_ID = "jNQXAC9IVRw"  # короткое публичное видео, стабильный ID
CHUNK_BYTES = 131072
DEFAULT_TIMEOUT = 8.0

_PLAYER_URLS = (
    "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
    "https://youtubei.googleapis.com/youtubei/v1/player?prettyPrint=false",
)
_CLIENT = {
    "clientName": "IOS",
    "clientVersion": "20.10.4",
    "deviceMake": "Apple",
    "deviceModel": "iPhone16,2",
    "osName": "iPhone",
    "osVersion": "18.3.2.22D82",
    "hl": "en",
    "gl": "US",
}
_USER_AGENT = (
    "com.google.ios.youtube/20.10.4 "
    "(iPhone16,2; U; CPU iOS 18_3_2 like Mac OS X;)"
)


@dataclass
class VideoProbe:
    ok: bool
    video_id: str
    status: str
    detail: str
    checked_at: str | None = None
    player_url: str | None = None
    stream_host: str | None = None
    http_status: int | None = None
    bytes_received: int = 0
    first_byte_ms: int | None = None
    total_ms: int | None = None
    speed_kbps: float = 0.0
    used_fallback: bool = False
    fallback_host: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _player_body(video_id: str) -> bytes:
    payload = {
        "videoId": video_id,
        "context": {"client": dict(_CLIENT)},
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def _request_json(url: str, body: bytes, timeout: float) -> dict[str, object]:
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": _USER_AGENT,
            "X-YouTube-Client-Name": "5",
            "X-YouTube-Client-Version": _CLIENT["clientVersion"],
            "Accept": "application/json",
            "Connection": "close",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        raw = response.read(2 * 1024 * 1024)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError("ответ player API не является объектом JSON")
    return data


def pick_stream_url(player_response: dict[str, object], *, chunk_bytes: int = CHUNK_BYTES) -> str | None:
    """Выбрать URL видеопотока с достаточной длиной и низким битрейтом."""

    playability = player_response.get("playabilityStatus")
    if isinstance(playability, dict) and playability.get("status") != "OK":
        return None
    streaming = player_response.get("streamingData")
    if not isinstance(streaming, dict):
        return None
    formats = streaming.get("adaptiveFormats")
    if not isinstance(formats, list):
        return None

    best_url: str | None = None
    best_bitrate: int | None = None
    for item in formats:
        if not isinstance(item, dict):
            continue
        mime = str(item.get("mimeType") or "")
        if not mime.startswith("video/"):
            continue
        url = item.get("url")
        if not isinstance(url, str) or not url:
            continue
        try:
            length = int(item.get("contentLength") or 0)
        except (TypeError, ValueError):
            length = 0
        if length < chunk_bytes:
            continue
        try:
            bitrate = int(item.get("bitrate") or 0)
        except (TypeError, ValueError):
            bitrate = 0
        if bitrate <= 0:
            bitrate = 2**31 - 1
        if best_bitrate is None or bitrate < best_bitrate:
            best_url = url
            best_bitrate = bitrate
    return best_url


def playability_status(player_response: dict[str, object]) -> str:
    playability = player_response.get("playabilityStatus")
    if not isinstance(playability, dict):
        return "unknown"
    status = playability.get("status")
    return str(status) if status else "unknown"


def fallback_stream_url(url: str) -> str | None:
    """Построить URL запасного видеосервера из mn/fvip."""

    try:
        parsed = urllib.parse.urlsplit(url)
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    except Exception:  # noqa: BLE001
        return None

    nodes_raw = (params.get("mn") or [""])[0]
    nodes = [node.strip() for node in nodes_raw.split(",") if node.strip()]
    if len(nodes) < 2:
        return None
    fvip_raw = (params.get("fvip") or [""])[0]
    try:
        server_index = int(fvip_raw)
    except (TypeError, ValueError):
        return None

    backup = nodes[1]
    if not backup.replace("-", "").isalnum():
        return None
    host = f"rr{server_index}---{backup}.googlevideo.com"
    return urllib.parse.urlunsplit((parsed.scheme, host, parsed.path, parsed.query, parsed.fragment))


def _stream_host(url: str | None) -> str | None:
    if not url:
        return None
    try:
        return urllib.parse.urlsplit(url).hostname
    except Exception:  # noqa: BLE001
        return None


def _download_chunk(url: str, *, timeout: float, chunk_bytes: int) -> dict[str, object]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Range": f"bytes=0-{chunk_bytes - 1}",
            "Connection": "close",
            "Accept": "*/*",
        },
        method="GET",
    )
    started = time.monotonic()
    first_byte_ms: int | None = None
    received = 0
    status: int | None = None
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            status = getattr(response, "status", None) or response.getcode()
            if status not in (200, 206):
                return {
                    "ok": False,
                    "status": status,
                    "bytes_received": 0,
                    "first_byte_ms": None,
                    "total_ms": int((time.monotonic() - started) * 1000),
                    "speed_kbps": 0.0,
                    "error": f"HTTP {status}",
                }
            while received < chunk_bytes:
                remaining = chunk_bytes - received
                chunk = response.read(min(16384, remaining))
                if not chunk:
                    break
                if first_byte_ms is None:
                    first_byte_ms = int((time.monotonic() - started) * 1000)
                received += len(chunk)
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        return {
            "ok": False,
            "status": status,
            "bytes_received": received,
            "first_byte_ms": first_byte_ms,
            "total_ms": int((time.monotonic() - started) * 1000),
            "speed_kbps": 0.0,
            "error": str(reason),
        }

    total_ms = max(int((time.monotonic() - started) * 1000), 1)
    speed_kbps = (received * 8 / 1000) / (total_ms / 1000) if received else 0.0
    if received < chunk_bytes:
        return {
            "ok": False,
            "status": status,
            "bytes_received": received,
            "first_byte_ms": first_byte_ms,
            "total_ms": total_ms,
            "speed_kbps": speed_kbps,
            "error": f"получено {received} из {chunk_bytes} байт",
        }
    return {
        "ok": True,
        "status": status,
        "bytes_received": received,
        "first_byte_ms": first_byte_ms,
        "total_ms": total_ms,
        "speed_kbps": speed_kbps,
        "error": None,
    }


def probe_video(
    *,
    video_id: str = DEFAULT_VIDEO_ID,
    timeout: float = DEFAULT_TIMEOUT,
    chunk_bytes: int = CHUNK_BYTES,
) -> VideoProbe:
    """Проверить, реально ли отдаётся видеопоток YouTube."""

    checked_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    last_error = "не удалось получить ссылку на поток"
    player_used: str | None = None
    player_response: dict[str, object] | None = None

    for player_url in _PLAYER_URLS:
        try:
            player_response = _request_json(player_url, _player_body(video_id), timeout)
            player_used = player_url
            break
        except Exception as exc:  # noqa: BLE001
            last_error = f"{urllib.parse.urlsplit(player_url).hostname}: {exc}"

    if player_response is None:
        return VideoProbe(
            ok=False,
            video_id=video_id,
            status="player_error",
            detail=f"Не удалось получить ссылку на видео: {last_error}",
            checked_at=checked_at,
        )

    status = playability_status(player_response)
    stream_url = pick_stream_url(player_response, chunk_bytes=chunk_bytes)
    if not stream_url:
        detail = "В ответе player API нет подходящей видеодорожки"
        if status != "OK":
            detail = f"Player API вернул статус {status}"
        return VideoProbe(
            ok=False,
            video_id=video_id,
            status="no_stream" if status == "OK" else "playability",
            detail=detail,
            checked_at=checked_at,
            player_url=player_used,
        )

    primary = _download_chunk(stream_url, timeout=timeout, chunk_bytes=chunk_bytes)
    host = _stream_host(stream_url)
    if primary["ok"]:
        return VideoProbe(
            ok=True,
            video_id=video_id,
            status="ok",
            detail=(
                f"Видео поток отдаётся: {host}, {primary['bytes_received']} байт, "
                f"первый байт {primary['first_byte_ms']} мс, {primary['speed_kbps']:.0f} кбит/с"
            ),
            checked_at=checked_at,
            player_url=player_used,
            stream_host=host,
            http_status=primary["status"],
            bytes_received=int(primary["bytes_received"]),
            first_byte_ms=primary["first_byte_ms"],
            total_ms=primary["total_ms"],
            speed_kbps=float(primary["speed_kbps"]),
        )

    fallback_url = fallback_stream_url(stream_url)
    fallback_host = _stream_host(fallback_url)
    if fallback_url:
        fallback = _download_chunk(fallback_url, timeout=timeout, chunk_bytes=chunk_bytes)
        if fallback["ok"]:
            return VideoProbe(
                ok=True,
                video_id=video_id,
                status="ok_fallback",
                detail=(
                    f"Основной узел не отдал видео ({host}: {primary['error']}), "
                    f"запасной узел работает: {fallback_host}, {fallback['speed_kbps']:.0f} кбит/с"
                ),
                checked_at=checked_at,
                player_url=player_used,
                stream_host=fallback_host,
                http_status=fallback["status"],
                bytes_received=int(fallback["bytes_received"]),
                first_byte_ms=fallback["first_byte_ms"],
                total_ms=fallback["total_ms"],
                speed_kbps=float(fallback["speed_kbps"]),
                used_fallback=True,
                fallback_host=fallback_host,
            )
        last_error = (
            f"{host}: {primary['error']}; запасной {fallback_host}: {fallback['error']}"
        )
    else:
        last_error = f"{host}: {primary['error']}"

    return VideoProbe(
        ok=False,
        video_id=video_id,
        status="stream_error",
        detail=f"Видео поток не загрузился: {last_error}",
        checked_at=checked_at,
        player_url=player_used,
        stream_host=host,
        http_status=primary["status"],
        bytes_received=int(primary["bytes_received"]),
        first_byte_ms=primary["first_byte_ms"],
        total_ms=primary["total_ms"],
        speed_kbps=float(primary["speed_kbps"]),
        used_fallback=bool(fallback_url),
        fallback_host=fallback_host,
    )


def probe_report(
    *,
    video_id: str = DEFAULT_VIDEO_ID,
    timeout: float = DEFAULT_TIMEOUT,
    chunk_bytes: int = CHUNK_BYTES,
) -> dict[str, object]:
    probe = probe_video(video_id=video_id, timeout=timeout, chunk_bytes=chunk_bytes)
    return probe.to_dict()
