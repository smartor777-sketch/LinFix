# План работ LinFix

Обновлено: 2026-12-25
Статус: живой документ

Здесь собраны планы работ LinFix: что уже сделано по GGC-диагностике,
задачи по GGC и CF-проверкам, а также структурированный план улучшений по
итогам разбора NetFix v1.2.1. Технические детали — в
`docs/GGC-SCAN-ANALYSIS-2026-12-13.md` и `docs/NETFIX-1.2.1-REVIEW.md`.

---

## 1. Сделано

### 1.1. Прототип GGC-диагностики

Коммит: `0922e49 Add read-only GGC cluster diagnostics (linfix youtube ggc)`.

**`src/linfix/ggc.py`** — read-only модуль:

- `fetch_mapping()` / `parse_mapping()` — запрос и разбор ответа
  `redirector.googlevideo.com/report_mapping?di=no` (включая вариант с `&gt;`);
- `cluster_to_sn()` — преобразование кода кластера в `sn`-метку (алгоритм
  `tools/conv.py` из `lennylxx/ipv6-hosts`, MIT);
- `node_candidates()` — имена `rrN---sn-<label>.googlevideo.com` и запасные
  `rrN.<cluster>.googlevideo.com`;
- `probe_node()` — проверка узла:
  - системный DNS (A + AAAA);
  - при пустом ответе — DoH Cloudflare (A + AAAA);
  - TCP 443;
  - TLS-хендшейк с SNI исходного имени;
- статусы узла: `tls_ok`, `tcp_only`, `dns_only`, `no_dns`;
- `probe_report()` — параллельная проверка `rr1…rrN`, итоговые счётчики
  `total`, `reachable`, `dns_ok`.

Гарантии модуля: ничего не пишет в систему, не меняет конфиги, DNS, hostlist
и `/etc/hosts`; при недоступном redirector возвращает `ok=false` и ошибку.

**CLI** — `src/linfix/cli.py`:

```bash
linfix youtube ggc
linfix youtube ggc --json
linfix youtube ggc --timeout 5 --nodes 10
```

- read-only, в отчёте всегда `read_only=true`, `applied=false`,
  `changed=false`, `system_dns_changed=false`;
- код возврата `0` — mapping получен и хотя бы один узел прошёл TLS;
  `5` — mapping недоступен или ни один узел не прошёл TLS.

**Тесты** — `tests/test_ggc.py`, 19 тестов:

- разбор форматов ответа, `&gt;`, ответа без IP, ошибок;
- `lclgaa-ah → ajab55-5i`, `lga25s86 → ab5l6nrd`;
- имена с `sn` и без, fallback на имя кластера при отказе DNS;
- статусы `tls_ok`, `tcp_only`, `dns_only`, `no_dns`;
- ошибка mapping и ограничение числа узлов.

**Документация** — `docs/GGC-SCAN-ANALYSIS-2026-12-13.md`: разбор исходного
`ggc_scan_fixed.bat`, почему это проверка DNS, а не ICMP, что полезно LinFix
и чего делать не стоит.

### 1.2. Проверки

- `PYTHONPATH=src python3 -m unittest tests.test_ggc -v` — 19 тестов, OK.
- `tests.test_youtube`, `tests.test_videocheck`, `tests.test_netdiag` —
  57 тестов, OK.
- `compileall` для `ggc.py`, `cli.py`, `test_ggc.py` — OK.
- Живой запуск `linfix youtube ggc`: redirector вернул
  `Connection reset by peer`; команда корректно отдала `ok=false` и код `5`,
  без трейсбека.

### 1.3. Известные ограничения прототипа

- mapping-эндпоинт может быть недоступен в конкретной сети;
- если системный DNS вернул адреса, DoH не запрашивается (не диагностируется
  подмена DNS);
- проверяется только TLS-хендшейк, без HTTP/2 и реального видеопотока;
- найденные `rrN` пока не используются как fallback-кандидаты в подписанных
  URL;
- в GUI и `doctor` GGC-проверка не встроена.

---

## 2. Задачи по GGC-диагностике

### GGC-01. Вердикт GGC в проверке видео

**Зачем:** отличить «локальный узел недоступен» от «узел работает, но видео
ломает desync/DPI».

**Где:** `src/linfix/videocheck.py`, `tests/test_videocheck.py`.

**Что сделать:**
- при неудаче `probe_video()` (или по отдельному флагу) запускать
  `ggc.probe_report()` с коротким таймаутом;
- добавлять в `detail`/отчёт пояснение:
  - `tls_ok == 0` → «узлы GGC недоступны — смена стратегии вряд ли поможет»;
  - `tls_ok > 0`, но видео не идёт → «узлы доступны, похоже на DPI/desync»;
- не ломать существующий формат `VideoProbe`: новые поля только
  опциональные/дополнительные.

**Готово, когда:** существующие тесты `videocheck` проходят; новые тесты
покрывают оба вердикта при замоканном `ggc`.

### GGC-02. Проверка в `doctor`

**Зачем:** показать GGC-состояние в общей диагностике.

**Где:** `src/linfix/doctor.py`, `tests/test_doctor.py`.

**Что сделать:**
- отдельный `Check` `ggc.reachable`:
  - mapping получен, есть `tls_ok` → `PASS` (кластер, N/M узлов);
  - mapping получен, `tls_ok == 0` → `WARN`;
  - mapping недоступен → `WARN` с понятной причиной, не `FAIL`;
- не замедлять `doctor` по умолчанию: короткий таймаут или выполнение только
  по явному запросу/в отдельном потоке.

**Готово, когда:** `doctor` не падает без сети; тесты на три исхода.

### GGC-03. GUI: блок «GGC» в «Диагностике»

**Зачем:** сделать проверку доступной без CLI.

**Где:** `src/linfix/gtk/screens/doctor.py`, локали
`src/linfix/data/locale/{ru,en}/LC_MESSAGES/linfix.po` (+ пересборка `.mo`),
`tests/test_gtk.py`.

**Что сделать:**
- кнопка «Проверить GGC» рядом с проверкой видео;
- таблица/строки: кластер, подсеть, `sn`, статус и TLS-задержка по `rrN`;
- выполнение в фоне, без блокировки UI;
- тексты через `_()`.

**Готово, когда:** кнопка работает при запущенном GUI; `test_gtk` проходит;
русские и английские строки добавлены в оба `.po`.

### GGC-04. `rrN` как дополнительные fallback-кандидаты

**Зачем:** расширить запасные узлы для `videocheck` за пределы `mn[1]` из
параметров ссылки.

**Где:** `src/linfix/videocheck.py`, `src/linfix/ggc.py`,
`tests/test_videocheck.py`.

**Сначала исследование:** проверить на реальных подписанных URL, что замена
хоста на `rrN---sn-...` или `rrN.<cluster>...` не ломает подпись/выдачу.
Если работает нестабильно — оставить только диагностикой.

**Готово, когда:** есть воспроизводимый тест/эксперимент; fallback не
включается по умолчанию без подтверждения.

### GGC-05. DoH-сравнение для диагностики DNS

**Зачем:** отличать «имя не существует» от «локальный DNS не отдаёт адрес».

**Где:** `src/linfix/ggc.py`, тесты.

