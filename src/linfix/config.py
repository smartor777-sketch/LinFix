"""Чтение и валидация конфигурации LinFix (TOML)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - python 3.10
    import tomli as tomllib  # type: ignore[no-redef]

DEFAULT_CONFIG_PATH = Path("/etc/linfix/config.toml")
STATE_PATH = Path("/var/lib/linfix/state.json")
DEFAULT_CF_DOMAINS_URL = (
    "https://raw.githubusercontent.com/Flowseal/tg-ws-proxy/main/.github/cfproxy-domains.txt"
)
DEFAULT_MARKER = "# linfix: tgws cf domains"


class ConfigError(Exception):
    """Некорректный конфиг."""


@dataclass(frozen=True)
class GeneralConfig:
    log_level: str = "info"
    language: str = "ru"
    ui_font_size: int = 0  # 0 = системный


@dataclass(frozen=True)
class ZapretConfig:
    install_dir: str = "/opt/zapret"
    service: str = "zapret"
    hostlist: str = ""
    restart_on_change: bool = True


@dataclass(frozen=True)
class TgwsConfig:
    install_dir: str = "/opt/tgwsproxy"
    binary: str = "/opt/tgwsproxy/TgWsProxy"
    port: int = 1080
    host: str = "127.0.0.1"
    autostart: bool = True


@dataclass(frozen=True)
class ListsConfig:
    cf_domains_url: str = DEFAULT_CF_DOMAINS_URL
    update_days: int = 7
    marker: str = DEFAULT_MARKER


@dataclass(frozen=True)
class GuardConfig:
    enabled: bool = True
    window_seconds: int = 60
    error_threshold: int = 20
    tgws_watchdog: bool = False


@dataclass(frozen=True)
class DnsConfig:
    """Custom DNS for LinFix-only checks; never changes system DNS."""

    mode: str = "system"  # system|custom
    provider: str = "cloudflare"  # known provider id or custom
    custom_servers: tuple[str, ...] = ()
    scope: str = "zapret_only"  # safe Zapret-only scope: only LinFix checks for Zapret domains
    apply_all: bool = False  # reserved; this scope does not change system DNS or nfqws2
    custom_last_check: str = ""  # persisted note: saved custom DNS name/IP + date/time it was checked

@dataclass(frozen=True)
class BlockcheckConfig:
    """Домены для подбора стратегий через blockcheck2."""

    domains: tuple[str, ...] = ("rutracker.org", "telegram.org")
    #: Быстрый отсев: только TLS и только применимые для CF семейства.
    #: Без него прогон на одном домене упирается в таймаут (замерено 25 мин,
    #: 0 найденных стратегий). ``False`` возвращает полный перебор.
    fast: bool = True
    #: Уровень скана. ``veryquick`` останавливается на первом успехе внутри
    #: семейства и укладывается в минуты; ``quick``/``standard`` — дольше.
    level: str = "veryquick"
    #: Сколько ждать. Замерено: прогрев blockcheck2 ~13 с, при 120 с
    #: находятся кандидаты, при 60 — не всегда.
    timeout: int = 180

    @property
    def effective_domains(self) -> tuple[str, ...]:
        return self.domains or ("rutracker.org", "telegram.org")


@dataclass(frozen=True)
class ProfilesConfig:
    enabled: bool = False


@dataclass(frozen=True)
class Config:
    general: GeneralConfig = field(default_factory=GeneralConfig)
    zapret: ZapretConfig = field(default_factory=ZapretConfig)
    tgws: TgwsConfig = field(default_factory=TgwsConfig)
    lists: ListsConfig = field(default_factory=ListsConfig)
    guard: GuardConfig = field(default_factory=GuardConfig)
    dns: DnsConfig = field(default_factory=DnsConfig)
    blockcheck: BlockcheckConfig = field(default_factory=BlockcheckConfig)
    profiles: ProfilesConfig = field(default_factory=ProfilesConfig)
    source: Path | None = None
    warnings: tuple[str, ...] = ()


def _expect_section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    value = raw.get(name, {})
    if not isinstance(value, dict):
        raise ConfigError(f"секция [{name}] должна быть таблицей")
    return value


def _get_typed(
    section: dict[str, Any],
    section_name: str,
    key: str,
    default: Any,
    warnings: list[str],
) -> Any:
    if key not in section:
        return default
    value = section[key]
    expected = type(default)
    if expected is bool:
        valid = isinstance(value, bool)
    elif expected is int:
        valid = isinstance(value, int) and not isinstance(value, bool)
    elif expected is str:
        valid = isinstance(value, str)
    else:  # pragma: no cover - на будущее
        valid = True
    if not valid:
        raise ConfigError(
            f"[{section_name}] {key}: ожидался {expected.__name__}, получено {type(value).__name__}"
        )
    return value


def _custom_servers(section: dict[str, Any], default: tuple[str, ...], warnings: list[str]) -> tuple[str, ...]:
    if "custom_servers" not in section:
        return default
    value = section["custom_servers"]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError("[dns] custom_servers: ожидался список строк")
    return tuple(item.strip() for item in value if item.strip())


def _warn_unknown(section: dict[str, Any], section_name: str, known: set[str], warnings: list[str]) -> None:
    for key in sorted(set(section) - known):
        warnings.append(f"неизвестный ключ [{section_name}] {key} — игнорируется")


def set_guard_enabled(text: str, enabled: bool) -> str:
    """Вернуть текст конфига с изменённым ``[guard] enabled``."""
    return set_guard_setting(text, "enabled", "true" if enabled else "false")


def _set_section_key(text: str, section: str, key: str, value: str) -> str:
    """Вернуть текст конфига с изменённым ключом в TOML-секции."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    section_header = f"[{section}]"

    start: int | None = None
    end = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if start is not None:
                end = index
                break
            if stripped == section_header:
                start = index

    if start is None:
        if text and not text.endswith(("\n", "\r")):
            text += newline
        separator = "" if not text else newline
        return f"{text}{separator}{section_header}{newline}{key} = {value}{newline}"

    for index in range(start + 1, end):
        stripped = lines[index].strip()
        if stripped.startswith(key):
            prefix = stripped.split("=", 1)[0]
            if prefix.strip() == key:
                indent = lines[index][: len(lines[index]) - len(lines[index].lstrip())]
                lines[index] = f"{indent}{key} = {value}{newline}"
                return "".join(lines)

    header = lines[start]
    header_newline = "\r\n" if header.endswith("\r\n") else newline
    lines.insert(start + 1, f"{key} = {value}{header_newline}")
    return "".join(lines)


