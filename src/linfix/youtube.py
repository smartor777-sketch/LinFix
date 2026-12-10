"""YouTube-профили zapret2: ALT9, ALT11, GooglevideoWS.

На части российских провайдеров общий профиль ``multisplit`` открывает
``google.com``, но не ``youtube.com``/``youtubei.googleapis.com``. Рабочие
варианты приходят из пресета ALT9 и запасного ALT11 из
Flowseal zapret-discord-youtube:

* ALT9 — ``hostfakesplit`` с фейковым хостом ``*.google.com`` и фулингом
  TCP timestamp; фейки видны ТСПУ, но отбрасываются Google;
* ALT11 — подмена всего ClientHello готовым blob-ом ``www.google.com``
  плюс ``multisplit`` с ``seqovl=681``. Это независимый механизм на случай,
  если ТСПУ научится ломать именно ``hostfakesplit``. Для ``googlevideo.com``
  добавляется компаньон ALT9: на этом провайдере чистый ALT11 ломает
  локальный GGC (таймаут), а с компаньоном видео работает.
* GooglevideoWS — отдельный optional `googlevideo.com` profile из Flowseal
  YouTube WS (`ws-disorder`): `wssize`, `wssize_compensate`,
  `wssize_first_retry`, `multidisorder`. Проверяется real video + speed;
  может помочь загрузке ценой скорости.

Профиль включается явно: ``linfix youtube alt9|alt11|googlevideows|off``. Имя профиля
пишется в ``/var/lib/linfix/youtube-profile``; этот файл не трогают ни
переустановка LinFix, ни обновление zapret2, поэтому helper и postinst.deb
могут вернуть именно выбранный профиль.

Список доменов вшит в правило через ``--hostlist-domains``: отдельный файл
в ``ipset`` не нужен, правило сохраняется вместе с конфигом. Маркером правила
служит уникальный аргумент ``hostfakesplit``/``--blob`` — комментарии внутри
``NFQWS2_OPT`` нельзя: при запуске они стали бы аргументами nfqws2.
"""

from __future__ import annotations

from pathlib import Path

from . import applystrategy, util

CONFIG_PATH = Path("/opt/zapret2/config")
STATE_PATH = Path("/var/lib/linfix/youtube-profile")
LEGACY_STATE_PATH = Path("/var/lib/linfix/youtube-enabled")
SERVICE = "zapret2"

PROFILES: tuple[str, ...] = ("alt9", "alt11", "googlevideows")
OFF = "off"
DEFAULT_PROFILE = "alt9"

GOOGLEVIDEO_WS_PROFILE = "googlevideows"
GOOGLEVIDEO_WS_NAME = "GooglevideoWS"
GOOGLEVIDEO_WS_MARKER = f"name={GOOGLEVIDEO_WS_NAME}"
GOOGLEVIDEO_WS_ACTION = "multidisorder:pos=1,midsld-1:ip_id=zero"

_LUA_DIR = Path(__file__).resolve().parent / "data" / "lua"
WSSIZE_COMPENSATE_LUA = _LUA_DIR / "wssize-compensate.lua"
WSSIZE_RETRY_LUA = _LUA_DIR / "wssize-retry.lua"

#: Уникальные куски нашего правила — по ним находим и заменяем строку.
RULE_MARKERS: dict[str, str] = {
    "alt9": "hostfakesplit:host=www.google.com",
    # Только имя переменной: совпадает и с ошибочной формой из первой
    # сборки 0.6.21 (``yt_fake_tls@``), и с правильной (``yt_fake_tls:@``).
    "alt11": "yt_fake_tls",
    GOOGLEVIDEO_WS_PROFILE: GOOGLEVIDEO_WS_MARKER,
}

QUIC_DROP_STATE_PATH = Path("/var/lib/linfix/youtube-quic-drop")
QUIC_DROP_MARKER = "--filter-l7=quic --hostlist-domains=youtube.com,"
QUIC_DROP_ACTION = "--lua-desync=drop"

#: Домены из list-google.txt пресета ALT9 без не-YouTube сервисов.
DOMAINS: tuple[str, ...] = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "youtubekids.com",
    "youtube.googleapis.com",
    "youtubei.googleapis.com",
    "youtubeembeddedplayer.googleapis.com",
    "jnn-pa.googleapis.com",
    "googlevideo.com",
    "ytimg.com",
    "ytimg.l.google.com",
    "yt3.ggpht.com",
    "yt4.ggpht.com",
    "yt3.googleusercontent.com",
    "youtube-ui.l.google.com",
    "wide-youtube.l.google.com",
    "yt-video-upload.l.google.com",
    "play.google.com",
    "www.gstatic.com",
)