**Что сделать:**
- опция `compare_doh=True` (или отдельный флаг CLI), чтобы запрашивать DoH
  даже при непустом системном ответе;
- в отчёте показывать расхождение `dns_system` и `dns_doh`.

**Готово, когда:** опция выключена по умолчанию, тесты покрывают расхождение.

### GGC-06. Кеш и офлайн-поведение

**Зачем:** не дёргать redirector при каждом открытии раздела.

**Ограничение:** не сохранять сырой DNS и лишние сетевые данные; принципы
`no raw DNS persistence` и `no silent` остаются.

**Вариант:** кеш только в памяти процесса на короткий TTL; в файл — не
писать, пока не будет явной необходимости.

### GGC-07. Тесты CLI и документации

- добавить тест парсинга `linfix youtube ggc --json` (через `cli.main` с
  замоканным `ggc.probe_report`);
- проверить коды возврата `0`/`5`;
- при интеграции обновить README и `docs/GGC-SCAN-ANALYSIS-2026-12-13.md`.

---

## 3. Задачи по CF-проверкам

### CF-01. Кнопка «Проверить все CF-хосты»

**Зачем:** сейчас GUI проверяет CF-домены только по `kws2`/`kws4`
(`cfdomains.test_domains`), а «Проверить профиль CF» — только по `kws2`.
Хосты `kws1`, `kws3`, `kws5` и `kws203` не проверяются, хотя в hostlist
профиля CF лежат все 120 пар (20 доменов × 6 хостов). При подозрении на
конкретный DC нужна полная картина.

**Где:** `src/linfix/cfdomains.py`, `src/linfix/gtk/screens/domains.py`,
локали `src/linfix/data/locale/{ru,en}/LC_MESSAGES/linfix.po` (+ пересборка
`.mo`), `tests/test_cfdomains.py`, `tests/test_gtk.py`.

**Что сделать:**
- кнопка «Проверить все CF-хосты» в режиме «Ротация» рядом с «Тест всего
  списка»;
- проверять все домены выбранного источника × `kws1`…`kws5`, `kws203`
  (120 пар для 20 доменов), параллельно, с прогрессом/отменой;
- результат показывать в таблице: по домену `OK`/`FAIL` и список упавших
  хостов в «Детали»; при необходимости — сводку по хостам;
- не запускать автоматически, ничего не менять в конфигах — только чтение;
- существующие кнопки и их поведение (`kws2`/`kws4` для быстрых тестов)
  сохранить.

**Готово, когда:** кнопка доступна в GUI, проверка идёт без блокировки окна,
тесты покрывают выбор хостов и обновление статусов, локали ru/en обновлены.

---

## 4. Улучшения по итогам анализа NetFix v1.2.1

Источник: `docs/NETFIX-1.2.1-REVIEW.md` (разделы 1–14 — анализ и
обоснования). Ниже — перенесённый оттуда структурированный план.

### Блок 1. Единая «Диагностика доступности»

**Текущая основа LinFix:** `netdiag`, `netdiag_history`, `sitecheck`, `doctor`, `proxyprobe`, `videocheck`, `mtufix`, `check_provider`, логи и история проверок.

1. **Сделать единый диагностический экран.**
   Объединить `netdiag`, `sitecheck`, `doctor`, `check_provider` и логи в один отчёт: что проверено, что не проверено, что блокируется, какие проверки пропущены и какие действия можно предложить.

2. **Сохранить и расширить проверки Telegram.**
   Оставить проверку пяти Telegram-датацентров по портам `443`, `80`, `5222`, базовых узлов интернета, DNS, медиа, TgWsProxy и текущего статуса Zapret. Показывать задержки, причины ошибок, отдельные результаты по DC/портам и итоговый вердикт.

3. **Добавить диагностику Discord.**
   Проверять доступность gateway, API, media, TCP и ограниченный набор UDP-портов. Явно отличать «UDP отвечает» от полноценной проверки голосового звонка, если реальная проверка голосового протокола не реализована.

4. **Расширить проверку DPI / SNI.**
   Проверять доступность того же IP с настоящим SNI и с нейтральным SNI, отличать `RST`, `timeout`, ошибку и успешное соединение, определять `SniBlock`, использовать `sitecheck` для произвольного домена. Не выдавать проверку handshake за проверку корректности сертификата.

5. **Проверять реальный контент, а не только доступность.**
   Добавлять параллельные проверки популярных сервисов, время ответа, HTTP status, загрузку страницы, body / media, `H2`, `256 KiB`, YouTube video / speed, Discord, Telegram, `ChatGPT`, `Gemini`, `YouTube`, `Discord`, `Telegram`, `Rutracker`, `CF`. Результаты `Ok`, `Limited`, `Fails` сопровождать понятной причиной.

6. **Выводить собранные, но сейчас не показанные поля.**
   Показывать `DnsResult`, `DpiResult`, `BlockType`, `Recommendations`, `Discord`, `Media`, `Udp`, подробности по DNS/SNI, вердикты и рекомендации. Не ограничиваться только кратким summary.

7. **Сохранять историю диагностики.**
   Хранить время, сеть, провайдера, текущую стратегию, результаты по проверкам и рекомендациям, чтобы можно было сравнивать состояние до и после изменений.

---

### Блок 2. DNS: защита, provider scoring, custom DNS, catalog

**Текущая основа LinFix:** `system`, `custom`, `plain`, `dot`, `doh`, `KNOWN_PROVIDERS`, `CUSTOM_PROVIDER`, `mdig`, `nfqws2 + mdig`, `check_provider`, `mdig_custom_resolve`, `apply_system_dns_x`, `apply_system_dns_x_rollback`, `sitecheck`.

1. **Добавить отдельную проверку DNS-подмены.**
   Добавить статус `nxdomain_spoofed` / `spoofed`, проверку `NXDOMAIN`, `RCODE`, `authoritative`, `authority`, random transaction id, повторы, `NoAnswer`, `Ok`, `Error`; отличать нет ответа, заблокированный DNS, NXDOMAIN и намеренную фильтрацию.

2. **Проверять DNS через разные источники.**
   Сравнивать system DNS с защищённым reference DNS, DoH и `1.1.1.1`, known-existing + known-NXDOMAIN + random `.invalid`, A + AAAA, отдельные результаты по доменам и провайдерам.

3. **Оценивать DNS provider по сервисам.**
   Добавить per-service `DnsServiceCheck`: `YouTube`, `Discord`, `Telegram`, `ChatGPT`, `Gemini`, optional custom. Проверять resolve, NXDOMAIN, unusable address, `RCode`, timeout, `HTTP 403`, `429`, `451`, `5xx`, успех; результаты `Ok / Limited / Fails`; различать DNS-ошибку, блокировку самого сервиса и запрет со стороны сервиса.

4. **Улучшить custom DNS.**
   Оставить текущие IPv4 + IPv6 custom servers, `plain`, `dot`, `doh`, real `A` / `AAAA`, `mdig`, `check_provider`, `custom_last_check`; добавить export / import списков custom DNS, лимиты, duplicate checks, safe validation, schema version, rollback.

