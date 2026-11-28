# NetFix Mobile 1.0.7: проверка заявлений и что взять в LinFix

- **Дата:** 2026-11-28
- **Источник:** <https://github.com/rupleide/NetFixMobile>, тег `v1.0.7`
- **Лицензия источника:** GPL-3.0
- **Лицензия LinFix:** MIT
- **Статус:** анализ, без изменений в коде LinFix

## Как проверял

1. Склонировал репозиторий на теге `v1.0.7`.
2. Сравнил `v1.0.6 → v1.0.7` (`git diff`).
3. Прочитал Kotlin-код и native Rust (`native/tgproxy-rust`).
4. Скачал release APK `NetFix-Mobile-v1.0.7-release.apk` и через `jadx` достал
   классы, которых нет в публичном репозитории.

## Итог

- Большая часть заявлений **подтверждается кодом**.
- Главная новинка — видео-каскад — **реальна**, но в публичном GitHub её
  код отсутствует; в APK он есть.
- Для LinFix самое ценное — не byedpi-флаги (у нас nfqws2), а **реальная
  проверка видеопотока** и **сравнение ALT9/ALT11**.
- Код NetFix Mobile под GPL-3.0. В LinFix (MIT) можно переносить идеи и
  поведение, но не копировать исходники.

## 1. Полнота публичного исходника

В публичном репозитории **нет трёх классов**, которые используются в коде:

- `app/src/main/java/com/rupleide/netfix/core/dpibypass/VideoCascade.kt`
- `app/src/main/java/com/rupleide/netfix/core/dpibypass/CloudflareUnfreeze.kt`
- `app/src/main/java/com/rupleide/netfix/core/dpibypass/SecureDnsRelay.kt`

При этом в release APK эти классы присутствуют (`classes2.dex`). То есть
публичный исходник неполный и в таком виде не собирается; APK собран из
более полной ветки. Именно `VideoCascade` отвечает за главную новинку 1.0.7,
поэтому по GitHub её проверить было нельзя — пришлось смотреть APK.

Для LinFix это значит: **нельзя считать публичный репозиторий полным
исходником** и нельзя рассчитывать, что все заявленные механики видны в
GitHub.

## 2. Проверка заявлений

### 2.1. YouTube

| Заявление | Статус | Что видно в коде |
|---|---|---|
| Отдельная система обхода для видео | ✅ | `VideoCascade` собирает каскад для `:googlevideo.com` |
| Запоминает способ для каждого сервера | 🟡 | Это часовой кэш byedpi `-u 3600`, а не постоянное хранилище |
| Очень мелкая нарезка соединения | ✅ | Группа `-m4 -r1:4096:1` |
| Прямое подключение как последний шаг | ✅ | В каскад добавляется пустая группа |
| Закрытый сервер → быстрый переход | ✅ | `--dead-ttl 120` |
| Подбор ставит выше способ, где загрузилось видео | ✅ | `StreamChunkProbe` + `videoByStrategy` + `scanVideoFirst` |
| Честно говорит, если видео не пошло | ✅ | `scanVideoNowhere` и текст в UI |
| IPv6 для видео | ✅ | VPN добавляет `::/0` при глобальном IPv6 |
| «Видео без QUIC» | ✅ | `VideoNoQuic` → `--quic-block` |
| NoDpiTube | ✅ | `YoutubeClient` знает пакет, ссылку и скачивание |

#### Видео-каскад: что именно делает

Из decompiled `VideoCascade`:

- `VIDEO_HOSTS = ":googlevideo.com"`
- `CACHE_TTL_SECONDS = "3600"`
- `DEAD_TTL_SECONDS = "120"`
- `REPLY_TIMEOUT_MS = "2000"`
- `FAILURE_TRIGGERS = "t,s,c"`
- `TCP_GROUPS`: пять групп, например `-r5+s -s25+s -d1`, `-q5+s -s25+s`,
  `-d5+s -d25+s`, `-r5+s -s50+s`, `-d1+s -d5+s -d10+s -d25+s`
- `BYTE_SPLIT_GROUP = "-m4 -r1:4096:1"`
- `DIRECT_GROUP = ""` — прямое подключение без обработки

Дополнительно в каскад добавляются:

- `-H :googlevideo.com`
- `-L s`
- `-u 3600`
- `-A t,s,c`
- `--dead-ttl 120`
- `--reply-timeout 2000`
- `-T 1.5:0:3:1` на Wi-Fi и `-T 2.5:0:3:1` на мобильной сети
- `--keep-timeout-suffix googlevideo.com`

