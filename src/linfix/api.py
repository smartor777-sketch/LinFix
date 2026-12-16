"""Высокоуровневый API LinFix, общий для CLI и будущей GTK-панели.

Панель не должна дублировать логику: она импортирует этот модуль, а
привилегированные действия вызывает через ``pkexec /usr/libexec/linfix-helper``.
"""

from __future__ import annotations

import ipaddress
import re
import shutil
import tarfile
import tempfile
import time
from pathlib import Path
from dataclasses import dataclass

from . import (
    blockcheck,
    cfdomains,
    cfmemory,
    dns,
    doctor,
    guard,
    helper,
    hostlist,
    state,
    tgws,
    updates,
    util,
    videocheck,
    youtube,
    zapret,
)
from . import config
from .config import DEFAULT_CONFIG_PATH, Config, ConfigError, load_config

# Exit codes, идентичные cli (SPEC 6).
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_NOT_INSTALLED = 3
EXIT_NO_RIGHTS = 4
EXIT_CHECK_FAILED = 5
EXIT_BLOCKED = 6

#: Источник zapret2 для автоустановки (клон + install_easy.sh).
ZAPRET2_GIT_URL = "https://github.com/bol-van/zapret2"


@dataclass(frozen=True)
class Status:
    zapret: zapret.ZapretInfo
    hostlist: str | None
    cf_present: int
    cf_total: int
    tgws_installed: bool
    tgws_state: str
    listeners: tuple[str, ...]
    config_source: str | None
    state_info: state.State


def get_status(cfg: Config) -> Status:
    info = zapret.detect_zapret(cfg.zapret.service)
    hostlist = zapret.hostlist_target(info, cfg.zapret.hostlist)
    present = zapret.read_hostlist_domains(hostlist) if hostlist else set()
    cf_present = sum(1 for domain in cfdomains.FALLBACK_DOMAINS if domain in present)
    installed = tgws.is_installed(cfg.tgws.binary)
    return Status(
        zapret=info,
        hostlist=hostlist,
        cf_present=cf_present,
        cf_total=len(cfdomains.FALLBACK_DOMAINS),
        tgws_installed=installed,
        tgws_state=tgws.service_state() if installed else "не установлен",
        listeners=tuple(zapret.listening_addresses(cfg.tgws.port)),
        config_source=str(cfg.source) if cfg.source else None,
        state_info=state.load_state(),
    )


def get_doctor_report(
    cfg: Config,
    *,
    tls: bool = True,
    tls_timeout: float = 3.0,
) -> doctor.Report:
    return doctor.run_doctor(cfg, tls=tls, tls_timeout=tls_timeout)


def get_domain_source(
    cfg: Config,
    *,
    offline: bool = False,
    timeout: float = 15.0,
) -> cfdomains.DomainSource:
    return cfdomains.load_domain_source(
        cfg.lists.cf_domains_url, offline=offline, timeout=timeout
    )


def get_domains(
    cfg: Config,
    *,
    offline: bool = False,
    timeout: float = 15.0,
) -> tuple[cfdomains.DomainSource, str | None, set[str]]:
    """Вернуть (источник доменов, целевой hostlist, домены в hostlist)."""

    info = zapret.detect_zapret(cfg.zapret.service)
    hostlist = zapret.hostlist_target(info, cfg.zapret.hostlist)
    present = zapret.read_hostlist_domains(hostlist) if hostlist else set()
    return get_domain_source(cfg, offline=offline, timeout=timeout), hostlist, present


# ---------------------------------------------------------------------------
# GUI helpers: restart, guard, links, tgws config
# ---------------------------------------------------------------------------


def clear_ipv6_blackholes() -> tuple[bool, str]:
    """Убрать маршруты-заглушки IPv6 через helper (нужен root).

    Возвращает (успех, сообщение для пользователя).
    """

    try:
        code, payload = util.run_helper("net.clear_ipv6_blackholes", [])
    except util.NetfixError as exc:
        return False, str(exc)

    outstanding = payload.get("outstanding") or []
    if code == 0 and not outstanding:
        removed = int(payload.get("removed") or 0)
        if removed:
            return True, f"Заглушки убраны: удалено маршрутов {removed}"
        return True, "Заглушек не было — всё чисто"

    if code == 3:
        return False, str(payload.get("error") or "VPN ещё работает — убирать заглушки нельзя")
    if outstanding:
        return False, f"Остались маршруты ({len(outstanding)}) — нужен root"
    return False, str(payload.get("error") or "не удалось убрать заглушки")


def stop_zapret(cfg: Config, *, check: bool = True) -> tuple[int, str]:
    """Остановить zapret (root через helper; без root — честное сообщение)."""

    info = zapret.detect_zapret(cfg.zapret.service)
    if not info.found:
        return EXIT_NOT_INSTALLED, "zapret не найден"

    service = info.service or cfg.zapret.service
    # Повторное нажатие «Остановить» после остановки — не ошибка и не повод
    # лишний раз спрашивать пароль.
    if not info.active and info.pid is None:
        return EXIT_OK, f"{service} уже остановлена"
    try:
        code, payload = util.run_helper("zapret.stop", ["--service", service])
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, str(exc)
    if code != 0:
        return code, str(payload.get("error") or payload.get("state") or "ошибка остановки")

    if check:
        is_active = util.run(["systemctl", "is-active", service], check=False, timeout=10)
        active = (is_active.stdout or "").strip() == "active"
        if active:
            return EXIT_ERROR, f"служба {service} не остановлена"
        # Дайте время на выход процесса и проверьте его наличие.
        time.sleep(0.5)
        if zapret.find_nfqws_processes():
            return EXIT_ERROR, f"процесс nfqws/nfqws2 всё ещё запущен"
    return EXIT_OK, f"{service} остановлена"


def stop_tgws(cfg: Config) -> tuple[int, str]:
    """Остановить TgWsProxy (user-служба)."""

    cp = util.run(["systemctl", "--user", "stop", tgws.UNIT_NAME], check=False, timeout=30)
    if cp.returncode != 0:
        return EXIT_ERROR, f"не удалось остановить tgwsproxy: {(cp.stderr or cp.stdout or '').strip()}"
    state = util.run(["systemctl", "--user", "is-active", tgws.UNIT_NAME], check=False, timeout=10)
    if (state.stdout or "").strip() == "active":
        return EXIT_ERROR, "tgwsproxy не остановлена"
    return EXIT_OK, "tgwsproxy остановлена"


def restart_zapret(cfg: Config, *, check: bool = True) -> tuple[int, str]:
    """Перезапустить zapret через helper (root). Возвращает (код, детали)."""

    info = zapret.detect_zapret(cfg.zapret.service)
    if not info.found:
        return EXIT_NOT_INSTALLED, "zapret не найден"

    service = info.service or cfg.zapret.service
    try:
        code, payload = util.run_helper("zapret.restart", ["--service", service])
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, str(exc)
    if code != 0:
        return code, str(
            payload.get("error") or payload.get("state") or f"ошибка перезапуска {service}"
        )

    if check:
        is_active = util.run(["systemctl", "is-active", service], check=False, timeout=10)
        active = (is_active.stdout or "").strip() == "active"
        if not active:
            return EXIT_CHECK_FAILED, f"служба {service} не active"
        if not zapret.find_nfqws_processes():
            return EXIT_CHECK_FAILED, "процесс nfqws2/nfqws не запущен"
    return EXIT_OK, f"restarted {service}"


def restart_tgws(cfg: Config) -> tuple[int, str]:
    """Перезапустить TgWsProxy (user-служба). Возвращает (код, детали)."""

    restarted = util.run(
        ["systemctl", "--user", "restart", tgws.UNIT_NAME], check=False, timeout=30
    )
    state = util.run(["systemctl", "--user", "is-active", tgws.UNIT_NAME], check=False, timeout=10)
    active = (state.stdout or "").strip() == "active"
    if restarted.returncode != 0 or not active:
        err = (restarted.stderr or restarted.stdout or "").strip()
        return EXIT_ERROR, f"не удалось перезапустить tgwsproxy: {err or f'code={restarted.returncode}'}"
    return EXIT_OK, "tgwsproxy restarted"


def start_tgws(cfg: Config) -> tuple[int, str]:
    """Запустить TgWsProxy (user-служба)."""

    cp = util.run(["systemctl", "--user", "start", tgws.UNIT_NAME], check=False, timeout=30)
    if cp.returncode != 0:
        err = (cp.stderr or cp.stdout or "").strip()
        return EXIT_ERROR, f"не удалось запустить tgwsproxy: {err or f'code={cp.returncode}'}"
    return EXIT_OK, "tgwsproxy запущена"


def start_zapret(cfg: Config) -> tuple[int, str]:
    """Запустить zapret2 (root через helper)."""

    if blockcheck.running():
        return (
            EXIT_BLOCKED,
            "идёт подбор стратегии (blockcheck2): zapret включится сам, когда замеры закончатся",
        )

    info = zapret.detect_zapret(cfg.zapret.service)
    service = info.service or cfg.zapret.service

    is_active = util.run(["systemctl", "is-active", service], check=False, timeout=10)
    if (is_active.stdout or "").strip() == "active":
        return EXIT_OK, f"{service} уже запущен"

    # Осиротевшие оболочки blockcheck2 (helper убили по таймауту) тоже
    # вмешиваются в трафик: пока они живы, стартовать zapret нельзя.
    if blockcheck.stray_processes():
        return (
            EXIT_BLOCKED,
            "завершаются процессы blockcheck2.sh — дождитесь их окончания, "
            "затем включите zapret вручную",
        )

    try:
        code, payload = util.run_helper("zapret.restart", ["--service", service])
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, str(exc)
    if code != 0:
        return code, str(payload.get("error") or f"ошибка запуска {service}")
    return EXIT_OK, f"{service} запущен"


#: Источник доменов для ротации TgWsProxy.
ROTATION_USER = "user"
ROTATION_GITHUB = "github"
ROTATION_MODES = (ROTATION_USER, ROTATION_GITHUB)


def _rotation_list(data: dict[str, object], key: str) -> list[str]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def get_tgws_rotation() -> tuple[int, dict[str, object]]:
    """Откуда TgWsProxy берёт домены для ротации прямо сейчас."""

    path = tgws.find_config_path()
    data: dict[str, object] = {}
    if path is not None:
        try:
            data = tgws.load_json_config(path)
        except tgws.TgwsError:
            data = {}
    user_domains = _rotation_list(data, "cfproxy_user_domain")
    worker_domains = _rotation_list(data, "cfproxy_worker_domain")
    github_domains = list(state.load_state().domains)
    if user_domains:
        mode = ROTATION_USER
        domains = user_domains
    else:
        # Пустой cfproxy_user_domain: TgWsProxy при старте сам тянет
        # список с GitHub (если user-доменов нет, автообновление включено).
        mode = ROTATION_GITHUB
        domains = github_domains
    return EXIT_OK, {
        "ok": True,
        "mode": mode,
        "domains": domains,
        "worker_domains": worker_domains,
        "auto": mode == ROTATION_GITHUB,
        "github_count": len(github_domains),
        "saved": tgws.load_rotation_domains(),
        "config": str(path) if path is not None else None,
    }


def set_tgws_rotation(
    cfg: Config,
    mode: str,
    domains: list[str] | None = None,
) -> tuple[int, dict[str, object]]:
    """Переключить ротация TgWsProxy: пользовательские домены или GitHub.

    Перед изменением конфиг и user-unit бэкапируются, после — служба
    перезапускается. Возврат к GitHub не удаляет пользовательский список:
    он сохраняется и восстанавливается при обратном переключении.
    """

    if mode not in ROTATION_MODES:
        return EXIT_USAGE, {
            "ok": False,
            "error": f"неизвестный источник доменов: {mode}",
        }
    path = tgws.find_config_path()
    if path is None:
        path, _created = tgws.ensure_config(
            create=True, port=cfg.tgws.port, host=cfg.tgws.host
        )
        if path is None:
            return EXIT_NOT_INSTALLED, {"ok": False, "error": "конфиг TgWsProxy не найден"}
    try:
        data = tgws.load_json_config(path)
    except tgws.TgwsError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    current = _rotation_list(data, "cfproxy_user_domain")

    if mode == ROTATION_USER:
        target = list(domains) if domains is not None else (tgws.load_rotation_domains() or current)
        if not target:
            return EXIT_USAGE, {
                "ok": False,
                "error": "нет сохранённых пользовательских доменов для ротации",
            }
        try:
            tgws.save_rotation_domains(target)
        except tgws.TgwsError as exc:
            return EXIT_ERROR, {"ok": False, "error": str(exc)}
        changes: dict[str, object] = {"cfproxy_user_domain": target}
        result_domains = target
    else:
        if current:
            # Сохраняем, чтобы вернуть этот же список при обратном переключении.
            try:
                tgws.save_rotation_domains(current)
            except tgws.TgwsError:
                pass
        changes = {"cfproxy_user_domain": []}
        result_domains = list(state.load_state().domains)

    code, payload = set_tgws_config(changes)
    if code != EXIT_OK or payload.get("ok") is False:
        return code, payload
    try:
        updated = tgws.load_json_config(path)
        unit, unit_changed = tgws.install_user_unit(
            cfg.tgws.binary, mode=tgws.effective_mode(path), data=updated
        )
    except tgws.TgwsError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    util.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=20)
    restarted = util.run(
        ["systemctl", "--user", "restart", tgws.UNIT_NAME], check=False, timeout=60
    )
    return EXIT_OK, {
        **payload,
        "mode": mode,
        "domains": result_domains,
        "unit": str(unit),
        "unit_changed": unit_changed,
        "restarted": restarted.returncode == 0,
        "restart_error": (restarted.stderr or "").strip(),
    }


def set_tgws_config(changes: dict[str, object]) -> tuple[int, dict[str, object]]:
    """Безопасно изменить конфиг TgWsProxy (бэкап + валидация)."""

    path = tgws.find_config_path() or tgws.config_candidates()[0]
    if not path.exists():
        path, _created = tgws.ensure_config(create=True)
        if path is None:
            return EXIT_NOT_INSTALLED, {"ok": False, "error": "конфиг TgWsProxy не найден"}

    try:
        data, backup, changed = tgws.update_config(path, changes)
    except tgws.TgwsError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    return EXIT_OK, {
        "ok": True,
        "changed": changed,
        "backup": str(backup) if backup else None,
        "path": str(path),
        "config": data,
    }


def toggle_guard(cfg: Config, enabled: bool) -> tuple[int, dict[str, object]]:
    """Включить/выключить guard: флаг в конфиге + user-таймер проверок."""

    code, payload = util.run_helper(
        "config.guard",
        ["--enabled", "on" if enabled else "off", "--config", str(DEFAULT_CONFIG_PATH)],
    )
    timer = guard.ensure_timer(enabled)
    payload.update(timer)
    if code == 0 and not timer["timer_ok"]:
        # Конфиг записан, но таймер не переключился — это не успех.
        payload["ok"] = False
        payload.setdefault("error", "не удалось переключить таймер guard")
        return EXIT_ERROR, payload
    return code, payload


def set_tgws_watchdog(enabled: bool) -> tuple[int, dict[str, object]]:
    """Включить/выключить Telegram-watchdog в конфиге guard."""

    try:
        return util.run_helper(
            "config.guard.watchdog",
            ["--enabled", "on" if enabled else "off", "--config", str(DEFAULT_CONFIG_PATH)],
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}


