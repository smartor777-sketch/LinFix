# План раздела DNS и пользовательских DNS-резолверов

Дата: 2026-12-02  
Статус: **private working plan / not implemented**  
База: LinFix `0.6.68`, P5 CF-domain memory уже реализована; custom DNS **ещё не внедрена**.  
Примечание по публикации: этот working MD — только private, не публиковать в public.

## Краткий вывод

Пользовательский DNS **не обязательно менять в Linux**. Для P5/custom DNS достаточно сначала реализовать безопасный первый вариант:

```text
scope=linfix_only
network=global
protocol=plain
default=system DNS
```

То есть: **custom DNS только для собственных проверок LinFix, глобально, обычным DNS; системный DNS по умолчанию**.

Менять системный DNS, per-network, DoT/DoH нужно отдельными фичами с backup/rollback/tests.

## Текущее состояние LinFix

- P5 уже реализован в `src/linfix/cfmemory.py`.
- Кэш CF-домена ключуется по `network_key + dns_fingerprint`.
- `network_key` — SHA-256, raw SSID/MAC/IP/UUID/resolver не сохраняются и не выводятся.
- `dns_fingerprint` — SHA-256 активной DNS-конфигурации.
- Источники fingerprint сейчас: `/etc/resolv.conf`, `resolvectl`, `systemd-resolve`, `nmcli`.
- Смена DNS меняет ключ/отдельную запись; старый CF-домен не считается валидным без live recheck + fallback.
- `LINFIX_DNS_FINGERPRINT_OVERRIDE` существует только для тестов; это **не** custom DNS и не меняет резолвинг.
- Сейчас LinFix **не меняет** системный DNS; он только читает активные настройки.
- Custom DNS-поля (`dns_mode`, `custom_dns`, `dns_protocol`, `dns_network`) пока не реализованы.

План P5: `docs/P5-CF-DOMAIN-NETWORK-CACHE-PLAN-2026-11-29.md`, раздел «Совместимость с пользовательскими DNS».  
План config export/import уже предвидит `custom_dns`/`dns_mode`, дефолт system DNS и безопасные новые поля: `docs/CONFIG-EXPORT-IMPORT-PLAN-2026-11-29.md`.

## Три вопроса, которые легко смешать

Это **три независимые оси**, но на каждой оси нужно выбрать один вариант.

### 1. Где применяется DNS?

Взаимоисключающее для конкретного резолвера/профиля:

- `linfix_only` / app-only — custom DNS только для проверок LinFix;
- `system` — менять системный DNS ОС.

Нельзя одновременно «не менять системный DNS» и «менять системный DNS» в одном профиле.

Но возможна комбинация: LinFix использует свой custom DNS для своих проверок, а система остаётся на system DNS.

### 2. К каким сетям применяется настройка?

Взаимоисключающее для конкретной настройки:

- `global` — один выбор для всех сетей;
- `per_network` — разные настройки по NetworkManager profile/SSID/interface.

Можно иметь глобальный fallback/default + per-network overrides.  
На каждом конкретном сетевом интерфейсе всё равно активен один effective DNS.

P5 per-network cache — не то же самое, что custom DNS per-network:

- P5 всегда может хранить отдельную запись по сети + DNS;
- custom per-network дополнительно меняет, **какой DNS используется**;
- пользовательское имя сети (`Домашний`, `Кафе`) не влияет на ключ P5;
- смена custom DNS меняет `dns_fingerprint`.

### 3. Какой протокол используется?

Взаимоисключающее для одного resolver entry/системного профиля:

- `plain` — обычный DNS, UDP/TCP 53;
- `dot` — DNS over TLS, обычно TCP 853;
- `doh` — DNS over HTTPS, обычно HTTPS 443.

Можно настроить multiple fallback resolvers, если платформа поддерживает, но это не “все три протокола одновременно для одного сервера”.  
Отдельно от протокола может включаться `DNSSEC`, если поддерживается.

### Сколько комбинаций?