`-u` в byedpi — это `--cache-ttl`, время жизни записи «хост → группа» в кэше.
По умолчанию там 28 часов, NetFix ставит 1 час. Поэтому «запоминает для
каждого сервера» верно только в пределах часа и только на время работы
процесса; после перезапуска кэш теряется. Постоянного хранилища
«сервер → способ» в APK нет.

`--dead-ttl 120` запоминает мёртвый узел на 2 минуты, чтобы не ждать его
повторно. Это и есть «если сервер закрыт, YouTube сразу уходит на другой».

#### Проверка видео и ранжирование

`StreamChunkProbe`:

- делает POST в `youtubei/v1/player` с iOS-клиентом;
- при недоступности `www.youtube.com` пробует `youtubei.googleapis.com`;
- выбирает видеоформат с достаточной длиной и низким битрейтом;
- качает 128 КБ (`CHUNK_BYTES = 131_072`);
- измеряет первый байт и скорость;
- при ошибке пробует запасной узел через `mn` и `fvip`.

`StrategyTester`:

- добавляет видео-стратегии в общий скан;
- добавляет видео-финалистов;
- учитывает `videoLoaded` при выборе лучшего способа;
- `StrategyTestManager` сохраняет `scanVideoNowhere` для честного сообщения.

### 2.2. Telegram

| Заявление | Статус | Что видно в коде |
|---|---|---|
| Исправлено окно «некорректные настройки» | 🟡 | Точный фикс не идентифицируется; в native переписаны пул, CF и рукопожатие |
| Переключение при молчащем сервере | ✅ | `TgProxyRecoveryPlanner` + native `CF_DEAD`/`CF_SILENT` |
| Прямой путь, если Cloudflare не работает | ✅ | `cf_with_early_direct` |
| Подсказка про старый прокси | ✅ | `StaleProxyDetector` |
| Ключ не меняется после переустановки | ✅ | `stableSecretFor(ANDROID_ID)` |
| Кнопка «Переподключить прокси» | ✅ | `reconnectFresh()` |

#### Стабильный ключ

`stableSecretFor()` считает:

```text
SHA-256("netfix-tgproxy-secret:" + ANDROID_ID)[:16]
```

и переводит в hex. Android ID переживает переустановку при той же подписи,
поэтому ссылка `tg://proxy` не меняется. Если Android ID недоступен или
равен известному «битому» значению, генерируется случайный секрет.

#### Failover

В native Rust:

- `CF_DEAD_FAILURES = 2`, `CF_DEAD_WINDOW = 60 с`,
  `CF_DEAD_HOLD = 180 с`, `CF_DEAD_DIRECT_TIMEOUT = 8 с`;
- `CF_SILENT_SESSIONS = 3`, `CF_SILENT_WINDOW = 30 с`,
  `CF_SILENT_HOLD = 300 с`;
- `cf_with_early_direct()` запускает CF и direct параллельно.

`TgProxyRecoveryPlanner` в Kotlin:

- окно 4 сэмпла;
- если общее число соединений выросло минимум на 4, а routed/downloaded не выросли —
  сначала `FlushPools`, затем `RestartCore`;
- не более 3 перезапусков за 30 минут.

#### «Некорректные настройки»

Точную строку-исправление в диффе найти не удалось. В `v1.0.6 → v1.0.7`
заметно переписаны `native/tgproxy-rust/src/proxy.rs` (пул, CF-пути,
рукопожатие), добавлены `SetTgCfFirst`, `SetTgCfFailover`, `TakeLogs`.
Причина могла быть в native-ядре, а не в Kotlin. Поэтому заявление
правдоподобно, но проверить «вот эта строка исправила» нельзя.

### 2.3. Подбор и обмен способами

| Заявление | Статус | Что видно в коде |
|---|---|---|
| Способы от пользователей | ✅ | Две захардкоженные `COMMUNITY_STRATEGIES`, подпись «От пользователей N» |
| «Поделиться способом» | ✅ | `StrategyShare` + `ACTION_SEND` + парсер |
| YTDLnis в списке NetFix | ✅ | `YtdlnisInBypass` |

Важно: «способы от пользователей» — это **курируемый список из двух
стратегий**, а не живая загрузка присланных пользователями способов.

### 2.4. Установка и обновления