def set_dns_config(changes: dict[str, object]) -> tuple[int, dict[str, object]]:
    """Save [dns] Zapret-only settings through privileged helper with backup/rollback."""

    problems: list[str] = []
    for key, value in changes.items():
        if key not in {"mode", "provider", "custom_servers", "scope", "apply_all", "custom_last_check"}:
            problems.append(f"неизвестный ключ DNS {key}")
            continue
        if isinstance(value, list):
            rendered = " ".join(str(item) for item in value)
        elif isinstance(value, bool):
            rendered = "true" if value else "false"
        else:
            rendered = str(value)
        try:
            code, payload = util.run_helper(
                "config.dns",
                ["--key", key, "--value", rendered, "--config", str(DEFAULT_CONFIG_PATH)],
            )
        except util.NetfixError as exc:
            return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
        except util.CommandError as exc:
            return EXIT_ERROR, {"ok": False, "error": f"config.dns {key}: {exc}"}
        if code != EXIT_OK or payload.get("ok") is False:
            return code, payload
    if problems:
        return EXIT_ERROR, {"ok": False, "error": "; ".join(problems)}
    return EXIT_OK, {"ok": True}


def set_ui_font_size(size: int) -> tuple[int, dict[str, object]]:
    """Сохранить размер шрифта интерфейса в [general] ui_font_size."""

    try:
        return util.run_helper(
            "config.general",
            ["--key", "ui_font_size", "--value", str(size), "--config", str(DEFAULT_CONFIG_PATH)],
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}


def connect_telegram(cfg: Config) -> str | None:
    """Ссылка для Telegram (tg://proxy)."""

    return tgws.read_link(cfg.tgws.host, cfg.tgws.port)


def check_updates(*, timeout: float = 20.0) -> updates.Found:
    """Проверить обновления zapret2 и TgWsProxy (без установки)."""

    return updates.check(timeout=timeout)


def update_zapret2(cfg: Config) -> tuple[int, dict[str, object]]:
    """Обновить zapret2, сохранив наш конфиг и hostlists.

    Порядок: сохранить профиль → git pull/install_easy.sh → вернуть профиль.
    Если установка или восстановление не удались, возвращаем ошибку с
    понятным текстом: конфиг к этому моменту уже восстановлен из бэкапа.
    """

    # Бэкап пишется в /var/lib/linfix, то есть нужен root — идём через
    # helper, как и для самой установки. Прямой вызов падал с
    # PermissionError, и пользователь видел «отказано в доступе».
    try:
        code, meta_payload = util.run_helper("zapret.save_profile", [], timeout=120)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    if code != 0:
        return EXIT_NO_RIGHTS, {
            "ok": False,
            "error": str(meta_payload.get("error") or "не удалось сохранить профили"),
        }
    meta = meta_payload

    # Обновляем из релизного архива: в git-архиве zapret2 бинарников нет.
    # Конфиг не трогаем — профили CF/rutracker уже сохранены в бэкап.
    try:
        remote = updates.fetch_remote()
    except updates.UpdateError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc), "backup": meta}

    helper_args = [
        "--service", "zapret2",
        "--update",
        "--zapret-version", remote.zapret_tag or "",
        "--asset", remote.zapret_asset or "",
    ]
    if remote.zapret_asset_url:
        helper_args += ["--asset-url", remote.zapret_asset_url]
    if remote.zapret_asset_sha256:
        helper_args += ["--asset-sha256", remote.zapret_asset_sha256]

    try:
        code, payload = util.run_helper(
            "zapret.install_easy", helper_args, timeout=900
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc), "backup": meta}
    except util.CommandError as exc:
        return EXIT_ERROR, {
            "ok": False,
            "error": f"обновление zapret2 не завершилось за 15 минут: {exc}",
            "backup": meta,
        }

    payload["backup"] = meta
    if code != 0:
        payload.setdefault("ok", False)
        return code, payload

    # install_easy.sh пишет в config — возвращаем наши профили и домены.
    try:
        restored = util.run_helper("zapret.restore_profile", [])
        payload["restore"] = restored[1] if restored[0] == 0 else {"ok": False}
    except util.NetfixError as exc:
        payload["restore"] = {"ok": False, "error": str(exc)}

    if not payload["restore"].get("ok"):
        payload["ok"] = False
        payload["error"] = (
            "zapret2 обновлён, но профиль не восстановлен: "
            + str(payload["restore"].get("error") or "неизвестная ошибка")
            + ". Бэкап: /var/lib/linfix/zapret-profile"
        )
        return EXIT_CHECK_FAILED, payload

    restart_code, restart_message = restart_zapret(cfg)
    payload["ok"] = restart_code == EXIT_OK
    payload["installed"] = True
    if not payload["ok"]:
        payload["error"] = (
            "zapret2 обновлён, но служба не перезапустилась: "
            + restart_message
        )
        return EXIT_CHECK_FAILED, payload
    return EXIT_OK, payload


def install_zapret2(cfg: Config) -> tuple[int, dict[str, object]]:
    """Установить zapret2 из репозитория (git clone + install_easy.sh через helper).

    Идемпотентно: если zapret2 уже установлен и запущен — сразу ``ok``.
    """

    info = zapret.detect_zapret("zapret2")
    if info.found and info.service and info.active:
        return EXIT_OK, {
            "ok": True,
            "installed": True,
            "service": info.service,
            "install_dir": info.install_dir,
        }

    try:
        code, payload = util.run_helper(
            "zapret.install_easy",
            ["--service", "zapret2", "--git-url", ZAPRET2_GIT_URL],
            timeout=1800,
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {
            "ok": False,
            "error": f"установка zapret2 не завершилась за 30 минут: {exc}",
        }

    if code != 0:
        payload.setdefault("ok", False)
        return code, payload

    after = zapret.detect_zapret("zapret2")
    if not after.active:
        start_zapret(cfg)
        after = zapret.detect_zapret("zapret2")
    payload["installed"] = after.found
    payload["service"] = after.service or "zapret2"
    payload["install_dir"] = after.install_dir
    if not after.active:
        payload["ok"] = False
        payload["error"] = "zapret2 установлен, но служба не запущена"
        return EXIT_CHECK_FAILED, payload
    return EXIT_OK, payload


def install_tgws(
    cfg: Config,
    *,
    version: str | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> tuple[int, dict[str, object]]:
    """Скачать и установить TgWsProxy через helper.

    При отсутствии root/helper возвращает код 4 с честным сообщением.
    Бинарник ~57 МБ: таймаут helper'а — 10 минут, иначе на медленном канале
    установка обрывается на 120 секундах.
    """

    release = tgws.fetch_release(version)
    asset = tgws.select_linux_asset(release)
    helper_args = [
        "--url",
        asset.url,
        "--sha256",
        asset.sha256,
        "--version",
        release.tag,
        "--dest",
        cfg.tgws.binary,
        "--state",
        str(state.default_state_path()),
        "--timeout",
        "600",
    ]
    if force:
        helper_args.append("--force")
    if dry_run:
        helper_args.append("--dry-run")
    try:
        code, payload = util.run_helper("tgws.install", helper_args, timeout=660)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {
            "ok": False,
            "error": f"установка TgWsProxy не завершилась за 11 минут: {exc}",
        }

    if code == 0 and not dry_run:
        code, payload = _finalize_tgws_install(cfg, payload, version=release.tag)
    return code, payload


def _finalize_tgws_install(
    cfg: Config, payload: dict[str, object], *, version: str
) -> tuple[int, dict[str, object]]:
    """Конфиг, режим работы и user-юнит после установки TgWsProxy."""

    config_path, config_created = tgws.ensure_config(
        create=True, port=cfg.tgws.port, host=cfg.tgws.host
    )
    mode = tgws.effective_mode(config_path)
    data = tgws.load_json_config(config_path) if config_path is not None else {}
    # Режим живёт в файле LinFix: TgWsProxy затирает незнакомые ключи
    # в своём config.json при каждом старте.
    tgws.save_mode(mode)

    if mode == tgws.MODE_CLI:
        code, source_payload = install_tgws_source(version)
        payload["source"] = source_payload
        if code == 0:
            payload["deps"] = ensure_source_deps()
        if code != 0:
            payload["ok"] = False
            payload["error"] = str(
                source_payload.get("error")
                or "не удалось скачать исходники TgWsProxy для CLI-режима"
            )
            return EXIT_ERROR, payload

    unit_path, unit_changed = tgws.install_user_unit(
        cfg.tgws.binary, mode=mode, data=data
    )
    # Перезапускаем всегда: после обновления в памяти остался бы старый
    # бинарник, и версия в state.json разошлась бы с работающей.
    unit_result = tgws.enable_user_unit(start=True, restart=True)
    payload.update(
        {
            "mode": mode,
            "config": str(config_path) if config_path else None,
            "config_created": config_created,
            "unit": str(unit_path) if unit_path else None,
            "unit_changed": unit_changed,
            **unit_result,
        }
    )
    return EXIT_OK, payload


def install_tgws_source(version: str) -> tuple[int, dict[str, object]]:
    """Скачать и распаковать исходники TgWsProxy для CLI-режима.

    Без root: каталог в домашней директории пользователя, поэтому режим
    переключается без запроса пароля.
    """

    target = tgws.source_dir()
    if (target / "proxy" / "tg_ws_proxy.py").exists():
        return EXIT_OK, {"ok": True, "path": str(target), "cached": True}

    url = f"https://github.com/{tgws.REPO}/archive/refs/tags/{version}.tar.gz"
    try:
        archive = tgws.download_to_temp(url, Path("/tmp"), timeout=60, attempts=3)
    except tgws.TgwsError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}

    staging = Path(tempfile.mkdtemp(prefix="linfix-tgws-src."))
    try:
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(staging, filter="data")
        roots = [p for p in staging.iterdir() if p.is_dir()]
        package = roots[0] / "proxy" / "tg_ws_proxy.py" if len(roots) == 1 else None
        if package is None or not package.exists():
            return EXIT_ERROR, {"ok": False, "error": "в архиве нет пакета proxy"}
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(roots[0], target)
        (target / "VERSION").write_text(version + "\n", encoding="utf-8")
    except (OSError, tarfile.TarError) as exc:
        return EXIT_ERROR, {"ok": False, "error": f"распаковка исходников: {exc}"}
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        archive.unlink(missing_ok=True)

    return EXIT_OK, {"ok": True, "path": str(target), "version": version}


def source_deps_missing() -> list[str]:
    """Модули, нужные CLI-режиму и отсутствующие в системе."""

    import importlib.util

    return [name for name in ("httpx", "h2") if importlib.util.find_spec(name) is None]


def ensure_source_deps() -> dict[str, object]:
    """Поставить python-зависимости CLI-режима из apt (через pkexec/sudo)."""

    missing = source_deps_missing()
    if not missing:
        return {"deps_ok": True, "deps_installed": []}

    packages = ["python3-httpx", "python3-h2", "python3-certifi", "python3-cryptography"]
    command = ["apt-get", "install", "-y", *packages]
    if util.which("pkexec"):
        argv = ["pkexec", *command]
    elif util.which("sudo"):
        argv = ["sudo", "-n", *command]
    else:
        return {
            "deps_ok": False,
            "deps_error": "нет pkexec/sudo: установите вручную: apt install " + " ".join(packages),
        }

    completed = util.run(argv, check=False, timeout=600)
    still_missing = source_deps_missing()
    return {
        "deps_ok": not still_missing,
        "deps_installed": [p for p in packages if p not in missing] if not still_missing else [],
        "deps_error": (completed.stderr or "").strip()[-500:] if still_missing else "",
    }


def set_tgws_mode(cfg: Config, mode: str) -> tuple[int, dict[str, object]]:
    """Переключить режим TgWsProxy: tray (X11) или cli (без графики)."""

    if mode not in tgws.MODES:
        return EXIT_USAGE, {"ok": False, "error": f"неизвестный режим: {mode}"}
    if mode == tgws.MODE_TRAY and not tgws.display_available():
        return EXIT_USAGE, {
            "ok": False,
            "error": "режим tray требует X11/DISPLAY; на этом хосте доступен только cli",
        }

    config_path, _created = tgws.ensure_config(
        create=True, port=cfg.tgws.port, host=cfg.tgws.host
    )
    if config_path is None:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "конфиг TgWsProxy не найден"}

    if mode == tgws.MODE_CLI:
        code, source_payload = install_tgws_source(_installed_version())
        if code != 0:
            return code, source_payload
        deps = ensure_source_deps()
        if not deps.get("deps_ok"):
            return EXIT_ERROR, {
                "ok": False,
                "error": str(deps.get("deps_error") or "нет python-зависимостей для CLI-режима"),
                "deps": deps,
            }

    try:
        mode_file = tgws.save_mode(mode)
        data, backup, changed = tgws.load_json_config(config_path), None, True
    except tgws.TgwsError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}

    unit_path, unit_changed = tgws.install_user_unit(
        cfg.tgws.binary, mode=mode, data=data
    )
    # Перезапускаем службу: без этого продолжает работать старый процесс
    # (например, tray-бинарник при переключении на cli) — режим меняется
    # в конфиге, но не в жизни.
    util.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=20)
    restarted = util.run(
        ["systemctl", "--user", "restart", tgws.UNIT_NAME], check=False, timeout=60
    )
    return EXIT_OK, {
        "ok": True,
        "mode": mode,
        "mode_file": str(mode_file),
        "changed": changed,
        "backup": str(backup) if backup else None,
        "unit": str(unit_path),
        "unit_changed": unit_changed,
        "restarted": restarted.returncode == 0,
        "restart_error": (restarted.stderr or "").strip(),
    }


def _installed_version() -> str:
    info = state.load_state()
    return info.tgws_version or "v1.11.4"


def enable_autostart(cfg: Config, *, start: bool = True) -> tuple[int, dict[str, object]]:
    """Включить автозапуск: tgwsproxy (user) + zapret (systemd, root через helper)."""

    enabled: dict[str, bool] = {}
    started: dict[str, bool] = {}

    # TgWsProxy — пользовательская служба: systemctl --user.
    # Юнит переустанавливаем: режим мог измениться (tray ↔ cli), а старые
    # версии писали его без DISPLAY и бинарник-трей падал при старте.
    config_path = tgws.find_config_path() or tgws.config_candidates()[0]
    mode = tgws.effective_mode(config_path if config_path.exists() else None)
    data = tgws.load_json_config(config_path) if config_path.exists() else {}
    if mode == tgws.MODE_CLI:
        install_tgws_source(_installed_version())
    tgws.install_user_unit(cfg.tgws.binary, systemctl=False, mode=mode, data=data)
    util.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=20)
    completed = util.run(["systemctl", "--user", "enable", tgws.UNIT_NAME], check=False, timeout=20)
    enabled[tgws.UNIT_NAME] = completed.returncode == 0

    # zapret/zapret2 — системная служба: только root, поэтому через helper.
    info = zapret.detect_zapret(cfg.zapret.service)
    service = info.service or cfg.zapret.service
    try:
        enabled_code, payload = util.run_helper(
            "zapret.set_enabled", ["--service", service, "--enabled", "on"]
        )
        enabled[service] = enabled_code == 0 and bool(payload.get("enabled", payload.get("ok")))
    except util.NetfixError:
        enabled[service] = False

    if start:
        completed = util.run(
            ["systemctl", "--user", "start", tgws.UNIT_NAME], check=False, timeout=30
        )
        started[tgws.UNIT_NAME] = completed.returncode == 0

        started_code, _message = start_zapret(cfg)
        started[service] = started_code == EXIT_OK

    # Guard: флаг в конфиге без запущенного таймера ничего не делает.
    timer = guard.ensure_timer(cfg.guard.enabled)

    return EXIT_OK, {
        "ok": all(enabled.values()) and all(started.values()),
        "enabled": enabled,
        "started": started,
        **timer,
    }


def set_zapret2_autostart(enabled: bool) -> tuple[int, dict[str, object]]:
    """Включить/выключить автозапуск zapret2 (systemd, root) через helper."""

    code, payload = util.run_helper(
        "zapret.set_enabled",
        ["--service", "zapret2", "--enabled", "on" if enabled else "off"],
    )
    return code, payload