5. **Рассмотреть signed revisioned DNS catalog.**
   Добавить обновляемый каталог DNS-провайдеров: `name`, `description`, `primary`, `secondary`, `primary6`, `secondary6`, `doh`, `revision`, `schemaVersion`, `tags` (`ai`, `family`, `adblock`, `fast`, `private`, `doh`, `unstable`); checksum / optional signature, safe source fallback, cache, no downgrade, no auto-apply, explicit user selection.

6. **Усилить применение системного DNS.**
   Оставить текущие backup + rollback + verify + no-silent invariants. Добавить `FallbackDNS` handling, `ignore-auto-dns`, `DNS=X`, `~.`, `DNSStubListener`, `nmcli`, `resolvectl`, `systemd-resolved`, NetworkManager / ifupdown paths, проверку `system_dns_changed`, `nfqws2 system DNS not changed`, `apply_all=false`, `scope=zapret_only`.

7. **Per-site DNS + Zapret apply.**
   Добавить per-site DNS checks, `nfqws2 + mdig`, `dry-run`, `apply`, `ipset`, `hostlist`, per-site exclusion, `no silent`, `no raw DNS`, `no secrets`, backup + restart + verify + rollback.

---

### Блок 3. Conflict scan + проверка среды

**Текущая основа LinFix:** `doctor`, `detect_zapret`, `find_nfqws_processes`, `vpn_interfaces`, `nft`, `nfqueue`, `blockcheck`, `nfqws2`, `mdig`, `nft` checks, `stray_processes`.

1. **Добавить read-only scan конфликтов.**
   Найти `GoodbyeDPI`, `ByeDPI`, `SpoofDPI`, `WARP`, `v2rayN`, `xray`, `Happ`, `Mihomo`, `Hiddify`, `Amnezia`, `Outline`, `Clash`, `Vanguard`, `ZapretGUI`, `Ricochet`, `ExitLag`, `NoPing`, `WTFast`, `Neko*`, `Throne`, другие `nfqws`, `nfqws2`, Zapret, `TgWsProxy`, VPN. Показывать process name, PID, exe path, service name, hint; **не убивать чужие процессы**.

2. **Проверять совместимость Zapret2.**
   Проверить версию `nfqws2`, `lua_compat_ver`, `blockcheck2`, required Lua scripts, required blobs, `nfqws2 --dry-run`, syntax, `mdig`, `nft`, `nfqueue`, `fwmark`, `qnum`, `nftables`, systemd, `zapret2`, `ipset`, `hostlist`, `in-range`, `out-range`, `payload`, `name`, `new`, `final`, `templates`, `imports`.

3. **Проверять `TCP timestamps`.**
   Показывать `sysctl net.ipv4.tcp_timestamps`, объяснять зависимость стратегий с `tcp_ts`, `tcp_ts_up`, `tcp_seq`, `tcp_ack`, `ip_id`; предлагать `sysctl -w` только после явного подтверждения.

4. **Проверять порядок профилей.**
   Показывать first matching profile, which profile handles domain/IP/port, included / excluded domains / IP, `ipset`, `hostlist`, `GameFilter`, `IPSet`, `payload`, `filter`, `in-range`, `out-range`, `name`, `new`, `final`, current generated `NFQWS2_OPT`, backup location.

5. **Проверять TgWsProxy.**
   Отдельно показывать enabled setting, actual running state, listening address / port, `proxy` link, secret hidden, `CF-домены`, `H2`, `WS`, `CF memory`, `remember` / `recall`, `order`, `failed`, `check`, `rotation`, source, restart status; режим `disable TLS for CF proxy`, если поддерживается runtime.

---

### Блок 4. Защита от зависаний и надёжное тестирование

**Текущая основа LinFix:** `blockcheck`, `_LineReader`, `_stop_group`, `blockcheck_stop`, `stray_processes`, `lock`, `scan_in_progress`, `timeout`, `cancel`, `applystrategy`, `verify_candidates`, backup + restore.

1. **Добавить watchdog для `blockcheck2`.**
   Контролировать `silence_limit`, `first_item_limit` / `first_config_limit`, `output_drain_limit`, total timeout, per-domain timeout, per-profile timeout. При зависании останавливать только собственные процессы, kill process tree, `killpg`, очищать test `nfqws2`, `nft`, lock, temp files, stray test process; восстанавливать сервис и исходный config.

2. **Не терять частичные результаты.**
   Сохранять `output`, `partial_results`, `streamed`, `works_without_bypass`, found candidates, `hung` reason, `event`, `logs`, `check_domain`, progress, `status`, `error`; отмечать, что результат неполный, а не считать его успешным.

3. **Расширить проверку кандидатов.**
   Проверять не только `lua-desync`, а **всё состояние профиля**: filters, ports, payload, in/out range, hostlist, ipset, excludes, `name`, `new`, `final`, `lua-init`, `lua-desync`, `multi-profile`, first matching order, `nfqws2` syntax, real body, media, regression, `blockcheck2`, restart + rollback + restore.

4. **Добавить hang / failure logs.**
   Сохранять `ServiceDebugLog`, `config_test.log`, `event`, `blockcheck.output`, `partial`, `hung`, `restore`, `rollback`, `error`, `result`, `support`; UI показывает кнопки `Cancel`, `Stop`, `Retry`, `Report`.

---

### Блок 5. Support bundle

1. **Создать одну кнопку `Сохранить отчёт`.**
   Собрать `doctor`, `netdiag`, `sitecheck`, `blockcheck.output`, logs LinFix / Zapret2 / TgWsProxy, `systemctl`, `journal`, `nft`, `nftables`, `ss`, `ip`, `nfqws2`, `mdig`, version, `lua_compat_ver`, current profile, sanitized args, sanitized config, hostlist stats, DNS snapshot, conflicts, app status, `BlockType`, `Recommendations`, `error`, `event`, `netdiag_history`.

2. **Сделать sanitization.**
   Скрыть secrets, proxy secret, passwords, keys, raw DNS, hostnames if needed, user home, username, personal data, `FallbackDNS`, custom DNS secrets; **no arbitrary shell**, **no secrets**, **no raw DNS**; no secrets in logs / event / backup notes; safe output file; ready-to-send report.

3. **Разделить `Copy`, `Save`, `Clear logs`.**
   Добавить copy / save report, combined logs, clear logs, export diagnostic JSON, safe Markdown / ZIP report; указывать, что очищается и что сохраняется.

---

### Блок 6. Sandbox-тестирование новых Zapret-стратегий

**Цель:** перед добавлением по умолчанию проверять новые профили отдельно, на test domains, с backup + rollback.