| Заявление | Статус | Что видно в коде |
|---|---|---|
| Play Protect больше не блокирует | ✅ механизм | Убран `REQUEST_INSTALL_PACKAGES`, загрузка через `DownloadManager` |
| Обновления и SmartTube/NoDpiTube качаются через загрузки | ✅ | `UpdateManager.downloadAndInstallApk()` |
| На ТВ открывается файловый менеджер | ✅ | `openDownloadsToInstall()` + `TV_FILE_MANAGERS` |
| После обновления чистится устаревшее | ✅ | `UpdateCleanup` |
| Настройки и способы остаются | ✅ | Whitelist в `UpdateCleanup` |

Механизм с Play Protect соответствует заявлению: приложение больше не
просит право на silent install и не устанавливает APK само. Но гарантировать
поведение Google Play Защиты нельзя — это внешняя система.

`UpdateCleanup`:

- при смене `versionCode` удаляет неизвестные prefs и кэш;
- сохраняет `byedpi_*`, `compat_*`, `tgproxy_*`, `secret_key`,
  `youtube_client_package`, `youtube_mode`, `selected_apps` и т.п.;
- версии 1.0.5/1.0.6/1.0.7 имеют `versionCode` 8/9/10, то есть очистка
  действительно запускается.

### 2.5. Smart TV

| Заявление | Статус | Что видно в коде |
|---|---|---|
| YouTube → SmartTube → NoDpiTube | ✅ | `YoutubeClient` + TV-лестница в UI |
| Автозапуск через «Специальные возможности» | ✅ | `NetFixAccessibilityService` + `BootAutostart` |
| Меню можно закрепить | ✅ | TV-настройки интерфейса |
| Пульт видит выбранную кнопку | ✅ | TV-фокус в Compose |

Это всё Android-TV-специфика; для LinFix напрямую не применимо.

### 2.6. DNS

| Заявление | Статус | Что видно в коде |
|---|---|---|
| ChatGPT/Gemini спрашивают выбранный DNS | 🟡 | DNS задаётся общим VPN-конфигом; флаг `TunnelDnsForAi` не используется |
| Список DNS можно обновить кнопкой | ✅ | `DnsCatalog.refreshNow()` |
| Список проверяется по подписи | ✅ | ECDSA P-256, `SHA256withECDSA` |
| Список обновляется раз в сутки | ✅ | `CHECK_EVERY_MS = 24 ч` |

`TunnelDnsCheck` действительно проверяет ChatGPT и Gemini, а `DnsCatalog`
умеет подписанный список и кнопку обновления. Но отдельного «AI сначала
спрашивает выбранный DNS» в публичном коде нет: DNS просто добавляется в
VPN для всех приложений.

### 2.7. Сеть и помощник

| Заявление | Статус | Что видно в коде |
|---|---|---|
| Обход не выключается при Wi-Fi → мобильная сеть | ✅ | Сетевой callback перезапускает обход |
| Кнопка «Заново» в уведомлении | ✅ | `RECONNECT_ACTION` |
| Помощник предлагает выключить экономию батареи | ✅ | `HelpFix.TgBatterySaverOff` |
| Помощник для «YouTube тормозит» проверяет DNS | ✅ | `HelpPlanner` добавляет DNS-цепочку |
| Исправлен импорт настроек | ⚠️ | Детально не разбирал |
| Исправлен поворот экрана | ⚠️ | Детально не разбирал |

## 3. Что взять в LinFix

### P1. Реальная проверка видео — высокий приоритет

**Что делает NetFix:** получает ссылку на видео через player API, качает
128 КБ реального видеопотока, измеряет первый байт и скорость, при неудаче
пробует запасной узел.

**Почему это нужно LinFix:** сейчас `sitecheck` и проверка кандидатов телом
256 КБ ловят «соединение открылось, но большие данные не идут». Это хорошо,
но не гарантирует, что конкретный `googlevideo`-сервер отдаёт видео.
Именно этот разрыв закрывает NetFix.

**Как встроить:**

- новый модуль `src/linfix/videocheck.py`;
- `probe_video(timeout=8, chunk=131_072)`:
  1. POST в `youtubei/v1/player` с iOS-клиентом;
  2. fallback на `youtubei.googleapis.com`;
  3. выбрать видеоформат с `contentLength >= chunk`;
  4. скачать первые 128 КБ, замерить первый байт и скорость;
  5. при ошибке разобрать `mn`/`fvip` и попробовать запасной узел;