```text
scope:   linfix_only | system                         = 2
network: global | per_network                         = 2
proto:   plain | dot | doh                            = 3
```

Формально `2 × 2 × 3 = 12`, но не все комбинации практичны.  
Примеры нужно явно показывать в UI, чтобы пользователь не думал, что выбирает всё сразу.

Примеры:

```text
linfix_only + global + plain
linfix_only + global + dot
linfix_only + global + doh
linfix_only + per_network + plain
system + global + dot
system + per_network + doh
...
```

Рискованные случаи:

- system + captive portal + DoT/DoH;
- system + VPN + per-network;
- per-network без реальной per-profile сетевой информации;
- `linfix_only` custom DNS + реальный TgWsProxy на system DNS (LinFix OK не гарантирует end-to-end).

## Разница для пользователя и Linux

### Только для LinFix-проверок (`linfix_only`)

LinFix сам делает DNS-запросы через выбранный resolver для своих проверок:

- CF-домены, `kws2/kws4`;
- TLS/H2 / CF profile;
- `googlevideo`, `youtube check`;
- `netdiag`, если явно решим применять effective DNS.

Не меняется:

- `/etc/resolv.conf`;
- NetworkManager;
- systemd-resolved;
- DNS для браузера, Telegram, `curl`, `nfqws2`, `TgWsProxy`, остальных приложений;
- не нужен root для смены DNS.

Последствия:

- безопаснее, проще откатить;
- LinFix может проверять домен через custom DNS, а реальный TgWsProxy/Telegram использует другой system DNS;
- нужно явно сказать пользователю, что это **не end-to-end DNS** для всех приложений;
- fingerprint P5 должен учитывать effective DNS именно для LinFix-проверок.

### Менять системный DNS (`system`)

Возможные механизмы Linux:

- NetworkManager: `nmcli connection modify ... ipv4.dns ...`, `ipv4.ignore-auto-dns`, `ipv6.dns`, `ipv6.ignore-auto-dns`, `dns-over-tls`, `dnssec`, `nmcli connection up`;
- systemd-resolved: `resolvectl dns`, `resolvectl domain`, `resolvectl dnsovertls`, `systemctl restart systemd-resolved`;
- `/etc/systemd/resolved.conf` для global defaults systemd-resolved;
- `/etc/resolv.conf`, но часто это symlink на NetworkManager/systemd-resolved; нельзя вслепую перезаписывать.

Последствия:

- влияет на все приложения;
- нужен root/helper;
- нужна backup/restore + rollback;
- нужны IPv4 + IPv6, search domains, `ignore-auto-dns`, VPN, captive portal, roaming, NetworkManager/systemd-resolved detection;
- риск “нет DNS”, filtering, DNS leaks, недоступности private DNS;
- может потребоваться restart zapret/TgWsProxy/приложений;
- перед применением нужен test resolver + dry-run;
- после применения P5 fingerprint меняется, cache recheck required.

Это отдельная более опасная фича, не просто поле ввода для P5.

## Обычный DNS vs DoT vs DoH

### Plain DNS

Обычный DNS, обычно UDP/TCP 53.  
Можно указать IPv4/IPv6 сервер.

Плюсы: просто, поддерживается везде, легче отлаживать.  
Минусы: не шифруется; сеть может блокировать/подменять/фильтровать; указание `1.1.1.1` само по себе не гарантирует anti-spoofing без `DNSSEC`/шифрованного транспорта.

### DoT — DNS over TLS

DNS через TLS, обычно TCP 853. Нужны provider hostname/IP, сертификат, bootstrap.  
Плюсы: шифрование, меньше видимого перехвата.  
Минусы: сеть может блокировать 853; нужен support systemd-resolved/NetworkManager; provider видит запросы; не гарантирует доступность сайтов.

### DoH — DNS over HTTPS

