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

1. **Custom DNS + arbitrary domain list**, safe first: `mdig -f`, stdin, `dig`, `dns.check_provider`, `A/AAAA`; no system changes; no silent system fallback; max `5/10/20`, no `all`; output `tested_domain`, `tested_dns_server`, `dns_protocol`, `timing_ms`, `ok`, `error`. **safe `1` implemented `1.0.6` (`mdig_custom_resolve`, `mdig_dns_dry_run`, `check_provider`, `nfqws2_mdig_dry_run` `3.1`); `nfqws2`-path `scope=zapret_only`; `nfqws2_changed=false`; no raw DNS; no secrets; nothing applied. Residual `3.1` output, `3.5`, `4`, `7`.** See canonical `1`.
2. **`mdig` custom DNS wrapper**: `mdig --dns-make-query` + custom `dig`/DoT/DoH + `mdig --dns-parse-query`; packaged wrapper; no arbitrary shell from config; custom `MDIG` usage only if service explicitly uses it; `nfqws2_changed=false` until separate apply. **packaged `linfix-mdig-wrapper`, `mdig --dns-make-query`+`mdig --dns-parse-query`, pure-Python raw relay instead of `dig`/system DNS, `nfqws2_changed=false until separate apply` implemented `1.0.6`; `MDIG` not set; no arbitrary shell; no raw DNS. Residual custom `dig`+`dot`/`doh`-mdig `mdig --dns-parse-query`, raw-DNS wire/RFC8484 fallback.** See canonical `2`.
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

**Каноническая нумерация одинакова во всех документах и соответствует реальным этапам работы:** `docs/DNS-SECTION-PLAN-2026-12-02.md`, `docs/DNS-ROUTING-LAUNCH-PLAN-2026-12-03.md`, `src/linfix/data/help/dns-routing.md`. Не вводить параллельную нумерацию. Оригинальные пункты «Порядок реализации» `1`–`7` = этапы `1`–`7`; `0.` setup/инварианты; `nfqws2 + mdig` = подпункты этапа `3.`/`4.`.

**Оси/не путать (не нумеруем отдельно; не путать с этапами `1`–`7`).** (1) `linfix_only` vs `system`; (2) `global` vs `per_network`; (3) `plain`/`dot`/`doh`. Custom DNS ≠ менять system DNS; `nfqws2 + mdig` `nfqws2_changed` (`3.*`,`4.1`) ≠ `nftables_changed` (`3.5`) ≠ `system_dns_changed` (`3.6`,`5`) ≠ `apply_all` (`5`); `nfqws2` остаётся на **своём** system DNS; custom DNS только для `mdig`/`nfqws2+mdig`, не system DNS; `nfqws2` filtering `--hostlist/--ipset` отдельно. `nfqws2_mdig_smoke.ok`=rc0 `nfqws2 --dry-run`, **не** mdig IP. `kws2/kws4`, TgWsProxy/CF excluded; `limit∈{5,10,20}`; `service=zapret|zapret2`; `scope=zapret_only`; per-app (`6`) отдельно.

### `0`. Подготовка / инварианты (setup, не отдельный этап `1`)
`nothing applied`, `nfqws2_changed=false`, `mdig_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`, no silent system-DNS fallback, no raw DNS, no secrets; `nfqws2` системный DNS не меняется; `nfqws2_base=/opt/zapret2`, `qnum`. **`nfqws2` droproot `UID=2147483647`** (`0x7FFFFFFF`, `can_drop_root`); `test_list_files` `file_open_test(O_RDONLY)` `--hostlist`/`--ipset` после `setuid`; private `0700` temp нечитаем → `file_open_test` + `cannot access hostlist`; **LinFix `1.0.6 os.chmod(tmp_path,0o755)`**; baseline `nfqws2 --dry-run` без hostlist ≠ smoke; `nfqws2_changed=true` only `4.1`.

### `1`. Custom DNS + arbitrary domain list (safe first) — **safe `1` implemented `1.0.6`; residual `3.1`/`3.5`/`4`/`7`** (original `1`)

**1. Custom DNS + arbitrary domain list, safe first.** Original `docs/DNS-SECTION-PLAN-2026-12-02.md` `1`. LinFix `1.0.6`; safe.

