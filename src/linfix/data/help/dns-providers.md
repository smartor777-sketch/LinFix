# Информация о провайдерах DNS

## Базовые публичные resolver’ы

- **Cloudflare 1.1.1.1**: `1.1.1.1`, `1.0.0.1`, IPv6; DoT `cloudflare-dns.com`; DoH `https://cloudflare-dns.com/dns-query`.
- **Google Public DNS 8.8.8.8**: `8.8.8.8`, `8.8.4.4`, IPv6; DoT `dns.google`; DoH `https://dns.google/dns-query`.
- **Quad9 9.9.9.9**: `9.9.9.9`, `149.112.112.112`, IPv6; secured blocking; DoT `dns.quad9.net`; DoH `https://dns.quad9.net/dns-query`.
- **AdGuard DNS 94.140.14.14**: `94.140.14.14`, `94.140.15.15`, IPv6; filtering; DoT `dns.adguard-dns.com`; DoH `https://dns.adguard-dns.com/dns-query`.
- **OpenDNS / Cisco Umbrella**: `208.67.222.222`, `208.67.220.220`; basic usually no registration; customization/Umbrella can require account; DoT `dns.opendns.com`; DoH `https://doh.opendns.com/dns-query`.
- **Yandex DNS 77.88.8.8**: `77.88.8.8`, `77.88.8.1`, IPv6; basic; safe/family variants separate.

## Дополнительные провайдеры

- **Comss.one DNS**: plain currently `45.8.146.108`, `45.8.146.110`, `91.107.124.176`; official DoT `dns.comss.one`, DoH `https://dns.comss.one/dns-query`; filtering/privacy/availability check.
- **Xbox DNS / xbox-dns.ru**: `111.88.96.54`, `111.88.96.55`, IPv6 `2a00:ab00:1233:26::50`, `2a00:ab00:1233:26::51`; DoT `xbox-dns.ru`, DoH `https://xbox-dns.ru/dns-query`; Smart DNS + **Supercell** support + public fallback; `xbox-dns.ru/test`.
- **WLRus DNS**: `dns.wlrus.cfd`, `95.85.240.254`, `138.124.254.134`; DoH `https://dns.wlrus.cfd/dns-query`, DoT `dns.wlrus.cfd`; WL DNS smart DNS/SNI proxy; old IPv4/service availability check.
- **GeoHide DNS**: `dns.geohide.ru`, `193.233.112.67`, `193.233.112.68`; DoH `https://dns.geohide.ru/dns-query`, DoT `dns.geohide.ru`; `:444`, `servers.json`, current service availability check; Smart DNS not just DNS.
- **AstraCat DNS**: `135.106.217.200`, `135.106.197.22`, `dns.astracat.network`; DoH `https://dns.astracat.network/dns-query`, DoT `dns.astracat.network`; recursive + Smart DNS; current availability check; official page can 403.
- **Dagami DNS**: `48.102.213.179`, `dns.dagami.ru`, DoH `https://dns.dagami.ru/dns-query`, DoT `dns.dagami.ru`; Luma `91.218.247.249`; Smart DNS/service rules + availability check.
- **NullsProxy DNS**: `dns.nullsproxy.com`, DoT `dns.nullsproxy.com`, DoH `https://dns.nullsproxy.com/dns-query`; classic DNS **TCP-only port 53, UDP disabled**, IP not permanent; specialized **Supercell** regional unblock/SNI proxy, not general DPI.

## Про `Supercell` / `Supersell`

- **`Supercell`** — компания/игры (`Brawl Stars`, `Clash Royale`, `Clash of Clans`, `Supercell ID`).
- **`Supersell`** — отдельного DNS-провайдера такого имени не найдено; не добавляется.
- **Xbox DNS** (`xbox-dns`) и **NullsProxy DNS** (`nullsproxy`) — разные сервисы. Xbox DNS указывает поддержку Supercell; NullsProxy — отдельный Supercell-specific provider.

## Ограничения

- `DNS` provider меняет только DNS-ответы, **не трафик приложения**; не гарантирует доступ к сайтам/сервисам.
- Многие сервисы — Smart DNS/special-domain proxy, не полный VPN и не general DPI bypass.
- **Без регистрации не гарантировано**; проверять текущие official docs/доступность.
- `DoT`/`DoH` endpoint hostnames/ports/bootstrap нужно проверять.
- Текущий LinFix Zapret-only `plain` checker использует IPv4/IPv6 + `dig`; **DoT/DoH provider prototype** отдельно; **nfqws2/system DNS/TgWsProxy не меняются**.