FAKE_TLS_BLOB = "/opt/zapret2/files/fake/tls_clienthello_www_google_com.bin"

#: Видео-домены идут через ALT9 даже в профиле ALT11 — иначе локальный GGC
#: (rr5---...googlevideo.com -> 188.128.79.16) отвечает по таймауту.
VIDEO_DOMAINS = ("googlevideo.com",)
ALT11_DOMAINS = tuple(domain for domain in DOMAINS if domain not in VIDEO_DOMAINS)


class YouTubeError(util.NetfixError):
    """Не удалось изменить YouTube-профиль."""


class UnknownProfile(YouTubeError):
    """Запрошен неизвестный профиль."""


def validate_profile(profile: str) -> str:
    """Принять ``off`` или один из ALT-профилей."""

    value = str(profile).strip().lower()
    if value == "on":  # обратная совместимость с первой версией 0.6.21
        value = DEFAULT_PROFILE
    if value not in PROFILES + (OFF,):
        raise UnknownProfile(
            f"неизвестный YouTube-профиль: {profile!r}; доступны: "
            + ", ".join(PROFILES + (OFF,))
        )
    return value


def _hostfakesplit_rule(domains: tuple[str, ...]) -> str:
    head = (
        "--filter-tcp=443 --filter-l7=tls --hostlist-domains="
        + ",".join(domains)
        + " --payload=tls_client_hello"
    )
    return (
        head
        + " --lua-desync=hostfakesplit:host=www.google.com:tcp_ts=-1000:"
        + "repeats=4:ip_id=zero --new"
    )


def _googlevideows_support_lines() -> list[str]:
    return [
        f"--lua-init=@{WSSIZE_COMPENSATE_LUA}",
        f"--lua-init=@{WSSIZE_RETRY_LUA}",
        "--ipcache-hostname=1",
    ]


def _googlevideows_rule() -> str:
    args = [
        f"--name={GOOGLEVIDEO_WS_NAME}",
        "--filter-tcp=443",
        "--hostlist-domains=googlevideo.com",
        "--payload=all",
        "--in-range=-s1",
        "--lua-desync=wssize_first_retry",
        "--lua-desync=wssize_compensate",
        "--in-range=x",
        "--lua-desync=wssize:wsize=1:scale=1",
        "--payload=tls_client_hello",
        f"--lua-desync={GOOGLEVIDEO_WS_ACTION}",
        "--new",
    ]
    return " ".join(args)


def _youtube_hostlist_domains(profile: str) -> tuple[str, ...]:
    profile = validate_profile(profile)
    if profile == OFF:
        return ()
    if profile == "alt11":
        return ALT11_DOMAINS + VIDEO_DOMAINS
    if profile == GOOGLEVIDEO_WS_PROFILE:
        return VIDEO_DOMAINS
    return DOMAINS


def quic_drop_rule(profile: str) -> str:
    """Аварийное правило: блокировать QUIC/HTTP3 только для YouTube-доменов."""

    domains = _youtube_hostlist_domains(profile)
    if not domains:
        raise UnknownProfile("у выключенного профиля нет QUIC-правила")
    return (
        "--filter-udp=443 --filter-l7=quic --hostlist-domains="
        + ",".join(domains)
        + " --payload=quic_initial "
        + QUIC_DROP_ACTION
        + " --new"
    )


def is_quic_drop_rule(line: str) -> bool:
    return QUIC_DROP_MARKER in line and QUIC_DROP_ACTION in line


def config_quic_drop(text: str) -> bool:
    return any(is_quic_drop_rule(line) for line in text.splitlines())


def current_quic_drop(*, state_path: str | Path = QUIC_DROP_STATE_PATH) -> bool:
    try:
        value = Path(state_path).read_text(encoding="utf-8").strip().lower()
    except OSError:
        return False
    return value in {"1", "true", "yes", "on"}