**Implemented (safe `1.0.6`):**
- `mdig -f`, stdin, `@server`, `dig`, `dns.check_provider`, `A/AAAA`; **arbitrary valid cleaned domain list** (`dns.mdig_custom_resolve`, `linfix-mdig-wrapper`; `_clean_domain`, no wildcard, no IP-as-domain; not apps; not `kws2/kws4`-auto-filtered here; `kws2/kws4`+TgWsProxy exclusion is `nfqws2`-path `3.1`, not stage `1` raw);
- **no system changes**; no silent system-DNS fallback; **no silent custom→system**; no silent downgrade; no raw DNS persisted; no secrets; no arbitrary shell; nothing applied;
- **no `all`; `max 5/10/20`** for `nfqws2_mdig_dry_run`/`mdig_dns_dry_run` (`limit`); **`max_domains` cap `MDIG_MAX_DOMAINS=20`** for raw `mdig_custom_resolve`/wrapper; `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`, `raw_dns_saved=false`, `apply_all=false`, `nothing_applied=true`;
- **output contract `tested_domain`, `tested_dns_server`, `dns_protocol`, `timing_ms`, `ok`, `error`** (real `time.monotonic`, not fake; `dns_server` kept for compatibility; per-domain `results[]`; `mdig_custom_resolve`, `mdig_dns_dry_run`, `check_provider`, `mdig_wrapper`);
- `nfqws2 + mdig` `nfqws2_mdig_dry_run` `3.1` safe (`nfqws2_mdig_smoke.ok`=rc0 NOT IP, `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`, `1.0.6 os.chmod`, `nfqws2_changed=false`) — **separate `scope=zapret_only`, `kws2/kws4`+TgWsProxy/CF+telegram excluded**; `nfqws2` own system DNS; `nfqws2_changed=false until separate apply` (`4.1`); `nfqws2` filtering `--hostlist/--ipset` separate.

**Остаток (не блокирует безопасную часть; см. `3.1`,`3.5`,`4`,`7`):** `nfqws2_mdig_dry_run.output` не равен stage-`1` output (`mdig_custom_dry_run` subset; `nfqws2_mdig_smoke`,`mdig_system_smoke`); `nfqws2`-path `scope=zapret_only` + exclusions; `tested_domain` top-level `null` for multi (`results[]`); `dns_protocol` mdig-channel `plain` (`dot`/`doh` отдельно `check_provider`, no silent); `nfqws2_changed=true` only `4.1`; `nfqws2` system DNS not changed.

### `2`. `mdig` custom DNS wrapper — **packaged safe `2` implemented `1.0.6`; residual `dig`/`dot`/`doh`-mdig + raw-DNS fallback; `nfqws2_changed=false until `4.1`** (original `2`)

**2. `mdig` custom DNS wrapper.** Original `docs/DNS-SECTION-PLAN-2026-12-02.md` `2`. LinFix `1.0.6`; safe. Builds on `1`.

**Implemented (safe `1.0.6`):**
- official **`mdig --dns-make-query=<domain> [--family=4|6]`** + **`mdig --dns-parse-query`** (`mdig --family=4|6|46`, `@server`, `+tcp`);
- `mdig --dns-make-query | <arbitrary custom transport> | mdig --dns-parse-query`; **custom transport** = pure-Python raw plain-DNS relay `_send_plain_dns` to explicit IP server, **instead of `dig`/system DNS**, no silent system-DNS fallback, no silent downgrade, no raw DNS persisted/returned, raw in memory only; `dns_protocol=plain`, `dns_port=53`, `tcp`, no system change; truncated UDP→TCP once (no system fallback);
- **packaged wrapper** `linfix-mdig-wrapper` (`src/linfix/mdig_wrapper.py`, `[project.scripts]`, `python3 -m linfix.mdig_wrapper`, `linfix-mdig-wrapper/v1`); `mdig_make_query`, `mdig_parse_query`, `send_plain_dns`, `mdig_custom_resolve`, `check_provider`; arbitrary domains, `-f`, stdin, no `all`, cap ≤20, explicit IP `--server`, `--mdig`, `--tcp`, `--schema`; **no arbitrary shell from config**; **`MDIG` not set**; custom `MDIG` **only if a service explicitly uses it** (LinFix does not); **`nfqws2_changed=false until separate apply` (`4.1`)**; `mdig_changed=false`, `system_dns_changed=false`, nothing applied; no `nfqws2` change/restart;
- `dns.check_provider(plain|dot|doh, no fallback)` separate; `dns_protocol=plain|dot|doh`, `dig`, no silent downgrade/fallback; **not silently combined with mdig `--dns-parse-query`.**