1. **Создать test harness.**
   Сравнивать current LinFix, current `ALT9`, `ALT11`, `QUIC drop`, `ALT14`, `FAKE TLS AUTO ALT4`, `GooglevideoWS`, `quic_upgrade`, `circular`, `Flowseal`, converted Flowseal profiles, `ws-disorder`, `ws-disorder2`, `ws-fake`, `wssize`, `fake`, `multidisorder`, `multisplit`, `udplen`, `send`, `syndata`, `fakedsplit`, `hostfakesplit`, `ip_id`, `tcp_*`, `seqovl`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`, `Lua blobs`. Только test-only, **nothing applied by default**, explicit confirmation, backup + rollback, first matching profile preserved, regression checks.

#### Отдельные стратегии

2. **`ALT14`.**
   Портировать **многопрофильную** стратегию, а не один `multidisorder`. Проверить `Domain Quic`, `Discord`, `Discord Media`, `YouTube`, `Domain TLS`, `IP Quic`, `IP TLS`, `GameFilter`, `fake`, `multidisorder`, `multisplit`, `udplen`, `send`, `syndata`, `stun2`, `tls_sochi_park`, `quic_google*`, `fake_default_tls`, `ACTIVE_*`, `ip_id`, `tcp_ts`, `tcp_ack`, `tcp_seq`, `midsld`, `sld`, `endhost`, `midsld-1`, `midsld+2`, `sld+2`, `sld+3`. Сначала измерить; не считать upstream `+30%` результатом LinFix.

3. **`FAKE TLS AUTO ALT4`.**
   Протестировать `fake`, `multisplit`, `multidisorder`, `send`, `syndata`, `quic_upgrade`, `hostfakesplit`, `fakedsplit`, `udplen`, `payload=all`, `tls_mod`, `sni`, `dupsid`, `rnd`, `tls_clienthello_*`, `quic_initial_*`, `fake_default_tls`, `zero4`, `gz`, `tls_google*`, `tls_sferum`; проверить TLS1.2 / TLS1.3, QUIC, real body, regression.

4. **`GooglevideoWS`.**
   Добавить **optional** separate `googlevideo.com`, disabled / `ws-disorder` / `ws-disorder2` / `ws-fake`. Проверить `wssize`, `wssize_compensate`, `wssize_first_retry`, `wssize:wsize=1:scale=1`, `multidisorder`, `fake`, `gz`, `scale`, `wsize`, `forced_cutoff`, `ipcache-hostname`, `wf-tcp-empty`, `payload`, `in-range`, `out-range`; vendor Flowseal Lua + required blobs + license + NOTICE. **Проверка реального видео уже есть:** `videocheck.probe_video`, `probe_report`, `check_youtube_video`, `api.test_youtube_profiles`, `helper.action_youtube_test`, GUI `check_youtube_video`, `test_youtube_profiles`; `ALT9` / `ALT11`, real stream `128 KiB`, `first_byte_ms`, `speed_kbps`, fallback, `apply_best`, restore original / apply best. Основное дополнение — **добавить `GooglevideoWS` как candidate/profile**, переиспользовать checking machinery, добавить его в `profiles` list; не создавать видео-проверку заново. Проверять real video + speed + no regression, не только доступность страницы. Сохранить `QUIC drop` как отдельный explicit emergency mode; сначала тестировать `ws-disorder`. Предупредить о возможном падении скорости.

5. **`quic_upgrade`.**
   Отдельно проверить QUIC v1 Initial → extra synthetic QUIC v2 attempt, `quic_v1`, `quic_v2`, `DCID`, `SCID`, `header`, `padding`, `rawsend`, coexistence original v1 + extra v2, `replay_first`, `payload`, `UDP`, QUIC service behavior; `nfqws2` version + Lua compatibility; side effects.

6. **`circular`.**
   Test-only per-host adaptive switching. Проверить `strategy=1..N`, no gaps, `final`, per-host state, `automate_host_record`, `automate_conn_record`, `standard_failure_detector`, `standard_success_detector`, incoming `RST`, HTTP `302` / `307`, retransmissions, UDP in/out, `inseq`, `maxseq`, `retrans`, `maxtime`, `fails`, `reset`, `hostkey`, `nld`, `key`, rate / scope; сравнить packet-level auto-switching с external `SiteProbe`, body checks, `sitecheck`, `check_site`, real video. Не включать silently.

#### Тестовая матрица

7. **Обязательные сценарии.**
   `YouTube`, real video + speed + preview, `googlevideo`, `YouTube API + GGC + ytimg + gstatic`, `Discord`, `Telegram`, `CF`, `Rutracker`, `HTTP`, `HTTPS`, `TLS`, `QUIC`, `UDP`, `H2`, full page, `body 256 KiB`, `already-working sites`, no regression, no hangs, no collateral damage, restart + rollback + restore, no-network, conflict, rate-limit, profile order.

8. **Портирование `.bat`.**
   Конвертировать `winws2.exe`, `.bat`, `%BIN%`, `%LISTS%`, `%LUA%`, `BIN`, `LISTS`, `LUA`, `CRLF`, Windows service, Windows paths, `GameFilter`, `IPSet`, `templates`, `imports`, `name`, `new`, `final`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`, `filter`, `lua-init`, `lua-desync`, `winws2` → `nfqws2`, WinDivert → nft/NFQUEUE. **Не копировать verbatim**; verify `lua-desync`, `lua-init`, `payload`, `filter`, `hostlist`, `ipset`, `excludes`, `name`, `new`, `final`, `templates`, `imports`, `send`, `syndata`, `fakedsplit`, `multidisorder`, `multisplit`, `hostfakesplit`, `udplen`, `wssize`, `quic_upgrade`, `circular`, `stun2`, `tls_sochi_park`, `quic_google*`, `ACTIVE_*`, `zero4`, `gz`, `fake_default_tls`, `tls_google*`, `tls_sferum`, `tls_mod`, `sni`, `dupsid`, `rnd`. Не использовать `powershell`, `curl`, `wget`, `certutil`, `reg`, `sc`, `hosts`, external downloads, arbitrary shell.

---

### Блок 7. Connection analysis + per-site exclusion

**Текущая основа LinFix:** `check_site`, `add_to_hostlist`, `remove_from_hostlist`, `merge`, `merge_hostlist_file`, `nfqws2 + mdig`, `dry-run`, `apply`, `ipset`, `hostlist`, `read_profiles`, `active_profile_for`, `sitecheck`, `nft`, `mdig`, `check_provider`, `nfqws2`, `nft`.

1. **Показывать per-app connection routing.**
   Для каждого приложения / соединения показывать PID, process name, exe path, remote + local IP, ports, protocol, state, traffic totals, speed, domain, DNS source, `hosts`, VPN / direct, Zapret / TgWsProxy / VPN / direct, `Zapret`, `TgWsProxy`, `VPN`, `nfqws2`, `nft`, `fwmark`, `qnum`, current config, match reason, profile, filters, `hostlist`, `ipset`, `exclude`, `payload`, `in-range`, `out-range`, `name`, `new`, `final`, `GameFilter`, `IPSet`, `wf-*`, `wf-tcp-out`, `wf-udp-out`, verified NetFix `wf-tcp` / `wf-udp` discrepancy; `Domain`, `IP`, `Port`, `Protocol`, `Remote`, `Local`, `State`, `Route`, `Adapter`, `Gateway`, `DNS`, `Hosts`.

2. **Добавить per-site exclusion.**
   Кнопка `Исключить domain / IP из Zapret`, выбор domain vs IP, `www.` strip, `list-general`, `list-google`, `list-exclude`, `list-exclude-user`, `ipset-all`, `ipset-exclude`, `ipset-exclude-user`, LinFix `zapret-hosts-user-exclude`, `zapret-hosts-user`, `zapret-hosts`, `zapret-ip`, `zapret-ip6`, `merge`, `add`, `remove`, backup + atomic + restart + verify; если Zapret выключен — применить при следующем запуске.

