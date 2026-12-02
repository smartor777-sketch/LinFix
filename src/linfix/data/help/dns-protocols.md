# Что такое plain DNS, DoT и DoH

## plain DNS

**Plain DNS** — обычный DNS без шифрования DNS-трафика. Обычно используется UDP или TCP port **53**. Клиент спрашивает DNS-сервер, получает `A`/`AAAA`, `CNAME`, `TXT`, `NS`, `SOA` и другие записи.

- **Плюсы:** просто, быстро, поддерживается везде.
- **Минусы:** запросы/ответы могут быть видны/перехвачены, фильтрованы или подменяться; без `DNSSEC` аутентичность ответа не гарантируется.
- **LinFix:** `dig @server +notcp A/AAAA`; current system DNS или custom IPv4/IPv6; no silent system fallback для custom.

## DoT — DNS over TLS

**DoT** — DNS поверх TLS, обычно **TCP port 853**. DNS-запросы/ответы шифруются, но **не меняется сам трафик приложений**. Provider всё равно видит запрашиваемые домены.

- Нужны TLS certificate validation, `tls-hostname`, `servername`, bootstrap IP/hostname.
- **Плюсы:** защита DNS-канала от перехвата/подмены, если provider доступен.
- **Минусы:** медленнее plain (TLS handshake), port 853 может быть заблокирован; не гарантирует доступ к сайтам.
- **LinFix prototype:** `dig -p 853 @server +tls +tls-ca +tls-hostname=... A/AAAA`; no plain fallback.

## DoH — DNS over HTTPS

**DoH** — DNS поверх HTTPS, обычно **TCP 443**, RFC8484. `POST`/`GET` с `Content-Type: application/dns-message`, `Accept`, endpoint вида `https://dns.example/dns-query`. DNS-канал шифруется TLS.

- Provider всё равно видит DNS-запросы; `DoH` не гарантирует обход DPI/блокировок и не защищает сам трафик приложения.
- Нужны HTTPS/TLS validation, endpoint path, bootstrap, `Accept`, response parsing.
- Может быть медленнее plain (TLS + HTTP), но иногда работает там, где plain DNS блокируется.
- **LinFix prototype:** `dig @host +https=/dns-query A/AAAA`; no plain fallback.

## `DNSSEC` отдельно

`DNSSEC` проверяет подписи зоны/цепочки доверия. Это **не то же самое**, что DoT/DoH. DoT/DoH шифруют транспорт; `DNSSEC` помогает с аутентичностью ответа, но не шифрует запрос.

## Что значит `FAIL`

`FAIL` в LinFix-проверке означает, что не вернулся валидный IPv4/IPv6 `A/AAAA`. Это **не обязательно** значит блокировку сайта, проблему TLS/`nfqws2`, или отсутствие домена. `_domainkey` (DKIM) часто не имеет A/AAAA; для `nfqws2` hostlist само имя может быть полезным.

## `nfqws2`

Текущий Zapret-only custom-DNS check **не меняет** `nfqws2`, `mdig`, system DNS, `systemd-resolved`, NetworkManager и `TgWsProxy`. Реальный `nfqws2` по-прежнему использует system DNS.