**Остаток:** `mdig --dns-make-query` + **custom `dig`** + `mdig --dns-parse-query`, **`dot`/`doh` inside mdig-channel + `mdig --dns-parse-query`**, **raw DNS wire/RFC8484 fallback if `dig` unavailable** не добавлены (`dig` not used in `mdig_custom_resolve`; pure-Python relay; `dot`/`doh` отдельно `check_provider`, no fallback); `nfqws2` DNS extraction plain UDP53 (`3.5`); `nfqws2_changed=true` only `4.1`.

### `3`. Zapret-only `nfqws2` integration (`nfqws2 + mdig`) (original `3`; safe → `3.5`,`3.6`)
`nfqws2 + mdig` smoke not only `dig`; `nfqws2_changed=false` until `4.1`; per-domain Zapret-only; `mdig` custom for hostlist; `kws2/kws4`, TgWsProxy/CF excluded. **Подэтапы (реальный порядок):**

- **`3.1` `nfqws2_mdig_dry_run`** (safe; **работает**; `nothing applied`; no root; `nfqws2_changed=false`): baseline `nfqws2 --dry-run`; `nfqws2_mdig_smoke` temp; `mdig --family=46`→temp; `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`; read-only `80-dns-intercept`/UDP53; custom `mdig_dns_dry_run`. `1.0.6 os.chmod(tmp_path,0o755)`. (GTK `⏳ Safe dry-run nfqws2 + mdig`.)
- **`3.2` `nfqws2_mdig_backup_preview`** (read-only; `nothing_applied=true`): `backup_dir`, `backup_targets`, `apply_gates`, `rollback_plan`, `nfqws2 --dry-run`; `backup_root` not created; `nfqws2_changed=false`. (GTK `⏳ backup preview nfqws2 + mdig`.)
- **`3.3` `nfqws2_mdig_apply_dry_apply`** (**no-change**, no root; `nothing_applied=true`): readiness+dry-run+backup; temp ipset; `nfqws2 --dry-run` candidate **до** apply; `would_write` `zapret-ip.txt`/`zapret-ip6.txt`; `would_restart=false`, `would_enable_80_dns_intercept=false`, `would_change_nftables=false`; `readiness_ok_for_dry_apply` vs `readiness_ok_for_real_apply`; root-only blocker excluded; `nfqws2_changed=false`. (GTK `⏳ dry-apply nfqws2 + mdig`.)
- **`3.4` `nfqws2_mdig_apply_readiness`** (read-only; `not_gtk_wired=true`, `not_executed=true`, `nfqws2_changed=false`): `ok`, `blockers`, `warnings`, `service_active_before`, root/helper; `nfqws2_mdig_apply.requires`: `explicit_confirm=true`, root/helper, dry-run first, backup verify, `nfqws2 --dry-run`, `nfqws2 + mdig smoke`, `UDP53/80-dns-intercept smoke`, explicit restart, rollback. (GTK `⏳ readiness nfqws2 + mdig`.)
- **`3.5` `80-dns-intercept` + `nftables` nfqws2 DNS extraction** (separate; NOT safe dry-run; `nfqws2_mdig_apply` **not enable**; `nftables_changed=false`, `would_change_nftables=false`, `would_enable_80_dns_intercept=false`, `nftables_changed=false`; read-only `_audit_80_dns_intercept`; **not implemented**): `init.d/custom.d/80-dns-intercept`; `mangle udp sport 53→NFQUEUE`, queue-bypass; ordering; `DESYNC_MARK`/`filter-mark`; `wf-filter-lan=0`/`wf-filter-loopback=0`, `wf-udp-in`; `127.0.0.53`; UDP/TCP53; no DoT/DoH; backup `nft list ruleset` + `nft -f`; verify `udp_sport_53_rules`. (If only `nfqws2+mdig` ipset, can defer.)
- **`3.6` `systemd-resolved` per-domain `~domain` routing** (plan `3`; **not implemented**; system DNS not changed): per-link `~domain` only Zapret→custom; NOT `~.`, NOT global, NOT per-app; `nfqws2` compatible; `nfqws2_changed=false`; backup/rollback + explicit + dry-run; `nfqws2_mdig_apply` not perform.