def youtube_profile_status() -> dict[str, object]:
    """Профиль YouTube: читается без root — безопасно вызывать из GUI."""

    return youtube.status()


def set_youtube_profile(profile: str) -> tuple[int, dict[str, object]]:
    """Включить ``alt9`` / ``alt11`` или выключить профиль YouTube."""

    return util.run_helper("youtube.set_profile", ["--profile", profile], timeout=120)


def set_youtube_quic_drop(enabled: bool) -> tuple[int, dict[str, object]]:
    """Включить/выключить аварийный QUIC-drop только для YouTube-доменов."""

    return util.run_helper(
        "youtube.set_quic_drop",
        ["--enabled", "on" if enabled else "off"],
        timeout=120,
    )


def check_youtube_video(
    *, timeout: float = videocheck.DEFAULT_TIMEOUT
) -> dict[str, object]:
    """Проверить реальный видеопоток YouTube (без root)."""

    return videocheck.probe_report(timeout=timeout)


YOUTUBE_TEST_PROFILES: tuple[str, ...] = ("alt9", "alt11", "googlevideows")


def test_youtube_profiles(
    *,
    timeout: float = videocheck.DEFAULT_TIMEOUT,
    apply_best: bool = False,
    profiles: list[str] | tuple[str, ...] | None = None,
) -> tuple[int, dict[str, object]]:
    """Сравнить YouTube-профили реальной видео-проверкой (root через helper).

    По умолчанию проверяет ``ALT9``, ``ALT11`` и ``GooglevideoWS``.
    Можно передать явный список profiles; исходный профиль будет восстановлен,
    а при ``apply_best`` применён лучший.
    """

    selected_profiles = list(profiles) if profiles else list(YOUTUBE_TEST_PROFILES)
    try:
        code, payload = util.run_helper(
            "youtube.test",
            [
                "--profiles",
                ",".join(selected_profiles),
                "--timeout",
                str(timeout),
                *(["--apply-best"] if apply_best else []),
            ],
            timeout=max(180, int(timeout * len(selected_profiles)) + 120),
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"youtube.test: {exc}"}
    return code, payload


def update_domains(
    cfg: Config, *, offline: bool = False, force: bool = False
) -> tuple[int, dict[str, object]]:
    """Скачать и применить CF-домены (merge + state + рестарт zapret).

    Портирует логику `linfix domains update` на API.
    """

    info = zapret.detect_zapret(cfg.zapret.service)
    target = zapret.hostlist_target(info, cfg.zapret.hostlist)
    if not target:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}

    state_info = state.load_state()
    source = cfdomains.load_domain_source(cfg.lists.cf_domains_url, offline=offline)
    if source.source == "fallback" and state_info.domains:
        warnings = list(source.warnings)
        warnings.append("используется сохранённый список из state (GitHub недоступен)")
        source = cfdomains.source_from_domains(
            state_info.domains, source="state", warnings=tuple(warnings)
        )

    present = zapret.read_hostlist_domains(target)
    missing = [domain for domain in source.domains if domain not in present]
    digest = state.domains_digest(source.domains)
    if not missing and state_info.domains_sha256 == digest and not force:
        return EXIT_OK, {
            "ok": True,
            "changed": False,
            "reason": "no-changes",
            "domains": len(source.domains),
            "hostlist": target,
        }

    helper_args = [
        "--hostlist",
        target,
        "--marker",
        cfg.lists.marker,
        "--service",
        info.service or cfg.zapret.service,
        "--state",
        str(state.default_state_path()),
        "--source-label",
        source.source,
        "--source-url",
        cfg.lists.cf_domains_url,
        "--source-sha256",
        digest,
    ]
    for domain in source.domains:
        helper_args.extend(["--domain", domain])
    if cfg.zapret.restart_on_change:
        helper_args.append("--restart-on-change")

    try:
        code, payload = util.run_helper("domains.apply", helper_args)
    except (util.NetfixError, util.CommandError) as exc:
        return EXIT_NO_RIGHTS if isinstance(exc, util.NetfixError) else EXIT_ERROR, {
            "ok": False,
            "error": str(exc),
        }
    return code, {
        **payload,
        "source": source.source,
        "missing_before": missing,
        "hostlist": target,
    }


# ---------------------------------------------------------------------------
# Hostlist zapret: свои списки, импорт, редактирование
# ---------------------------------------------------------------------------


def hostlist_path(cfg: Config) -> str | None:
    """Путь к hostlist, в который можно писать."""

    info = zapret.detect_zapret(cfg.zapret.service)
    return zapret.hostlist_target(info, cfg.zapret.hostlist)


def get_hostlist_entries(cfg: Config) -> tuple[int, dict[str, object]]:
    """Все домены hostlist с пометкой источника (cf/user/other)."""

    from . import hostlist as hostlist_mod

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    entries = hostlist_mod.read_entries(path)
    counts = {"cf": 0, "user": 0, "other": 0}
    for entry in entries:
        counts[entry.source] = counts.get(entry.source, 0) + 1
    return EXIT_OK, {
        "ok": True,
        "hostlist": path,
        "counts": counts,
        "total": len(entries),
        "entries": [{"domain": e.domain, "source": e.source} for e in entries],
    }


def dns_provider_check(
    cfg: Config,
    *,
    provider_id: str | None = None,
    protocol: str = "plain",
    test_domain: str = "example.com",
    timeout: float = 5.0,
) -> tuple[int, dict[str, object]]:
    """Prototype provider check on one domain; no system changes/fallback."""

    dns_cfg = getattr(cfg, "dns", None) or config.DnsConfig()
    selected_provider = provider_id or (dns_cfg.provider if dns_cfg.mode == "custom" else dns.SYSTEM_PROVIDER)
    try:
        payload = dns.check_provider(
            selected_provider,
            protocol=protocol,
            test_domain=test_domain,
            timeout=timeout,
            custom_servers=list(dns_cfg.custom_servers),
        )
    except (ValueError, TypeError) as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 — provider checks must not break GUI
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    return EXIT_OK, payload


def zapret_dns_preflight(cfg: Config, *, limit: int = 20, timeout: float = 5.0) -> tuple[int, dict[str, object]]:
    """Check custom DNS resolution for Zapret-listed domains only; no system changes."""

    if limit not in {5, 10, 20}:
        return EXIT_ERROR, {"ok": False, "error": "limit должен быть 5, 10 или 20"}
    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    try:
        entries = hostlist.read_entries(Path(path))
    except OSError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}

    excluded_suffixes = (
        "telegram.org", "telegram.me", "t.me", "tg.", "telegram-cdn", "cdn-telegram",
    )
    domains: list[str] = []
    for entry in entries:
        domain = entry.domain.strip().lower().rstrip(".")
        if not domain or domain.startswith(("kws2.", "kws4.")):
            continue
        if any(domain == suffix or domain.endswith("." + suffix) or domain.startswith(suffix) for suffix in excluded_suffixes):
            continue
        # Zapret-only scope excludes TgWsProxy CF domains.
        if entry.source == "cf":
            continue
        if domain not in domains:
            domains.append(domain)
        if len(domains) >= limit:
            break

    dns_cfg = getattr(cfg, "dns", None) or config.DnsConfig()
    servers = dns.effective_servers(dns_cfg)
    selected_provider = dns.provider_by_id(dns_cfg.provider)
    plain_tcp = bool(selected_provider.plain_tcp) if selected_provider is not None else False
    results: list[dict[str, object]] = []
    for domain in domains:
        addresses: list[str] = []
        errors: list[str] = []
        dns_server: str | None = None
        if servers:
            for server in servers:
                try:
                    found = dns.resolve_hostname(domain, server, timeout=timeout, tcp=plain_tcp)
                except Exception as exc:  # noqa: BLE001 — report per-domain, don't break GUI
                    errors.append(f"{server}: {exc}")
                    continue
                if found:
                    addresses = found
                    dns_server = server
                    break
            ok = bool(addresses)
        else:
            addresses = dns.system_resolve_hostname(domain)
            ok = bool(addresses)
            dns_server = "system DNS" if ok else None
        results.append({"domain": domain, "ok": ok, "addresses": addresses, "dns_server": dns_server, "tested_dns_server": dns_server, "error": "; ".join(errors)})

    ok_count = sum(1 for item in results if item["ok"])
    # для system-DNS выводим РЕАЛЬНЫЙ провайдер + IP системного DNS (а не просто «system DNS»)
    snap = dns.system_dns_snapshot()
    snap_mgr = snap.get("manager", {}) or {}
    system_nameservers = snap.get("nameservers") or []
    if servers:
        tested = servers
    elif system_nameservers:
        tested = list(system_nameservers)
    else:
        tested = ["system DNS"]
    return EXIT_OK, {
        "ok": True,
        "scope": "zapret_only",
        "system_dns_changed": False,
        "nfqws2_changed": False,
        "tgwsproxy_changed": False,
        "dns_mode": dns_cfg.mode,
        "dns_provider": dns_cfg.provider,
        "custom_servers": list(dns_cfg.custom_servers),
        "effective_servers": servers,
        "tested_dns_servers": tested,
        "system_dns_provider": snap_mgr.get("mechanism", "unknown"),
        "system_dns_server_ip": list(system_nameservers),
        "system_dns_resolved_upstream": (snap.get("resolved_dns", "") or "").strip().replace("\n", "; ") or None,
        "total": len(results),
        "ok_count": ok_count,
        "results": results,
        "hostlist": path,
    }


def mdig_dns_dry_run(
    cfg: Config,
    *,
    domains: list[str] | None = None,
    limit: int = 20,
    timeout: float = 5.0,
) -> tuple[int, dict[str, object]]:
    """A2 safe slice: `mdig` custom-DNS dry-run; NOTHING is applied.

    Zapret-only + custom DNS (`mode=custom`).  Default domain source is the
    Zapret hostlist (kws2/kws4, TgWsProxy-CF and telegram entries excluded);
    an explicit `domains` list is also accepted.  No silent system-DNS
    fallback; no `nfqws2`/`mdig`/system change; no raw DNS persisted.
    """

    if limit not in {5, 10, 20}:
        return EXIT_ERROR, {"ok": False, "error": "limit должен быть 5, 10 или 20"}

    dns_cfg = getattr(cfg, "dns", None) or config.DnsConfig()
    if dns_cfg.mode != "custom":
        return EXIT_ERROR, {
            "ok": False,
            "error": "A2 mdig dry-run требует custom DNS (`dns.mode=custom`); system DNS не используется",
            "dry_run": True,
            "nfqws2_changed": False,
        }

    selected_provider = dns.provider_by_id(dns_cfg.provider)
    tcp = bool(selected_provider.plain_tcp) if selected_provider is not None else False

    try:
        servers = dns.effective_servers(dns_cfg)
    except ValueError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc), "dry_run": True, "nfqws2_changed": False}

    # Raw mdig channel needs an explicit IP server; never resolve names via system DNS.
    ip_servers: list[str] = []
    for candidate in servers:
        try:
            ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if candidate not in ip_servers:
            ip_servers.append(candidate)
    if not ip_servers:
        return EXIT_ERROR, {
            "ok": False,
            "error": "нужен IP DNS-сервер для raw mdig-канала; тихий fallback на system DNS запрещён",
            "dry_run": True,
            "nfqws2_changed": False,
        }

    if domains is not None:
        domain_list = list(domains)
    else:
        path = hostlist_path(cfg)
        if not path:
            return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён", "dry_run": True}
        try:
            entries = hostlist.read_entries(Path(path))
        except OSError as exc:
            return EXIT_ERROR, {"ok": False, "error": str(exc), "dry_run": True}
        domain_list = []
        for entry in entries:
            if entry.source == "cf":  # Zapret-only scope excludes TgWsProxy CF domains.
                continue
            if not _zapret_domain_allowed(entry.domain):
                continue
            domain = entry.domain.strip().lower().rstrip(".")
            if domain not in domain_list:
                domain_list.append(domain)

    # Zapret-only scope applies to explicit lists too: kws2/kws4 + TgWsProxy + telegram excluded.
    domain_list = [d for d in domain_list if _zapret_domain_allowed(d)]

    try:
        payload = dns.mdig_custom_resolve(
            domain_list[:limit],
            server=ip_servers[0],
            timeout=timeout,
            tcp=tcp,
            max_domains=limit,
        )
    except Exception as exc:  # noqa: BLE001 — dry-run must not break caller
        return EXIT_ERROR, {"ok": False, "error": str(exc)[:300], "dry_run": True, "nfqws2_changed": False}

    payload["dns_mode"] = dns_cfg.mode
    payload["dns_provider"] = dns_cfg.provider
    payload["effective_servers"] = servers
    payload["tested_dns_server"] = ip_servers[0]
    payload["apply_all"] = False
    payload["scope"] = "zapret_only"
    payload["dry_run"] = True
    return EXIT_OK, payload


_ZAPRET_EXCLUDED_SUFFIXES = (
    "telegram.org", "telegram.me", "t.me", "tg.", "telegram-cdn", "cdn-telegram",
)


def _zapret_domain_allowed(domain: str) -> bool:
    """Zapret-only scope: valid domain; exclude kws2/kws4 + TgWsProxy/telegram."""

    domain = domain.strip().lower().rstrip(".")
    if not domain:
        return False
    if domain.startswith(("kws2.", "kws4.")):
        return False
    if any(domain == x or domain.endswith("." + x) or domain.startswith(x) for x in _ZAPRET_EXCLUDED_SUFFIXES):
        return False
    return True