3. **Добавить per-site actions.**
   `check_site`, `sitecheck`, `add_to_hostlist`, `remove_from_hostlist`, `nfqws2 + mdig`, `dry-run`, `apply`, `ipset`, `hostlist`, `DNS`, `SNI`, `PMTU`, `MTU`, `desync`, `strategy`, `conflict`, `exclude`, `restart`, `verify`, `rollback`; no harm to other sites; first matching profile checks; baseline checks.

---

### Блок 8. Opt-in auto repair

**Текущая основа LinFix:** `pick_strategy`, `verify_candidates`, `applystrategy`, `blockcheck`, `apply_strategy`, `backup`, `restore`, `restart`, `guard`, `watchdog`, `cfmemory`, `sitecheck`, `netdiag`, `videocheck`, `nothing applied`, `explicit_confirm`, `rollback`.

1. **Добавить `auto_repair`, выключенный по умолчанию.**
   Только explicit user opt-in; no silent changes; no applying by default; per-attempt confirmation для one-shot; automatic mode only if user explicitly enables it; no auto system DNS / no silent FallbackDNS / no arbitrary shell / no secrets; honest `nfqws2_changed`, `nftables_changed`, `mdig_changed`, `system_dns_changed`, `apply_all=false`, `scope=zapret_only`.

2. **Использовать checks.**
   `checks = broken + baseline`, `FailuresBeforeRepair=2`, `RepairNormalInterval=3m`, `RepairRecheckInterval=40s`, `RepairWindow=1h`, `MaxRepairsPerWindow=3`, `recheck_after=6s`, `RepairBaseline`, `RepairTried`, `RepairAttempts`, `SiteProbe.Core`, `SiteProbe.All`, `check_site`, `check_internet`, `check_provider`, `check_body`, `check_media`, `check_video`, `already-working`, `Discord`, `Telegram`, `YouTube`, `ChatGPT`, `Gemini`, custom. Проверять не только `broken`, но и `baseline not regressed`, full page / body / media, no hangs, no conflicts.

3. **Использовать только verified strategies.**
   Candidates из `blockcheck`, `verify_candidates`, tested `.bat`, `GooglevideoWS`, `ALT14`, `FAKE TLS AUTO ALT4`, `ALT9`, `ALT11`, `circular`, `Flowseal`, generated LinFix strategies; `cache`, `favorites`, `pin`, `tested_domains`, `body_ok`, `success`, `total`, `score`, `speed`, `latency`, `result`, `version`, `profile`, `history`; per-host / per-site results.

4. **Обеспечить rollback.**
   Сохранить `original`, `current`, `previous`, `current strategy`, `current config`, `backup`, `snapshot`, `DNS`, `hostlist`, `ipset`, `nft`, `mdig`, `version`, `service state`, `profile`, `nfqws2`, `nft`, `systemd`. Если кандидат не помогает, восстановить предыдущего; если помогает, оставить только `if better`; если ничего не помогло, `restore original`, restart + verify + rollback on error; **не оставлять последний неудачный кандидат**.

5. **Обеспечить защиту от циклов.**
   `rate-limit`, `cooldown`, `max attempts`, `window`, `_repairAttempts`, `_repairTried`, `lock`, `scan_in_progress`, `blockcheck.running`, `blockcheck_stop`, `_stop_group`, `kill`, `cancel`, `hang watchdog`, no restart loops, `network signature`, `per-network`, `per-host`, `per-strategy`, `per-site`, `stop`, `pause`, `user notification`, `logs`, `event`, `report`, `restore original`.

6. **Отдельно рассмотреть `circular`.**
   Использовать per-host adaptive switching внутри `nfqws2`, если оно подтверждается sandbox; сначала test-only; не смешивать `circular`, global auto repair, `AutoRepair`, `GooglevideoWS`, `QUIC drop`, `YouTube`, `Discord`, `Telegram`, `CF`, `Rutracker`, no silent.

---

### Блок 9. Unified backup / restore

**Текущая основа LinFix:** `util.backup_file`, atomic write, restore, `applystrategy`, `merge`, `merge_hostlist_file`, `zapret.save_profile`, `zapret.restore_profile`, `zapret.restore_config`, `apply_system_dns_x`, `apply_system_dns_x_rollback`, per-operation backups, `profile`, `hostlist`, `ipset`, `config`, `DNS`, `event`, `logs`.

1. **Добавить `backup create / list / compare / restore`.**
   Snapshot `/opt/zapret2`, relevant `binaries`, `lua`, `nfq2`, `mdig`, `blockcheck2`, `ipset`, `hostlists`, `config`, current `NFQWS2_OPT`, current strategy, LinFix config, DNS, `TgWsProxy`, `CF`, `GeoHide`, version, service enabled / running, `/etc/hosts` only if ever modified; `manifest`, `backup.json`, `sha256`, timestamp, reason, version, includes, baseline, auto/manual, size, source, current config; safe `.old`, staging, verify readable; explicit confirmation.

2. **Добавить `restore-only-changed`.**
   Compare current vs backup; restore only changed; preserve unrelated user files; `safety backup`, `rollback`, `restart + verify`, `restore original`, `restore previous service state`, `nft`, `systemd`, `TgWsProxy`, `Zapret`, `DNS`, `hosts`, `settings`, `cache`, `profile`, `merge`, `custom`, `generated`, `known`, `active`, `inactive`, `backup`, `logs`, `event`, `version`, `list`, `block`, `LinFix`, `TgWs`, `Zapret`. Remove stale files only inside verified release replacement; don't delete user work; preserve `config`, hostlists, custom profiles, `mod_*.bat`, lists, `GameFilter`, `YouTube WS`, `list-exclude-user`, `ipset`, `source`, `License`, `NOTICE`, `README`, `docs`, `LinFix`, `version`, `backup`.

3. **Покрыть все рисковые операции.**
   Require backup + rollback + no silent + verification + honest output for `apply_strategy`, `applystrategy`, `merge`, `import`, `export`, `hostlist`, `ipset`, `DNS`, `apply_system_dns_x`, `apply_system_dns_x_rollback`, `update`, `version`, `restore`, `restart`, `blockcheck`, `test`, `profile`, `youtube`, `quic`, `wssize`, `circular`, `mods`, `custom`, `list`, `hosts`, `config`, `nfqws2`, `nft`, `system_dns`, `no silent FallbackDNS`, `no silent custom→system`, `no arbitrary shell`, `no secrets`, `nothing applied`.

4. **Safe replacement + safe restore.**
   Для update / rollback использовать `.old`, `.restore`, `.rollback`, `staging`, `safe extract`, `no ..`, `no absolute`, `no symlinks`, safe names, `Sha256`, `asset`, `asset_url`, `version`, `pin`, `release`, `source`, `checksum`, `signature`, `size`, `license`; restore `SavePreserved` / `RestorePreserved`, `ReleaseManifestFile`, known releases, custom files, active list mods, current config if exists; `LinFix` currently `_update_zapret_from_release`, `GitHubWeb`, `profile`, `sha256`, safe `tarfile`, but stale files + pin + historical rollback + embedded reserve + full backup can be added.