DNS через HTTPS, обычно 443, URL вида `https://dns.example/dns-query`.  
Плюсы: шифрование; может работать там, где UDP/53 закрыт.  
Минусы: сложнее конфиг; bootstrap; фильтры могут блокировать HTTPS/DoH; provider видит запросы; не гарантирует обход DPI/блокировок.

### DNSSEC

Отдельная аутентификация ответов, не то же самое, что DoT/DoH.  
DoT/DoH шифруют транспорт; `DNSSEC` проверяет подпись зоны. Не все домены подписаны.

## Предлагаемый UI раздела DNS

Добавить отдельный раздел/вкладку **DNS**.

Вверху **3 кнопки подразделов**, как в `Gtk.Stack` паттерне:

```text
[ Область ] [ Сети ] [ Протокол ]
```

Вариант названий:

1. **Область**
   - `Только для LinFix` (рекомендуется первым)
   - `Менять системный DNS` (root, backup, rollback)
2. **Сети**
   - `Глобально` (рекомендуется первым)
   - `Для каждой сети` / per-network
3. **Протокол**
   - `Обычный DNS` (рекомендуется первым)
   - `DNS over TLS (DoT)`
   - `DNS over HTTPS (DoH)`

На каждой кнопке показывать текущий выбор.  
Внутри `Протокол` предлагать known resolvers + custom manual input.  
Снизу показывать effective DNS summary + safe preview + test resolver.

Альтернативная трактовка “3 варианта”: если нужно ровно 3 кнопки по протоколу, то верхние кнопки = `Обычный DNS`, `DoT`, `DoH`, а область/сети вынести на общую панель. Но для сохранения различия лучше 3 подраздела = 3 оси выше.

## Первый минимальный релиз custom DNS

Стартовый вариант:

```text
dns_mode=system|custom
dns_scope=linfix_only
dns_protocol=plain
dns_network=global
custom_dns=...
```

Не менять системный DNS.  
По умолчанию `dns_mode=system`.

Реализовать:

1. config schema + validation;
2. CLI + API;
3. UI в разделе DNS;
4. effective DNS для собственных LinFix-проверок;
5. `dns_fingerprint` учитывает effective DNS;
6. no raw DNS persistence в P5 cache;
7. live recheck + fallback;
8. tests.

Отдельно позже:

- system DNS change;
- per-network;
- DoT/DoH;
- DNSSEC;
- backup/restore + rollback;
- config export/import schema.

## Список известных публичных DNS-провайдеров

### Исходный список пользователя (как был прислан)

```text
Cloudflare 1.1.1.1
Google Public DNS 8.8.8.8, 8.8.4.4
Yandex DNS 77.88.8.8 77.88.8.1
Quad9 9.9.9.9, 149.112.112.112
AdGuard DNS 94.140.14.14, 94.14..15.15
OpenDNS (Cisco Umbrella) 2.8.67.222.222
```

Пользователь сам не уверен, какие из этих публичных DNS доступны без регистрации, кроме Cloudflare и Google.

### Важные замечания к списку

- `94.14..15.15` похоже на опечатку; известный адрес AdGuard DNS `94.140.15.15`.
- `2.8.67.222.222` не похож на валидный IPv4; известный OpenDNS адрес `208.67.222.222`. Второй OpenDNS `208.67.220.220`.
- Нужно **не доверять списку вслепую**: проверять текущие официальные docs provider + реальный `resolvectl`/DoH/DoT + end-to-end перед показом как supported.
- “Без регистрации” не значит “без условий/privacy/filtering”; у providers могут быть фильтры, safe modes, rate limits, logging policy, regional availability, legal restrictions.

### Нормализованный рабочий список для plan