def rule_lines(profile: str, *, quic_drop: bool = False) -> list[str]:
    """Правила NFQWS2_OPT для профиля — в порядке применения."""

    profile = validate_profile(profile)
    if profile == OFF:
        raise UnknownProfile("у выключенного профиля нет правила")
    if profile == "alt9":
        lines = [_hostfakesplit_rule(DOMAINS)]
    elif profile == GOOGLEVIDEO_WS_PROFILE:
        lines = [*_googlevideows_support_lines(), _googlevideows_rule()]
    else:
        # ALT11 дословно повторяет YouTube-правило из general (ALT11).bat
        # Flowseal: tcp_ts=-600000 и seqovl_pattern с тем же blob'ом (681 байт).
        # ':' после имени обязателен: nfqws2 читает имя до ':', затем @<файл>.
        head = (
            "--filter-tcp=443 --filter-l7=tls --hostlist-domains="
            + ",".join(ALT11_DOMAINS)
            + " --payload=tls_client_hello"
        )
        blob = f"--blob=yt_fake_tls:@{FAKE_TLS_BLOB}"
        alt11 = (
            head
            + " "
            + blob
            + " --lua-desync=fake:blob=yt_fake_tls:tcp_ts=-600000:ip_id=zero:repeats=8"
            + " --lua-desync=multisplit:pos=1:seqovl=681:seqovl_pattern=yt_fake_tls:ip_id=zero"
            + " --new"
        )
        # Чистый ALT11 здесь ломает локальный GGC, поэтому видео-домены
        # оставляем на проверенном hostfakesplit.
        lines = [alt11, _hostfakesplit_rule(VIDEO_DOMAINS)]
    if quic_drop:
        lines.append(quic_drop_rule(profile))
    return lines


def rule_line(profile: str) -> str:
    """Первое правило профиля — для статуса и обратной совместимости."""

    return rule_lines(profile)[0]


def _config_parts(text: str) -> tuple[str, list[str], str]:
    start = text.find(applystrategy.OPT_START)
    if start < 0:
        raise YouTubeError("в конфиге zapret2 нет блока NFQWS2_OPT")
    start += len(applystrategy.OPT_START)
    end = text.find(applystrategy.OPT_END, start)
    if end < 0:
        raise YouTubeError("не найден конец блока NFQWS2_OPT")
    lines = [line for line in text[start:end].splitlines() if line.strip()]
    return text[:start], lines, text[end:]


def is_our_rule(line: str) -> bool:
    """Это наше правило (любого профиля)?"""

    return any(marker in line for marker in RULE_MARKERS.values())


def is_our_extra_line(line: str) -> bool:
    """Дополнительные `lua-init`, добавленные для `GooglevideoWS`."""

    return line in _googlevideows_support_lines()


def is_our_line(line: str) -> bool:
    return is_our_rule(line) or is_our_extra_line(line)


def config_profile(text: str) -> str:
    """Профиль, найденный в конфиге, или ``off``."""

    # GooglevideoWS, ALT11 проверяем первыми: в ALT11 есть компаньон ALT9.
    for profile in (GOOGLEVIDEO_WS_PROFILE, "alt11", "alt9"):
        if RULE_MARKERS[profile] in text:
            return profile
    return OFF


def current_profile(
    *, config_path: str | Path = CONFIG_PATH, state_path: str | Path = STATE_PATH
) -> str:
    """Профиль из маркера; при отсутствии — из конфига (миграция)."""

    for path in (state_path, LEGACY_STATE_PATH):
        try:
            value = Path(path).read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue
        if value == "on":
            return DEFAULT_PROFILE
        if value in PROFILES + (OFF,):
            return value
    try:
        return config_profile(Path(config_path).read_text(encoding="utf-8"))
    except OSError:
        return OFF


def status(
    *,
    config_path: str | Path = CONFIG_PATH,
    state_path: str | Path = STATE_PATH,
    quic_drop_state_path: str | Path = QUIC_DROP_STATE_PATH,
    service: str = SERVICE,
) -> dict[str, object]:
    """Состояние маркера, конфига и службы — для CLI и GUI."""

    profile = current_profile(config_path=config_path, state_path=state_path)
    try:
        text = Path(config_path).read_text(encoding="utf-8")
    except OSError:
        text = ""
    found = config_profile(text)
    quic_drop = current_quic_drop(state_path=quic_drop_state_path)
    quic_drop_in_config = config_quic_drop(text)
    active = (
        util.run(["systemctl", "is-active", service], check=False, timeout=10).stdout or ""
    ).strip()
    return {
        "ok": True,
        "profile": profile,
        "config_profile": found,
        "enabled": profile != OFF,
        "in_config": found != OFF,
        "needs_restore": profile != OFF and found != profile,
        "quic_drop": quic_drop,
        "quic_drop_in_config": quic_drop_in_config,
        "quic_drop_needs_restore": quic_drop != quic_drop_in_config,
        "service": service,
        "active": active == "active",
        "profiles": list(PROFILES),
        "rule": rule_line(profile) if profile != OFF else None,
        "rules": rule_lines(profile, quic_drop=quic_drop) if profile != OFF else [],
    }