---

### Блок 10. Version picker + update / rollback

1. **Добавить historical Zapret2 version picker.**
   List available versions, install any past version, `rollback`, `pin`, `PinnedZapretVersion`, `don't remind`, `don't auto-update`, explicit `Update`; distinguish pinned vs latest; preserve current config / strategy / lists; show installed vs remote version; `cache`, `release`, `source`, `reason`, `error`, `status`, `sha256`, `asset`, `asset_url`, `version`, `date`, `embedded`, `reserve`.

2. **Усилить release update.**
   GitHub API + Atom fallback + CDN + raw GitHub + embedded reserve + retries + timeout + release cache + `Sha256` + safe `asset`, `asset_url`, `asset_sha256`, `zapret_version`; safe tar / zip; stop service; `.old`; stale cleanup; `restart + verify`; smoke; rollback on error; version record; no forced latest update; no network applied silently.

3. **Добавить safe `pin`.**
   Pinning means don't remind / don't auto-update, not forced rollback; explicit unpin / `Update`; preserve user choice; don't downgrade automatically; keep `nothing applied`, `explicit_confirm`, `backup + rollback`, `no silent`, `no arbitrary shell`, `no secrets`.

---

### Блок 11. Mods / reusable profile packs

1. **Добавить LinFix-native profile packs, не копировать NetFix Windows mods.**
   Reusable `.linfix-mod` / `.netfix-mod`-like ZIP, `mod.json`, name / version / author / description / type / source / license / checksum / optional signature / icon, required Zapret2 version, `Lua`, `blobs`, tested domains, verified result, `profile`, `target`, `scope`, `payload`, `filters`, `hostlist`, `ipset`, `excludes`, `in-range`, `out-range`, `name`, `new`, `final`, `lua-init`, `lua-desync`, `multi-profile`, per-site / per-game / per-service packs, `nfqws2` syntax check + test + backup + rollback + explicit enable.

2. **Начать с `List`.**
   Портировать per-site domain lists, allowlists, excludes, `ipset`, `CIDR`, `IPv4`, `IPv6`, `punycode`, `wildcard`, `duplicate`, `invalid`, `normalized`, `comments`, `TargetFile`, generated marked blocks, `DomainListValidator`, `ListModBlock`, `merge_hostlist_file`, `add`, `remove`, `import`, `export`, backup + atomic. `List-general`, `list-google`, `list-exclude`, `ipset-all`, `ipset-exclude`, `user`, `auto`, `source`, `known`, `active`, `inactive`. `List mods need restart`.

3. **Затем `Strategy`.**
   Портировать Flowseal `ALT*`, `ALT14`, `FAKE TLS AUTO*`, `FAKE TLS AUTO ALT4`, `SIMPLE FAKE*`, `GooglevideoWS`, `YouTube`, `Discord`, `Telegram`, `CF`, `Rutracker`, `Circular`, `wssize`, `quic_upgrade`, `udplen`, `multidisorder`, `multisplit`, `fake`, `hostfakesplit`, `fakedsplit`, `send`, `syndata`, `payload`, `blobs`, `Lua`, `templates`, `imports`, `name`, `new`, `final`, `filter`, `port`, `in-range`, `out-range`, `hostlist`, `ipset`, `excludes`. Convert Windows `.bat`, `winws2`, `WinDivert`, `%BIN%`, `%LISTS%`, `%LUA%`, `GameFilter`, `service.bat`, `sc`, `PowerShell`, `CRLF`, `Windows`, `Flowseal`, `Zapret1`, `Zapret2`, `nfqws2`, `nft`; preserve first matching profile; test before enabling; no arbitrary shell; no external downloads; no secrets; no harm to baseline; rollback.

4. **`Hosts` only explicitly.**
   Don't rewrite `/etc/hosts` by default. If needed, root + backup + diff + restore + `DomainListValidator`, `IP hostname`, `0.0.0.0`, `127.0.0.1`, `pin`, `block`, `redirect`, safe `hosts` block, `FlushDnsCache`, `resolvectl`, `nmcli`, browser restart note, `GeoHide`, `dns_malw_link`, `YtimgPin`, `i.ytimg.com`, `IP-logger`, conflicts, size warning, no silent FallbackDNS, no silent custom→system, no secrets.

5. **Distribution + restore.**
   `.netfix-mod`-like ZIP can work but require schema, allowed files, no symlinks, size limits, safe extraction, no `..`, safe names, no duplicates, checksum + optional signature, source/license, explicit enable; preserve user mods + active list; rollback. `recommended`, `standard restore`, `custom create`, `import`, `export`, `favorites`, `rename`, `delete`, `icon`, `source`, `version`, `rollback`, `preserve user mods`, `active list`, `inactive`, `known`, `generated`, `backup`, `safe`, `schema`, `no powershell/curl/wget/certutil/reg/sc`, `no arbitrary shell`, `no external`, `max size`, `duplicates`, `secret scrub`. Do not copy NetFix weaknesses: arbitrary `.netfix-mod` isn't sandboxed; standard restore conflicts; generated list handling; no automatic conversion; no anti-cheat.

---

### Блок 12. TgWsProxy + CF + minor functional gaps

1. **Управление сервисом.**
   Separate `start`, `stop`, `restart`, `stop Zapret`, `stop TgWsProxy`, `stop all`, `restart all`, `restart only component`, `stop only component`, `pause`, `resume`, `status`, `event`, `logs`, `report`; respect enabled setting; disabled services not launched; stop really stops; restart only affected; verify actual process + service + listener + proxy; don't kill foreign `TgWsProxy`, `nfqws`, `nfqws2`, Zapret, VPN; backup + rollback + restore previous service state.

2. **Настройки TgWsProxy.**
   Expose `TgWsNoSecure` / `disable TLS for CF proxy`, `SetNoSecure`, `GetNoSecure`, `restart if running`, `CF`, `H2`, `WS`, `h2`, `CF-домены`, `secret`, `port`, `host`, `mode`, `source`, `rotation`, `remember`, `recall`, `order`, `check`, `forget`, `reset`, `rename`, `source`, `user`, `github`, `manual`, `CF-домен`, `CF memory`, `remembered`, `failed`, `network`, `DNS`, `DoH`, `apply`, `restore`, `backup`, `nothing applied`, `explicit_confirm`, `no secrets`, `no silent`, `no arbitrary shell`. Keep secrets hidden.

3. **Optional `YtimgPin`.**
   Only if LinFix adds hosts-mods: check `i.ytimg.com`, remembered IP, known IPs, DoH, actual thumbnail, replace pinned address, reapply generated hosts block, flush DNS, backup + restore + verify + rollback. Verify actual JPEG content before claiming preview repair.

4. **Conditional DNS conflicts.**
   If `GeoHide`, `dns_malw_link`, `dns.malw.link`, `malw`, `GeoHide` hosts pin are supported, warn about conflict; don't silently enable both; preserve existing provider; check `system_dns`, `nfqws2`, `nft`, `mdig`, `no silent`, `apply_all`, `scope`, `rollback`.