| Provider | IPv4 | IPv6 | DoT | DoH | Регистрация | Заметки |
|---|---|---|---|---|---|---|
| Cloudflare 1.1.1.1 | `1.1.1.1`, `1.0.0.1` | `2606:4700:4700::1111`, `2606:4700:4700::1001` | `cloudflare-dns.com` | `https://cloudflare-dns.com/dns-query` | Публичный, обычно без регистрации; проверить текущие docs | Также `one.one.one.one`; malware/family variants отдельно; privacy policy проверять |
| Google Public DNS | `8.8.8.8`, `8.8.4.4` | `2001:4860:4860::8888`, `2001:4860:4860::8844` | `dns.google` | `https://dns.google/dns-query` | Публичный, обычно без регистрации; проверить текущие docs | Отдельный filtering не является целью; `DNSSEC` support проверять |
| Yandex DNS | `77.88.8.8`, `77.88.8.1` | `2a02:6b8::feed:0ff`, `2a02:6b8:0:1::feed:0ff` | provider-specific | provider-specific | Публичный; проверить текущие docs | Basic; safe/family variants отдельно; доступность по региону проверять |
| Quad9 | `9.9.9.9`, `149.112.112.112` | `2620:fe::fe`, `2620:fe::9` | `dns.quad9.net` | `https://dns.quad9.net/dns-query` | Публичный; проверить текущие docs | Secured blocking mode; `9.9.9.10`/`149.112.112.10` unsecured no-blocking отдельно |
| AdGuard DNS | `94.140.14.14`, `94.140.15.15` | `2a10:50c0::ad1:ff`, `2a10:50c0::ad2:ff` | `dns.adguard-dns.com` / `dns.adguard.com` | `https://dns.adguard-dns.com/dns-query` / `https://dns.adguard.com/dns-query` | Публичный; проверить текущие docs | Default filtering; non-filtering/family variants отдельно; точный URL provider проверять |
| OpenDNS / Cisco Umbrella | `208.67.222.222`, `208.67.220.220` | provider-specific | `dns.opendns.com` | `https://doh.opendns.com/dns-query` | Basic обычно без регистрации; customization/Umbrella могут требовать аккаунт; проверить | Исходный `2.8.67.222.222` невалиден; использовать `208.67.222.222`; FamilyShield отдельно |

### Что не включать без проверки

- случайные адреса из памяти;
- корпоративные/private DNS;
- `127.0.0.53`, `::1`, `127.0.0.1`, `::ffff:127.0.0.1` без понимания stub/resolved;
- `0.0.0.0`, multicast, link-local без явного scope;
- `1.1.1.1` как “гарантированный обход блокировок”;
- DoH/DoT URL без TLS/bootstrap validation;
- IPv4-only list для сети с IPv6-only.

## P5 / cache последствия

Пользовательский DNS не ломает P5, если effective DNS включён в `dns_fingerprint`.

Нужно учитывать:

- `dns_mode`;
- `dns_scope`;
- `dns_protocol`;
- resolver order/options;
- search domains если влияют на resolution;
- bootstrap host/IP для DoH/DoT;
- `DNSSEC`, filtering mode если влияет;
- system DNS vs LinFix-only;
- per-network profile;
- VPN/systemd-resolved/NetworkManager context если влияет.

При этом raw DNS не сохранять в P5 cache/output; использовать hash.  
Смена DNS = отдельная запись/инвалидация; remembered CF-домен не считается рабочим без live recheck; fallback на обычный CF pool сохраняется; successful fallback updates cache; memory save errors не ломают сеть.

## Безопасность / Linux

Если реализуем `system` scope:

- backup current state before change;
- dry-run preview;
- restore/rollback one button/CLI;
- no arbitrary commands from config;
- strict validation;
- root only through helper;
- preserve IPv4 + IPv6;
- preserve `/etc/resolv.conf` symlink semantics;
- don't override VPN/captive portal silently;
- test resolver before applying;
- restore on failure;
- explicit user confirmation;
- no secrets persistence;
- no raw sensitive network identifiers in public logs/output.

## Открытые вопросы

