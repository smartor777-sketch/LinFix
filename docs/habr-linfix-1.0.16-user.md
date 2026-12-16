# LinFix: улучшаем доступ в интернет на Linux-десктопе

Сетевая настройка в Linux редко ломается с грохотом. Чаще она тихо обрастает слоями: здесь строчка в hostlist, там перезапущенная служба, в третьем месте DNS, который «вроде бы» указывает не туда. Через месяц уже никто не помнит, что именно меняли и зачем, а любой новый эксперимент страшно делать — вдруг перестанет работать то, что ещё держалось.

За LinFix стоит простая мысль. Для Windows уже есть **NetFix**, а похожего решения для Linux не было. Это и привело к идее перенести логику работы NetFix в программу под другую операционную систему — со своими особенностями и своими решениями.

**LinFix** — открытая программа для Linux с графическим интерфейсом и CLI, которая пытается вернуть этому процессу управляемость. Она помогает проверять и настраивать **zapret2**, **TgWsProxy**, DNS, отдельные сайты, службы и YouTube — но не прячет действия и не переписывает лишнего. Текущая версия — **1.0.16**.

Сразу важное уточнение: это не VPN и не новый способ обхода блокировок. LinFix работает с уже существующими компонентами: объясняет причину проблемы, предлагает минимальное действие, честно показывает результат и помогает откатить ключевые изменения.