5. **Small diagnostic rendering gaps.**
   Render `Dns`, `Dpi`, `Media`, `Udp`, `Discord`, `Block`, `Recommendations`, `Event`, `Logs`, `Status`, `Source`, `Reason`, `Error`, `Suggested`, `Output`, `Copy`, `Save`, `Clear`, `Report`, `Restore`, `Retry`, `Cancel`, `Rollback`; honest `nothing_applied`, `applied`, `changed`, `failed`, `hung`, `partial`, `ok`, `limited`, `fails`, `spoofed`, `blocked`, `throttled`, `conflict`, `version`, `profile`, `backup`, `restore`, `rollback`.

---

### Блок 13. Safety invariants для всех улучшений

1. `nothing applied by default`; **opt-in**, **explicit_confirm**, `no silent`; **backup + rollback**; `restart + verify`; `nfqws2 system DNS not changed`; `system_dns_changed` honestly; `nfqws2_changed`, `nftables_changed`, `mdig_changed`, `system_dns_changed`, `apply_all=false`, `scope=zapret_only`, `no arbitrary shell`, `no secrets`, `no raw DNS`; `no silent FallbackDNS`, `no silent custom→system`, `no silent downgrade`, `no harm to already-working sites`, `no killing foreign processes`, `no system change without confirmation`, `no hidden test application`, `no automatic version update without opt-in`, `no secret leakage in support report`, `no silent hosts modification`.
2. **Keep LinFix `zapret2` invariants**; don't replace with NetFix `StopAsync`, anti-cheat restart, silent backups, header-only `SiteProbe`, no-rollback `AutoRepair`, arbitrary `.bat`, Windows service, WinDivert, PowerShell, `curl`, `wget`, `certutil`, `reg`, `sc`, external shell, secrets.

---

### Итоги NetFix Mobile v1.0.8 (проверено 2026-12-25)

Источник: публичный репозиторий на теге `v1.0.8` (`d84b027`) и release APK
v1.0.8 (jadx). В публичном коде есть `BreakThrough` / `BreakPlan` /
`BreakSnapshot`, `QualityWatch`, `DnsBackup` / `DnsFailover`, `AiUnlock` /
`AiVerdict`, `SiteList`, `AppExclusions`, изменения `StrategyTester` и fork
`tgproxy-rust` (`early.rs`). Нет в публичном коде, но есть в APK:
`WarpBackup` / `WarpRoute` / `WarpEngine`, `DeepTune`, `CloudflareUnfreeze`,
`VideoCascade`, `SecureDnsRelay`. Публичный источник по-прежнему неполный;
socket-детали и WARP-обвязку проверять по APK.

**Новое и полезное для LinFix:**

1. **`MOB-01` WARP как опциональный YouTube-fallback — только исследование.**
   В APK `WarpEngine` поднимает `usque-app` как локальный SOCKS5
   `127.0.0.1:<port>` (профиль в no-backup хранилище); `WarpBackup` выключен
   по умолчанию, требует принятия условий, раз в 30 с проверяет хост и
   периодически реальное видео, отступает до 10 минут, переподключается при
   смене сети и обновляет/заменяет профиль с лимитами
   (3 неудачные проверки, 3 сомнения в профиле, замена не чаще раза в сутки);
   `WarpRoute` добавляет ByeDPI `-Kt -V443 -H :googlevideo.com youtube.com
   youtubei.googleapis.com -C 127.0.0.1:<port> -An`, `--proxy-fallback` и
   `--quic-block`. Для LinFix `nfqws2` не умеет `-C`, поэтому это **не
   перенос аргументов**, а отдельное исследование: отдельный routing/proxy
   только для YouTube-хостов, явное согласие, backup + rollback, без смены
   системного DNS и без секретов WARP в логах/отчётах. Конфликт-скан WARP уже
   есть в Блоке 3.1.

2. **`MOB-02` Одноразовое поэтапное восстановление со снимком состояния.**
   `BreakThrough` по кнопке пользователя проходит этапы «Подготовка →
   текущий способ → перебор/проверка → WARP → DeepTune → DNS → финал →
   возврат», лимит 15 минут; `BreakSnapshot` сохраняет prefs и файлы
   результатов и автоматически возвращает их при ошибке, отмене или
   прерванном запуске (восстановление при следующем старте). Оставляет
   улучшение только при устойчивом видео и отсутствии регрессии. Полезная
   часть для Блока 8/9 — не автономный режим, а явный one-shot запуск,
   снимок всего изменяемого состояния, восстановление при падении и принцип
   «оставлять только подтверждённое улучшение». Учесть расхождение: в
   `BreakPlan.STEADY_ENOUGH_SECONDS = 20`, тогда как
   `VideoProbe.STEADY_SECONDS = 60`; в LinFix нужен один явный порог и
   честный текст, а не обещание «минуты» при 20 секундах.

3. **`MOB-03` Сохранённые custom DNS и короткий failover проверок.**
   `DnsBackup` хранит до 5 пользовательских custom-DNS конфигураций (только
   в custom-режиме, без системного DNS и без логов запросов),
   `DnsFailover` пропускает сервер на 120 с после 3 ошибок; в APK
   `SecureDnsRelay` добавляет опрос нескольких серверов, DoH-fallback и
   проверку подмены, `AiUnlock` подбирает DNS для ChatGPT и Gemini с
   откатом при неудаче. Для LinFix: добавить в Блок 2.3/2.4 сохранение
   custom-конфигов с лимитом и проверку с failover/DoH-fallback как
   read-only; применять DNS только явно, с backup + rollback + verify. Это
   расширяет существующие проверки и импорт/экспорт, а не заменяет их.

4. **`MOB-04` Локальная мутация аргументов стратегии (`DeepTune`) —
   research-only.** В APK мутирует блоки текущей стратегии (удаление/замена
   числовых аргументов и позиций из ограниченного пула), гоняет до 4 раундов
   по 12 соседей, требует отрыв 5 % (в форсированном режиме 2 раунда с
   допуском 0.97), лимит 10 минут, хранит предыдущий вариант по сети и умеет
   откатывать. Идею можно проверить только в песочнице Блока 6 после
   появления тестового стенда и только для аргументов `nfqws2`; не включать
   по умолчанию и не считать авторемонтом.

**Частично покрыто — уточнить в существующих блоках:**

- **`QualityWatch`** (публичный код) близок к Блоку 8: проверка 3
  YouTube-эндпоинтов и видео, первый запуск через 45 с, далее раз в 30 минут,
  подтверждение 60 с, память «плохо» 6 ч по сети и стратегии, уведомление по
  умолчанию и смена только при явно включённом `quality_watch_auto_switch`;
  не проверять при выключенном экране и во время других сканов. Добавить эти
  предохранители в Блок 8.2/8.5, не создавая отдельный авторемонт.
- **`AiUnlock`** проверяет только `ChatGPT` и `Gemini`, хотя в `AiVerdict`
  перечислены также `Grok` и `Claude`; телефонный Private DNS и
  `CloudflareUnfreeze` — Android-обвязка. В LinFix это может быть только
  явный мастер подбора DNS после per-service проверок Блока 2.3, с
  backup/rollback и без обещания «всех AI».