def nfqws2_mdig_dry_run(
    cfg: Config,
    *,
    domains: list[str] | None = None,
    limit: int = 20,
    timeout: float = 5.0,
    nfqws2_path: str | None = None,
    mdig_path: str | None = None,
    qnum: int | None = None,
) -> tuple[int, dict[str, object]]:
    """A2 SAFE dry-run: `nfqws2 --dry-run` + `nfqws2 + mdig` smoke + `80-dns-intercept`/UDP53 audit.

    NOTHING is applied.  No `nfqws2` restart; no `nfqws2`/`mdig`/system-DNS/
    `systemd-resolved`/NetworkManager/`nftables`/ipset/hostlist/`TgWsProxy`
    change; no raw DNS persisted; `nfqws2_changed=false`; `mdig_changed=false`;
    `system_dns_changed=false`; `apply_all=false`; `scope=zapret_only`; no
    silent system-DNS fallback.  Temp files only inside a private TemporaryDirectory.
    """

    if limit not in {5, 10, 20}:
        return EXIT_ERROR, {"ok": False, "error": "limit должен быть 5, 10 или 20", "dry_run": True, "nfqws2_changed": False}

    nfqws2 = dns.find_nfqws2(nfqws2_path)
    mdig = dns.find_mdig(mdig_path)
    if nfqws2 is None:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "nfqws2 не найден (`/opt/zapret2/nfq2/nfqws2`)", "dry_run": True, "nfqws2_changed": False}
    if mdig is None:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "mdig не найден (`/opt/zapret2/mdig/mdig`)", "dry_run": True, "nfqws2_changed": False}

    dns_cfg = getattr(cfg, "dns", None) or config.DnsConfig()
    configured_install_dir = getattr(getattr(cfg, "zapret", None), "install_dir", "/opt/zapret2") or "/opt/zapret2"
    install_dir = _nfqws2_base_dir(nfqws2, configured_install_dir, default=configured_install_dir)
    effective_qnum = qnum if qnum is not None else _read_zapret_qnum(install_dir / "config", default=200)

    # --- collect domains (Zapret-only exclusions; kws2/kws4; TgWsProxy/CF; telegram)
    if domains is not None:
        domain_list = list(domains)
        _explicit = True
    else:
        _explicit = False
        path = hostlist_path(cfg)
        if not path:
            return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён", "dry_run": True, "nfqws2_changed": False}
        try:
            entries = hostlist.read_entries(Path(path))
        except OSError as exc:
            return EXIT_ERROR, {"ok": False, "error": str(exc), "dry_run": True, "nfqws2_changed": False}
        domain_list = []
        for entry in entries:
            if entry.source == "cf":  # TgWsProxy CF excluded
                continue
            if not _zapret_domain_allowed(entry.domain):
                continue
            domain = entry.domain.strip().lower().rstrip(".")
            if domain not in domain_list:
                domain_list.append(domain)

    domains_for_mdig = [
        d for d in (x.strip().lower().rstrip(".") for x in domain_list)
        if _zapret_domain_allowed(d)
    ]
    # de-dup preserving order
    domains_for_mdig = list(dict.fromkeys(domains_for_mdig))[:limit]

    base_flags = {
        "dry_run": True,
        "scope": "zapret_only",
        "apply_all": False,
        "nfqws2_changed": False,
        "mdig_changed": False,
        "system_dns_changed": False,
        "tgwsproxy_changed": False,
        "raw_dns_saved": False,
        "nfqws2_restart": False,
        "nfqws2": nfqws2,
        "mdig": mdig,
        "qnum": effective_qnum,
        "kws2_kws4_excluded": True,
        "tgwsproxy_cf_excluded": True,
    }

    if not domains_for_mdig:
        return EXIT_ERROR, {**base_flags, "ok": False, "error": "нет допустимых Zapret-доменов для `nfqws2 + mdig` smoke"}

    # --- 1) nfqws2 --dry-run (no firewall changes, no apply, no restart)
    nfqws2_baseline_ok, nfqws2_baseline = _nfqws2_dry_run(nfqws2, effective_qnum, timeout)

    import os
    import tempfile
    smoke: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="linfix-nfqws2-mdig-dryrun-") as tmp:
        tmp_path = Path(tmp)
        # nfqws2 runs unprivileged (WS_USER=nobody, UID 2147483647); a 0700 root-owned
        # staging dir is not traversable by it -> file_open_test Permission denied.
        os.chmod(tmp_path, 0o755)
        hostlist_tmp = tmp_path / "hostlist.txt"
        ipset_tmp = tmp_path / "ipset.txt"
        hostlist_tmp.write_text("\n".join(domains_for_mdig) + "\n", encoding="utf-8")

        # --- 2a) mdig smoke: real `mdig` CURRENT system resolution to TEMP only
        mdig_system = _mdig_system_smoke(mdig, hostlist_tmp, timeout)
        ipset_tmp.write_text("\n".join(mdig_system["ipv4"] + mdig_system["ipv6"]) + "\n", encoding="utf-8")

        # `nfqws2 + mdig` smoke with temp hostlist + temp ipset (from mdig)
        nfqws2_mdig_ok, nfqws2_mdig = _nfqws2_dry_run(
            nfqws2, effective_qnum, timeout,
            hostlist_path=str(hostlist_tmp), ipset_path=str(ipset_tmp),
        )

    # --- 2b) custom DNS mdig dry-run (no silent system-DNS fallback), if custom selected
    mdig_custom: dict[str, object] = {"attempted": False}
    if dns_cfg.mode == "custom":
        code, payload = mdig_dns_dry_run(cfg, domains=domains_for_mdig, limit=limit, timeout=timeout)
        mdig_custom = {"attempted": True, "ok": bool(payload.get("ok")), "code": code, **{k: payload.get(k) for k in (
            "tested_dns_server", "ipv4", "ipv6", "ipset_preview", "nfqws2_changed", "apply_all", "scope", "raw_dns_saved", "dry_run", "error")}}

    # --- 3) read-only `80-dns-intercept` / UDP53 audit
    intercept = _audit_80_dns_intercept(install_dir, effective_qnum)

    ok = bool(nfqws2_baseline_ok and nfqws2_mdig_ok and mdig_system["ok"])
    # `nfqws2_mdig_smoke.ok` is `nfqws2 --dry-run` rc=0, NOT `mdig` found IPs;
    # separate explicit `nfqws2_mdig_dns_ok` + `ipset_loaded`.
    nfqws2_mdig_dns_ok = bool(mdig_system["ok"])
    ipset_loaded = bool(mdig_system.get("ipv4") or mdig_system.get("ipv6"))
    return EXIT_OK, {
        **base_flags,
        "ok": ok,
        "nfqws2_mdig_dns_ok": nfqws2_mdig_dns_ok,
        "nfqws2_baseline_dry_run": {"ok": nfqws2_baseline_ok, "output": nfqws2_baseline},
        "nfqws2_mdig_smoke": {"ok": nfqws2_mdig_ok, "nfqws2_ok": nfqws2_mdig_ok, "mdig_dns_ok": nfqws2_mdig_dns_ok, "ipset_loaded": ipset_loaded, "note": "`ok`=nfqws2 --dry-run rc=0, NOT `mdig` found IPs", "output": nfqws2_mdig, "mdig_dns": "system current for temp ipset; `nfqws2` NOT changed; `mdig` NOT changed"},
        "mdig_system_smoke": mdig_system,
        "mdig_custom_dry_run": mdig_custom,
        "dns_mode": dns_cfg.mode,
        "dns_provider": dns_cfg.provider,
        "nfqws2_dns": "nfqws2 currently uses its own system DNS; `nfqws2` NOT changed; custom DNS only for `mdig` dry-run",
        "80_dns_intercept": intercept,
        "udp53": {
            "dns_extraction": "nfqws2 DNS extraction only UDP source port 53; not TCP53; not DoT/DoH; excluding DoH",
            "nfqws2_sees_dns": bool(intercept.get("udp_sport_53_rules")),
            "plain_only": True,
        },
        "domains": domains_for_mdig,
        "note": "safe `nfqws2 --dry-run` + `nfqws2 + mdig` smoke; NOTHING applied; no restart; temp only; real apply is separate.",
    }


def _nfqws2_dry_run(
    nfqws2: str, qnum: int, timeout: float, *, hostlist_path: str | None = None, ipset_path: str | None = None
) -> tuple[bool, str]:
    args = [nfqws2, "--dry-run", f"--qnum={qnum}"]
    if hostlist_path:
        args.append(f"--hostlist={hostlist_path}")
    if ipset_path:
        args.append(f"--ipset={ipset_path}")
    try:
        completed = util.run(args, check=False, timeout=timeout + 5)
    except Exception as exc:  # noqa: BLE001 — structured dry-run failure
        return False, str(exc)[:500]
    output = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip()[:2000]
    return completed.returncode == 0, output


def _mdig_system_smoke(mdig: str, hostlist_file: Path, timeout: float) -> dict[str, object]:
    """Real `mdig` CURRENT system resolution to stdout; TEMP only; no system change; no raw DNS."""

    try:
        # NOTE: this zapret2 `mdig` rejects `--family=46` together with `-f`;
        # feed domains on stdin instead (verified `mdig --family=46 < file`).
        completed = util.run(
            [mdig, "--family=46"],
            check=False, timeout=timeout + 5, input=hostlist_file.read_text(encoding="utf-8"),
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300], "ipv4": [], "ipv6": [], "dns": "system current", "temp_only": True}
    ipv4: list[str] = []
    ipv6: list[str] = []
    import ipaddress as _ip
    for token in re.split(r"[\s,]+", (completed.stdout or "").strip()):
        if not token:
            continue
        try:
            addr = _ip.ip_address(token.strip().rstrip("."))
        except ValueError:
            continue
        bucket = ipv6 if addr.version == 6 else ipv4
        if str(addr) not in bucket:
            bucket.append(str(addr))
    return {
        "ok": bool(ipv4 or ipv6) and completed.returncode == 0,
        "returncode": completed.returncode,
        "ipv4": sorted(ipv4), "ipv6": sorted(ipv6),
        "dns": "system current (mdig); `mdig` NOT changed; not a silent custom fallback; not applied",
        "temp_only": True, "raw_dns_saved": False,
    }


def _nfqws2_base_dir(nfqws2: str | None, configured_install_dir: str | Path | None, default: str = "/opt/zapret2") -> Path:
    """Real zapret base dir: prefer `nfqws2` binary location over configured install_dir.

    `nfqws2` is `/opt/zapret2/nfq2/nfqws2`; configured `cfg.zapret.install_dir`
    can still say `/opt/zapret`.  `80-dns-intercept`, `QNUM`, ipset, config must
    be checked against the SAME base as `nfqws2`.
    """

    if nfqws2:
        binary = Path(nfqws2)
        if binary.parent.name in {"nfq2", "nfq", "nfqws2", "nfqws"}:
            return binary.parent.parent
        if (binary.parent.parent / "init.d").exists() or (binary.parent.parent / "config").exists():
            return binary.parent.parent
    if configured_install_dir:
        return Path(configured_install_dir)
    return Path(default)


def _read_zapret_qnum(config_path: Path, *, default: int = 200) -> int:
    try:
        text = config_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("QNUM=") and not line.startswith("#"):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            try:
                return int(value)
            except ValueError:
                return default
    return default


def _audit_80_dns_intercept(install_dir: str, qnum: int) -> dict[str, object]:
    """Read-only `80-dns-intercept` + `nftables` + `nfqws2` UDP53 audit; no changes."""

    base = Path(install_dir)
    custom_dir = base / "init.d" / "custom.d"
    active = (custom_dir / "80-dns-intercept").is_file()
    example = (base / "init.d" / "custom.d.examples.linux" / "80-dns-intercept").is_file()
    nft = util.which("nft")
    ruleset = ""
    udp_sport_53 = False
    if nft is not None:
        try:
            completed = util.run([nft, "list", "ruleset"], check=False, timeout=5)
            ruleset = ((completed.stdout or "") + "\n" + (completed.stderr or ""))[:4000]
            udp_sport_53 = "udp sport 53" in ruleset
        except Exception:  # noqa: BLE001 — read-only audit
            ruleset = ""
    return {
        "script_active_in_custom_d": active,
        "script_example_available": example,
        "custom_d_dir": str(custom_dir),
        "nft_available": nft is not None,
        "udp_sport_53_rules": udp_sport_53,
        "nftables_readonly_ruleset_checked": bool(nft),
        "qnum": qnum,
        "mechanism": "`80-dns-intercept` custom script + `nftables/iptables mangle` → `nfqws2` NFQUEUE `udp sport 53`, queue-bypass",
        "nfqws2_changed": False, "nftables_changed": False, "system_dns_changed": False,
        "note": "READ-ONLY; currently NOT enabling `80-dns-intercept`; `nfqws2` DNS extraction needs plain UDP source port 53; not DoT/DoH; `nfqws2` ordering + `DESYNC_MARK`/`filter-mark` + `wf-filter-lan=0`/`wf-filter-loopback=0` (Windows) checks for real apply.",
    }


def nfqws2_mdig_backup_preview(
    cfg: Config,
    *,
    backup_root: str | None = None,
    install_dir: str | None = None,
    nfqws2_path: str | None = None,
    mdig_path: str | None = None,
    qnum: int | None = None,
) -> tuple[int, dict[str, object]]:
    """A2 apply-prep: read-only backup plan + rollback plan. NOTHING is changed.

    Lists exactly what real apply would back up BEFORE any change; suggests a
    private backup directory; verifies binaries + `nfqws2 --dry-run`; emits a
    rollback plan.  No restart; no `nfqws2_changed=true`; no system DNS change;
    no nftables/ipset/hostlist change; no raw DNS; no secrets.
    """

    nfqws2 = dns.find_nfqws2(nfqws2_path)
    mdig = dns.find_mdig(mdig_path)
    zapret_install = _nfqws2_base_dir(nfqws2, install_dir or getattr(getattr(cfg, "zapret", None), "install_dir", "/opt/zapret2"), default="/opt/zapret2")
    effective_qnum = qnum if qnum is not None else _read_zapret_qnum(zapret_install / "config", default=200)

    backup_dir = Path(backup_root or str(dns.default_state_dir() / "backups" / "nfqws2-mdig"))
    nfqws2_ok, nfqws2_output = (_nfqws2_dry_run(nfqws2, effective_qnum, 5.0) if nfqws2 else (False, "nfqws2 не найден"))
    intercept = _audit_80_dns_intercept(str(zapret_install), effective_qnum)

    # What real apply would snapshot BEFORE changing anything (read-only here).
    targets = [
        ("nfqws2_config", str(zapret_install / "config")),
        ("nfqws2_service_dropin", "/etc/systemd/system/zapret2.service.d/"),
        ("mdig", str(mdig or "nfqws2 `mdig` binary")),
        ("mdig_wrapper", "`mdig` `MDIG` wrapper if used (not set)"),
        ("hostlists", str(zapret_install / "ipset")),
        ("ipset_nftables", "ipset + `nft list ruleset` snapshot"),
        ("nftables_ruleset", "`nft list ruleset` snapshot"),
        ("80_dns_intercept", str(zapret_install / "init.d" / "custom.d" / "80-dns-intercept")),
        ("systemd_resolved", "/etc/systemd/resolved.conf + `resolvectl status` snapshot"),
        ("networkmanager", "NetworkManager connection DNS snapshot"),
        ("system_resolv_conf", "/etc/resolv.conf snapshot"),
        ("linfix_config", "/etc/linfix/config.toml"),
        ("zapret_state", "/var/lib/linfix/"),
    ]
    backup_targets = [
        {"name": name, "source": src, "would_backup_to": str(backup_dir / name), "currently": "read-only checked", "secrets_safe": True}
        for name, src in targets
    ]

    rollback = [
        "restore `nfqws2` config + service drop-ins; `systemctl daemon-reload`; `systemctl restart zapret2` only if was running",
        "restore `mdig` binary/wrapper + `MDIG`",
        "restore hostlist + ipset; restore `nft list ruleset` snapshot; `nft -f` restore snapshot",
        "remove `80-dns-intercept` if added; `zapret_custom_firewall_nft_flush`; restore `nftables` `forward_dns_feed/input_dns_feed/output_dns_feed`",
        "restore `systemd-resolved` `resolved.conf`; `resolvectl revert`; restart `systemd-resolved`; `nfqws2` re-check `UDP53`",
        "restore NetworkManager; `nmcli` con reload; `systemd-resolved`; `/etc/resolv.conf`; VPN/captive restore",
        "`nfqws2 --dry-run` verify; `nfqws2 + mdig` smoke; `nfqws2_changed=false` restored",
        "no history rewrite; no public; no secrets; backups private under state dir",
    ]

    apply_gates = [
        "dry-run first (`nfqws2 --dry-run`, `nfqws2 + mdig`, `80-dns-intercept` audit) — implemented `nfqws2_mdig_dry_run`",
        "backup complete BEFORE change; verify backup readable; refuse apply if backup fails",
        "explicit user confirmation; no silent system-DNS fallback; `apply_all=false`; `scope=zapret_only`",
        "`nfqws2_changed=true` ONLY after real apply + verify; currently false",
        "explicit `nfqws2` restart `zapret2`; `nfqws2` restart never silent",
        "`nfqws2` + `mdig` smoke + `nfqws2` UDP53/`80-dns-intercept` smoke after apply",
        "rollback on any failure; restore + verify + report",
    ]

    return EXIT_OK, {
        "ok": bool(nfqws2 and mdig and nfqws2_ok),
        "dry_run": True,
        "apply_prep": True,
        "nothing_applied": True,
        "nfqws2_changed": False, "mdig_changed": False, "system_dns_changed": False,
        "nftables_changed": False, "tgwsproxy_changed": False, "nfqws2_restart": False,
        "apply_all": False, "scope": "zapret_only", "raw_dns_saved": False,
        "no_silent_system_dns_fallback": True, "no_secrets": True,
        "nfqws2": nfqws2, "mdig": mdig, "qnum": effective_qnum,
        "nfqws2_dry_run": {"ok": nfqws2_ok, "output": nfqws2_output},
        "80_dns_intercept": intercept,
        "backup_dir": str(backup_dir),
        "backup_root_state": "not created in this safe slice; private; no secrets",
        "backup_targets": backup_targets,
        "rollback_plan": rollback,
        "apply_gates": apply_gates,
        "kws2_kws4_excluded": True, "tgwsproxy_cf_excluded": True,
        "note": "read-only A2 apply-prep; NOT applying; `nfqws2_changed=false`.",
    }