- CLI `linfix youtube check [--json]`;
- проверка в «Диагностике»;
- кнопка «Проверить видео» в «Настройках → Профиль YouTube»;
- тесты с замоканным HTTP, без сети.

**Риски:** YouTube может менять player API, может понадобиться PoToken.
Нужен мягкий fallback: если ссылку получить не удалось, писать «проверить
не удалось», а не «видео не работает».

### P2. Сравнение ALT9 и ALT11 по видео — высокий приоритет

**Что делает NetFix:** подбор проверяет видео на кандидатах и ставит выше
тот способ, на котором видео загрузилось.

**Почему это нужно LinFix:** у нас уже есть два профиля и утверждение, что
«оба работают одинаково быстро». В конкретной сети видео может идти только
на одном. Это стоит проверять фактически.

**Как встроить:**

- использовать `applystrategy.applied()` для временного применения профиля;
- `linfix youtube test [--apply-best]`:
  1. применить ALT9;
  2. перезапустить zapret2;
  3. прогнать `probe_video`;
  4. откатить конфиг;
  5. повторить для ALT11;
  6. показать таблицу и, при `--apply-best`, оставить лучший;
- кнопка «Сравнить ALT9/ALT11» в GUI;
- сохранять результат проверки с временем и профилем сети.

**Риски:** требует helper/root, перезапускает zapret2, занимает время.
Не запускать автоматически без явного действия пользователя. Откат должен
быть гарантирован даже при ошибке.

### P3. Telegram-watchdog по реальному MTProto-запросу — средне-высокий

**Что делает NetFix:** следит за статистикой прокси; если соединения
появляются, а прогресса нет, сначала чистит пул, потом перезапускает ядро;
не более 3 перезапусков за 30 минут.

**Почему это нужно LinFix:** Guard уже ловит лавину `CF proxy failed` и
зависания H2, но не «сервер молчит, а ошибок в логе нет». `proxyprobe.py`
уже умеет настоящий `req_pq → resPQ`.

**Как встроить:**

- раз в N минут (например, 5) при активном `tgwsproxy` запускать
  `proxyprobe.probe()`;
- 2–3 провала подряд → `systemctl --user restart tgwsproxy`;
- backoff: не более 3 перезапусков за 30 минут;
- событие в историю Guard;
- при смене сети — перезапуск, если проба не проходит;
- не трогать прокси, если он выключен пользователем.

**Риски:** ложные срабатывания при сне/переключении сети. Поэтому только
после серии провалов и с ограничением частоты.

### P4. QUIC-off как аварийный переключатель — средний, сначала эксперимент

**Что делает NetFix:** `--quic-block` заставляет YouTube идти по TCP.

**Почему это может быть полезно:** когда видео зависает на QUIC, принудительный
TCP иногда помогает.

**Как встроить:** сначала проверить, умеет ли nfqws2 дропать QUIC для
`googlevideo.com`, и не ломает ли это другие сервисы. Если делать — только
для YouTube-доменов и только ручным тумблером.

**Риски:** глобальный блок QUIC сломает другие сервисы. Без замеров не
включать.

### P5. Память рабочего CF-домена по сетям — средний, опционально

**Что делает NetFix:** хранит `cf_unfreeze_records` с ключом «тип сети +
оператор/регион/фингерпринт» и подставляет рабочий адрес при возврате в сеть.

**Почему это может быть полезно LinFix:** ноутбук ходит между сетями, а
рабочий CF-домен может отличаться. Сейчас в LinFix один глобальный список.

**Как встроить:** ключ сети (SSID + gateway MAC или UUID подключения
NetworkManager), значение — рабочий CF-домен, TTL и дата проверки.

**Риски:** приватность SSID, устаревшие записи, ложные совпадения. Нужен
сброс и ручное управление.

### P6. Подпись списка CF-доменов — средний, безопасность

**Что делает NetFix:** `DnsCatalog` проверяет ECDSA-подпись списка перед
применением.

**Почему это полезно:** LinFix сейчас доверяет GitHub/fallback без подписи.
Подпись защищает от подмены списка.

**Как встроить:** ECDSA P-256, публичный ключ в репозитории, подпись в CI,
проверка перед применением, fallback на встроенный список.

**Риски:** управление ключом, сложность CI. Можно отложить.

### P7. Экспорт/импорт профиля — низкий

`linfix youtube export` / `import` или копирование строки профиля. Полезно
для поддержки и обмена, но не срочно.

### P8. Очистка состояния после обновления — низкий