Исходный код, инструкции, скриншоты и подробности — в репозитории: [github.com/smartor777-sketch/LinFix](https://github.com/smartor777-sketch/LinFix). Лицензия — MIT. Скриншоты актуальны для **v1.0.16**. Внутренние файлы проекта в обзоре не перечисляются — только то, что видит и делает пользователь.

---

## Пять правил, на которых всё держится

Вместо длинного списка возможностей проще сначала понять характер программы. Он складывается из пяти принципов.

1. **Сначала проверить.** Состояние службы, причина проблемного сайта, DNS, прокси, видео или стратегия проверяются до любых изменений. Диагностика сама по себе ничего не трогает.
2. **Применить только выбранное.** По умолчанию действует правило `nothing applied by default`: пользователь сам запускает действие. Опасные изменения требуют явного подтверждения — `explicit_confirm`.
3. **Ограничить область.** Точечные правила для сайтов строятся на `nfqws2 + mdig`, отдельно живут custom DNS, `GooglevideoWS`, `apply_all=false` и `scope=zapret_only`. Посторонние приложения, уже рабочие сайты и домены вне выбора не затрагиваются. При этом **`nfqws2 system DNS not changed`** — системный DNS остаётся на месте.
4. **Сохранить и проверить.** Ключевые изменения защищаются **backup + rollback**, повторной проверкой и честным результатом. Если откат невозможен, программа так и говорит, а не выдаёт желаемое за `rolled_back`.
5. **No silent.** Никаких скрытых restart, backup, подмены DNS, `FallbackDNS`, превращения custom в system, downgrade, `apply_best`, `QUIC-off`, правки MTU или «очистки лишнего» за спиной пользователя.

После каждого действия LinFix показывает не только бодрое `ok`, но и то, что произошло на самом деле: `applied`, `nothing_applied`, `applied=false`, `changed`, `restarted`, `rolled_back`, `restored`, `system_dns_changed`, `nfqws2_changed`, `nftables_changed`, `mdig_changed`, `verified_x`, `mechanism_applied`, `error`. Флаг `*_changed=true` появляется только при фактическом изменении, а `ok` не подменяет собой проверку.

**Права.** Привилегированные действия проходят через ограниченный `linfix-helper`, обычно через `pkexec`, и только тогда, когда они действительно нужны. Произвольный shell недоступен.

**Секреты и DNS.** С чувствительными данными программа обращается осторожно: действует принцип `no secrets`, `no raw DNS`, `no raw DNS persistence`. MTProto secret, секрет прокси, пароли, ключи, токены и DNS-секреты не попадают в отчёты и логи, а сырой вывод DNS не сохраняется на постоянной основе.

---

## Быстрый старт

Установить готовый **`.deb`**-пакет **LinFix 1.0.16** можно на Debian, Ubuntu, Linux Mint и совместимые системы. После установки достаточно открыть **LinFix** из меню или запустить `linfix-gui`. Обычно требуются `pkexec`, `systemd`, `nftables`, `Python ≥ 3.10` и `GTK3`. Для полной работы — `zapret2`, `nfqws2`, `mdig` и TgWsProxy.

```bash
sudo apt install <локальный-пакет.deb>
linfix-gui
```

Дальше можно пройти **Мастер настройки** — пять шагов по кнопке «Далее»: проверка системы → `zapret2` → TgWsProxy → CF-домены → автозапуск. На каждом шаге доступны back и retry, а ошибка останавливает текущий шаг, не утаскивая за собой остальные. Мастер не меняет DNS молча, не выбирает стратегию за вас, не включает YouTube и не перезаписывает посторонние настройки.

### CLI

Ниже — команды, которые только смотрят и ничего не меняют:

```bash
linfix --version
linfix status
linfix doctor
linfix logs --lines 100
linfix domains list
linfix tgws status
linfix youtube status
linfix youtube check
```

А эти **меняют состояние** — и запускаются осознанно:

```bash
linfix setup
linfix domains update
linfix youtube alt9                   # или alt11
linfix youtube googlevideows
linfix youtube test
linfix youtube test --profiles alt9,alt11,googlevideows
linfix youtube test --apply-best
linfix youtube off
```

Полный список — `linfix --help`. Сборка из исходников и `.deb` описаны в репозитории.

---

## Прогулка по разделам окна

Интерфейс разбит на десять разделов. Порядок не случайный: сначала посмотреть, потом подготовить, затем разобраться в причине и лишь в конце что-то менять.

### 1. Статус

![Статус](screenshots/status.png)

Статус — это приборная панель. Здесь видно, какие службы запущены, какие у них версии, что происходит с `nfqws2`, `nft`, `qnum`, `fwmark`, `hostlist`, `cf`, TgWsProxy и Telegram (`server`, `port`, `secret`, `connections`, `status`), а также состояние доменов, `CF`, `DNS`, `IPv6`, VPN и обновлений. Если в этот момент идёт `blockcheck`, состояние `inactive` не выдаётся за сбой — это важная деталь, которая избавляет от ложной тревоги.

Отдельно стоит запомнить: «служба active» и «сеть проверена» — разные вещи, и LinFix не смешивает их в одну зелёную галочку. Обновление тоже показано отдельно, с backup и restore. А локальную ссылку прокси лучше не публиковать.

### 2. Мастер настройки

![Мастер настройки](screenshots/setup.png)

Мастер заменяет длинную ручную инструкцию одним последовательным сценарием. Он пошагово проверяет окружение, устанавливает `nfqws2`, `mdig`, `nft`, `zapret2` и TgWsProxy, сверяет SHA-256, обновляет CF-домены, делает `merge`, backup и `restart`, а затем включает автозапуск.

Привилегированные шаги выполняются только там, где без них не обойтись. Проверки безопасные, контрольные суммы на месте, распаковка — безопасная, где это реализовано. И главное: ничего не применяется молча.

### 3. Диагностика

![Диагностика](screenshots/doctor.png)

Общая диагностика говорит на понятном языке: `PASS`, `WARN`, `FAIL`, плюс hints, details и возможность скопировать отчёт. Проверяются `nfqws2`, `nft`, `fwmark`, `qnum`, `lua`, `hostlist`, `mdig`, `systemd`, `journal`, `CF`, `CF proxy`, `CF profile`, `CF memory`, `h2`, `H2`, `WS`, `DNS`, `DoH`, `IPv6`, VPN и `guard`. Рядом — диагностика сети, проверка видео и история.

Формула проверки простая и честная: `service + process + nft + DNS + proxy + real check`. Рекомендации не применяются автоматически — это именно рекомендации, а не кнопка «починить всё».

#### Подбор стратегий (desync)

![Диагностика — Подбор стратегий](screenshots/doctor-strategy.png)

Это, пожалуй, самый «исследовательский» раздел. Его задача — найти стратегию обхода DPI, которая работает не только на одном удачном запросе, но и на реальной нагрузке.

`blockcheck2` перебирает `fake`, `multisplit`, `multidisorder`, `hostfakesplit`, `fakedsplit`, `send`, `syndata`, `wssize`, `udplen`, `quic`, а также TLS и HTTP на выбранных доменах. Глубина поиска задаётся режимами `veryquick`, `quick`, `standard`, `force`; результат описывается через `success`, `total`, `score`, `best` и `works_without_bypass`.

Но здесь есть ловушка, на которую легко купиться: успешный TLS-хендшейк ещё не значит, что страница или видео действительно загрузятся. Поэтому кандидаты проходят вторую проверку — `verify_candidates` отправляет реальное **H2 body 256 КиБ** и показывает `body_ok`, `body_ok_count`, `body_total`. Именно этот шаг отсеивает стратегии, которые домен открывают, но ломают передачу больших тел: классический пример — `tcpseg`, при котором H2-канал залипает на телах больше ~16–24 КиБ.

Применение устроено так же осторожно, как и всё остальное. `apply_strategy` делает backup, перезапускает службу и откатывается, если она не поднялась. Из GUI, где нет root, тот же вызов идёт через `apply_strategy_via_helper` и `linfix-helper` (pkexec): helper получает только список desync-аргументов и сам вызывает `apply_strategy` уже от root. Профиль выбирает пользователь; непроверенный вариант можно включить только осознанно. Выбранное правило вставляется первым — nfqws2 применяет первое совпавшее правило, поэтому порядок здесь действительно решает, — а существующие правила сохраняются. Исходный конфиг можно вернуть. Никакого `apply_all`, и снова — **`nfqws2 system DNS not changed`**.

### 4. TgWsProxy

![TgWsProxy](screenshots/domains.png)

TgWsProxy перебирает контролируемые CF-домены, чтобы Telegram мог найти рабочий путь. Источником может быть **GitHub** или **пользовательский список**. Домены можно добавлять, удалять и редактировать; каждый проверяется через TLS + body + `CF profile`. В интерфейсе видны статусы `CF`, `user`, `other`, `MISSING`, `OK` и поле `source`. Изменения проходят backup, валидацию и restart, а сохранённый список остаётся на месте.

Есть деталь, без которой вся ротация теряет смысл: рабочий домен сам по себе ещё не гарантирует соединения. TgWsProxy подключается к Cloudflare-домену напрямую, но LinFix привязывает CF-домены к отдельному профилю Zapret — `fake` + `multidisorder` через hostlist `linfix-cf-hosts.txt`. Профиль вставляется первым, чтобы nfqws2 применил его раньше глобальных правил, и ограничивается только CF-хостами. Применяется он скриптом `scripts/apply-cf-profile.sh` (нужен root); если профиль пропал или сломался, прокси будет ходить через заблокированный SNI. Поэтому в разделе есть проверка **«Проверить профиль CF»** — реальный TLS-хендшейк и HTTP/2-тело 256 КиБ. Она ловит случай, когда TLS вроде бы проходит, а медиа всё равно не грузится.

#### Запомнить CF-домен

![TgWsProxy — Запомнить CF домен](screenshots/domains-memory.png)

Для текущей сети можно запомнить рабочий CF-домен — и даже дать сети понятное имя. Источник помечается как `source=user`, `source=github` или `source=manual`; в данных есть `network`, `network_key`, `network signature` и `checked`. Домены можно перепроверять (`check remembered`, `check profile`), а также `remember`, `recall`, `order`, `failed`, `record_failure`, `rename`, `forget`, `reset`, `restore`, `rollback`.

Важно, что запомненный домен — это оптимизация, а не единственная надежда. Он проверяется; если не сработал, обычная ротация спокойно пробует другие CF-домены. Исходный или последний рабочий профиль при необходимости восстанавливается.

### 5. Zapret

![Zapret](screenshots/hostlist.png)

**Hostlist** — место, где живёт список доменов. Сюда можно добавить сразу много адресов, отфильтровать список, удалить записи `CF` или `user` (но не `other`), импортировать URL или файл, а также загрузить готовые источники, когда они доступны: `Antizapret`, `Refilter`, реестр, `Rutracker`, `Flowseal`, `GitHub`, `LinFix`, `CF`, `user`.

Свои списки, общие списки, исключения и списки IPv4/IPv6 остаются раздельными. Чужие записи не переписываются.

Изменения проходят `merge`, `dedup`, атомарную запись и backup. Строки нормализуются: `http`, `https`, путь, порт и завершающая точка убираются, регистр приводится к нижнему, некорректные записи пропускаются. Посторонние строки сохраняются как есть. Удаление `CF` требует **двух подтверждений** — и не зря: это может сломать TgWsProxy или Telegram.

**Profiles** — сердце Zapret. Внутри живут `nfqws2`, `lua-desync`, `lua-init`, а также параметры `name`, `new`, `final`, `filter`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `exclude`, `multisplit`, `multidisorder`, `hostfakesplit`, `fakedsplit`, `fake`, `send`, `syndata`, `wssize`, `udplen`, `circular`, `ip_id`, `tcp_ts`, `tcp_seq` и `seqovl`. Ниже — `nft`, `nftables`, `nfqueue`, `fwmark`, `qnum`, `mdig`, а также готовые `GooglevideoWS`, `ALT9`, `ALT11`, `QUIC drop`, `QUIC-off`, `YouTube` и `Flowseal`.

### 6. DNS

#### Тестирование

![DNS](screenshots/dns.png)

DNS-раздел начинается с проверки провайдеров: `system`, `custom`, `cloudflare`, `google`, `quad9`, `adguard`, `opendns`, `yandex`, `comss.one`, `xbox-dns`, `wlrus`, `geohide`, `astracat`, `dagami`, `nullsproxy`.

Проверка `check_provider` использует `mdig` и реальные `A` / `AAAA`-запросы в режимах `plain`, `dot` и `doh`. Результат содержит `ok`, `addresses`, `ipv4`, `ipv6`, `timing_ms`, `dns_server`, `tested_domain`, `dns_protocol` и `error`. Никакого молчаливого fallback: если провайдер не отвечает, так и написано.

Custom DNS принимает IPv4 и IPv6, проверяет синтаксис и реальный ответ, а затем сохраняет состояние в `provider=custom`, `custom_servers` и `custom_last_check`. Список сохраняется только после успешной проверки.

Отдельный сценарий — **per-site `nfqws2 + mdig`**. Для доменов из списка Zapret программа получает адреса точечно, не меняя системный DNS. В отчёте видны `apply_all=false`, `scope=zapret_only`, `nfqws2_changed`, `mdig_changed`, `nftables_changed`, `system_dns_changed` и `nothing_applied`.

#### Custom + app→X

![DNS — Custom DNS routing](screenshots/dns-routing.png)

Маршрутизация custom DNS не превращается молча в системную: нет ни `custom→system`, ни `FallbackDNS`, ни тихого downgrade.

**app→X** — это отдельная, явно подтверждённая смена системного DNS на уровне всей ОС. В роли `X` могут выступать `quad9`, `cloudflare`, `google`, `adguard`, `opendns`, `yandex`, `comss.one`, `xbox-dns`, `wlrus`, `geohide`, `astracat`, `dagami`, `nullsproxy` или `custom`. Превращение `system→X` запрещено. Сначала выполняется `check_provider(X)`, затем `apply_system_dns_x`, а при необходимости — `apply_system_dns_x_rollback`; всё это с `apply_all=false`. В GUI по умолчанию выбран `quad9`. Сам `nfqws2` при этом не меняется.

Перед изменением сохраняются оригинальная конфигурация DNS-резолвера, stub, `systemd-resolved`, сетевые интерфейсы, цель симлинка и snapshot, где это доступно. При ошибке выполняется restore + reload + verify; явный rollback тоже предусмотрен. В результате честно появляются `nothing_to_restore`, `nothing restored`, `applied=false`, `system_dns_changed` или `rolled_back`.

Механизмы поддерживаются разные: `systemd-resolved`, per-link DNS с `~.`, очистка `FallbackDNS=`, reload или restart, опциональный `ignore-auto-dns` у NetworkManager, проверка nameserver, upstream и фактического резолва. Stub `127.0.0.53` не переписывается вслепую. Для `ifupdown` используются `nameserver` и `dns-nameservers`, для простых конфигураций — обычный `nameserver`. Остальные сценарии требуют проверки `mechanism`; при ошибке показываются error и rollback.

### 7. Сайты

![Сайты](screenshots/sitecheck.png)

`check_site` — read-only проверка конкретного сайта. Она ставит один из статусов: `ok`, `slow`, `pmtu`, `sni`, `tls_ip`, `http_only`, `desync`, `ip_block`, `dns` или `error`. За каждым стоит понятная причина:

- **DNS** — домен не резолвится.
- **IP block** — TCP 443 не отвечает; проверяется TCP 80, и подмена SNI здесь не поможет.
- **TLS IP** — TLS-соединение сбрасывается уже на IP.
- **SNI** — сбрасывается настоящий SNI, а чужой проходит; лечится добавлением в hostlist и restart.
- **OK / slow / HTTP only** — сайт работает, но путь до него медленный либо HTTPS сбрасывается, а HTTP отвечает.
- **Desync** — домен есть в `hostlist`, но стратегия не срабатывает или вредит.
- **PMTU / MTU** — видны `_path_mtu`, `_interface_mtu` и `suggested_mtu`.

Минимальное исправление подбирается под причину: `add_to_hostlist`, `remove_from_hostlist`, backup + restart + verify + rollback там, где это реализовано. Всё с подтверждением, без вреда для соседних доменов и без `apply_all`. Добавление условное. Для MTU доступны `tcp_mtu_probing`, `1492`, `1400`, `1480`, `1500` и восстановление исходного значения.

### 8. Настройки

![Настройки](screenshots/settings.png)

#### Службы и TgWsProxy

- **Zapret2:** start / stop / restart. **TgWsProxy:** start / stop / restart. **Автозапуск.** Save / restore / backup. Останавливаются только свои службы; чужие не убиваются.
- **Telegram.** Копирование MTProto-ссылки: `tg://proxy`, `server`, `port`, `secret`.
- **Proxy.** `port`, `host`, `verbose`, `log_max_mb`, `mode=tray`, `mode=cli`, `CF`, `H2`, `WS`, `CF memory`, `network`. Разрешены только `127.0.0.1`, `localhost` и `::1`. Поддерживаются `X11` и `Wayland`.
- **Clear logs.** Очищается только лог TgWsProxy и его ротированная копия — не Zapret2, не `systemd`, не `journal`, не `blockcheck` и не backup-файлы.

#### Guard

`Guard` и `watchdog` следят за TgWsProxy и Telegram, но не за YouTube и не за Zapret. В событиях — `CF proxy failed`, `CF`, `CF memory`, TLS. Доступны `remember`, `recall`, `check`, `restore`, `failed`, `network`, `event`, `logs`, `history`, `rename`, `forget`, `reset`, `source`. Проверка идёт через H2 и реальный запрос, а MTProto watchdog отслеживает цепочку `req_pq→resPQ`.

#### YouTube в 1.0.16

**Profiles:** `off`, **ALT9**, **ALT11**, **GooglevideoWS**. Применение сопровождается restart `zapret2`.

- **ALT9.** `hostfakesplit`, `host=www.google.com`, `tcp_ts=-1000`, `repeats=4`, `ip_id=zero`; работает для YouTube и `googlevideo.com`.
- **ALT11.** Fake ClientHello + `multisplit`, `seqovl=681`, `tcp_ts=-600000`, `repeats=8`; запасной вариант.
- **QUIC-off.** Отдельная аварийная мера для YouTube QUIC/HTTP3: включается явно, с `apply_all=false`, и переводит воспроизведение на TCP.

#### GooglevideoWS

Необязательный отдельный профиль для `googlevideo.com` на основе **Flowseal `ws-disorder`**. Он пытается вернуть загрузку видео, но **скорость может упасть**. Внутри — `wssize`, `wssize_compensate`, `wssize_first_retry`, `multidisorder`, `wssize:wsize=1:scale=1`, `ipcache-hostname`. Никаких Windows-сущностей вроде `wf-tcp-empty`, `wf-tcp-out`, `wf-udp-out`, `wf-*`, `winws2`, `ws-disorder2` и `ws-fake` здесь нет.

#### Реальная проверка и `apply_best`

Проверка запускает настоящий видеопоток YouTube и измеряет `speed_kbps`, `first_byte_ms`, `bytes_received`, `ok`, `fallback`, `status` и `detail`. `test_youtube_profiles` временно применяет профиль, перезапускает `zapret2` и проверяет результат; в отчёте остаются `original_profile`, `final_profile`, `results` и `best_profile`.

Оценка считается как `_score = (ok, speed_kbps, -first_byte_ms)`. Побеждает лучший из проверенных: сначала `ok`, затем `speed_kbps`, а при равенстве — меньший `first_byte_ms`. Провалившиеся профили не выигрывают. Если `best_profile=null`, восстанавливается исходный. **По умолчанию исходный профиль и возвращается.** `apply_best`, если его выбрать явно, оставляет лучший. При этом `apply_best` не выберет `GooglevideoWS`, пока тот реально не победит.

В CLI это выглядит так: `linfix youtube test`, `linfix youtube test --profiles alt9,alt11,googlevideows`, `linfix youtube test --apply-best`, `linfix youtube check`, `linfix youtube googlevideows`.

### 9. Логи

![Логи](screenshots/logs.png)

Здесь собраны последние логи Zapret2 и TgWsProxy. Их можно фильтровать и копировать, кириллица при копировании не ломается. Диагностический вывод охватывает `blockcheck`, `doctor`, `sitecheck`, `netdiag`, `apply`, `restore`, `rollback`, `report`, `backup`, `status`, `reason`, `source` и `error`.

Перед публикацией логи нужно очистить: `secret`, `tg://proxy`, сырой DNS, `FallbackDNS`, custom-серверы, настройки nameserver, настройки приложения, логи прокси и journal. Кнопка **Clear logs** в «Настройках» при этом не трогает Zapret2 и `systemd` — это не «убрать всё», а точечная уборка.

### 10. Справка

![Справка](screenshots/help.png)

В «О программе LinFix» видны **version `1.0.16`**, `__version__`, название **LinFix**, описание «Linux-панель настройки и диагностики сетевого доступа», ссылка на репозиторий, лицензия **MIT**, copyright и логотип.

Там же проговорена область ответственности: не VPN, не новый обход, а явное управление существующими компонентами. `nothing applied by default`, `apply_all=false`, `scope=zapret_only`, **`nfqws2 system DNS not changed`**, app→X отдельно, backup + rollback, no secrets, no raw DNS, no arbitrary shell, `pkexec`.

---

## Итог

Если собрать всё вместе, получается такая карта:

| Раздел | Зачем он нужен |
|---|---|
| **Статус** | Показать текущее состояние без прикрас |
| **Мастер** | Подготовить окружение за пять шагов |
| **Диагностика** | Найти причину, проверить и выборочно применить |
| **TgWsProxy** | CF-домены, ротация и память по сетям |
| **Zapret** | Управляемые списки и профили |
| **DNS** | Проверка, custom, per-site, app→X и rollback |
| **Сайты** | Диагноз для конкретного сайта и минимальное лечение |
| **Настройки** | Службы, TgWsProxy, Guard, YouTube, `GooglevideoWS`, `apply_best`, `QUIC-off` |
| **Логи** | Что произошло и что можно безопасно показать |
| **Справка** | Границы возможностей и версия |

Главный принцип LinFix укладывается в одну фразу: не менять всё подряд, а проверять, подтверждать, применять минимально, сохранять backup, верифицировать и уметь откатиться.

**Исходники:** [github.com/smartor777-sketch/LinFix](https://github.com/smartor777-sketch/LinFix)
**Версия статьи:** LinFix `1.0.16`.

## Теги

`linux`, `opensource`, `zapret`, `zapret2`, `nfqws2`, `telegram`, `tgwsproxy`, `dns`, `networking`, `gtk`, `python`, `linfix`, `googlevideows`, `youtube`

## Хабы

- Настройка Linux
- Сетевые технологии
- Open source
- Разработка под Linux
- Python
