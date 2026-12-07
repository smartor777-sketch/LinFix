# Как работает кастомный DNS

Custom DNS выбирает, **какой DNS-сервис опрашивать**. Это отдельный слой от **nfqws2**, **mdig**, **systemd-resolved/NetworkManager**, **TgWsProxy** и от **системного DNS**.

## Сначала проверяйте DNS-сервис

Любой DNS-сервис (в т.ч. свой, не из списка) перед использованием проверяйте в **«DNS» → «Тестирование»** (`check_provider`): протокол `plain`/`dot`/`doh`, ответ A/AAAA, доступность/маршрут/timeout, `ok`, `timing`. **No silent fallback** на системный DNS. **Если Вы не уверены, что это необходимо сделать, то не делайте!**

## Два уровня: custom-DNS (LinFix) vs системный DNS

- **DNS для избранных сайтов (e.g. Zapret list), per-domain.** **Custom DNS в LinFix (`provider=custom`, `scope=zapret_only`).** Выбранный DNS используется LinFix для **собственных проверок по Zapret-доменам** и для построения per-site списка (`mdig`→ipset). **Системный DNS ОС не меняется; nfqws2 не меняется; `nfqws2 system DNS not changed`.** `apply_all=false`. `scope=zapret_only`. No silent system-DNS fallback / custom→system / no silent downgrade. TgWsProxy/CF-прокси и `kws2.*`/`kws4.*` исключаются. «Сохранить свой DNS» проверяет сервер и сохраняет `provider=custom` + `custom_servers` + дату/время проверки (`custom_last_check`), **не** меняет системный DNS.
- **Глобальный DNS в системе / Сменить системный DNS → X (app→X, Design-1).** Меняет DNS **всей системы/для всех приложений**, не per-domain. Отдельная **явная** кнопка с `explicit`-подтверждением и красным предупреждением. **Меняет системный DNS ОС-wide** (`nameserver X`, `dns-nameservers X`, один DNS X), `system_dns_changed=true`. `check_provider(X)` сначала; **no silent fallback**; `apply_all=false`; **не route-all**; `nfqws2 system DNS not changed`; backup + rollback; нужны root/pkexec. **Ничего не применяется без подтверждения.** Это отдельно от custom-сохранения выше.

## nfqws2 + mdig (Zapret-only, per-site)

- **nfqws2** фильтрация (`--hostlist`, `--ipset`, `--filter-l7=dns`, `--filter-udp`, ...) — **отдельно** от DNS-сервера. `nfqws2 system DNS not changed`. `nfqws2_changed` отдельно от `system_dns_changed`/`nftables_changed`.
- **mdig** (zapret2 `/opt/zapret2/mdig/mdig`) резолвит список доменов через **заданный сервер** → per-site **ipset** (`zapret-ip.txt`, `zapret-ip6.txt`, `zapret-hosts.txt`), **не** для всех приложений; arbitrary domain list; cap; no silent; no raw DNS saved; no secrets. `nfqws2` matching app-IP==ipset + hostlist/`ipcache`.
- **nfqws2 + mdig real apply** (per-site, `scope=zapret_only`): `nfqws2_changed=true` только после реального apply + verify; `explicit_confirm`; root/helper; dry-run first; backup + rollback; smoke `nfqws2 + mdig`; `apply_all=false`; `nfqws2 system DNS not changed`; no silent. (Отдельно от app→X system DNS.)
- **nfqws2 DNS extraction** — `udp sport 53`→NFQUEUE (`80-dns-intercept`, `nftables`), только **plain UDP-53 source-port-53**, **не** DoT/DoH; `nftables_changed` отдельно; backup `nft list ruleset`. 

## nfqws2 system DNS vs system DNS

nfqws2 **не запускает DNS-сервер**, **не меняет app/system DNS**, **не делает DNS-fallback**, **не rewrite'ит DNS-ответ** (без custom-Lua). app должен иметь DNS-endpoint. `nft queue bypass` ≠ DNS-fallback; `nfqws2 reinject`/`VERDICT_PASS` ≠ DNS switch. `nfqws2 system DNS not changed`.

## Per-app DNS

Не native per-app `systemd-resolved`. Per-app требует собрать **домены** приложения + отдельный network namespace/`dnsmasq`/`unbound` + mounted `resolv.conf`, per-app DNS proxy, `nftables` uid/gid/cgroup+`TPROXY`, и т.п. **`nfqws2` per-app не назначает DNS.** Отдельный функционал.

## Гарантии

No silent system-DNS fallback; no silent custom→system; no silent downgrade; no raw DNS saved; no secrets; no arbitrary shell; nothing applied by default; `explicit_confirm`; backup + rollback; `system_dns_changed` / `nfqws2_changed` / `nftables_changed` honest; `apply_all=false`; `scope=zapret_only`. 