def set_guard_setting(text: str, key: str, value: str) -> str:
    """Вернуть текст конфига с изменённым ключом секции ``[guard]``."""
    return _set_section_key(text, "guard", key, value)


def set_general_setting(text: str, key: str, value: str) -> str:
    """Вернуть текст конфига с изменённым ключом секции ``[general]``."""
    return _set_section_key(text, "general", key, value)


def set_blockcheck_domains(text: str, domains: list[str]) -> str:
    """Вернуть текст конфига с обновлённым ``[blockcheck] domains``.

    Сохраняет остальные ключи и комментарии; при отсутствии секции или ключа
    добавляет их в конец секции.
    """

    items = [item.strip().lower() for item in domains if item.strip()]
    if not items:
        raise ValueError("список доменов не может быть пустым")
    rendered = ", ".join(f'"{item}"' for item in items)
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)

    section_start: int | None = None
    section_end = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if section_start is not None:
                section_end = index
                break
            if stripped == "[blockcheck]":
                section_start = index

    if section_start is None:
        if text and not text.endswith(("\n", "\r")):
            text += newline
        separator = "" if not text else newline
        return f"{text}{separator}[blockcheck]{newline}domains = [{rendered}]{newline}"

    for index in range(section_start + 1, section_end):
        if lines[index].strip().startswith("domains"):
            indent = lines[index][: len(lines[index]) - len(lines[index].lstrip())]
            lines[index] = f"{indent}domains = [{rendered}]{newline}"
            return "".join(lines)

    header = lines[section_start]
    header_newline = "\r\n" if header.endswith("\r\n") else newline
    lines.insert(section_start + 1, f"domains = [{rendered}]{header_newline}")
    return "".join(lines)