1. 3 верхние кнопки = **область/сети/протокол** или **три протокола plain/DoT/DoH**?
2. Стартовый первый релиз = только `linfix_only + global + plain`?
3. Custom DNS влияет только на P5/CF-проверки или все LinFix-проверки (`youtube`, `netdiag`, `sitecheck`)?
4. Нужен ли fallback order и multiple resolvers?
5. Менять системный DNS вообще в LinFix или только ссылаться на системные настройки?
6. Per-network привязывать к NetworkManager profile/SSID/interface?
7. DoT/DoH provider presets: минимальный набор?
8. Как хранить private DNS credentials/tokens, если появятся? no secrets export by default.
9. Как взаимодействовать с VPN, captive portal, systemd-resolved, IPv6?
10. Нужна ли `DNSSEC` опция отдельно от DoT/DoH?

## Предыдущие объяснения / рекомендации, сохранённые в этом документе

- custom DNS не требует менять P5 cache schema; нужно включить effective DNS в `dns_fingerprint`;
- `LINFIX_DNS_FINGERPRINT_OVERRIDE` не является custom DNS;
- масштаб `scope` отдельно от `network` и `protocol`;
- нельзя выбрать одновременно все варианты внутри одной оси;
- `2 × 2 × 3 = 12`, но не все комбинации практичны;
- safe default `system`; recommended first `linfix_only + global + plain`;
- app-only vs system-level consequences;
- global vs per-network consequences;
- plain vs DoT vs DoH + DNSSEC distinction;
- список providers пользователя + normalized/verified-needs-check version;
- proposal 3 top subtabs + known resolvers + manual input + test/summary;
- P5 live recheck + fallback + no raw persistence;
- system DNS change requires backup/rollback/root/helper/validation.

## Уточнение `nfqws2 + mdig`: не только домены Zapret

`nfqws2 + mdig` **не означает “только домены Zapret”** и `mdig` не означает “все приложения используют выбранный DNS”.

### Что делает `mdig`

- `mdig` резолвит **произвольный список валидных доменов**, не только `zapret-hosts.txt` / `zapret-hosts-user.txt`.
- `mdig -f list.txt`, stdin, `@server`, `-4`, `-6`, `+tcp`, etc.
- zapret2 сейчас использует `mdig` для `zapret-hosts*` → `zapret-ip*`, но это **конфигурация zapret**, не ограничение `mdig`.
- custom DNS для `mdig` влияет только на **как `mdig` резолвит поданный список**, не на `nfqws2` filtering.
- `dig @server` тоже поддерживает произвольные домены/A/AAAA/TXT/NS/SOA/CNAME/DNSSEC.
- `dns.check_provider(test_domain=...)` уже проверяет concrete domain (`example.com`, `youtube`, `googlevideo`, etc.).
- `dns.zapret_dns_preflight` текущий LinFix A1/Zapret-only является отдельным узким режимом, не ограничением `mdig`.

### Что делает `nfqws2` отдельно

- `nfqws2` смотрит **реальные сетевые пакеты/NFQUEUE**, L7, `--filter-*`, `--hostlist`, `--hostlist-auto`, `--hostlist-exclude`, profiles/order.
- `--hostlist` ограничивает применение стратегии, **не** `mdig`, **не** system DNS, **не** DNS-resolution приложения.
- Без hostlist restriction `nfqws2` может применяться к другому трафику в зависимости от профиля; конкретный LinFix config нужно проверять.
- `nfqws2` может использовать hostlist по именам доменов даже без A/AAAA для совпадения.
- `nfqws2` анализирует DNS-ответы/UDP53 и L7; `80-dns-intercept`, `wf-udp-in`, `wf-filter-lan`, `wf-filter-loopback`, stub `127.0.0.53`, `nfqws2` ordering нужно проверить.
- `mdig` custom DNS не гарантирует, что `nfqws2` использует те же IP, что приложение.
- `TgWsProxy` исключается только явной фильтрацией; `mdig` сам по себе не исключает TgWsProxy.

### Список приложений — отдельный, более сложный слой

**Нельзя подать “список приложений” в `mdig`.** Приложения не являются доменами. Нужно собирать домены per-app:

- app configs;
- `journalctl`, `strace`, `ss`, `tcpdump`, `nftables`, `nfqws2` logs;
- `/proc`, `cgroup`, `systemd`, `uid/gid`;
- `nsswitch`, `/etc/hosts`, `systemd-resolved`;
- app может использовать DoH/DoT, built-in resolver, hardcoded IP, `mDNS`, `.local`, `localhost`, proxy;
- app может использовать `resolvectl`, IP instead of hostname, dynamic CDN;
- app-specific discovery не должна включать secrets/paths/IP output.

`systemd-resolved` имеет per-link/per-interface/routing domains, **not native per-app DNS**. `resolvectl` не задаёт `app=Firefox`.

Реальные per-app варианты:

- отдельный **network namespace** per app + отдельный `systemd-resolved`/`dnsmasq` + mounted `resolv.conf`;
- `unshare`, `bwrap`, `firejail`, private `/etc`;
- per-app **DNS proxy**;
- **`nftables` output by uid/gid/cgroup** + `TPROXY`/`REDIRECT` к local DNS proxy;
- per-app `LD_PRELOAD`/wrapper `getaddrinfo`, **not robust**;
- `nfqws2` per-app is not a native DNS assignment.

### Порядок реализации

1. **Custom DNS + arbitrary domain list**, safe first:
   - `mdig -f`, stdin, `dig`, `dns.check_provider`, `A/AAAA`;
   - no system changes;
   - no silent system fallback;
   - max `5/10/20`, no `all`;
   - output `tested_domain`, `tested_dns_server`, `dns_protocol`, `timing_ms`, `ok`, `error`.
2. **`mdig` custom DNS wrapper**:
   - `mdig --dns-make-query` + custom `dig`/DoT/DoH + `mdig --dns-parse-query`;
   - packaged wrapper; no arbitrary shell from config;
   - custom `MDIG` usage only if service explicitly uses it;
   - `nfqws2_changed=false` until separate apply.
3. **Zapret-only `nfqws2` integration**:
   - per-domain routing only Zapret-listed domains;
   - `mdig` custom DNS for hostlist resolution;
   - `systemd-resolved` per-domain routing / `nfqws2` compatibility;
   - TgWsProxy/CF excluded;
   - `nfqws2` smoke `nfqws2 + mdig`, not only `dig`;
   - `80-dns-intercept`, UDP/TCP53, `nfqws2` `dns` extraction checks.
4. **Safe `nfqws2` apply**:
   - `nfqws2_changed=true` only after real apply;
   - backup current `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager state;
   - dry-run; explicit confirmation; restart explicit; rollback on failure;
   - `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager service validation.
5. **Risky `apply_all` / `system_all`** separate:
   - change **system DNS**, not route all traffic through DNS;
   - `nmcli`/`systemd-resolved`, IPv4+IPv6, `ignore-auto-dns`, VPN/captive portal, backup/rollback;
   - default off; no silent system DNS.
6. **Per-app DNS** separate big feature:
   - app discovery + domain extraction + secret safe output;
   - namespaces/unshare/proxy + `nftables` uid/gid/cgroup + `TPROXY`;
   - per-app exclusions including TgWsProxy;
   - backup/rollback + tests.
7. **Optional protocol hardening**:
   - `dns_protocol=plain|dot|doh`, `DNSSEC`, `bootstrap`, `tls_name`, endpoint validation;
   - no silent downgrade/fallback;
   - raw DNS wire/RFC8484 fallback if `dig` unavailable;
   - P5 `dns_fingerprint` include effective `mdig`/`nfqws2` context.

---

## Пошаговый запуск DNS-роутинга (`nfqws2 + mdig`, `nfqws2_mdig_*`) — конденсат

Полная версия: `docs/DNS-ROUTING-LAUNCH-PLAN-2026-12-03.md`. LinFix `1.0.6`. **Ничего автоматически не применяется**: `nothing applied`, `nfqws2_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`, no silent system-DNS fallback, no raw DNS saved, no secrets. Real apply — отдельный явный шаг.