### `4`. Safe `nfqws2` apply (original `4`; `nfqws2_changed=true` ONLY after real apply + verify; backup/rollback; explicit)
**safe `3.1`–`3.4` + `3.5` prep first.** Backup current `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager; dry-run; explicit confirmation; restart explicit; rollback; service validation.

- **`4.1` `nfqws2_mdig_apply` REAL `nfqws2 + mdig`** (A2 hard-to-undo; **NOT GTK-wired**; `nfqws2_mdig_apply_helper`, `linfix-helper nfqws2_mdig_apply`/`pkexec`, allowlist; no arbitrary shell; `nfqws2_changed=true` only here after success + verify + smoke + rollback; **not executed**): **`explicit_confirm=true`**; **root/helper**; `apply_all=false`, `scope=zapret_only`, `service`, `limit∈{5,10,20}`, `restart=false` default; safe dry-run FIRST + readiness + backup prep; **backup ДО изменения + verify readable; refuse if incomplete** (`nfqws2` `config`, `ipset`, `custom.d`, `80-dns-intercept`, `zapret2.service.d`, `/etc/systemd/resolved.conf`, `/etc/resolv.conf`, `/etc/linfix/config.toml`, `nft list ruleset`, service-active, applied; no history rewrite; no public); `mdig` no silent fallback; `nfqws2 --dry-run` candidate **перед**; write `ipset/zapret-ip.txt`+`zapret-ip6.txt`+`zapret-hosts.txt`; `nfqws2_changed=true`, `mdig_changed=true`, `system_dns_changed=false`, `nftables_changed=false`, `nfqws2 system DNS not changed`, `apply_all=false`; `nfqws2 --dry-run` applied; **restart `nfqws2` ONLY `restart=true`+explicit**; `systemctl daemon-reload`+`restart zapret2`; `nfqws2_changed=true` ONLY after real apply+verify; smoke `nfqws2 + mdig` + UDP53/`80-dns-intercept`; **rollback on ANY failure + restored `nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `rollback_executed=true`, `rollback_log`, `rollback_available=true`, `nfqws2_changed=false restored`** (code restores `config`,`ipset`,applied,`nft -f`,`custom.d`; roadmap resolved/NetworkManager/resolv.conf).
- **`4.2` verify after real apply**: `nfqws2` active; `nfqws2 --dry-run`; `nfqws2_mdig_smoke`; applied ipset + `zapret-hosts.txt`; `nfqws2_changed=true` only now; `system_dns_changed=false`, `nftables_changed=false`, `apply_all=false`, `scope=zapret_only`, no raw DNS/secrets, backups private, `nfqws2 system DNS not changed`; site checks separate; rollback restores `nfqws2_changed=false`.

### `5`. Risky `apply_all` / `system_all` (original `5`; `apply_all=false`; **not implemented**)
system DNS; `nmcli`/`systemd-resolved`, IPv4+IPv6, `ignore-auto-dns`, `127.0.0.53`, VPN/captive; backup/rollback; explicit; default off; no silent; `system_dns_changed`, `nfqws2_changed` separate. Not `nfqws2 + mdig` `4.1`.

### `6`. Per-app DNS (original `6`; **not implemented**; not `3.6`)
app discovery + domain extraction + secret-safe; namespaces/unshare/proxy; `nftables` uid/gid/cgroup + `TPROXY`; `nfqws2` per-app not native; exclusions TgWsProxy; backup/rollback + tests.

### `7`. Optional protocol hardening (original `7`; **not implemented**)
`dns_protocol=plain|dot|doh`, `DNSSEC`, `bootstrap`, `tls_name`, endpoint validation; no silent downgrade/fallback; raw DNS wire/RFC8484 fallback; `nfqws2` DNS extraction plain UDP53 (`3.5`).

**Текущая позиция:** `0`✅; `1` safe `1.0.6` (residual `3.1`/`3.5`/`4`/`7`); `2` packaged safe `1.0.6` (residual `dig`/`dot`/`doh`-mdig + raw-DNS fallback); `3.1`✅; `3.2`,`3.3`,`3.4`✅ safe read-only/no-change; `3.5`❌ read-only audit; `3.6`❌; `4.1` реализован, not executed, `not_gtk_wired`; `4.2`❌; `5`,`6`,`7`❌. **Практически сейчас:** `3.1`→`3.2`→`3.3`→`3.4` (no-change); затем `3.5`; затем `4.1` separate явно; затем `4.2`. `nothing applied`, `nfqws2_changed=false`, `apply_all=false`, `scope=zapret_only`.