- **TgWsProxy** в v1.0.8 получил в собственном fork `early.rs` ранний
  retry/replay (окно 15 с, лимит открытия 10 с, replay до 256 КиБ) и
  `TgFasterFallback`; оба флага включаются compat-настройками. LinFix ставит
  upstream Flowseal TgWsProxy, поэтому переносить fork или патчить бинарник
  нельзя; учитывать только в Блоке 12 как наблюдение за upstream.
- **Остальное v1.0.8:** `SiteList` до 100 доменов (`Skip` / `Only` / `Add`),
  `AppExclusions` «все кроме», `NetworkChangeTracker` / `SteadyNetwork`,
  ранние cutoff/финалисты сканирования и `isBodyComplete`, QR-шаринг и тема —
  это либо Android-only, либо уже покрыто Блоками 4/7/8; отдельные пункты не
  заводить. `VideoCascade` и `CloudflareUnfreeze` уже разобраны в
  `docs/NETFIX-MOBILE-1.0.7-2026-11-28.md`.

**Не брать:**

- **`CloudflareUnfreeze`** — запоминает рабочий IP по сети и добавляет
  `--redirect-set` для всех диапазонов Cloudflare на один IP; это меняет
  маршрут для чужих CF-сайтов и создаёт побочный риск. В LinFix уже есть
  проверки CF и `cfmemory`; широкий redirect не добавлять, максимум —
  read-only диагностика по конкретному домену.
- **WARP-маршрут `-C`, `--proxy-fallback`, `--quic-block`** — не переносить
  как настройки `nfqws2`; только отдельный эксперимент из `MOB-01`.
- **Android-специфика:** `VideoCascade`, `ByeDpiVpnService`, Private DNS,
  уведомления, QR, темы, установка APK — в LinFix не переносить.

---

## 5. Что не включать в план LinFix

- NetFix **redesign**, light theme, animations, onboarding, FAQ search, `Game`, `Mods` as game content, `Sound`, `Tracks`, `.netfix` as game/media transfer, `DiscordRpc`, screenshots-only changes, Windows-specific features.
- **`AntiCheatBypassService`**; actual NetFix behavior is stop/restart Zapret around anti-cheat/game process, **not** anti-cheat defeat; `Ricochet`, `ZapretGUI`, `Call of Duty + Ricochet` in announcement aren't verified process matches; NetFix `StopAsync` can kill all `winws` / `winws2`. LinFix should not copy it.
- Unverified NetFix claims `+30%`, `30 mods`, `Ricochet`, `ZapretGUI`, `DisableTls`, exact `TgWsProxy` backup scope, etc.; treat them as claims to test, not confirmed improvements.
- Из NetFix Mobile v1.0.8 не брать: широкий `--redirect-set` всех CF-диапазонов на один IP (`CloudflareUnfreeze`), Android-only VPN/Private DNS/уведомления/QR/темы, WARP-механику как замену `nfqws2`; «AI» в `AiUnlock` фактически проверяет только ChatGPT и Gemini, а «до 15 минут» в `BreakThrough` использует порог устойчивости 20 с при `VideoProbe.STEADY_SECONDS = 60`.

---

## 6. Инварианты для всех задач

### 6.1. Read-only и GGC

- Только чтение: никаких изменений конфигов, DNS, hostlist, `/etc/hosts`,
  zapret-профилей.
- `nothing applied by default`, `applied=false`, `changed=false`,
  `system_dns_changed=false`.
- Не делать выводов по ICMP; статусы только по DNS + TCP/TLS (и H2, где это
  уместно).
- Недоступность redirector/DoH — штатная ситуация с понятной ошибкой, а не
  падение.
- Без секретов и без сохранения сырого DNS.

### 6.2. Safety invariants по итогам анализа NetFix

См. «Блок 13. Safety invariants для всех улучшений» в разделе 4. Для любых
изменений действуют: `nothing applied by default`, явное подтверждение,
backup + rollback + verify, честные флаги `*_changed`, без произвольного
shell, секретов и сохранения сырого DNS.

---

## 7. Предлагаемый порядок

### 7.1. По GGC-диагностике

1. **GGC-01** — вердикт в `videocheck` (даёт практическую пользу сразу).
2. **GGC-02** — проверка в `doctor`.
3. **GGC-03** — GUI-блок и локали.
4. **GGC-04** — исследование fallback-кандидатов (если решим развивать).
5. **GGC-05 / GGC-06 / GGC-07** — по мере необходимости.

### 7.2. По CF-проверкам

- **CF-01** — кнопка «Проверить все CF-хосты».

### 7.3. По итогам анализа NetFix v1.2.1

1. **Read-only diagnostics:** unified `Диагностика доступности`, DNS spoof, per-service checks, DPI/SNI, conflict scan, TCP timestamps, `nfqws2 --dry-run`, support bundle.
2. **Safety baseline:** verify / complete backup + restore + rollback for current Zapret2 + DNS + hostlists + current strategy + service state; test restore.
3. **Strategy sandbox:** converted full profiles; `ALT14`, `FAKE TLS AUTO ALT4`, `GooglevideoWS`, `quic_upgrade`, `circular`; test matrix; measure; don't change defaults.
4. **Test-only `ALT14`** as first concrete strategy comparison after read-only diagnostics; then `FAKE TLS AUTO ALT4`, `GooglevideoWS`, `quic_upgrade`, `circular`.
5. **Connection analysis + per-site exclusion** with backup + restart + verify + no regression.
6. **Opt-in auto repair** only after verified strategy cache + baseline + rollback + rate limits + conflicts + hang watchdog.
7. **Unified backup/restore + version rollback + pin + safe update preservation.**
8. **Safe profile packs / mods**, starting with per-site lists, then `nfqws2` strategy packs; leave hosts-mods optional.
9. **Optional DNS catalog + custom list import/export + `ai` tag**; keep explicit apply + rollback.
10. **TgWsProxy improvements**; keep secrets hidden; preserve currently working CF / H2 / WS paths and run regression.

### 7.4. По NetFix Mobile v1.0.8

1. **`MOB-03`** — сохранённые custom DNS + failover/DoH проверок в Блоке 2 (read-only; применение только явно).
2. **`MOB-02`** — one-shot поэтапное восстановление со снимком состояния после готовности Блоков 8 и 9; туда же предохранители `QualityWatch`.
3. **`MOB-04`** — только после появления sandbox/стенда Блока 6 и не по умолчанию.
4. **`MOB-01`** — отдельное исследование WARP-fallback после стабильного backup/restore и только для YouTube-хостов.
5. **`AiUnlock`** — не раньше per-service DNS-проверок; без Android-обвязки и без обещаний для Grok/Claude.

**Общий принцип:** **сначала измерить и проверить, потом добавить; не менять defaults; любое изменение — backup + rollback + verify + honest report + explicit user confirmation.**

---

## 8. Команды проверки

```bash
cd /home/alex/LinFix
PYTHONPATH=src python3 -m unittest tests.test_ggc -v
PYTHONPATH=src python3 -m unittest tests.test_youtube tests.test_videocheck tests.test_netdiag -q
PYTHONPATH=src python3 -m linfix.cli youtube ggc --help
PYTHONPATH=src python3 -m linfix.cli youtube ggc --json --timeout 5 --nodes 3
```

