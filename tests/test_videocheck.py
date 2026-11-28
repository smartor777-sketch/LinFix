from __future__ import annotations

import io
import json
import unittest
from unittest import mock

from linfix import videocheck


class _Resp:
    def __init__(self, payload: bytes | str, status: int = 200):
        self._payload = payload.encode("utf-8") if isinstance(payload, str) else payload
        self.status = status

    def read(self, _n: int = -1) -> bytes:
        if _n < 0:
            data, self._payload = self._payload, b""
            return data
        data, self._payload = self._payload[:_n], self._payload[_n:]
        return data

    def getcode(self) -> int:
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _player_response(url: str = "https://rr1---sn-a.example/googlevideo.com/videoplayback?id=1&mn=sn-a,sn-b&fvip=1") -> str:
    return json.dumps(
        {
            "playabilityStatus": {"status": "OK"},
            "streamingData": {
                "adaptiveFormats": [
                    {
                        "mimeType": "video/mp4; codecs=\"avc1\"",
                        "bitrate": 100000,
                        "contentLength": str(videocheck.CHUNK_BYTES + 1024),
                        "url": url,
                    }
                ]
            },
        }
    )


class VideoCheckTests(unittest.TestCase):
    def test_pick_stream_url_prefers_low_bitrate_video(self) -> None:
        response = {
            "playabilityStatus": {"status": "OK"},
            "streamingData": {
                "adaptiveFormats": [
                    {
                        "mimeType": "audio/mp4",
                        "bitrate": 1,
                        "contentLength": str(videocheck.CHUNK_BYTES + 1),
                        "url": "https://a.example/audio",
                    },
                    {
                        "mimeType": "video/mp4",
                        "bitrate": 500,
                        "contentLength": str(videocheck.CHUNK_BYTES + 1),
                        "url": "https://a.example/high",
                    },
                    {
                        "mimeType": "video/mp4",
                        "bitrate": 100,
                        "contentLength": str(videocheck.CHUNK_BYTES + 1),
                        "url": "https://a.example/low",
                    },
                ]
            },
        }
        self.assertEqual(videocheck.pick_stream_url(response), "https://a.example/low")

    def test_fallback_stream_url_uses_second_mn_node(self) -> None:
        url = "https://rr1---sn-primary.example/googlevideo.com/videoplayback?id=1&mn=sn-primary,sn-backup&fvip=1&foo=bar"
        fallback = videocheck.fallback_stream_url(url)
        self.assertEqual(
            fallback,
            "https://rr1---sn-backup.googlevideo.com/googlevideo.com/videoplayback?id=1&mn=sn-primary,sn-backup&fvip=1&foo=bar",
        )

    def test_probe_video_success(self) -> None:
        player = _player_response()
        chunk = b"x" * videocheck.CHUNK_BYTES

        def fake_urlopen(request, timeout=0):  # noqa: ARG001
            url = request.full_url
            if "youtubei/v1/player" in url:
                return _Resp(player)
            return _Resp(chunk, status=206)

        with mock.patch.object(videocheck.urllib.request, "urlopen", side_effect=fake_urlopen):
            probe = videocheck.probe_video(timeout=1)
        self.assertTrue(probe.ok)
        self.assertEqual(probe.status, "ok")
        self.assertEqual(probe.bytes_received, videocheck.CHUNK_BYTES)
        self.assertIsNotNone(probe.first_byte_ms)

    def test_probe_video_uses_fallback_node(self) -> None:
        player = _player_response()
        chunk = b"x" * videocheck.CHUNK_BYTES

        def fake_urlopen(request, timeout=0):  # noqa: ARG001
            url = request.full_url
            if "youtubei/v1/player" in url:
                return _Resp(player)
            if "sn-a.example" in url:
                raise TimeoutError("stuck")
            return _Resp(chunk, status=206)

        with mock.patch.object(videocheck.urllib.request, "urlopen", side_effect=fake_urlopen):
            probe = videocheck.probe_video(timeout=1)
        self.assertTrue(probe.ok)
        self.assertEqual(probe.status, "ok_fallback")
        self.assertTrue(probe.used_fallback)
        self.assertIn("rr1---sn-b.googlevideo.com", probe.detail)

    def test_probe_video_reports_player_failure(self) -> None:
        with mock.patch.object(
            videocheck.urllib.request, "urlopen", side_effect=OSError("dns fail")
        ):
            probe = videocheck.probe_video(timeout=1)
        self.assertFalse(probe.ok)
        self.assertEqual(probe.status, "player_error")
        self.assertIn("Не удалось получить ссылку на видео", probe.detail)


if __name__ == "__main__":
    unittest.main()