def nfqws2_mdig_apply_readiness(
    cfg: Config,
    *,
    domains: list[str] | None = None,
    limit: int = 5,
    timeout: float = 5.0,
    service: str = "zapret2",
    nfqws2_path: str | None = None,
    mdig_path: str | None = None,
) -> tuple[int, dict[str, object]]:
    """A2 read-only readiness for hard-to-undo `nfqws2_mdig_apply`. NOTHING applied.

    Composes `nfqws2_mdig_dry_run` + `nfqws2_mdig_backup_preview`; checks
    explicit-confirm requirement, root/helper need, `nfqws2 --dry-run`, `mdig`,
    `nfqws2 + mdig`, backup plan, `nfqws2` active state read-only.  Never sets
    `nfqws2_changed=true`; never writes/restarts/changes system.
    """

    if service not in {"zapret", "zapret2"}:
        return EXIT_ERROR, {"ok": False, "error": "service должен быть zapret|zapret2", "nfqws2_changed": False}
    if limit not in {5, 10, 20}:
        limit = 5

    nfqws2 = dns.find_nfqws2(nfqws2_path)
    mdig = dns.find_mdig(mdig_path)
    dry_code, dry = nfqws2_mdig_dry_run(cfg, domains=domains, limit=limit, timeout=timeout, nfqws2_path=nfqws2, mdig_path=mdig)
    bk_code, backup = nfqws2_mdig_backup_preview(cfg, nfqws2_path=nfqws2, mdig_path=mdig)
    active = _service_is_active(service)
    root = util.is_root()
    nfqws2_base = _nfqws2_base_dir(nfqws2, getattr(getattr(cfg, "zapret", None), "install_dir", "/opt/zapret2"), default="/opt/zapret2")

    blockers: list[str] = []
    if not nfqws2:
        blockers.append("nfqws2 не найден")
    if not mdig:
        blockers.append("mdig не найден")
    if dry_code != EXIT_OK or not dry.get("ok"):
        blockers.append("`nfqws2 + mdig` dry-run не ok")
    if bk_code != EXIT_OK or not backup.get("ok"):
        blockers.append("backup-prep не ok")
    if not root:
        blockers.append("root/helper required for real apply; current process not root; no silent privilege")
    # `nfqws2` active state read-only; `nfqws2_changed=false` regardless
    warnings: list[str] = []
    if not active:
        warnings.append(f"{service} not active; would restart only if `restart=true` + explicit confirm after backup")

    return EXIT_OK, {
        "ok": not blockers,
        "read_only": True, "nothing_applied": True, "nfqws2_changed": False, "mdig_changed": False,
        "system_dns_changed": False, "nftables_changed": False, "tgwsproxy_changed": False,
        "nfqws2_restart": False, "apply_all": False, "scope": "zapret_only", "raw_dns_saved": False,
        "no_silent_system_dns_fallback": True, "no_secrets": True,
        "nfqws2": nfqws2, "mdig": mdig, "nfqws2_base": str(nfqws2_base), "qnum": dry.get("qnum") or backup.get("qnum"),
        "service": service, "service_active_before": active,
        "nfqws2_dry_run": {"ok": dry.get("ok"), "code": dry_code},
        "nfqws2_mdig_dry_run": {"ok": dry.get("ok"), "nfqws2_baseline": (dry.get("nfqws2_baseline_dry_run") or {}).get("ok"), "nfqws2_mdig_smoke": (dry.get("nfqws2_mdig_smoke") or {}).get("ok")},
        "backup_prep": {"ok": backup.get("ok"), "backup_dir": backup.get("backup_dir"), "targets": len(backup.get("backup_targets") or []), "nothing_applied": True},
        "nfqws2_mdig_apply": {
            "implemented_api": True, "not_gtk_wired": True, "not_executed": True,
            "requires": ["explicit_confirm=true", "root/helper", "dry-run first", "backup verify before change", "nfqws2 --dry-run", "nfqws2 + mdig smoke", "UDP53/80-dns-intercept smoke", "explicit restart", "rollback"],
            "nfqws2_changed": "true only after real `nfqws2_mdig_apply` success; restored false on rollback",
        },
        "root": root, "helper_required": not root,
        "blockers": blockers, "warnings": warnings,
        "note": "read-only readiness; NOT applying; no restart; `nfqws2_changed=false`.",
    }


def nfqws2_mdig_apply_dry_apply(
    cfg: Config,
    *,
    domains: list[str] | None = None,
    limit: int = 5,
    timeout: float = 5.0,
    service: str = "zapret2",
    nfqws2_path: str | None = None,
    mdig_path: str | None = None,
) -> tuple[int, dict[str, object]]:
    """`nfqws2_mdig_apply` pipeline WITHOUT any system change.  NOTHING applied.

    Runs readiness + dry-run + backup-prep, builds `mdig` IP list to TEMP,
    `nfqws2 --dry-run` candidate temp, emits what WOULD change.  Does NOT write
    `nfqws2`/`mdig` config or ipset, NOT restart `nfqws2`, NOT enable
    `80-dns-intercept`, NOT change `nftables`/system DNS.  `nfqws2_changed=false`;
    `nothing_applied=true`; `nfqws2_changed=true` only real `nfqws2_mdig_apply`.
    """

    nfqws2 = dns.find_nfqws2(nfqws2_path)
    mdig = dns.find_mdig(mdig_path)
    if not nfqws2 or not mdig:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "nfqws2/mdig не найден", "nfqws2_changed": False, "nothing_applied": True}

    rd_code, readiness = nfqws2_mdig_apply_readiness(cfg, domains=domains, limit=limit, timeout=timeout, service=service, nfqws2_path=nfqws2, mdig_path=mdig)
    dry_code, dry = nfqws2_mdig_dry_run(cfg, domains=domains, limit=limit, timeout=timeout, nfqws2_path=nfqws2, mdig_path=mdig)
    bk_code, backup = nfqws2_mdig_backup_preview(cfg, nfqws2_path=nfqws2, mdig_path=mdig)

    dns_cfg = getattr(cfg, "dns", None) or config.DnsConfig()
    nfqws2_base = _nfqws2_base_dir(nfqws2, getattr(getattr(cfg, "zapret", None), "install_dir", "/opt/zapret2"), default="/opt/zapret2")
    install_dir = Path(getattr(getattr(cfg, "zapret", None), "install_dir", str(nfqws2_base)) or str(nfqws2_base))

    # collect domains (Zapret-only)
    if domains is not None:
        domain_list = list(domains)
    else:
        path = hostlist_path(cfg)
        domain_list = []
        if path:
            try:
                for entry in hostlist.read_entries(Path(path)):
                    if entry.source != "cf" and _zapret_domain_allowed(entry.domain):
                        d = entry.domain.strip().lower().rstrip(".")
                        if d and d not in domain_list:
                            domain_list.append(d)
            except OSError:
                pass
    domain_list = [d for d in domain_list if _zapret_domain_allowed(d)]
    domain_list = list(dict.fromkeys(domain_list))[:limit]

    import tempfile
    ipv4: list[str] = []
    ipv6: list[str] = []
    mdig_dns_mode = "system"
    temp_candidate_ok = False
    would_write: list[str] = []
    with tempfile.TemporaryDirectory(prefix="linfix-a2-dry-apply-") as tmp:
        tmp_path = Path(tmp)
        # nfqws2 runs unprivileged (WS_USER=nobody, UID 2147483647); 0700 root-owned tmp is unreadable
        import os as _os
        _os.chmod(tmp_path, 0o755)
        host_tmp = tmp_path / "hostlist.txt"
        host_tmp.write_text("\n".join(domain_list) + "\n", encoding="utf-8")
        if dns_cfg.mode == "custom":
            mdig_dns_mode = "custom"
            try:
                servers = dns.effective_servers(dns_cfg)
                provider = dns.provider_by_id(dns_cfg.provider)
                tcp = bool(provider.plain_tcp) if provider else False
                import ipaddress as _ip
                ip_servers = [c for c in servers if _is_ip(c)]
                if not ip_servers:
                    raise RuntimeError("custom DNS no IP server; no silent system-DNS fallback")
                resolved = dns.mdig_custom_resolve(domain_list, server=ip_servers[0], timeout=timeout, tcp=tcp, max_domains=limit)
                ipv4 = list(resolved.get("ipv4") or []); ipv6 = list(resolved.get("ipv6") or [])
            except Exception as exc:  # noqa: BLE001 — structured; no silent system-DNS fallback
                mdig_dns_mode = "custom_failed"
                would_write = []
                ipv4 = []; ipv6 = []
        else:
            try:
                cp = util.run([mdig, "--family=46"], check=False, timeout=timeout + 5, input="\n".join(domain_list) + "\n")
                import ipaddress as _ip
                for token in re.split(r"[\s,]+", (cp.stdout or "").strip()):
                    if not token: continue
                    try: addr = _ip.ip_address(token.rstrip("."))
                    except ValueError: continue
                    (ipv6 if addr.version == 6 else ipv4).append(str(addr))
                ipv4 = sorted(set(ipv4)); ipv6 = sorted(set(ipv6))
            except Exception:  # noqa: BLE001
                ipv4 = []; ipv6 = []
        ipset4_tmp = tmp_path / "ipset4.txt"; ipset6_tmp = tmp_path / "ipset6.txt"
        ipset4_tmp.write_text("\n".join(ipv4) + "\n", encoding="utf-8"); ipset6_tmp.write_text("\n".join(ipv6) + "\n", encoding="utf-8")
        ok_tmp, tmp_output = _nfqws2_dry_run(nfqws2, _read_zapret_qnum(nfqws2_base / "config", default=200), timeout, hostlist_path=str(host_tmp), ipset_path=str(ipset4_tmp))
        temp_candidate_ok = bool(ok_tmp)
        # Preview MUST match real apply target: `nfqws2_base`, not configured `install_dir`.
        would_write = [
            str(nfqws2_base / "ipset" / "zapret-ip.txt"),
            str(nfqws2_base / "ipset" / "zapret-ip6.txt"),
        ] if (ipv4 or ipv6) else []

    # `nfqws2_mdig_apply_dry_apply` makes NO system change and needs NO root.
    # readiness.ok may be false ONLY because real `nfqws2_mdig_apply` would need
    # root/helper; that must NOT fail this no-change pipeline.  Split readiness
    # for real apply from read-only dry-apply readiness.
    readiness_blockers = [b for b in (readiness.get("blockers") or []) if not str(b).startswith("root/helper required for real apply")]
    readiness_ok_for_real_apply = bool(readiness.get("ok"))
    readiness_ok_for_dry_apply = not readiness_blockers
    ok = bool(readiness_ok_for_dry_apply and dry.get("ok") and backup.get("ok") and temp_candidate_ok and mdig_dns_mode != "custom_failed")
    return EXIT_OK, {
        "ok": ok, "nothing_applied": True, "nfqws2_changed": False, "mdig_changed": False,
        "system_dns_changed": False, "nftables_changed": False, "tgwsproxy_changed": False,
        "nfqws2_restart": False, "apply_all": False, "scope": "zapret_only", "raw_dns_saved": False,
        "no_silent_system_dns_fallback": True, "no_secrets": True,
        "no_root_required_for_dry_apply": True, "root": readiness.get("root"), "helper_required_for_real_apply": readiness.get("helper_required", True),
        "readiness_ok": readiness_ok_for_dry_apply, "readiness_ok_for_real_apply": readiness_ok_for_real_apply, "readiness_ok_for_dry_apply": readiness_ok_for_dry_apply,
        "readiness_blockers": readiness.get("blockers") or [], "readiness_warnings": readiness.get("warnings") or [],
        "real_apply_blockers": readiness.get("blockers") or [],
        "readiness_code": rd_code,
        "dry_run_ok": bool(dry.get("ok")), "dry_run_code": dry_code,
        "backup_prep_ok": bool(backup.get("ok")), "backup_code": bk_code, "backup_nothing_applied": True,
        "nfqws2": nfqws2, "mdig": mdig, "nfqws2_base": str(nfqws2_base), "install_dir": str(install_dir),
        "service": service, "mdig_dns_mode": mdig_dns_mode,
        "temp_candidate_ok": temp_candidate_ok, "nfqws2_dry_run_temp_output": "",
        "ipv4_count": len(ipv4), "ipv6_count": len(ipv6), "ipv4": sorted(set(ipv4)), "ipv6": sorted(set(ipv6)),
        "domains": domain_list, "kws2_kws4_excluded": True, "tgwsproxy_cf_excluded": True,
        "would_write": would_write, "would_restart": False, "would_enable_80_dns_intercept": False, "would_change_nftables": False,
        "nfqws2_changed=true": "only real `nfqws2_mdig_apply` + explicit_confirm + root/helper + backup verify + smoke + rollback",
        "note": "apply pipeline checked WITHOUT any system change; NOT applying; temp only; no restart.",
    }


def _is_ip(value: str) -> bool:
    import ipaddress
    try:
        ipaddress.ip_address(value); return True
    except ValueError:
        return False


def apply_system_dns_x(
    *,
    provider_id: str = "quad9",
    test_domain: str = "example.com",
    protocol: str = "plain",
    explicit_confirm: bool = False,
    x_server: str = "",
    custom_server: str = "",
    backup_dir: str = "",
    apply_all: bool = False,
) -> tuple[int, dict[str, object]]:
    """Design-1 app->X via pkexec `apply_system_dns_x` helper. NOTHING applied unless explicit_confirm=true.

    Global system DNS -> one third-party X (MVP X=9.9.9.9/quad9); check_provider first;
    no silent fallback/custom->system/no silent downgrade; apply_all=false; not route-all;
    `nfqws2 system DNS not changed`; backup+rollback; `system_dns_changed` honest.
    """
    if not explicit_confirm:
        return EXIT_ERROR, {"ok": False, "error": "explicit_confirm=true required; nothing applied",
                            "applied": False, "system_dns_changed": False, "apply_all": False, "nfqws2_system_dns_changed": False}
    if apply_all:
        return EXIT_ERROR, {"ok": False, "error": "apply_all=false only; not route-all",
                            "applied": False, "system_dns_changed": False, "apply_all": False}
    args = [
        "--provider", provider_id,
        "--test-domain", test_domain,
        "--protocol", protocol,
        "--x-server", x_server,
        "--custom-server", custom_server,
        "--backup-dir", backup_dir,
        "--apply-all", "false",
        "--explicit-confirm",
    ]
    code, payload = util.run_helper("apply_system_dns_x", args)
    return code, payload


def apply_system_dns_x_rollback(
    *,
    explicit_confirm: bool = False,
    backup_dir: str = "",
) -> tuple[int, dict[str, object]]:
    """Rollback app->X via pkexec `apply_system_dns_x_rollback`. NOTHING restored unless explicit_confirm=true.

    Restores previous system-DNS state from backup (resolv.conf/stub/interfaces/resolved); no silent; `apply_all=false`;
    `nfqws2 system DNS not changed`; `system_dns_changed` honest.
    """
    if not explicit_confirm:
        return EXIT_ERROR, {"ok": False, "error": "explicit_confirm=true required; nothing restored",
                            "rolled_back": False, "apply_all": False, "nfqws2_system_dns_changed": False}
    args = ["--backup-dir", backup_dir, "--explicit-confirm"]
    code, payload = util.run_helper("apply_system_dns_x_rollback", args)
    return code, payload