**Оси/не путать.** (1) `linfix_only` vs `system`; (2) `global` vs `per_network`; (3) `plain`/`dot`/`doh`. Отдельно от custom DNS: **(а) `nfqws2 + mdig` zapret-only** (`nfqws2_changed`), **(б) `80-dns-intercept` + `nftables` `udp sport 53→NFQUEUE` nfqws2 DNS extraction** (`nftables_changed`, read-only audit сейчас), **(в) `systemd-resolved` per-domain `~domain`** (не `~.`, не per-app; не реализовано), **(г) `apply_all`/`system_all` system DNS** (`apply_all=false`, не реализовано), **(д) per-app DNS** (не реализовано). `nfqws2` остаётся на **своём** system DNS; custom DNS только для `mdig`/`nfqws2+mdig`, не system DNS; `nfqws2` filtering `--hostlist/--ipset` отдельно. `nfqws2_mdig_smoke.ok`=rc0 `nfqws2 --dry-run`, **не** mdig IP. `kws2/kws4`, TgWsProxy/CF excluded; `limit∈{5,10,20}`; `service=zapret|zapret2`; `scope=zapret_only`.

**Подготовка `nfqws2 + mdig`.** `nfqws2` droproot `UID=2147483647` (`0x7FFFFFFF`, `can_drop_root`); `test_list_files` `file_open_test(O_RDONLY)` `--hostlist`/`--ipset` после `setuid`; private `0700` temp нечитаем → `file_open_test` + `cannot access hostlist`; **LinFix `1.0.6 os.chmod(tmp_path,0o755)`**; baseline `nfqws2 --dry-run` без hostlist ≠ smoke; applied/temp lists readable после drop.

**Порядок (safe → отдельно real):**