def set_profile(
    profile: str,
    *,
    config_path: str | Path = CONFIG_PATH,
    state_path: str | Path = STATE_PATH,
    quic_drop_state_path: str | Path = QUIC_DROP_STATE_PATH,
    quic_drop: bool | None = None,
    service: str = SERVICE,
    restart: bool = True,
) -> dict[str, object]:
    """Включить ALT9 / ALT11 / GooglevideoWS или выключить профиль. Возвращает, что изменилось."""

    profile = validate_profile(profile)
    marker = Path(state_path)
    quic_marker = Path(quic_drop_state_path)
    config = Path(config_path)
    if quic_drop is None:
        quic_drop = current_quic_drop(state_path=quic_marker)
    try:
        # Явный off пишет маркеры: после восстановления старого конфига
        # ensure() не должен вернуть правило, которое пользователь убрал.
        util.atomic_write(marker, profile + "\n", mode=0o644)
        util.atomic_write(quic_marker, ("on" if quic_drop else "off") + "\n", mode=0o644)
        try:
            LEGACY_STATE_PATH.unlink(missing_ok=True)
        except OSError:
            pass  # старый маркер мог быть создан от root — не мешаем работе

        text = config.read_text(encoding="utf-8")
        prefix, lines, suffix = _config_parts(text)
        old = [line for line in lines if is_our_line(line) or is_quic_drop_rule(line)]
        lines = [line for line in lines if not is_our_line(line) and not is_quic_drop_rule(line)]
        new_rules = rule_lines(profile, quic_drop=quic_drop) if profile != OFF else []
        changed = old != new_rules
        lines[0:0] = new_rules
        updated = prefix + "\n".join(lines) + suffix
        if changed:
            util.atomic_write(config, updated)
    except OSError as exc:
        raise YouTubeError(f"не удалось изменить YouTube-профиль: {exc}") from exc

    restarted = False
    if changed and restart:
        restarted = applystrategy.restart(service)
    return {
        "ok": True,
        "profile": profile,
        "enabled": profile != OFF,
        "in_config": bool(new_rules),
        "quic_drop": bool(quic_drop),
        "changed": changed,
        "restarted": restarted,
    }


def set_enabled(
    enabled: bool,
    **kwargs: object,
) -> dict[str, object]:
    """Обратная совместимость: ``on`` = ALT9, ``off`` = выключить."""

    return set_profile(DEFAULT_PROFILE if enabled else OFF, **kwargs)  # type: ignore[arg-type]


def set_quic_drop(
    enabled: bool,
    *,
    config_path: str | Path = CONFIG_PATH,
    state_path: str | Path = STATE_PATH,
    quic_drop_state_path: str | Path = QUIC_DROP_STATE_PATH,
    service: str = SERVICE,
    restart: bool = True,
) -> dict[str, object]:
    """Включить/выключить аварийный QUIC-drop для YouTube-доменов."""

    profile = current_profile(config_path=config_path, state_path=state_path)
    return set_profile(
        profile,
        config_path=config_path,
        state_path=state_path,
        quic_drop_state_path=quic_drop_state_path,
        quic_drop=bool(enabled),
        service=service,
        restart=restart,
    )


def ensure(
    *,
    config_path: str | Path = CONFIG_PATH,
    state_path: str | Path = STATE_PATH,
    quic_drop_state_path: str | Path = QUIC_DROP_STATE_PATH,
    service: str = SERVICE,
    restart: bool = False,
) -> dict[str, object]:
    """Вернуть выбранный профиль после обновления/переустановки zapret."""

    profile = current_profile(config_path=config_path, state_path=state_path)
    quic_drop = current_quic_drop(state_path=quic_drop_state_path)
    try:
        text = Path(config_path).read_text(encoding="utf-8")
    except OSError as exc:
        raise YouTubeError(f"не удалось прочитать конфиг zapret2: {exc}") from exc
    if profile == OFF and config_profile(text) == OFF and not config_quic_drop(text):
        return {"ok": True, "enabled": False, "quic_drop": quic_drop, "changed": False, "skipped": True}
    return set_profile(
        profile,
        config_path=config_path,
        state_path=state_path,
        quic_drop_state_path=quic_drop_state_path,
        quic_drop=quic_drop,
        service=service,
        restart=restart,
    )