`UpdateCleanup` в NetFix удаляет устаревшие prefs и кэш. В LinFix состояние
небольшое, но аналогичная очистка может пригодиться после смены форматов
конфига.

## 4. Что не стоит тащить

- **byedpi-флаги** (`-H`, `-L`, `-u`, `-A`, `-m4`) — у LinFix nfqws2,
  они не заработают.
- **Android VPN, TV, Play Protect, accessibility, APK-установку** — другая
  платформа.
- **GPL-3.0 код** — LinFix под MIT; только идеи и собственный код.
- **«Постоянную память по серверам»** — в APK это часовой кэш byedpi, а не
  сохранение на диск.
- **Глобальный блок QUIC** — сломает другие сервисы; только точечно и после
  тестов.
- **Копирование CF-failover как есть** — у LinFix другой TgWsProxy и другой
  способ управления CF-путём.

## 5. Предлагаемый план

### 0.6.29 — видео-проверка

- `linfix youtube check`;
- `probe_video()` с player API, 128 КБ, fallback-узлом;
- проверка в «Диагностике»;
- кнопка «Проверить видео» в «Настройках»;
- тесты на разбор ответа, fallback и ошибки;
- README + `docs/DECISIONS.md`.

### 0.6.30 — сравнение профилей

- `linfix youtube test`;
- временное применение ALT9/ALT11 через `applystrategy`;
- гарантированный откат;
- `--apply-best`;
- GUI-кнопка «Сравнить ALT9/ALT11».

### 0.6.31 — Telegram-watchdog

- `proxyprobe` в Guard;
- перезапуск `tgwsproxy` после серии провалов;
- backoff и события в истории;
- проверка на смену сети.

### Backlog

- P4 QUIC-off после эксперимента;
- P5 память CF-домена по сетям;
- P6 подпись списка CF;
- P7 экспорт/импорт;
- P8 очистка состояния.

## Приложение A. Ключевые константы VideoCascade

```text
VIDEO_HOSTS       = ":googlevideo.com"
CACHE_TTL_SECONDS = "3600"
DEAD_TTL_SECONDS  = "120"
REPLY_TIMEOUT_MS  = "2000"
FAILURE_TRIGGERS  = "t,s,c"
BYTE_SPLIT_GROUP  = "-m4 -r1:4096:1"
DIRECT_GROUP      = ""
```

TCP-группы:

```text
-r5+s -s25+s -d1
-q5+s -s25+s
-d5+s -d25+s
-r5+s -s50+s
-d1+s -d5+s -d10+s -d25+s
```

## Приложение B. Файлы источника, на которые опирался анализ

- `app/src/main/java/com/rupleide/netfix/core/dpibypass/VideoCascade.kt`
  (нет в публичном репо; взят из APK)
- `app/src/main/java/com/rupleide/netfix/core/dpibypass/StreamChunkProbe.kt`
- `app/src/main/java/com/rupleide/netfix/core/dpibypass/StrategyTester.kt`
- `app/src/main/java/com/rupleide/netfix/core/dpibypass/StrategyTestManager.kt`
- `app/src/main/java/com/rupleide/netfix/core/dpibypass/VideoFastFail.kt`
- `app/src/main/java/com/rupleide/netfix/core/dpibypass/VideoNoQuic.kt`
- `app/src/main/java/com/rupleide/netfix/core/dpibypass/ByeDpiVpnService.kt`
- `app/src/main/java/com/rupleide/netfix/core/tgproxy/TgProxyController.kt`
- `app/src/main/java/com/rupleide/netfix/core/tgproxy/TgProxyRecoveryPlanner.kt`
- `app/src/main/java/com/rupleide/netfix/core/tgproxy/StaleProxyDetector.kt`
- `native/tgproxy-rust/src/proxy.rs`
- `app/src/main/java/com/rupleide/netfix/core/update/UpdateManager.kt`
- `app/src/main/java/com/rupleide/netfix/core/UpdateCleanup.kt`
- `app/src/main/java/com/rupleide/netfix/core/dnscheck/DnsCatalog.kt`
- `app/src/main/java/com/rupleide/netfix/core/dnscheck/TunnelDnsCheck.kt`
- `app/src/main/java/com/rupleide/netfix/core/YoutubeClient.kt`
- `app/src/main/java/com/rupleide/netfix/service/NetFixAccessibilityService.kt`
- `app/src/main/java/com/rupleide/netfix/service/BootAutostart.kt`
- `app/src/main/AndroidManifest.xml`