0. **Scope**: `apply_all=false`, `scope=zapret_only`, `nfqws2` system DNS не меняем, no silent fallback, no raw DNS, no secrets; custom DNS→IP server; `nfqws2_base=/opt/zapret2`, `qnum`.
1. **`nfqws2_mdig_dry_run`** (A2 safe; `nothing applied`; no root для этого шага): baseline `nfqws2 --dry-run`; `nfqws2 + mdig` smoke temp; `mdig --family=46`→temp; `nfqws2_mdig_dns_ok`, `ipset_loaded`; read-only `80-dns-intercept`/UDP53; `nfqws2_changed=false`. **(уже работает)**
2. **`nfqws2_mdig_backup_preview`** (read-only): `backup_dir`, `backup_targets`, `apply_gates`, `rollback_plan`, `nfqws2 --dry-run`; nothing applied.
3. **`nfqws2_mdig_apply_dry_apply`** (no-change, no root): readiness+dry-run+backup; temp ipset; `nfqws2 --dry-run` candidate **до** apply; `would_write` `zapret-ip.txt`/`zapret-ip6.txt`; `would_restart=false`, `would_enable_80_dns_intercept=false`, `would_change_nftables=false`, `nothing_applied=true`; `readiness_ok_for_dry_apply` vs `readiness_ok_for_real_apply`.
4. **`nfqws2_mdig_apply_readiness`** (read-only): `ok`, `blockers`, `warnings`, `service_active_before`, root/helper; `nfqws2_mdig_apply.requires`: `explicit_confirm=true`, root/helper, dry-run first, backup verify, `nfqws2 --dry-run`, `nfqws2 + mdig smoke`, `UDP53/80-dns-intercept smoke`, explicit restart, rollback; `not_gtk_wired=true`, `not_executed=true`, `nfqws2_changed=false`.
5. **Отдельно `80-dns-intercept` + `nftables`** (не в safe dry-run; `nfqws2_mdig_apply` **не включает**; `nftables_changed=false`, `would_change_nftables=false`, `would_enable_80_dns_intercept=false`): `init.d/custom.d/80-dns-intercept`; `mangle udp sport 53→NFQUEUE`, queue-bypass; ordering; `DESYNC_MARK`/`filter-mark`; `wf-filter-lan=0`/`wf-filter-loopback=0`, `wf-udp-in`; `127.0.0.53`; UDP/TCP53; no DoT/DoH; backup `nft list ruleset` + `nft -f` rollback; verify `udp_sport_53_rules`; **не автоматизировано**. (Если цель только `nfqws2+mdig` ipset — можно отложить.)
6. **REAL `nfqws2_mdig_apply`** (A2 hard-to-undo; **не GTK-wired**; `linfix-helper nfqws2_mdig_apply` / `pkexec`, `nfqws2_mdig_apply_helper`, allowlist; no arbitrary shell; `nfqws2_changed=true` только здесь после успеха):
   - **`explicit_confirm=true`**; **root/helper**; `apply_all=false`, `scope=zapret_only`, `service`, `limit∈{5,10,20}`, `restart=false` default; no silent privilege;
   - **safe dry-run FIRST** + backup prep + readiness; failed→nothing applied;
   - **backup ДО изменения** private `backup_dir/<stamp>`; snapshots `nfqws2` `config`, `ipset`, `init.d/custom.d`, `80-dns-intercept`, `zapret2.service.d`, `/etc/systemd/resolved.conf`, `/etc/resolv.conf`, `/etc/linfix/config.toml`, `nft list ruleset`, service-active; **verify readable; refuse if backup incomplete**; no history rewrite; no public;
   - `mdig` custom/system no silent fallback→temp; `nfqws2 --dry-run` candidate **перед** apply; `kws2/kws4`, TgWsProxy/CF excluded;
   - **APPLY**: `ipset/zapret-ip.txt`+`zapret-ip6.txt`+`zapret-hosts.txt`; snapshot applied; `nfqws2_changed=true`, `mdig_changed=true`; `system_dns_changed=false`, `nftables_changed=false`, `nfqws2 system DNS not changed`, `apply_all=false`; `nfqws2 --dry-run` applied;
   - **restart `nfqws2` ONLY `restart=true` + explicit**; `systemctl daemon-reload`+`restart zapret2`; `nfqws2_restart`; `nfqws2_changed=true` ONLY after real apply + verify;
   - **smoke after apply**: `nfqws2 + mdig`, `nfqws2_mdig_smoke`, `nfqws2_dry_run_applied`, UDP53/`80-dns-intercept` read-only;
   - **rollback on ANY failure**: restore `nfqws2` `config`, `ipset`, applied, `nft -f`, `custom.d`, `zapret2.service.d`, `80-dns-intercept`, resolved/NetworkManager/resolv.conf **(план; код: `config`, `ipset`, applied, `nft -f`, `custom.d`)**; `nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `rollback_executed=true`, `rollback_log`, `rollback_available=true`, `nfqws2_changed=false restored`.
7. **Verify after real apply**: `nfqws2` active; `nfqws2 --dry-run`; `nfqws2_mdig_smoke`; applied ipset; `nfqws2_changed=true` only now; `system_dns_changed=false`, `nftables_changed=false`, `apply_all=false`, `scope=zapret_only`, no raw DNS/secrets, backups private, `nfqws2 system DNS not changed`; site checks separate; rollback restores `nfqws2_changed=false`.
8. **`systemd-resolved` per-domain routing** (plan item 3; не реализовано): per-link `~domain` only Zapret→custom; `nfqws2` compat; `nfqws2_changed` отдельно; system DNS не меняется сейчас; backup/rollback + explicit + dry-run.
9. **Отдельно позднее**: `apply_all`/`system_all` system DNS (не реализовано); `mdig` custom wrapper; per-app; protocol hardening; см. пункты плана 2/5/6/7.

**Практически сейчас:** после `nfqws2_mdig_smoke=true` → `nfqws2_mdig_backup_preview` → `nfqws2_mdig_apply_dry_apply` → `nfqws2_mdig_apply_readiness` (всё no-change). Real apply — отдельно явно, не из safe dry-run.