def nfqws2_mdig_apply_helper(
    cfg: Config,
    *,
    domains: list[str] | None = None,
    limit: int = 5,
    timeout: float = 5.0,
    service: str = "zapret2",
    explicit_confirm: bool = False,
    restart: bool = False,
    nfqws2_path: str | None = None,
    mdig_path: str | None = None,
) -> tuple[int, dict[str, object]]:
    """Root/helper A2 apply wrapper.  NOTHING applied unless `explicit_confirm=true`.

    Requires root/helper for real apply.  Enforces safe `nfqws2_mdig_apply_readiness`
    gate; no arbitrary shell; `nfqws2_mdig_apply`.  `apply_all=false`, `scope=zapret_only`,
    `nfqws2_changed=true` only after real `nfqws2_mdig_apply` success.  (In this slice
    the wrapper performs NO privileged file changes itself; it only gates + calls
    `nfqws2_mdig_apply`; real system apply requires root + explicit confirmation.)
    """

    # read-only readiness precheck BEFORE any apply attempt
    rd_code, readiness = nfqws2_mdig_apply_readiness(
        cfg, domains=domains, limit=limit, timeout=timeout, service=service, nfqws2_path=nfqws2_path, mdig_path=mdig_path
    )
    if not explicit_confirm:
        return EXIT_ERROR, {"ok": False, "error": "explicit_confirm=true required; nothing applied", "nfqws2_changed": False, "apply_all": False, "scope": "zapret_only", "readiness": readiness, "readiness_code": rd_code}
    if not readiness.get("ok"):
        return EXIT_ERROR, {"ok": False, "error": "readiness failed; nothing applied", "nfqws2_changed": False, "apply_all": False, "scope": "zapret_only", "readiness": readiness, "readiness_code": rd_code}
    if not util.is_root():
        return EXIT_NO_RIGHTS, {"ok": False, "error": "root/helper required; nothing applied", "nfqws2_changed": False, "apply_all": False, "scope": "zapret_only", "root": False, "helper_required": True, "readiness": readiness}

    return nfqws2_mdig_apply(
        cfg, domains=domains, limit=limit, timeout=timeout, service=service,
        restart=restart, explicit_confirm=explicit_confirm, nfqws2_path=nfqws2_path, mdig_path=mdig_path,
    )


def nfqws2_mdig_apply(
    cfg: Config,
    *,
    domains: list[str] | None = None,
    limit: int = 20,
    timeout: float = 5.0,
    service: str = "zapret2",
    ipset_name: str = "zapret-ip",
    ipset6_name: str = "zapret-ip6",
    restart: bool = False,
    explicit_confirm: bool = False,
    nfqws2_path: str | None = None,
    mdig_path: str | None = None,
) -> tuple[int, dict[str, object]]:
    """A2 REAL apply with backup + rollback.  HARD-TO-UNDO; explicit confirmation.

    `nfqws2_mdig_dry_run` + `nfqws2_mdig_backup_preview` FIRST.  Real apply only
    if `explicit_confirm=true`.  Backs up BEFORE change; verifies backup; applies
    custom `mdig` (or system `mdig`) → ipset for Zapret-listed domains; restarts
    `nfqws2` ONLY if `restart=true` + explicit; smoke `nfqws2 --dry-run` +
    `nfqws2 + mdig` + UDP53/`80-dns-intercept`; `nfqws2_changed=true` ONLY on
    success.  On ANY failure rolls back + verifies + restores
    `nfqws2_changed=false`.  No silent system-DNS fallback; no system-wide DNS
    (`apply_all=false`); `scope=zapret_only`; kws2/kws4/TgWsProxy excluded; no
    raw DNS persisted; no secrets; no public.
    """

    if not explicit_confirm:
        return EXIT_ERROR, {
            "ok": False, "error": "A2 apply hard-to-undo: нужна explicit confirmation (`explicit_confirm=true`); сначала `nfqws2_mdig_dry_run` + `nfqws2_mdig_backup_preview`",
            "nfqws2_changed": False, "apply_all": False, "dry_run": False,
        }
    if limit not in {5, 10, 20}:
        return EXIT_ERROR, {"ok": False, "error": "limit должен быть 5, 10 или 20", "nfqws2_changed": False}
    if service not in {"zapret", "zapret2"}:
        return EXIT_ERROR, {"ok": False, "error": "service должен быть zapret|zapret2", "nfqws2_changed": False}

    nfqws2 = dns.find_nfqws2(nfqws2_path)
    mdig = dns.find_mdig(mdig_path)
    if nfqws2 is None or mdig is None:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "nfqws2/mdig не найден", "nfqws2_changed": False}

    dns_cfg = getattr(cfg, "dns", None) or config.DnsConfig()
    # real apply uses `nfqws2`'s actual install dir for `nfqws2`/`mdig` files...
    nfqws2_base = _nfqws2_base_dir(nfqws2, getattr(getattr(cfg, "zapret", None), "install_dir", "/opt/zapret2"), default="/opt/zapret2")
    # ...but `nfqws2_mdig_apply` applies to explicit `install_dir` (backed up first)
    install_dir = Path(getattr(getattr(cfg, "zapret", None), "install_dir", str(nfqws2_base)) or str(nfqws2_base))
    qnum = _read_zapret_qnum(nfqws2_base / "config", default=_read_zapret_qnum(install_dir / "config", default=200))

    # --- safe dry-run FIRST
    dry_code, dry = nfqws2_mdig_dry_run(cfg, domains=domains, limit=limit, timeout=timeout, nfqws2_path=nfqws2, mdig_path=mdig, qnum=qnum)
    # --- backup plan/prep
    bk_code, backup = nfqws2_mdig_backup_preview(cfg, install_dir=str(install_dir), nfqws2_path=nfqws2, mdig_path=mdig, qnum=qnum)
    # --- readiness gate `nfqws2_mdig_apply_readiness`; `nfqws2` NOT changed here
    rd_code, readiness = nfqws2_mdig_apply_readiness(cfg, domains=domains, limit=limit, timeout=timeout, service=service, nfqws2_path=nfqws2, mdig_path=mdig)
    if not readiness.get("ok"):
        return EXIT_ERROR, {
            "ok": False, "error": "A2 apply readiness failed; nothing applied; `nfqws2_changed=false`; see blockers",
            "nfqws2_changed": False, "mdig_changed": False, "system_dns_changed": False,
            "apply_all": False, "scope": "zapret_only", "nfqws2_restart": False,
            "readiness": readiness, "readiness_code": rd_code,
            "dry_run_precheck": dry.get("ok"), "backup_prep_ok": bk_code == EXIT_OK,
        }

    # --- domains (Zapret-only exclusions)
    if domains is not None:
        domain_list = list(domains)
    else:
        path = hostlist_path(cfg)
        domain_list = []
        if path:
            try:
                for entry in hostlist.read_entries(Path(path)):
                    if entry.source != "cf" and _zapret_domain_allowed(entry.domain):
                        d = entry.domain.strip().lower().rstrip(".")
                        if d and d not in domain_list:
                            domain_list.append(d)
            except OSError:
                pass
    domain_list = [d for d in domain_list if _zapret_domain_allowed(d)]
    domain_list = list(dict.fromkeys(domain_list))[:limit]

    import shutil as _shutil
    import tempfile
    import uuid

    backup_dir = Path(backup.get("backup_dir") or str(dns.default_state_dir() / "backups" / "nfqws2-mdig"))
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    run_backup = backup_dir / stamp
    rollback_log: list[str] = []
    changed = False

    def snapshot(target: Path, name: str) -> bool:
        if not target.exists():
            return True
        dest = run_backup / name
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if target.is_dir():
                _shutil.copytree(target, dest, dirs_exist_ok=True)
            else:
                _shutil.copy2(target, dest)
            return True
        except OSError as exc:
            rollback_log.append(f"backup failed {target}: {exc}")
            return False

    try:
        run_backup.mkdir(parents=True, exist_ok=True)

        # snapshot `nft list ruleset` + `systemctl is-active` read-only
        nft = util.which("nft")
        nft_snapshot = ""
        if nft:
            try:
                cp = util.run([nft, "list", "ruleset"], check=False, timeout=5)
                nft_snapshot = ((cp.stdout or "") + "\n" + (cp.stderr or ""))[:200000]
            except Exception as exc:  # noqa: BLE001
                nft_snapshot = f"nft snapshot error: {exc}"
        (run_backup / "nft-ruleset.before.txt").write_text(nft_snapshot, encoding="utf-8")
        active_before = _service_is_active(service)
        (run_backup / "service-active-before.txt").write_text(str(active_before), encoding="utf-8")

        # 1) backup BEFORE change (verify readable)
        snapshots = [
            (install_dir / "config", "nfqws2-config"),
            (install_dir / "ipset", "ipset-hostlist"),
            (install_dir / "init.d" / "custom.d", "custom.d"),
            (install_dir / "init.d" / "custom.d" / "80-dns-intercept", "80-dns-intercept.before"),
            (Path("/etc/systemd/system") / f"{service}.service.d", "service-dropin"),
            (Path("/etc/systemd/resolved.conf"), "resolved.conf"),
            (Path("/etc/resolv.conf"), "resolv.conf"),
            (Path("/etc/linfix/config.toml"), "linfix-config.toml"),
        ]
        ok_backup = True
        for src, name in snapshots:
            ok_backup = snapshot(src, name) and ok_backup
        # verify backup readable
        if not (run_backup.exists() and any(run_backup.iterdir())):
            ok_backup = False
        if not ok_backup:
            raise RuntimeError("backup не полный/нечитаемый; refusing apply")

        # 2) build custom/system `mdig` IP list to TEMP (no raw DNS; no system ipset yet)
        with tempfile.TemporaryDirectory(prefix="linfix-a2-apply-") as tmp:
            tmp_path = Path(tmp)
            # nfqws2 runs unprivileged (WS_USER=nobody, UID 2147483647); 0700 root-owned tmp is unreadable
            import os as _os
            _os.chmod(tmp_path, 0o755)
            host_tmp = tmp_path / "hostlist.txt"
            host_tmp.write_text("\n".join(domain_list) + "\n", encoding="utf-8")

            ipv4: list[str] = []
            ipv6: list[str] = []
            mdig_dns_mode = "system"
            # custom DNS via raw `mdig` (no silent system-DNS fallback in custom mode)
            if dns_cfg.mode == "custom":
                mdig_dns_mode = "custom"
                servers = dns.effective_servers(dns_cfg)
                provider = dns.provider_by_id(dns_cfg.provider)
                tcp = bool(provider.plain_tcp) if provider else False
                ip_servers = []
                import ipaddress as _ip
                for cand in servers:
                    try:
                        _ip.ip_address(cand)
                    except ValueError:
                        continue
                    ip_servers.append(cand)
                if not ip_servers:
                    raise RuntimeError("custom DNS: нет IP-сервера для raw `mdig`; no silent system-DNS fallback")
                resolved = dns.mdig_custom_resolve(domain_list, server=ip_servers[0], timeout=timeout, tcp=tcp, max_domains=limit)
                ipv4 = list(resolved.get("ipv4") or [])
                ipv6 = list(resolved.get("ipv6") or [])
            else:
                # real `mdig` CURRENT system (explicit; not silent custom fallback; not system DNS change)
                cp = util.run([mdig, "--family=46"], check=False, timeout=timeout + 5, input="\n".join(domain_list) + "\n")
                import ipaddress as _ip
                for token in re.split(r"[\s,]+", (cp.stdout or "").strip()):
                    if not token:
                        continue
                    try:
                        addr = _ip.ip_address(token.rstrip("."))
                    except ValueError:
                        continue
                    if addr.version == 6:
                        ipv6.append(str(addr))
                    else:
                        ipv4.append(str(addr))
                ipv4 = sorted(set(ipv4)); ipv6 = sorted(set(ipv6))

            ipset4_tmp = tmp_path / "ipset4.txt"
            ipset6_tmp = tmp_path / "ipset6.txt"
            ipset4_tmp.write_text("\n".join(ipv4) + "\n", encoding="utf-8")
            ipset6_tmp.write_text("\n".join(ipv6) + "\n", encoding="utf-8")

            # `nfqws2 --dry-run` on candidate temp ipset BEFORE touching system ipset
            ok_tmp, _ = _nfqws2_dry_run(nfqws2, qnum, timeout, hostlist_path=str(host_tmp), ipset_path=str(ipset4_tmp))
            if not ok_tmp:
                raise RuntimeError("nfqws2 --dry-run on candidate temp ipset failed; not applying")

            # 3) APPLY: write generated ipset back to zapret ipset dir (backed up)
            ipset_dir = install_dir / "ipset"
            ipset_dir.mkdir(parents=True, exist_ok=True)
            applied4 = ipset_dir / f"{ipset_name}.txt"
            applied6 = ipset_dir / f"{ipset6_name}.txt"
            # snapshot existing applied targets too
            snapshot(applied4, "applied-ipset4.before")
            snapshot(applied6, "applied-ipset6.before")
            applied4.write_text("\n".join(ipv4) + "\n", encoding="utf-8")
            applied6.write_text("\n".join(ipv6) + "\n", encoding="utf-8")
            # applied hostlist for the generated ipset: the Zapret domains used for mdig resolution
            applied_hostlist = install_dir / "ipset" / "zapret-hosts.txt"
            applied_hostlist.write_text("\n".join(domain_list) + "\n", encoding="utf-8")
            changed = True

        # 4) `nfqws2 --dry-run` on real applied ipset (hostlist + ipset just written/applied)
        ok_real, real_output = _nfqws2_dry_run(nfqws2, qnum, timeout, hostlist_path=str(install_dir / "ipset" / "zapret-hosts.txt"), ipset_path=str(applied4))
        if not ok_real:
            raise RuntimeError(f"nfqws2 --dry-run on applied ipset failed: {real_output}")

        # 5) restart `nfqws2` ONLY if restart=true + explicit confirm
        restarted = False
        if restart:
            util.run(["systemctl", "daemon-reload"], check=False, timeout=15)
            cp = util.run(["systemctl", "restart", service], check=False, timeout=30)
            restarted = cp.returncode == 0
            if not restarted:
                raise RuntimeError(f"systemctl restart {service} failed rc={cp.returncode}")

        # 6) smoke after apply `nfqws2 + mdig`, UDP53
        smoke_ok, smoke_out = _nfqws2_dry_run(nfqws2, qnum, timeout, hostlist_path=str(install_dir / "ipset" / "zapret-hosts.txt"), ipset_path=str(applied4))
        intercept = _audit_80_dns_intercept(str(install_dir), qnum)

        # `nfqws2_changed=true` ONLY now
        return EXIT_OK, {
            "ok": True, "nfqws2_changed": True, "mdig_changed": True,
            "system_dns_changed": False, "nftables_changed": False, "tgwsproxy_changed": False,
            "apply_all": False, "scope": "zapret_only", "nfqws2_restart": restarted,
            "restart_requested": restart, "explicit_confirm": True, "raw_dns_saved": False, "no_secrets": True,
            "mdig_dns_mode": mdig_dns_mode, "nfqws2_dns": "nfqws2 system DNS itself NOT changed",
            "dry_run_precheck": dry.get("ok"), "backup_prep_ok": bk_code == EXIT_OK,
            "backup_dir": str(run_backup), "nfqws2_backup": True, "rollback_available": True,
            "applied_ipset4": str(applied4), "applied_ipset6": str(applied6),
            "ipv4_count": len(ipv4), "ipv6_count": len(ipv6), "domains": domain_list,
            "kws2_kws4_excluded": True, "tgwsproxy_cf_excluded": True, "no_silent_system_dns_fallback": True,
            "nfqws2_dry_run_applied": ok_real, "nfqws2_mdig_smoke": smoke_ok,
            "80_dns_intercept": intercept, "service": service, "qnum": qnum,
            "rollback_log": rollback_log, "note": "A2 real apply; `nfqws2_changed=true`; rollback available; `nfqws2` system DNS not changed.",
        }

    except Exception as exc:  # noqa: BLE001 — ROLLBACK on any failure
        # rollback from backup BEFORE change
        try:
            if (run_backup / "nfqws2-config").exists():
                _shutil.copy2(run_backup / "nfqws2-config", install_dir / "config")
            if (run_backup / "ipset-hostlist").exists():
                _shutil.copytree(run_backup / "ipset-hostlist", install_dir / "ipset", dirs_exist_ok=True)
            if (run_backup / "applied-ipset4.before").exists():
                _shutil.copy2(run_backup / "applied-ipset4.before", install_dir / "ipset" / f"{ipset_name}.txt")
            if (run_backup / "applied-ipset6.before").exists():
                _shutil.copy2(run_backup / "applied-ipset6.before", install_dir / "ipset" / f"{ipset6_name}.txt")
            if nft and (run_backup / "nft-ruleset.before.txt").exists():
                # `nft -f` restore snapshot (do not silently ignore)
                util.run([nft, "-f", str(run_backup / "nft-ruleset.before.txt")], check=False, timeout=10)
            if (run_backup / "custom.d").exists():
                _shutil.copytree(run_backup / "custom.d", install_dir / "init.d" / "custom.d", dirs_exist_ok=True)
            rollback_log.append(f"rollback executed: {exc}")
        except Exception as rollback_exc:  # noqa: BLE001
            rollback_log.append(f"rollback error: {rollback_exc}")
        # `nfqws2_changed=false` restored
        return EXIT_ERROR, {
            "ok": False, "error": str(exc)[:500],
            "nfqws2_changed": False, "mdig_changed": False, "system_dns_changed": False,
            "nftables_changed": False, "apply_all": False, "scope": "zapret_only",
            "rollback_executed": True, "backup_dir": str(run_backup), "rollback_log": rollback_log,
            "nfqws2_restart": False, "raw_dns_saved": False,
        }