def load_config(path: str | Path | None = None) -> Config:
    """Загрузить конфиг или вернуть значения по умолчанию.

    Явный аргумент важнее переменной окружения ``LINFIX_CONFIG``.
    Отсутствие файла — не ошибка: используются дефолты из SPEC.
    """

    if path is None:
        env_path = os.environ.get("LINFIX_CONFIG")
        path = Path(env_path) if env_path else DEFAULT_CONFIG_PATH
    config_path = Path(path)

    warnings: list[str] = []
    if not config_path.exists():
        warnings.append(f"конфиг {config_path} не найден, используются значения по умолчанию")
        return Config(source=None, warnings=tuple(warnings))

    try:
        raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"не удалось прочитать {config_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path}: корень TOML должен быть таблицей")

    general_raw = _expect_section(raw, "general")
    zapret_raw = _expect_section(raw, "zapret")
    tgws_raw = _expect_section(raw, "tgws")
    lists_raw = _expect_section(raw, "lists")
    guard_raw = _expect_section(raw, "guard")
    dns_raw = _expect_section(raw, "dns")
    blockcheck_raw = _expect_section(raw, "blockcheck")
    profiles_raw = _expect_section(raw, "profiles")

    _warn_unknown(general_raw, "general", {"log_level", "language", "ui_font_size"}, warnings)
    _warn_unknown(
        zapret_raw,
        "zapret",
        {"install_dir", "service", "hostlist", "restart_on_change"},
        warnings,
    )
    _warn_unknown(
        tgws_raw,
        "tgws",
        {"install_dir", "binary", "port", "host", "autostart"},
        warnings,
    )
    _warn_unknown(lists_raw, "lists", {"cf_domains_url", "update_days", "marker"}, warnings)
    _warn_unknown(guard_raw, "guard", {"enabled", "window_seconds", "error_threshold", "tgws_watchdog"}, warnings)
    _warn_unknown(dns_raw, "dns", {"mode", "provider", "custom_servers", "scope", "apply_all"}, warnings)
    _warn_unknown(blockcheck_raw, "blockcheck", {"domains"}, warnings)
    _warn_unknown(profiles_raw, "profiles", {"enabled"}, warnings)
    for key in sorted(set(raw) - {"general", "zapret", "tgws", "lists", "guard", "dns", "blockcheck", "profiles"}):
        warnings.append(f"неизвестная секция [{key}] — игнорируется")

    general_defaults = GeneralConfig()
    zapret_defaults = ZapretConfig()
    tgws_defaults = TgwsConfig()
    lists_defaults = ListsConfig()
    guard_defaults = GuardConfig()
    dns_defaults = DnsConfig()
    blockcheck_defaults = BlockcheckConfig()
    profiles_defaults = ProfilesConfig()

    general = GeneralConfig(
        log_level=_get_typed(general_raw, "general", "log_level", general_defaults.log_level, warnings),
        language=_get_typed(general_raw, "general", "language", general_defaults.language, warnings),
        ui_font_size=_get_typed(general_raw, "general", "ui_font_size", general_defaults.ui_font_size, warnings),
    )
    zapret = ZapretConfig(
        install_dir=_get_typed(
            zapret_raw, "zapret", "install_dir", zapret_defaults.install_dir, warnings
        ),
        service=_get_typed(zapret_raw, "zapret", "service", zapret_defaults.service, warnings),
        hostlist=_get_typed(zapret_raw, "zapret", "hostlist", zapret_defaults.hostlist, warnings),
        restart_on_change=_get_typed(
            zapret_raw, "zapret", "restart_on_change", zapret_defaults.restart_on_change, warnings
        ),
    )
    tgws = TgwsConfig(
        install_dir=_get_typed(tgws_raw, "tgws", "install_dir", tgws_defaults.install_dir, warnings),
        binary=_get_typed(tgws_raw, "tgws", "binary", tgws_defaults.binary, warnings),
        port=_get_typed(tgws_raw, "tgws", "port", tgws_defaults.port, warnings),
        host=_get_typed(tgws_raw, "tgws", "host", tgws_defaults.host, warnings),
        autostart=_get_typed(tgws_raw, "tgws", "autostart", tgws_defaults.autostart, warnings),
    )
    lists = ListsConfig(
        cf_domains_url=_get_typed(
            lists_raw, "lists", "cf_domains_url", lists_defaults.cf_domains_url, warnings
        ),
        update_days=_get_typed(lists_raw, "lists", "update_days", lists_defaults.update_days, warnings),
        marker=_get_typed(lists_raw, "lists", "marker", lists_defaults.marker, warnings),
    )
    guard = GuardConfig(
        enabled=_get_typed(guard_raw, "guard", "enabled", guard_defaults.enabled, warnings),
        window_seconds=_get_typed(
            guard_raw, "guard", "window_seconds", guard_defaults.window_seconds, warnings
        ),
        error_threshold=_get_typed(
            guard_raw, "guard", "error_threshold", guard_defaults.error_threshold, warnings
        ),
        tgws_watchdog=_get_typed(
            guard_raw, "guard", "tgws_watchdog", guard_defaults.tgws_watchdog, warnings
        ),
    )
    dns = DnsConfig(
        mode=_get_typed(dns_raw, "dns", "mode", dns_defaults.mode, warnings),
        provider=_get_typed(dns_raw, "dns", "provider", dns_defaults.provider, warnings),
        custom_servers=_custom_servers(dns_raw, dns_defaults.custom_servers, warnings),
        scope=_get_typed(dns_raw, "dns", "scope", dns_defaults.scope, warnings),
        apply_all=_get_typed(dns_raw, "dns", "apply_all", dns_defaults.apply_all, warnings),
        custom_last_check=_get_typed(dns_raw, "dns", "custom_last_check", dns_defaults.custom_last_check, warnings),
    )
    raw_domains = blockcheck_raw.get("domains")
    blockcheck_domains = blockcheck_defaults.domains
    if raw_domains is not None:
        if not isinstance(raw_domains, list) or not all(
            isinstance(item, str) for item in raw_domains
        ):
            warnings.append("[blockcheck] domains: ожидается список строк — игнорируется")
        else:
            cleaned = tuple(
                item.strip().lower() for item in raw_domains if item.strip()
            )
            if cleaned:
                blockcheck_domains = cleaned
            else:
                warnings.append("[blockcheck] domains: пустой список — берутся значения по умолчанию")
    blockcheck_fast = _get_typed(
        blockcheck_raw, "blockcheck", "fast", blockcheck_defaults.fast, warnings
    )
    blockcheck_level = str(
        _get_typed(blockcheck_raw, "blockcheck", "level", blockcheck_defaults.level, warnings)
    )
    blockcheck_timeout = _get_typed(
        blockcheck_raw, "blockcheck", "timeout", blockcheck_defaults.timeout, warnings
    )
    if blockcheck_level not in {"veryquick", "quick", "standard", "force"}:
        warnings.append(
            f"[blockcheck] level: неизвестный уровень {blockcheck_level!r} — берётся veryquick"
        )
        blockcheck_level = blockcheck_defaults.level
    blockcheck = BlockcheckConfig(
        domains=blockcheck_domains,
        fast=bool(blockcheck_fast),
        level=blockcheck_level,
        timeout=int(blockcheck_timeout) if str(blockcheck_timeout).isdigit() else blockcheck_defaults.timeout,
    )

    profiles = ProfilesConfig(
        enabled=_get_typed(profiles_raw, "profiles", "enabled", profiles_defaults.enabled, warnings),
    )

    if tgws.port < 1 or tgws.port > 65535:
        raise ConfigError(f"[tgws] port: недопустимый порт {tgws.port}")
    if general.log_level not in {"debug", "info", "warn", "error"}:
        raise ConfigError(f"[general] log_level: недопустимое значение {general.log_level!r}")
    if general.language not in {"ru", "en"}:
        raise ConfigError(f"[general] language: недопустимое значение {general.language!r}")
    if guard.window_seconds <= 0:
        raise ConfigError("[guard] window_seconds должен быть больше 0")
    if guard.error_threshold <= 0:
        raise ConfigError("[guard] error_threshold должен быть больше 0")
    if not isinstance(general.ui_font_size, int) or isinstance(general.ui_font_size, bool):
        raise ConfigError("[general] ui_font_size: ожидалось целое число")
    if general.ui_font_size != 0 and (general.ui_font_size < 9 or general.ui_font_size > 24):
        raise ConfigError("[general] ui_font_size: допустимо 0 или 9..24")

    return Config(
        general=general,
        zapret=zapret,
        tgws=tgws,
        lists=lists,
        guard=guard,
        dns=dns,
        blockcheck=blockcheck,
        profiles=profiles,
        source=config_path,
        warnings=tuple(warnings),
    )