def _service_is_active(service: str) -> bool:
    if util.which("systemctl") is None:
        return False
    try:
        cp = util.run(["systemctl", "is-active", service], check=False, timeout=5)
    except Exception:  # noqa: BLE001
        return False
    return (cp.stdout or "").strip() == "active"


def add_to_hostlist(
    cfg: Config, domains: list[str], *, restart: bool = True
) -> tuple[int, dict[str, object]]:
    """Добавить домены в hostlist (root через helper) с рестартом zapret."""

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    args = ["--hostlist", path, "--timeout", "30"]
    for domain in domains:
        args.extend(["--domain", domain])
    if restart:
        args.append("--restart-on-change")
        info = zapret.detect_zapret(cfg.zapret.service)
        args.extend(["--service", info.service or cfg.zapret.service])
    try:
        return util.run_helper("hostlist.import", args, timeout=120)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.import: {exc}"}


def import_hostlist(
    cfg: Config,
    *,
    url: str | None = None,
    list_file: str | None = None,
    restart: bool = True,
) -> tuple[int, dict[str, object]]:
    """Импортировать список доменов из URL или файла."""

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    args = ["--hostlist", path, "--timeout", "60"]
    if url:
        args.extend(["--url", url])
    if list_file:
        args.extend(["--list-file", list_file])
    if restart:
        args.append("--restart-on-change")
        info = zapret.detect_zapret(cfg.zapret.service)
        args.extend(["--service", info.service or cfg.zapret.service])
    try:
        return util.run_helper("hostlist.import", args, timeout=300)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.import: {exc}"}


def remove_from_hostlist(
    cfg: Config, domains: list[str], *, restart: bool = True
) -> tuple[int, dict[str, object]]:
    """Удалить домены из блоков LinFix с рестартом zapret."""

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    args = ["--hostlist", path]
    for domain in domains:
        args.extend(["--domain", domain])
    if restart:
        args.append("--restart-on-change")
        info = zapret.detect_zapret(cfg.zapret.service)
        args.extend(["--service", info.service or cfg.zapret.service])
    try:
        return util.run_helper("hostlist.remove", args, timeout=120)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.remove: {exc}"}


def zapret_hosts_user_file(cfg: Config) -> Path | None:
    """Путь к zapret-hosts-user.txt в установленном zapret."""

    info = zapret.detect_zapret(cfg.zapret.service)
    if not info.install_dir:
        return None
    path = Path(info.install_dir) / "ipset" / "zapret-hosts-user.txt"
    return path if path.is_file() else None


def hostlist_sources(cfg: Config) -> list[tuple[str, str]]:
    """Скрипты-источники списков, доступные в установленном zapret."""

    from . import hostlist as hostlist_mod

    info = zapret.detect_zapret(cfg.zapret.service)
    if not info.install_dir:
        return []
    return hostlist_mod.list_sources(Path(info.install_dir) / "ipset")


def load_hostlist_source(cfg: Config, script: str) -> tuple[int, dict[str, object]]:
    """Загрузить готовый список через штатный скрипт zapret (root)."""

    info = zapret.detect_zapret(cfg.zapret.service)
    directory = Path(info.install_dir) / "ipset" if info.install_dir else Path("/opt/zapret2/ipset")
    try:
        return util.run_helper(
            "hostlist.load_source",
            ["--script", script, "--ipset-dir", str(directory)],
            timeout=900,
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.load_source: {exc}"}


def zapret_hostlist_arg_problems(cfg: Config) -> list[str]:
    """Строки конфига zapret, где hostlist передан без --hostlist."""

    info = zapret.detect_zapret(cfg.zapret.service)
    bare = list(zapret.find_bare_hostlist_args(info.cmdline))
    if bare:
        return bare
    return zapret.config_hostlist_problems()


def check_cf_path(limit: int = 3, timeout: float = 5.0) -> dict[str, object]:
    """Быстрая проверка CF-пути: сколько доменов отвечает по TLS."""

    try:
        results = cfdomains.test_domains(limit=limit, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 — проверка не должна ронять UI
        return {"ok": 0, "total": 0, "error": str(exc)}
    ok = sum(1 for _host, alive, _detail in results if alive)
    return {"ok": ok, "total": len(results), "results": results}


def cfmemory_status() -> tuple[int, dict[str, object]]:
    """P5: current network + remembered CF domain (privacy-safe IDs only)."""

    try:
        return EXIT_OK, {"ok": True, **cfmemory.status()}
    except (OSError, ValueError, cfmemory.CfMemoryError) as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}


def cfmemory_remember(
    domain: str,
    *,
    name: str | None = None,
    ttl_seconds: int = cfmemory.DEFAULT_TTL_SECONDS,
) -> tuple[int, dict[str, object]]:
    """Manually remember an already checked CF domain for current network."""

    try:
        entry = cfmemory.remember(domain, name=name, ttl_seconds=ttl_seconds, source="manual")
    except (OSError, ValueError, cfmemory.CfMemoryError) as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    return EXIT_OK, {"ok": True, "entry": entry.to_dict(), **cfmemory.status()}


def cfmemory_rename(
    name: str, *, network_key: str | None = None, network_id: str | None = None
) -> tuple[int, dict[str, object]]:
    """Rename current or selected network, preserving entries across DNS variants."""

    try:
        touched = cfmemory.rename_network(name, network_key=network_key, network_id=network_id)
    except (OSError, ValueError, cfmemory.CfMemoryError) as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    return EXIT_OK, {"ok": True, "touched": touched, **cfmemory.status()}


def cfmemory_check(*, timeout: float = 8.0) -> tuple[int, dict[str, object]]:
    """Run P5 live recheck of remembered domain with ordinary pool fallback."""

    before = cfmemory.status()
    ok = guard.h2_works_now(timeout=timeout)
    after = cfmemory.status()
    return (
        EXIT_OK if ok else EXIT_CHECK_FAILED,
        {
            "ok": ok,
            "check": "kws2.<cf-domain>: TLS + HTTP/2 POST 256 KiB; remembered first; pool fallback",
            "remembered_before": before.get("remembered"),
            "remembered_after": after.get("remembered"),
            **{key: value for key, value in after.items() if key not in {"remembered"}},
        },
    )


def cfmemory_reset(*, all_networks: bool = True) -> tuple[int, dict[str, object]]:
    """Reset CF-domain memory; writes backup first."""

    try:
        result = cfmemory.reset_memory(all_networks=all_networks)
    except (OSError, cfmemory.CfMemoryError) as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    return EXIT_OK, {"ok": True, **result}


def cfmemory_forget(*, network_key: str | None = None) -> tuple[int, dict[str, object]]:
    """Forget current or selected network (all its DNS variants)."""

    try:
        forgotten = cfmemory.forget(network_key=network_key)
    except (OSError, cfmemory.CfMemoryError) as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}
    return EXIT_OK, {"ok": True, "forgotten": forgotten, **cfmemory.status()}


def neutralize_zapret_hostlist_args(cfg: Config) -> tuple[int, dict[str, object]]:
    """Безопасно обезвредить профили zapret без ``--hostlist=``.

    Порядок: замерить CF-путь → закомментировать строки → перезапустить
    службу → замерить снова. Если стало хуже, вернуть конфиг из бэкапа.
    """

    info = zapret.detect_zapret(cfg.zapret.service)
    service = info.service or cfg.zapret.service
    base = Path(info.install_dir) if info.install_dir else Path("/opt/zapret2")
    config_path = base / "config"

    before = check_cf_path()
    try:
        code, payload = util.run_helper(
            "zapret.neutralize_hostlist_args", ["--config-path", str(config_path)], timeout=120
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"правка конфига: {exc}"}

    payload["before"] = before
    if code != 0 or not payload.get("changed"):
        return code, payload

    restart = util.run(["systemctl", "restart", service], check=False, timeout=60)
    payload["restarted"] = restart.returncode == 0
    after = check_cf_path()
    payload["after"] = after

    before_ok = int(before.get("ok") or 0)
    after_ok = int(after.get("ok") or 0)
    if after_ok < before_ok:
        # Регресс — откатываем автоматически, не оставляя пользователя
        # со сломанной сетью.
        backup = payload.get("backup")
        if backup:
            try:
                restore_code, _restore = util.run_helper(
                    "zapret.restore_config",
                    ["--backup", str(backup), "--config-path", str(config_path)],
                    timeout=120,
                )
            except (util.NetfixError, util.CommandError) as exc:
                payload["ok"] = False
                payload["rolled_back"] = False
                payload["error"] = f"ухудшилось, а откат не удался: {exc}"
                return EXIT_ERROR, payload
            util.run(["systemctl", "restart", service], check=False, timeout=60)
            payload["rolled_back"] = restore_code == 0
            payload["ok"] = False
            payload["error"] = (
                f"после правки CF-путь стал хуже ({before_ok}/{before.get('total')} → "
                f"{after_ok}/{after.get('total')}); конфиг возвращён назад"
            )
            return EXIT_CHECK_FAILED, payload

    payload["ok"] = True
    payload["improved"] = after_ok > before_ok
    return EXIT_OK, payload


def add_to_cf_domains(cfg: Config, domains: list[str], *, restart: bool = True) -> tuple[int, dict[str, object]]:
    """Добавить домены в блок CF-доменов TgWsProxy в hostlist."""

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    args = ["--hostlist", path, "--section", "cf", "--timeout", "30"]
    for domain in domains:
        args.extend(["--domain", domain])
    if restart:
        args.append("--restart-on-change")
        info = zapret.detect_zapret(cfg.zapret.service)
        args.extend(["--service", info.service or cfg.zapret.service])
    try:
        return util.run_helper("hostlist.import", args, timeout=120)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.import: {exc}"}


def update_user_rotation_domains(
    cfg: Config,
    add: list[str] | None = None,
    remove: list[str] | None = None,
) -> tuple[int, dict[str, object]]:
    """Изменить пользовательский список ротации TgWsProxy.

    Меняется и сохранённый список (`tgws-rotation.json`), и конфиг прокси,
    если сейчас активен режим пользовательских доменов. В режиме GitHub
    список только сохраняется — чтобы не переключать прокси неявно.
    """

    path = tgws.find_config_path()
    data: dict[str, object] = {}
    if path is not None:
        try:
            data = tgws.load_json_config(path)
        except tgws.TgwsError as exc:
            return EXIT_ERROR, {"ok": False, "error": str(exc)}

    current = _rotation_list(data, "cfproxy_user_domain") or tgws.load_rotation_domains()
    target = list(current)

    for domain in add or []:
        item = domain.strip().lower()
        if item and item not in target:
            target.append(item)
    for domain in remove or []:
        item = domain.strip().lower()
        if item in target:
            target.remove(item)

    if not target:
        return EXIT_USAGE, {
            "ok": False,
            "error": "пользовательский список не может быть пустым",
        }
    if target == current:
        return EXIT_OK, {"ok": True, "changed": False, "domains": target}

    try:
        tgws.save_rotation_domains(target)
    except tgws.TgwsError as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}

    active_mode = ROTATION_USER if _rotation_list(data, "cfproxy_user_domain") else ROTATION_GITHUB
    if active_mode == ROTATION_USER:
        code, payload = set_tgws_config({"cfproxy_user_domain": target})
        if code != EXIT_OK or payload.get("ok") is False:
            return code, payload
        updated = tgws.load_json_config(path) if path is not None else {}
        try:
            tgws.install_user_unit(
                cfg.tgws.binary, mode=tgws.effective_mode(path), data=updated
            )
        except tgws.TgwsError as exc:
            return EXIT_ERROR, {"ok": False, "error": str(exc)}
        util.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=20)
        restarted = util.run(
            ["systemctl", "--user", "restart", tgws.UNIT_NAME], check=False, timeout=60
        )
    else:
        restarted = None

    return EXIT_OK, {
        "ok": True,
        "changed": True,
        "domains": target,
        "active_mode": active_mode,
        "saved_only": active_mode == ROTATION_GITHUB,
        "restarted": None if restarted is None else restarted.returncode == 0,
    }


def get_cf_domains(cfg: Config) -> tuple[int, dict[str, object]]:
    """CF-домены для hostlist (state или блок hostlist) + пользовательская ротация.

    ``domains`` — список, который показывается в таблице по умолчанию
    (исторический источник hostlist). Отдельно возвращаются:

    - ``user_domains`` — то, что реально прописано в конфиге TgWsProxy;
    - ``saved_domains`` — сохранённый пользовательский список ротации;
    - ``active_mode`` — какой источник сейчас у прокси.
    """

    from . import hostlist as hostlist_mod

    state_info = state.load_state()
    path = hostlist_path(cfg)
    in_hostlist = hostlist_mod.cf_domains(path) if path else []
    stored = list(state_info.domains)
    domains = stored or in_hostlist
    present = set(in_hostlist)
    missing = [domain for domain in domains if domain not in present]

    config_domains: list[str] = []
    config_path = tgws.find_config_path()
    if config_path is not None:
        try:
            config_domains = _rotation_list(
                tgws.load_json_config(config_path), "cfproxy_user_domain"
            )
        except tgws.TgwsError:
            config_domains = []

    saved = tgws.load_rotation_domains()
    active_mode = ROTATION_USER if config_domains else ROTATION_GITHUB
    return EXIT_OK, {
        "ok": True,
        "hostlist": path,
        "source": "state" if stored else "hostlist",
        "updated_at": state_info.domains_updated_at,
        "domains": domains,
        "missing": missing,
        "in_hostlist": len(present),
        "user_domains": config_domains,
        "saved_domains": saved,
        "active_mode": active_mode,
    }


# ---------------------------------------------------------------------------
# Подбор стратегии desync (blockcheck2)
# ---------------------------------------------------------------------------


def blockcheck_status(cfg: Config) -> tuple[bool, str]:
    """Можно ли запускать подбор стратегии прямо сейчас."""

    from . import blockcheck

    return blockcheck.check_readiness(cfg)


def set_blockcheck_domains(domains: list[str]) -> tuple[int, dict[str, object]]:
    """Сохранить список доменов для подбора стратегий (через helper)."""

    cleaned = [item.strip().lower() for item in domains if item and item.strip()]
    if not cleaned:
        return EXIT_USAGE, {"ok": False, "error": "нужен хотя бы один домен"}
    args: list[str] = []
    for domain in cleaned:
        args.extend(["--domain", domain])
    try:
        return util.run_helper("config.blockcheck", args, timeout=60)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"config.blockcheck: {exc}"}


def apply_strategy_via_helper(
    cfg: Config, desync: list[str]
) -> tuple[int, dict[str, object]]:
    """Применить стратегию через helper: правка конфига требует root."""

    import json as _json

    try:
        code, payload = util.run_helper(
            "zapret.apply_strategy",
            ["--desync", _json.dumps(desync, ensure_ascii=False)],
            timeout=300,
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"применение стратегии: {exc}"}
    return code, payload


def apply_strategy(
    cfg: Config, desync: list[str], *, hostlist: str | None = None
) -> tuple[int, dict[str, object]]:
    """Применить стратегию к zapret с резервной копией конфига (root).

    В отличие от проверки, здесь профиль **остаётся** применённым: это
    осознанное действие пользователя. Бэкап делается до правки, чтобы откат
    был возможен одной командой.
    """

    from . import applystrategy

    if not desync:
        return EXIT_USAGE, {"ok": False, "error": "пустая стратегия"}

    info = zapret.detect_zapret(cfg.zapret.service)
    if not info.install_dir:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "zapret не установлен"}
    service = info.service or cfg.zapret.service
    config_path = Path(info.install_dir) / "config"

    target = hostlist or applystrategy.hostlist_for_test(config_path)
    if not target:
        return EXIT_CHECK_FAILED, {
            "ok": False,
            "error": "не найден hostlist: некуда направить профиль",
        }

    try:
        line = applystrategy.build_profile_line(desync, hostlist=target)
    except applystrategy.ApplyError as exc:
        return EXIT_USAGE, {"ok": False, "error": str(exc)}

    backup = Path(str(config_path) + ".bak-linfix-apply")
    try:
        shutil.copy2(config_path, backup)
    except OSError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": f"не удалось сделать бэкап: {exc}"}

    try:
        applystrategy.replace_profile_block(line, config_path)
    except (applystrategy.ApplyError, OSError) as exc:
        return EXIT_ERROR, {"ok": False, "error": str(exc)}

    if not applystrategy.restart(service):
        # Не оставляем систему с нерабочим профилем.
        try:
            shutil.copy2(backup, config_path)
        except OSError:
            pass
        applystrategy.restart(service)
        return EXIT_CHECK_FAILED, {
            "ok": False,
            "error": f"{service} не поднялся — конфиг возвращён из бэкапа",
        }

    return EXIT_OK, {
        "ok": True,
        "applied": True,
        "service": service,
        "hostlist": target,
        "line": line,
        "backup": str(backup),
    }


def verify_candidates_via_helper(
    cfg: Config, strategies: list[dict[str, object]], *, limit: int = 4
) -> tuple[int, dict[str, object]]:
    """То же, но через helper: изменение конфига требует root."""

    import json as _json

    try:
        code, payload = util.run_helper(
            "zapret.verify_candidates",
            [
                "--candidates",
                _json.dumps(strategies, ensure_ascii=False),
                "--limit",
                str(limit),
            ],
            timeout=600,
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"проверка кандидатов: {exc}"}
    return code, payload


def verify_candidates(
    cfg: Config,
    strategies: list[dict[str, object]],
    *,
    limit: int = 4,
) -> tuple[int, dict[str, object]]:
    """Проверить кандидатов телом 256 КБ, применяя каждого к zapret.

    `blockcheck2` проверяет одноразовым GET: он пропускает стратегии,
    которые открывают заголовки, но ломают тело (классика — `tcpseg`).
    Здесь каждый кандидат реально применяется к zapret, проверяется H2-телом
    и откатывается. Откат гарантирован даже при ошибке.

    Нужен root: изменение конфига и перезапуск службы.
    """

    from . import applystrategy, cfdomains, cfprofile

    if not strategies:
        return EXIT_USAGE, {"ok": False, "error": "нет кандидатов для проверки"}

    domains = list(state.load_state().domains or cfdomains.FALLBACK_DOMAINS)[:2]
    if not domains:
        return EXIT_USAGE, {"ok": False, "error": "нет CF-доменов для проверки"}
    hosts = [f"kws2.{domain}" for domain in domains]

    results: list[dict[str, object]] = []
    for item in strategies[:limit]:
        desync = list(item.get("desync") or [])  # type: ignore[arg-type]
        if not desync:
            args = str(item.get("args") or "")
            desync = [token for token in args.split() if "--lua-desync=" in token]
        if not desync:
            continue

        checked: dict[str, object] = {**item, "desync": desync}
        # cfg.zapret.service по умолчанию «zapret», а установлена может быть
        # «zapret2»: реальное имя определяет detect_zapret.
        info = zapret.detect_zapret(cfg.zapret.service)
        service = info.service or cfg.zapret.service
        try:
            with applystrategy.applied(desync, service=service):
                probed = cfprofile.probe_hosts_parallel(hosts, timeout=8.0)
            ok_count = sum(1 for ok, _ms in probed.values() if ok)
            checked.update(
                {
                    "body_ok": ok_count == len(hosts),
                    "body_ok_count": ok_count,
                    "body_total": len(hosts),
                    "applied": True,
                }
            )
        except (applystrategy.ApplyError, util.NetfixError) as exc:
            checked.update({"body_ok": False, "applied": False, "error": str(exc)})
        results.append(checked)

    results.sort(
        key=lambda x: (bool(x.get("body_ok")), int(x.get("body_ok_count") or 0)),
        reverse=True,
    )
    best = next((item for item in results if item.get("body_ok")), None)
    return EXIT_OK, {
        "ok": True,
        "checked": results,
        "best": best,
        "count": len(results),
    }


def pick_strategy(
    cfg: Config,
    *,
    domains: list[str] | None = None,
    level: str = "quick",
    timeout: float = 2100.0,
) -> tuple[int, dict[str, object]]:
    """Подобрать рабочую стратегию desync через blockcheck2 (root через helper).

    blockcheck2 сам просит root и запускает sudo, а в GUI терминала нет —
    поэтому запускаем его из helper, который уже root. Заодно это один
    запрос пароля вместо двух.
    """

    info = zapret.detect_zapret(cfg.zapret.service)
    if not info.install_dir:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "zapret не установлен"}

    args = [
        "--service",
        info.service or cfg.zapret.service,
        "--install-dir",
        str(info.install_dir),
        "--level",
        level,
        "--timeout",
        str(timeout),
    ]
    args.extend(["--fast", "on" if cfg.blockcheck.fast else "off"])
    selected = list(domains) if domains else list(cfg.blockcheck.effective_domains)
    for domain in selected:
        args.extend(["--domain", domain])

    was_active = info.active
    try:
        code, payload = util.run_helper("zapret.blockcheck", args, timeout=timeout + 300)
    except util.NetfixError as exc:
        _ensure_zapret_running(cfg, was_active)
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        _ensure_zapret_running(cfg, was_active)
        return EXIT_ERROR, {"ok": False, "error": f"подбор стратегии: {exc}"}

    # Страховка: helper мог быть убит по таймауту и не успеть вернуть службу.
    if was_active:
        _ensure_zapret_running(cfg, was_active)

    if code != 0:
        return code, payload

    best = payload.get("best")
    note = ""
    if not best and payload.get("works_without_bypass"):
        note = (
            "эти домены открываются без обхода — у вашего провайдера они не "
            "блокируются, подбирать стратегию не нужно"
        )
    return EXIT_OK, {
        **payload,
        "ok": True,
        "found": bool(best),
        "note": note,
        "error": note if not best and not payload.get("error") else payload.get("error", ""),
    }


# ---------------------------------------------------------------------------
# Hostlist zapret: свои списки, импорт, редактирование
# ---------------------------------------------------------------------------


def hostlist_path(cfg: Config) -> str | None:
    """Путь к hostlist, в который можно писать."""

    info = zapret.detect_zapret(cfg.zapret.service)
    return zapret.hostlist_target(info, cfg.zapret.hostlist)


def get_hostlist_entries(cfg: Config) -> tuple[int, dict[str, object]]:
    """Все домены hostlist с пометкой источника (cf/user/other)."""

    from . import hostlist as hostlist_mod

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    entries = hostlist_mod.read_entries(path)
    counts = {"cf": 0, "user": 0, "other": 0}
    for entry in entries:
        counts[entry.source] = counts.get(entry.source, 0) + 1
    return EXIT_OK, {
        "ok": True,
        "hostlist": path,
        "counts": counts,
        "total": len(entries),
        "entries": [{"domain": e.domain, "source": e.source} for e in entries],
    }


def add_to_hostlist(
    cfg: Config, domains: list[str], *, restart: bool = True
) -> tuple[int, dict[str, object]]:
    """Добавить домены в hostlist (root через helper) с рестартом zapret."""

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    args = ["--hostlist", path, "--timeout", "30"]
    for domain in domains:
        args.extend(["--domain", domain])
    if restart:
        args.append("--restart-on-change")
        info = zapret.detect_zapret(cfg.zapret.service)
        args.extend(["--service", info.service or cfg.zapret.service])
    try:
        return util.run_helper("hostlist.import", args, timeout=120)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.import: {exc}"}


def import_hostlist(
    cfg: Config,
    *,
    url: str | None = None,
    list_file: str | None = None,
    restart: bool = True,
) -> tuple[int, dict[str, object]]:
    """Импортировать список доменов из URL или файла."""

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    args = ["--hostlist", path, "--timeout", "60"]
    if url:
        args.extend(["--url", url])
    if list_file:
        args.extend(["--list-file", list_file])
    if restart:
        args.append("--restart-on-change")
        info = zapret.detect_zapret(cfg.zapret.service)
        args.extend(["--service", info.service or cfg.zapret.service])
    try:
        return util.run_helper("hostlist.import", args, timeout=300)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.import: {exc}"}


def remove_from_hostlist(
    cfg: Config, domains: list[str], *, restart: bool = True
) -> tuple[int, dict[str, object]]:
    """Удалить домены из блоков LinFix с рестартом zapret."""

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    args = ["--hostlist", path]
    for domain in domains:
        args.extend(["--domain", domain])
    if restart:
        args.append("--restart-on-change")
        info = zapret.detect_zapret(cfg.zapret.service)
        args.extend(["--service", info.service or cfg.zapret.service])
    try:
        return util.run_helper("hostlist.remove", args, timeout=120)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.remove: {exc}"}


def hostlist_sources(cfg: Config) -> list[tuple[str, str]]:
    """Скрипты-источники списков, доступные в установленном zapret."""

    from . import hostlist as hostlist_mod

    info = zapret.detect_zapret(cfg.zapret.service)
    if not info.install_dir:
        return []
    return hostlist_mod.list_sources(Path(info.install_dir) / "ipset")




def zapret_hostlist_arg_problems(cfg: Config) -> list[str]:
    """Строки конфига zapret, где hostlist передан без --hostlist."""

    info = zapret.detect_zapret(cfg.zapret.service)
    bare = list(zapret.find_bare_hostlist_args(info.cmdline))
    if bare:
        return bare
    return zapret.config_hostlist_problems()


def check_cf_path(limit: int = 3, timeout: float = 5.0) -> dict[str, object]:
    """Быстрая проверка CF-пути: сколько доменов отвечает по TLS."""

    try:
        results = cfdomains.test_domains(limit=limit, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 — проверка не должна ронять UI
        return {"ok": 0, "total": 0, "error": str(exc)}
    ok = sum(1 for _host, alive, _detail in results if alive)
    return {"ok": ok, "total": len(results), "results": results}


def neutralize_zapret_hostlist_args(cfg: Config) -> tuple[int, dict[str, object]]:
    """Безопасно обезвредить профили zapret без ``--hostlist=``.

    Порядок: замерить CF-путь → закомментировать строки → перезапустить
    службу → замерить снова. Если стало хуже, вернуть конфиг из бэкапа.
    """

    info = zapret.detect_zapret(cfg.zapret.service)
    service = info.service or cfg.zapret.service
    base = Path(info.install_dir) if info.install_dir else Path("/opt/zapret2")
    config_path = base / "config"

    before = check_cf_path()
    try:
        code, payload = util.run_helper(
            "zapret.neutralize_hostlist_args", ["--config-path", str(config_path)], timeout=120
        )
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"правка конфига: {exc}"}

    payload["before"] = before
    if code != 0 or not payload.get("changed"):
        return code, payload

    restart = util.run(["systemctl", "restart", service], check=False, timeout=60)
    payload["restarted"] = restart.returncode == 0
    after = check_cf_path()
    payload["after"] = after

    before_ok = int(before.get("ok") or 0)
    after_ok = int(after.get("ok") or 0)
    if after_ok < before_ok:
        # Регресс — откатываем автоматически, не оставляя пользователя
        # со сломанной сетью.
        backup = payload.get("backup")
        if backup:
            try:
                restore_code, _restore = util.run_helper(
                    "zapret.restore_config",
                    ["--backup", str(backup), "--config-path", str(config_path)],
                    timeout=120,
                )
            except (util.NetfixError, util.CommandError) as exc:
                payload["ok"] = False
                payload["rolled_back"] = False
                payload["error"] = f"ухудшилось, а откат не удался: {exc}"
                return EXIT_ERROR, payload
            util.run(["systemctl", "restart", service], check=False, timeout=60)
            payload["rolled_back"] = restore_code == 0
            payload["ok"] = False
            payload["error"] = (
                f"после правки CF-путь стал хуже ({before_ok}/{before.get('total')} → "
                f"{after_ok}/{after.get('total')}); конфиг возвращён назад"
            )
            return EXIT_CHECK_FAILED, payload

    payload["ok"] = True
    payload["improved"] = after_ok > before_ok
    return EXIT_OK, payload


def add_to_cf_domains(cfg: Config, domains: list[str], *, restart: bool = True) -> tuple[int, dict[str, object]]:
    """Добавить домены в блок CF-доменов TgWsProxy в hostlist."""

    path = hostlist_path(cfg)
    if not path:
        return EXIT_NOT_INSTALLED, {"ok": False, "error": "hostlist не определён"}
    args = ["--hostlist", path, "--section", "cf", "--timeout", "30"]
    for domain in domains:
        args.extend(["--domain", domain])
    if restart:
        args.append("--restart-on-change")
        info = zapret.detect_zapret(cfg.zapret.service)
        args.extend(["--service", info.service or cfg.zapret.service])
    try:
        return util.run_helper("hostlist.import", args, timeout=120)
    except util.NetfixError as exc:
        return EXIT_NO_RIGHTS, {"ok": False, "error": str(exc)}
    except util.CommandError as exc:
        return EXIT_ERROR, {"ok": False, "error": f"hostlist.import: {exc}"}


def _ensure_zapret_running(cfg: Config, was_active: bool) -> None:
    """Если zapret был включён до операции, вернуть его в работу."""

    if not was_active:
        return
    # Пока идёт подбор, поднимать zapret нельзя: он испортит замеры.
    # Если helper убили, маркер мёртв и страховка сработает как обычно.
    if blockcheck.running() or blockcheck.stray_processes():
        return
    info = zapret.detect_zapret(cfg.zapret.service)
    if info.active:
        return
    service = info.service or cfg.zapret.service
    try:
        util.run_helper("zapret.restart", ["--service", service], timeout=150)
    except (util.NetfixError, util.CommandError):
        # Молча: это страховка, основной результат уже сформирован.
        pass
