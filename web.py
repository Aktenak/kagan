"""Yerel web arayüzü: yalnız 127.0.0.1, tek kullanıcı (sahip), tek seferde tek tur.
Kullanım: python web.py  ->  http://127.0.0.1:8765
Telefon: politikanın 'web' bölümündeki Tailscale adresleri de dinlenir.
HTTPS gerekmez: Tailscale trafiği zaten WireGuard ile uçtan uca şifreli; internete/LAN'a hiç açılmaz.
"""
import hmac
import json
import re
import socket
import threading
import time
import uuid
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from brifing import Brifingci
from harness import Harness, ModelHatasi, http_istemci, mcp_baslat
from policy import Politika, web_adresi_gecerli

try:
    import web_gelistirici as gelistirici
    from web_gelistirici import _incele  # noqa: F401  (yildirim/uretim testleri buradan okur)
except ImportError:  # yayınlanan uygulamada yok
    gelistirici = None

ADRES, PORT = "127.0.0.1", 8765
ONAY_ZAMAN_ASIMI = 120.0
UYGULAMA_ADI = "Aktenak Kağan"  # başlık ve <title>; modelin adı değil, tek yerden değişir
MAKS_GOVDE = 64 * 1024

# Temalar yalnız bir CSS değişken kümesidir (düzen değişmez): ad, kip, bg pn ln tx mu ac, yazı ailesi f (s/m/r), köşe r (px), çizgi stili.
# Yeni tema = bir satır. act (vurgu üstü yazı rengi) aşağıda ac'nin parlaklığından hesaplanır; tema.js bu tabloyu satır içi alır.
def _T(ad, mod, bg, pn, ln, tx, mu, ac, f, r, cizgi="solid"):
    return dict(ad=ad, mod=mod, bg=bg, pn=pn, ln=ln, tx=tx, mu=mu, ac=ac, f=f, r=r, cizgi=cizgi)


def _kontrast(a, b):  # WCAG 2.x
    def l(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    x, y = sorted((l(a), l(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


TEMALAR = {
    "acik": _T("Açık", "normal", "#ffffff", "#f6f6f7", "#d9d9de", "#111111", "#5f6368", "#2b5fd9", "s", 6),
    "klasik-koyu": _T("Klasik koyu", "normal", "#1a1a1a", "#232323", "#333333", "#e8e6e3", "#8a8885", "#d97757", "s", 8),
    "murdum": _T("Mürdüm", "normal", "#1b1826", "#24202f", "#36304a", "#e6e3f0", "#8d87a3", "#9d8cf2", "s", 8),
    "minimal": _T("Minimal", "normal", "#161616", "#161616", "#2a2a2a", "#ededed", "#7d7d7d", "#ededed", "s", 0),
    "siberpunk": _T("Siberpunk", "normal", "#141218", "#1c1a21", "#3a2f33", "#ece6e8", "#8f8589", "#e5484d", "m", 2),
    "nord": _T("Nord", "normal", "#2e3440", "#3b4252", "#4c566a", "#eceff4", "#9aa3b5", "#88c0d0", "s", 6),
    "monokrom": _T("Monokrom", "normal", "#000000", "#0d0d0d", "#2b2b2b", "#ffffff", "#8c8c8c", "#ffffff", "m", 0),
    "gece-kagidi": _T("Gece kâğıdı", "normal", "#191c2b", "#21253a", "#343a57", "#e9e7f2", "#8e92ad", "#f0b6c8", "r", 12),
    "orman": _T("Orman", "normal", "#141a16", "#1a221d", "#2c3a31", "#e4ece6", "#86978b", "#5fb37f", "s", 8),
    "kirmizi-minimal": _T("Kırmızı minimal", "normal", "#171414", "#1f1a1a", "#352b2b", "#eee6e6", "#978a8a", "#d9534f", "s", 6),
    "celik-mavi": _T("Çelik mavi", "normal", "#121821", "#18202b", "#2a3646", "#e3eaf2", "#8695a8", "#4a9eda", "s", 8),
    "kuzey": _T("Kuzey", "normal", "#0f1a1c", "#152325", "#26393c", "#e2eeee", "#84a0a1", "#5ec4b0", "s", 10),
    "luks": _T("Lüks", "normal", "#14120e", "#1b1914", "#3a3427", "#efe9dc", "#9a917f", "#c9a45c", "r", 2),
    "klasik-mavi": _T("Klasik mavi", "kahya", "#042C53", "#063661", "#185FA5", "#E6F1FB", "#85B7EB", "#85B7EB", "m", 6),
    "uzay": _T("Uzay", "kahya", "#03070f", "#070d19", "#16243d", "#d6e2f2", "#6e83a3", "#a5b4fc", "m", 6),
    "blueprint": _T("Blueprint", "kahya", "#0d3b66", "#0d3b66", "#5b8cc0", "#f4f8fc", "#a9c4e0", "#ffffff", "m", 0, "dashed"),
}
for _t in TEMALAR.values():  # vurgu üstü yazı: koyu ya da açık, hangisi daha okunaklıysa
    _t["act"] = max(("#111111", "#ffffff"), key=lambda c: _kontrast(c, _t["ac"]))
CSP = "default-src 'self'; img-src 'self'; script-src 'self'; frame-ancestors 'none'"

SAYFA = """<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__AD__</title><link rel="stylesheet" href="/stil.css"><script src="/tema.js"></script></head>
<body class="sohbet"__GEL__>
<header id="ust">
  <button id="sol-ac" class="ikon" type="button" aria-label="Sohbet geçmişi panelini aç/kapat" aria-expanded="true" aria-controls="sol">
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><rect x="1.5" y="2.5" width="15" height="13" rx="2" fill="none" stroke="currentColor" stroke-width="1.5"/><line x1="6.5" y1="2.5" x2="6.5" y2="15.5" stroke="currentColor" stroke-width="1.5"/></svg>
  </button>
  <h1>__AD__</h1>
  <button id="sag-ac" class="ikon" type="button" aria-label="Onay ve işlem akışı panelini aç/kapat" aria-expanded="true" aria-controls="sag">
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><rect x="1.5" y="2.5" width="15" height="13" rx="2" fill="none" stroke="currentColor" stroke-width="1.5"/><line x1="11.5" y1="2.5" x2="11.5" y2="15.5" stroke="currentColor" stroke-width="1.5"/></svg>
    <span id="rozet" aria-label="Bekleyen onay" hidden>0</span>
  </button>
</header>
<div id="alan">
<nav id="sol" class="panel" aria-label="Sohbet geçmişi">
  <div id="sol-kaydir">
    <button id="yeni-sohbet" type="button">+ Yeni sohbet</button>
    <div id="sohbet-liste"></div>
    <p class="soluk">Yeni sohbet modelin bağlamını da sıfırlar. Geçmiş sohbetler yalnız bu tarayıcıda durur; model onları hatırlamaz.</p>
  </div>
  <button id="kullanici" type="button" aria-haspopup="menu" aria-expanded="false">
    <span class="avatar" aria-hidden="true">S</span><span class="ad">Siz</span>
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 5l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
  </button>
</nav>
<aside id="durum-kol" aria-label="Sistem durumu">
  <div id="halka" data-durum="hazir" role="status"><span id="halka-yazi">HAZIR</span></div>
  <div id="durum-satirlar">
    <span id="d-token">token —</span><span id="d-taint">taint: yok</span><span id="d-araclar">araçlar: —</span><span id="d-model">—</span>
  </div>
</aside>
<main id="orta">
<section id="brifing" class="kart" aria-label="Günün brifingi" hidden>
  <div class="kart-ust">
    <strong id="brifing-baslik">Günün brifingi</strong>
    <button id="brifing-dar" class="ikon" type="button" aria-expanded="true" aria-controls="brifing-govde" aria-label="Brifingi daralt">▾</button>
    <button id="brifing-kapat" class="ikon" type="button" aria-label="Brifingi kapat">×</button>
  </div>
  <div id="brifing-govde">
    <pre id="brifing-metin"></pre>
    <button id="brifing-yenile" type="button">Yenile</button>
  </div>
</section>
<p id="bilgi" class="soluk" role="status" hidden></p>
<p id="gecmis-not" class="soluk" hidden>Geçmiş sohbet: model bu konuşmayı hatırlamıyor. Yazarsan yeni sohbet başlar.</p>
<div id="gecmis" role="log" aria-live="polite" aria-label="Sohbet geçmişi"></div>
<div id="geri" hidden>
  <button id="begen" type="button">Beğen</button>
  <button id="duzelt-ac" type="button">Düzelt</button>
  <span id="geri-durum" role="status"></span>
</div>
<form id="duzelt-form" hidden>
  <label for="duzelt-metin">Doğru cevap</label>
  <textarea id="duzelt-metin" rows="3"></textarea>
  <button type="submit">Düzeltmeyi gönder</button>
</form>
<form id="form">
  <label for="mesaj" class="soluk">Mesajınız (Enter gönderir, Shift+Enter yeni satır)</label>
  <textarea id="mesaj" rows="3" autofocus></textarea>
  <button id="gonder" type="submit">Gönder</button>
</form>
<div id="alt">
  <select id="model" disabled aria-label="Etkin model"><option>…</option></select>
  <span id="token" title="Bugünkü token / günlük tavan">—</span>
</div>
</main>
<aside id="sag" class="panel" aria-label="Onaylar ve işlem akışı">
  <div role="tablist" aria-label="Sağ panel sekmeleri">
    <button id="sekme-onay" type="button" role="tab" aria-selected="true" aria-controls="sayfa-onay">Onaylar (0)</button>
    <button id="sekme-akis" type="button" role="tab" aria-selected="false" aria-controls="sayfa-akis">İşlem akışı</button>
  </div>
  <div id="sayfa-onay" role="tabpanel" aria-labelledby="sekme-onay">
    <div id="onay" role="alertdialog" aria-live="assertive" hidden></div>
    <h3>Bu oturumun makbuzları</h3>
    <ul id="makbuz-liste" class="akis"></ul>
  </div>
  <div id="sayfa-akis" role="tabpanel" aria-labelledby="sekme-akis" hidden>
    <ul id="akis-liste" class="akis"></ul>
  </div>
</aside>
</div>
<dialog id="ayarlar" aria-labelledby="ayarlar-baslik">
  <h2 id="ayarlar-baslik">Ayarlar</h2>
  <fieldset id="tema-normal"><legend>Tema</legend></fieldset>
  <fieldset id="tema-kahya"><legend>Kâhya teması</legend></fieldset>
  <fieldset><legend>Mod</legend>
    <label><input type="radio" name="mod" value="kahya"> Kâhya</label>
    <label><input type="radio" name="mod" value="normal"> Normal</label>
  </fieldset>
  <p class="soluk">Normal ve Kâhya temaları ayrı saklanır; yalnız etkin modun listesi görünür.</p>
  <button id="ayarlar-kapat" type="button">Kapat</button>
</dialog>
<script src="/app.js"></script></body></html>
""".replace("__AD__", UYGULAMA_ADI).replace("__GEL__", " data-gelistirici" if gelistirici else "")

STIL = """:root{color-scheme:light;--bg:#fff;--yuzey:#f6f6f7;--cizgi:#d9d9de;--yazi:#111;--soluk:#5f6368;--vurgu:#2b5fd9;--act:#fff;--font:system-ui,sans-serif;--r:6px;--cs:solid;--uyari:#b45f00;--uyarit:#fff;--hata:#b00020;--k:var(--yuzey);--a:var(--bg);--hover:color-mix(in srgb,var(--yazi) 9%,var(--bg));--uyaribg:color-mix(in srgb,var(--uyari) 12%,var(--bg));--hatabg:color-mix(in srgb,var(--hata) 12%,var(--bg))}
html:not([data-tema=acik]){--uyari:#e0a030;--uyarit:#111;--hata:#ff8a80}
[hidden]{display:none!important}
body{font:16px/1.5 var(--font);margin:0;background:var(--bg);color:var(--yazi)}
main{max-width:46rem;margin:0 auto;padding:1rem}
.m{white-space:pre-wrap;border:1px var(--cs) var(--cizgi);border-radius:var(--r);padding:.5rem .75rem;margin:.5rem 0}
.m.k{background:var(--k)}.m.a{background:var(--a)}.m.h{background:var(--hatabg);border-color:var(--hata)}
.kart{border:3px var(--cs) var(--uyari);background:var(--uyaribg);padding:.75rem;margin:.5rem 0;border-radius:var(--r)}
.kalan{margin:.4rem 0 0;font-variant-numeric:tabular-nums}
.kart pre{white-space:pre-wrap;word-break:break-word}
.kart-ust{display:flex;align-items:center;gap:.4rem}
.kart-ust strong{flex:1}
.kart-ust button{margin:0;line-height:1;padding:.25rem .5rem}
#brifing{flex:none;border:1px var(--cs) var(--vurgu);background:var(--yuzey)}
#brifing-govde{max-height:40vh;overflow:auto}
textarea,select{display:block;width:100%;box-sizing:border-box;font:inherit;background:var(--bg);color:var(--yazi);border:1px var(--cs) var(--cizgi);border-radius:var(--r)}
button{font:inherit;padding:.4rem .9rem;margin:.4rem .4rem .4rem 0;background:var(--yuzey);color:var(--yazi);border:1px var(--cs) var(--cizgi);border-radius:var(--r);cursor:pointer}
#gonder,.birincil{background:var(--vurgu);color:var(--act);border-color:var(--vurgu)}
#onay .birincil{background:var(--uyari);color:var(--uyarit);border-color:var(--uyari)}  /* onay her temada amber: kırmızı vurgulu temada tehlike düğmesine benzemesin */
button:disabled{opacity:.5;cursor:default}
button:focus,textarea:focus,select:focus,input:focus,[role=menuitem]:focus{outline:3px var(--cs) var(--vurgu);outline-offset:2px}
.soluk{color:var(--soluk);font-size:.85rem}
body.sohbet{height:100vh;display:flex;flex-direction:column;overflow:hidden}
#ust{display:flex;align-items:center;gap:.5rem;padding:.35rem .75rem;border-bottom:1px var(--cs) var(--cizgi);background:var(--yuzey)}
#ust h1{font-size:1.1rem;margin:0;flex:1}
#ust button{margin:0}
.ikon{position:relative;padding:.3rem .45rem;line-height:0}
#rozet{position:absolute;top:-6px;right:-6px;background:#d00;color:#fff;border-radius:999px;font:700 .7rem/1.1rem system-ui;min-width:1.1rem;text-align:center}
#alan{flex:1;display:flex;min-height:0}
.panel{width:17rem;flex:none;overflow:auto;box-sizing:border-box;padding:.6rem;background:var(--yuzey);border-right:1px var(--cs) var(--cizgi)}
#sol{display:flex;flex-direction:column;overflow:hidden}
#sol-kaydir{flex:1;min-height:0;overflow:auto}
#sag{width:21rem;border-right:0;border-left:1px var(--cs) var(--cizgi)}
#orta{flex:1;min-width:0;max-width:none;margin:0;display:flex;flex-direction:column;overflow:auto;width:100%}
#gecmis{flex:1;min-height:6rem;overflow:auto;margin-bottom:.5rem}
#alt{display:flex;justify-content:space-between;align-items:center;gap:1rem;margin-top:.3rem}
#alt select{width:auto}
#token{font-variant-numeric:tabular-nums;color:var(--soluk)}
#sohbet-liste h3,#sag h3{font-size:.8rem;color:var(--soluk);margin:.8rem 0 .2rem;text-transform:uppercase}
.satir{position:relative}
.oge{display:block;width:100%;text-align:left;margin:.1rem 0;padding-right:2.2rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;background:transparent;border-color:transparent}
.oge:hover,.satir:focus-within .oge{background:var(--hover)}
.oge[aria-current=true]{background:var(--bg);border-color:var(--cizgi)}
.nokta{position:absolute;right:.2rem;top:50%;transform:translateY(-50%);margin:0;padding:.1rem .45rem;border-color:transparent;background:transparent;opacity:0;font-weight:700}
.satir:hover .nokta,.satir:focus-within .nokta,.nokta[aria-expanded=true]{opacity:1;background:var(--hover)}
@media (hover:none){.nokta{opacity:1}}
#kullanici{display:flex;align-items:center;gap:.5rem;width:100%;margin:.4rem 0 0;border-color:transparent;background:transparent;text-align:left}
#kullanici:hover,#kullanici[aria-expanded=true]{background:var(--hover)}
#kullanici .ad{flex:1}
.avatar{display:inline-grid;place-items:center;width:1.7rem;height:1.7rem;border-radius:50%;background:var(--yazi);color:var(--bg);font-weight:700;font-size:.85rem}
#menu{position:fixed;z-index:20;min-width:11rem;padding:.25rem;background:var(--yuzey);color:var(--yazi);border:1px var(--cs) var(--cizgi);border-radius:var(--r)}
#menu [role=menuitem]{display:block;width:100%;box-sizing:border-box;margin:0;padding:.4rem .7rem;border:0;border-radius:5px;background:transparent;color:inherit;text-align:left;text-decoration:none;cursor:pointer}
#menu [role=menuitem]:hover,#menu [role=menuitem]:focus{background:var(--hover)}
#menu .tehlike{color:var(--hata)}
dialog{max-height:85vh;overflow:auto;background:var(--bg);color:var(--yazi);border:1px var(--cs) var(--cizgi);border-radius:var(--r);padding:1rem 1.25rem;min-width:16rem}
dialog::backdrop{background:rgba(0,0,0,.5)}
dialog h2{font-size:1.1rem;margin:0 0 .5rem}
dialog fieldset{border:1px var(--cs) var(--cizgi);border-radius:var(--r);margin:.5rem 0}
dialog fieldset{display:grid;grid-template-columns:repeat(auto-fill,minmax(11rem,1fr));gap:.3rem 1rem}
dialog label{display:flex;align-items:center;gap:.3rem}
.ornek{display:inline-flex;gap:.15rem;margin-left:auto}
.ornek i{width:.75rem;height:.75rem;border-radius:50%;border:1px var(--cs) var(--cizgi)}
[role=tablist]{display:flex;gap:.3rem}
[role=tab]{margin:0}
[role=tab][aria-selected=true]{background:var(--yazi);color:var(--bg)}
.akis{list-style:none;padding:0;margin:.4rem 0;font-size:.85rem}
.akis li{padding:.25rem 0;border-bottom:1px var(--cs) var(--cizgi);word-break:break-word}
.akis time{color:var(--soluk);margin-right:.4rem}
#durum-kol{display:none}
html[data-mod=kahya] #durum-kol{display:flex;flex-direction:column;align-items:stretch;width:170px;box-sizing:border-box;padding:1rem .6rem;border-right:1px var(--cs) var(--cizgi);background:var(--bg);overflow:auto;font:.78rem/1.5 ui-monospace,Consolas,monospace;color:var(--yazi)}
#halka{position:relative;width:6.5rem;height:6.5rem;border-radius:50%;display:grid;place-items:center;margin:.6rem auto 1.2rem;flex:none;color:var(--yazi);font:700 .8rem ui-monospace,Consolas,monospace;letter-spacing:.12em}
#halka::before{content:"";position:absolute;inset:0;border-radius:50%;border:3px var(--cs) var(--vurgu)}
#halka[data-durum=dusunuyor]::before{border-color:var(--cizgi);border-top-color:var(--vurgu)}
#halka[data-durum=onay]::before{border-color:var(--uyari)}
#durum-satirlar{display:flex;flex-direction:column;gap:.35rem;width:100%;word-break:break-word}
@media (prefers-reduced-motion:no-preference){
  #halka[data-durum=hazir]::before{animation:nefes 3.2s ease-in-out infinite}
  #halka[data-durum=dusunuyor]::before{animation:don 1.1s linear infinite}
  #halka[data-durum=onay]::before{animation:nefes 1s ease-in-out infinite}
}
@keyframes nefes{50%{opacity:.35}}
@keyframes don{to{transform:rotate(360deg)}}
html[data-mod=kahya] #ust h1{font:600 .9rem ui-monospace,Consolas,monospace;letter-spacing:.18em;text-transform:uppercase;color:var(--yazi)}
html[data-mod=kahya] #alan{display:grid;grid-template-columns:170px minmax(0,1fr);grid-template-rows:minmax(0,1fr)}
html[data-mod=kahya] #alt{display:none}
html[data-mod=kahya] #durum-kol #kullanici{margin-top:auto;padding:.4rem .3rem;font:inherit;color:var(--yazi)}
html[data-mod=kahya] #orta{box-sizing:border-box;width:auto;padding:1rem 1.5rem}
html[data-mod=kahya] .panel{position:fixed;top:2.6rem;bottom:0;z-index:5;width:min(20rem,88vw)}
html[data-mod=kahya] #sol{left:0}html[data-mod=kahya] #sag{right:0}
html[data-mod=kahya] .m{border:0;border-radius:0;background:transparent;padding:0;margin:0 0 1.1rem}
html[data-mod=kahya] .m::before{content:attr(data-etk);display:block;font:.75rem ui-monospace,Consolas,monospace;letter-spacing:.08em;color:var(--soluk)}
html[data-mod=kahya] .m.a::before{color:var(--vurgu)}
html[data-mod=kahya] .m.h{color:var(--hata)}
html[data-mod=kahya] .m[data-makbuz]::after{content:"makbuz: " attr(data-makbuz);display:block;margin-top:.3rem;font:.75rem ui-monospace,Consolas,monospace;color:var(--soluk)}
html[data-mod=kahya] #gecmis{display:block}
html[data-mod=kahya] #gecmis .kart{margin:.5rem 0 1.1rem}
html[data-mod=kahya] textarea{font-family:ui-monospace,Consolas,monospace}
@media (max-width:760px){
  .panel{position:fixed;top:3rem;bottom:0;z-index:5;width:min(20rem,88vw)}
  #sol{left:0}#sag{right:0}
  .nokta{opacity:1}
  html[data-mod=kahya] #alan{grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr)}
  html[data-mod=kahya] #durum-kol{flex-direction:row;align-items:center;width:auto;padding:.3rem .75rem;gap:.7rem;border-right:0;border-bottom:1px var(--cs) var(--cizgi);overflow-x:auto;white-space:nowrap}
  html[data-mod=kahya] #halka{width:auto;height:auto;margin:0;display:flex;align-items:center;gap:.4rem;font-size:.75rem}
  html[data-mod=kahya] #halka::before{position:static;inset:auto;width:.7rem;height:.7rem;flex:none}
  html[data-mod=kahya] #durum-satirlar{flex-direction:row;width:auto;gap:.8rem}
  html[data-mod=kahya] #orta{padding:.6rem .8rem}
  html[data-mod=kahya] #durum-kol #kullanici{position:sticky;right:0;width:auto;flex:none;margin:0 0 0 auto;padding:.2rem .4rem;background:var(--bg)}
  html[data-mod=kahya] #durum-kol #kullanici .ad{display:none}
}
"""

JS = r"""'use strict';
const $ = (id) => document.getElementById(id);
const dar = () => matchMedia('(max-width: 760px)').matches;
const dep = {  // localStorage kapalıysa sessizce çalışmaya devam eder
  oku(k, v) { try { const x = localStorage.getItem(k); return x === null ? v : x; } catch (e) { return v; } },
  yaz(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* dolu/kapalı */ } },
};
let sonCevapVar = false, yerelTur = false, sonOnay = null, aktif = null, goruntulenen = null, modelAd = '', kullaniciAd = 'Siz', sonMesgul = false;
const ekMenu = [];  // uygulama.js kendi satırlarını ekler
const kah = () => document.documentElement.dataset.mod === 'kahya';
const acilisZamani = Date.now() - 2000;
const SINIR = 50;

async function api(yol, govde) {
  const o = govde === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(govde)};
  const r = await fetch(yol, o);
  return [r.status, await r.json()];
}

// ---- kip (Normal / Kâhya); tema tablosu, seçim okuma ve eski değer göçleri tema.js'te (ilk boyamadan önce uygulanır)
function modAyarla(m, ilk) {  // yalnız Ayarlar'dan değişir
  dep.yaz('mod', m); temaUygula(m);
  for (const r of document.querySelectorAll('input[name=mod]')) r.checked = r.value === m;
  $('tema-normal').hidden = m === 'kahya'; $('tema-kahya').hidden = m !== 'kahya';
  $('mesaj').placeholder = m === 'kahya' ? 'Komut verin, efendim…' : '';
  if (!ilk) {  // Kâhya'da paneller çekmece: kapalı başlar; Normal'e dönünce saklanan durum geri gelir
    acik.sol = m !== 'kahya' && !dar() && dep.oku('sol_acik', '1') === '1';
    acik.sag = m !== 'kahya' && (!!sonOnay || !dar() && dep.oku('sag_acik', '1') === '1');  // bekleyen onay Normal'de görünür kalsın
    panelUygula();
  }
  (m === 'kahya' ? $('durum-kol') : $('sol')).appendChild($('kullanici'));  // tek kullanıcı satırı: Kâhya'da durum sütununun altına taşınır
  onayYerlestir(); halka();
}

// ---- açılır menü (tek örnek): dugme yanında açılır, dışarı tıklama/Esc kapatır
let menuDugme = null;
function menuKapat(odak) {
  const m = $('menu');
  if (m) m.remove();
  if (menuDugme) { menuDugme.setAttribute('aria-expanded', 'false'); if (odak) menuDugme.focus(); }
  menuDugme = null;
}
function menuAc(dugme, ogeler, sagaHizala) {
  const acikti = menuDugme === dugme;
  menuKapat(false);
  if (acikti) return;
  const m = document.createElement('div');
  m.id = 'menu'; m.setAttribute('role', 'menu'); m.setAttribute('aria-label', dugme.getAttribute('aria-label') || dugme.textContent.trim());
  for (const o of ogeler) {
    const e = document.createElement(o.href ? 'a' : 'button');
    e.setAttribute('role', 'menuitem'); e.textContent = o.ad; e.tabIndex = -1;
    if (o.href) e.href = o.href; else e.type = 'button';
    if (o.tehlike) e.className = 'tehlike';
    e.onclick = () => { menuKapat(false); if (o.fn) o.fn(); };
    m.appendChild(e);
  }
  document.body.appendChild(m);
  const r = dugme.getBoundingClientRect(), w = m.offsetWidth, h = m.offsetHeight;
  const x = sagaHizala ? r.right - w : r.left;
  m.style.left = Math.max(8, Math.min(x, innerWidth - w - 8)) + 'px';
  m.style.top = Math.max(8, r.bottom + 4 + h > innerHeight ? r.top - h - 4 : r.bottom + 4) + 'px';
  dugme.setAttribute('aria-expanded', 'true'); menuDugme = dugme;
  m.firstChild.focus();
}
document.addEventListener('click', (e) => { if (menuDugme && !e.target.closest('#menu') && !menuDugme.contains(e.target)) menuKapat(false); });
document.addEventListener('keydown', (e) => {
  if (!menuDugme) return;
  if (e.key === 'Escape') { e.preventDefault(); menuKapat(true); return; }
  const l = [...$('menu').children], i = l.indexOf(document.activeElement);
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); l[(i + (e.key === 'ArrowDown' ? 1 : l.length - 1)) % l.length].focus(); }
  else if (e.key === 'Tab') menuKapat(false);
});

// ---- kullanıcı satırı + Ayarlar penceresi
$('kullanici').onclick = () => menuAc($('kullanici'), [
  {ad: 'Ayarlar', fn: ayarlarAc}, ...ekMenu,
  ...('gelistirici' in document.body.dataset ? [{ad: 'Kalibrasyon puanla', href: '/puanla?etiket=taban'}, {ad: 'Veri gözden geçir', href: '/veri'}] : [])], false);
function ayarlarAc() {
  const sec = temaOku();
  for (const r of document.querySelectorAll('input[name=tema], input[name=kahya_tema]')) r.checked = r.value === sec[r.name === 'tema' ? 0 : 1];
  for (const r of document.querySelectorAll('input[name=mod]')) r.checked = r.value === document.documentElement.dataset.mod;
  $('ayarlar').showModal();  // Esc, odak tuzağı ve odağı geri verme tarayıcıdan
}
for (const [anah, mod] of [['tema', 'normal'], ['kahya_tema', 'kahya']]) {  // listeler tablodan kurulur: tema eklemek tabloya satır eklemektir
  const kap = $('tema-' + (mod === 'kahya' ? 'kahya' : 'normal'));
  for (const [id, ad] of (mod === 'normal' ? [['sistem', 'Sistem']] : []).concat(Object.entries(TEMALAR).filter((e) => e[1].mod === mod).map((e) => [e[0], e[1].ad]))) {
    const l = document.createElement('label'), r = document.createElement('input');
    r.type = 'radio'; r.name = anah; r.value = id;
    r.onchange = () => { dep.yaz(anah, id); temaUygula(); };
    l.append(r, ' ' + ad);
    if (TEMALAR[id]) {  // üç nokta: bg / pn / ac; renk CSSOM ile (style özniteliği CSP'ye takılır)
      const n = document.createElement('span'); n.className = 'ornek';
      for (const c of [TEMALAR[id].bg, TEMALAR[id].pn, TEMALAR[id].ac]) { const i = document.createElement('i'); i.style.background = c; n.appendChild(i); }
      l.appendChild(n);
    }
    kap.appendChild(l);
  }
}
for (const r of document.querySelectorAll('input[name=mod]')) r.onchange = () => modAyarla(r.value);
$('ayarlar-kapat').onclick = () => $('ayarlar').close();
$('ayarlar').addEventListener('click', (e) => { if (e.target === $('ayarlar')) $('ayarlar').close(); });  // dış (backdrop) tıklaması

// ---- paneller (dar ekranda varsayılan kapalı, saklanan durum yok sayılır)
const acik = {sol: !dar() && !kah() && dep.oku('sol_acik', '1') === '1', sag: !dar() && !kah() && dep.oku('sag_acik', '1') === '1'};
function panelUygula() {
  for (const ad of ['sol', 'sag']) { $(ad).hidden = !acik[ad]; $(ad + '-ac').setAttribute('aria-expanded', String(acik[ad])); }
}
function ac(ad, v, kalici = true) {
  acik[ad] = v;
  if (kalici && !dar() && !kah()) dep.yaz(ad + '_acik', v ? '1' : '0');
  panelUygula();
}
$('sol-ac').onclick = () => ac('sol', !acik.sol);
$('sag-ac').onclick = () => ac('sag', !acik.sag);
panelUygula();
modAyarla(kah() ? 'kahya' : 'normal', true);

function sekme(ad) {
  for (const s of ['onay', 'akis']) {
    $('sekme-' + s).setAttribute('aria-selected', String(s === ad));
    $('sayfa-' + s).hidden = s !== ad;
  }
}
$('sekme-onay').onclick = () => sekme('onay');
$('sekme-akis').onclick = () => sekme('akis');

// Güvenlik kuralı: sağ panel kapalıyken onay gelirse panel açılmalı.
function panelAcilmali(bekleyen, sagAcik) { return !!bekleyen && !sagAcik; }

// ---- sohbet geçmişi (yalnız tarayıcı localStorage; sunucuya gitmez)
function sohbetleriOku() {
  try {  // bozuk/elle değiştirilmiş kayıt listeCiz'i düşürüp onay yoklamasını durdurmasın
    const v = JSON.parse(dep.oku('sohbetler', '[]'));
    return Array.isArray(v) ? v.filter((c) => c && typeof c === 'object' && typeof c.id === 'string') : [];
  } catch (e) { return []; }
}
let sohbetler = sohbetleriOku();

function kaydet() {
  if (!aktif) return;
  if (!sohbetler.includes(aktif)) sohbetler.unshift(aktif);
  sohbetler = sohbetler.filter((c, i) => c.sabit || i < SINIR);
  dep.yaz('sohbetler', JSON.stringify(sohbetler));
  listeCiz();
}

// Kâhya etiketi CSS ::before ile data-etk'den çizilir (ek düğüm yok); makbuz satırı data-makbuz'dan.
const etiketAd = (sinif) => sinif === 'k' ? '> ' + kullaniciAd.toLocaleUpperCase('tr') : sinif === 'a' ? '> ' + (modelAd || 'model').toUpperCase() : '> SİSTEM';
function balonCiz(sinif, metin, makbuz) {
  const d = document.createElement('div');
  d.className = 'm ' + sinif;
  d.dataset.etk = etiketAd(sinif);
  if (makbuz) d.dataset.makbuz = makbuz;
  d.textContent = metin;
  const on = $('onay');  // Kâhya'da onay kartı akışın sonunda durur: mesajlar hep ondan önce
  if (on.parentNode === $('gecmis')) $('gecmis').insertBefore(d, on); else $('gecmis').appendChild(d);
  d.scrollIntoView();
}

function ekle(sinif, metin, makbuz) {
  balonCiz(sinif, metin, makbuz);
  if (!aktif) aktif = {id: Date.now().toString(36), baslik: metin.length > 40 ? metin.slice(0, 40) + '…' : metin, zaman: Date.now(), mesajlar: []};
  aktif.mesajlar.push({rol: sinif, metin: metin, makbuz: makbuz || undefined});
  kaydet();
}

function gecmisTemizle() { onayYerlestir(true); $('gecmis').replaceChildren(); onayYerlestir(); }  // onay kartı akışla birlikte silinmesin, Kâhya'da akışa geri döner
let bilgiZ = null;
function bilgi(t) { $('bilgi').textContent = t; $('bilgi').hidden = !t; clearTimeout(bilgiZ); if (t) bilgiZ = setTimeout(() => bilgi(''), 5000); }

// Saf yardımcı: sabitlenenler ayrı grupta en üstte, kalanlar Bugün/Dün/Daha eski.
function gruplaSohbetler(liste, t0) {
  const g = {'Sabitlenen': [], 'Bugün': [], 'Dün': [], 'Daha eski': []};
  for (const c of liste) g[c.sabit ? 'Sabitlenen' : c.zaman >= t0 ? 'Bugün' : c.zaman >= t0 - 864e5 ? 'Dün' : 'Daha eski'].push(c);
  return Object.entries(g).filter(([, l]) => l.length);
}

function sohbetKaydet() { dep.yaz('sohbetler', JSON.stringify(sohbetler)); listeCiz(); }

function sohbetMenu(c, dugme) {
  menuAc(dugme, [
    {ad: 'Yeniden adlandır', fn: () => {
      const y = (prompt('Sohbetin yeni adı', c.baslik || '') || '').trim();
      if (y) { c.baslik = y.slice(0, 80); sohbetKaydet(); }
    }},
    {ad: c.sabit ? 'Sabitlemeyi kaldır' : 'Sabitle', fn: () => { c.sabit = !c.sabit; sohbetKaydet(); }},
    {ad: 'Sil', tehlike: true, fn: async () => {
      if (yerelTur && aktif && aktif.id === c.id) return;  // cevap beklenirken silinirse sohbet geri eklenirdi
      if (!confirm('Bu sohbet silinsin mi? Yalnız bu tarayıcıdan silinir.')) return;
      if (((aktif && aktif.id === c.id) || goruntulenen === c.id) && !(await yeniSohbet())) return;  // sıfırlanamadıysa silme
      sohbetler = sohbetler.filter((x) => x.id !== c.id);
      dep.yaz('sohbetler', JSON.stringify(sohbetler)); listeCiz();
    }},
  ], true);
}

function listeCiz() {
  menuKapat(false);
  const kap = $('sohbet-liste');
  kap.replaceChildren();
  for (const [ad, liste] of gruplaSohbetler(sohbetler, new Date().setHours(0, 0, 0, 0))) {
    const h = document.createElement('h3'); h.textContent = ad; kap.appendChild(h);
    for (const c of liste) {
      const satir = document.createElement('div'); satir.className = 'satir';
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'oge'; b.textContent = String(c.baslik || '(boş)'); b.title = b.textContent;
      if (c.id === (aktif && aktif.id) || c.id === goruntulenen) b.setAttribute('aria-current', 'true');
      b.onclick = () => gecmisGoster(c);
      const n = document.createElement('button');
      n.type = 'button'; n.className = 'nokta'; n.textContent = '⋯'; n.setAttribute('aria-label', 'Sohbet seçenekleri: ' + b.textContent);
      n.setAttribute('aria-haspopup', 'menu'); n.setAttribute('aria-expanded', 'false');
      n.onclick = () => sohbetMenu(c, n);
      satir.append(b, n); kap.appendChild(satir);
    }
  }
}

// Sunucudaki model bağlamı ve taint de sıfırlanır; 409 (tur/onay sürüyor) ise ekran da temizlenmez.
async function yeniSohbet() {
  if (yerelTur) return false;  // tur sürerken cevap yanlış sohbete yazılmasın
  try {
    const [kod, v] = await api('/api/yeni', {});
    if (kod !== 200) { bilgi(kod === 409 ? 'Tur ya da onay sürüyor; yeni sohbet şimdi başlatılamadı.' : (v.hata || 'Yeni sohbet başlatılamadı.')); return false; }
  } catch (e) { bilgi('Sunucuya ulaşılamadı; yeni sohbet başlatılamadı.'); return false; }
  aktif = null; goruntulenen = null; bilgi('');
  gecmisTemizle(); $('gecmis-not').hidden = true; $('geri').hidden = true;
  listeCiz(); $('mesaj').focus();
  if (dar()) ac('sol', false);
  return true;
}
$('yeni-sohbet').onclick = yeniSohbet;

function gecmisGoster(c) {
  if (yerelTur || (aktif && aktif.id === c.id)) return;
  aktif = null; goruntulenen = c.id;
  gecmisTemizle(); $('geri').hidden = true;
  for (const m of Array.isArray(c.mesajlar) ? c.mesajlar : []) balonCiz(String(m.rol), String(m.metin), typeof m.makbuz === 'string' ? m.makbuz : '');
  $('gecmis-not').hidden = false;
  listeCiz();
  if (dar()) ac('sol', false);
}
listeCiz();

// ---- onay kartı (Normal: sağ panelde; Kâhya: akışın içinde)
let onaySon = 0;  // kartın bitiş anı (performance.now); her yoklamada sunucudaki kalan süreyle eşlenir
function onayYerlestir(panele) {
  const k = $('onay'), yer = kah() && !panele ? $('gecmis') : $('sayfa-onay');
  if (k.parentNode === yer) return;
  if (yer === $('gecmis')) yer.appendChild(k); else yer.insertBefore(k, yer.firstChild);
}
function kalanCiz() {
  const e = $('onay-kalan');
  if (!e) return;
  const sn = Math.ceil((onaySon - performance.now()) / 1000);
  e.textContent = sn > 0 ? 'Kalan süre: ' + sn + ' sn' : 'Zaman aşımı, reddedildi';
  if (sn <= 0) for (const b of $('onay').querySelectorAll('button')) b.disabled = true;
}
setInterval(kalanCiz, 250);
function kartCiz(b) {
  const k = $('onay');
  onayYerlestir();
  if (!b) { k.hidden = true; k.replaceChildren(); k.dataset.id = ''; return; }
  if (k.dataset.id === b.id) return;
  k.dataset.id = b.id;
  const bas = document.createElement('div'); bas.className = 'kart';
  const t = document.createElement('strong'); t.textContent = 'Onay gerekiyor (sistemden, model yazmadı)';
  const p = document.createElement('p'); p.textContent = 'Araç: ' + b.arac + ' — Neden: ' + b.neden;
  const a = document.createElement('pre'); a.textContent = JSON.stringify(b.arg, null, 2);
  const kal = document.createElement('p'); kal.id = 'onay-kalan'; kal.className = 'kalan'; kal.setAttribute('aria-live', 'off');
  const ok = document.createElement('button'); ok.type = 'button'; ok.className = 'birincil'; ok.textContent = 'Onayla';
  const red = document.createElement('button'); red.type = 'button'; red.textContent = 'Reddet';
  const ver = (e) => { api('/api/onay', {id: b.id, onay: e}); onayIsle(null); };
  ok.onclick = () => ver(true); red.onclick = () => ver(false);
  bas.append(t, p, a, kal, ok, red);
  k.replaceChildren(bas); k.hidden = false; red.focus();  // yazarken basılan boşluk ya da Enter onay sayılmasın
  k.scrollIntoView({block: 'nearest'});
}

function onayIsle(b) {
  if (b && b.id !== sonOnay) { menuKapat(false); if ($('ayarlar').open) $('ayarlar').close(); }  // showModal sağ paneli inert yapar; onay erişilebilir kalsın
  if (b && typeof b.kalan === 'number') onaySon = performance.now() + b.kalan * 1000;
  kartCiz(b); kalanCiz();
  $('rozet').hidden = !b; $('rozet').textContent = b ? '1' : '0';
  $('sekme-onay').textContent = 'Onaylar (' + (b ? 1 : 0) + ')';
  if (b && b.id !== sonOnay) {
    if (!kah() && panelAcilmali(b, acik.sag)) ac('sag', true, false);  // Kâhya'da kart akışta, çekmece gerekmez
    sekme('onay');
  }
  sonOnay = b ? b.id : null;
  halka();
}

// ---- işlem akışı
const ETIKET = {arac: 'Araç', arac_red: 'Reddedildi', arac_hata: 'Araç hatası', makbuzsuz_iddia_bloklandi: 'Makbuzsuz iddia engellendi',
  mcp_hata: 'MCP hatası', onay: 'Onay', tavan: 'Günlük token tavanı doldu', brifing: 'Brifing'};
function olayMetni(o) {
  let s = ETIKET[o.tur] || o.tur;
  if (o.arac) s += ': ' + o.arac;
  if (o.makbuz) s += ' (' + o.makbuz + ')';
  if (o.arg_anahtarlar && o.arg_anahtarlar.length) s += ' [' + o.arg_anahtarlar.join(', ') + ']';
  if (o.karar) s += ' → ' + o.karar;
  if (o.neden) s += ' — ' + o.neden;
  if (typeof o.mail_basarili === 'number') s += ' (' + o.mail_basarili + ' mail)';
  return s;
}
function satirYap(o) {
  const li = document.createElement('li');
  const z = document.createElement('time'); z.textContent = String(o.zaman || '').slice(11, 19);
  li.append(z, document.createTextNode(olayMetni(o)));
  return li;
}
let sonAkis = null;  // null: henüz çekilmedi (makbuz farkı hesaplanamaz)
const aracAnahtar = (o) => o.zaman + '|' + (o.makbuz || o.arac || '');
async function akisGetir() {
  const [k, v] = await api('/api/akis');
  if (k !== 200) return;
  sonAkis = v.olaylar;
  const ters = v.olaylar.slice().reverse();
  $('akis-liste').replaceChildren(...ters.map(satirYap));
  $('makbuz-liste').replaceChildren(...ters.filter((o) => o.tur === 'arac' && Date.parse(o.zaman) >= acilisZamani).map(satirYap));
}

// ---- model / token
const kisa = (n) => n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, '') + 'k' : String(n);
function adGoster(ad) {
  if (!ad || kullaniciAd === ad) return;
  kullaniciAd = ad;
  $('kullanici').querySelector('.ad').textContent = ad;
  $('kullanici').querySelector('.avatar').textContent = [...ad][0].toLocaleUpperCase('tr');
  for (const m of document.querySelectorAll('.m.k')) m.dataset.etk = etiketAd('k');
}
function altGoster(d) {
  adGoster(d.kullanici);
  if (d.model && modelAd !== d.model) {
    modelAd = d.model;
    const o = document.createElement('option'); o.textContent = d.model; $('model').replaceChildren(o);
    for (const m of document.querySelectorAll('.m.a')) m.dataset.etk = etiketAd('a');
  }
  if (d.token) $('token').textContent = kisa(d.token.bugun) + ' / ' + kisa(d.token.tavan);
  $('d-token').textContent = d.token ? 'token ' + kisa(d.token.bugun) + '/' + kisa(d.token.tavan) : 'token —';
  $('d-taint').textContent = 'taint: ' + (d.taint ? 'var' : 'yok');
  $('d-araclar').textContent = 'araçlar: ' + (Array.isArray(d.araclar) && d.araclar.length ? d.araclar.join(' · ') : '—');
  $('d-model').textContent = d.model || '—';
}
// Durum halkası: ONAY (bekleyen onay) > DÜŞÜNÜYOR (tur sürüyor) > HAZIR
function halka() {
  const d = sonOnay ? 'onay' : (yerelTur || sonMesgul) ? 'dusunuyor' : 'hazir';
  $('halka').dataset.durum = d;
  $('halka-yazi').textContent = d === 'onay' ? 'ONAY' : d === 'dusunuyor' ? 'DÜŞÜNÜYOR' : 'HAZIR';
}

// Durum yoklaması her zaman çalışır: boştayken 2 sn, tur sürerken 700 ms. F5 sonrası süren tur/onay da böyle geri gelir.
async function sorgula() {
  let bekle = 2000;
  try {
    const d = (await api('/api/durum'))[1];
    sonMesgul = d.mesgul;
    onayIsle(d.bekleyen);
    altGoster(d);
    $('gonder').disabled = yerelTur || d.mesgul;
    if (d.mesgul || yerelTur) bekle = 700;
    if (acik.sag || kah()) await akisGetir();  // Kâhya makbuz satırı için akış her zaman gerekir
  } catch (e) { /* sonraki turda yine denenir */ }
  setTimeout(sorgula, bekle);
}
sorgula();

// ---- brifing (açık / dar / kapalı; durum günlük saklanır)
const yerelGun = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
// Saf yardımcılar: yeni gün -> açık; aynı gün daha önce açılmışsa dar, kapatılmışsa kapalı.
function brifingBaslangic(kayit, bugun) { return !kayit || kayit.tarih !== bugun ? 'acik' : kayit.durum === 'kapali' ? 'kapali' : 'dar'; }
function brifingOzet(say) {
  const p = ['Günün brifingi'];
  if (say && Number.isInteger(say.mail)) p.push(say.mail + ' mail');
  if (say && Number.isInteger(say.is)) p.push(say.is + ' iş');
  return p.join(' · ');
}
let bDurum, bVar = false, bSay = null, brifingBekle = null;
try { bDurum = brifingBaslangic(JSON.parse(dep.oku('brifing_durum', 'null')), yerelGun()); } catch (e) { bDurum = 'acik'; }
function brifingAyarla(d) { bDurum = d; dep.yaz('brifing_durum', JSON.stringify({tarih: yerelGun(), durum: d})); brifingCiz(); }
function brifingCiz() {
  $('brifing').hidden = !bVar || bDurum === 'kapali';
  const dar = bDurum === 'dar';
  $('brifing-govde').hidden = dar;
  $('brifing-baslik').textContent = dar ? brifingOzet(bSay) : 'Günün brifingi';
  $('brifing-dar').textContent = dar ? '▸' : '▾';
  $('brifing-dar').setAttribute('aria-expanded', String(!dar));
  $('brifing-dar').setAttribute('aria-label', dar ? 'Brifingi genişlet' : 'Brifingi daralt');
}
async function brifingGetir(yenile) {
  try {
    const [kod, v] = yenile ? await api('/api/brifing', {}) : await api('/api/brifing');
    if (v.durum === 'kapali') return;
    bVar = true; bSay = v.sayilar || null;
    $('brifing-metin').textContent = v.durum === 'hazir' ? v.metin : v.durum === 'hata' ? 'Brifing hazırlanamadı: ' + v.hata
      : kod === 200 ? 'hazırlanıyor…' : (v.hata || 'Hata');
    brifingCiz();
    if (v.durum === 'hazirlaniyor' && !brifingBekle) brifingBekle = setInterval(() => brifingGetir(false), 2000);
    if (v.durum !== 'hazirlaniyor' && brifingBekle) { clearInterval(brifingBekle); brifingBekle = null; }
  } catch (e) { /* sunucu yoksa sessiz */ }
}
$('brifing-yenile').onclick = () => brifingGetir(true);
$('brifing-dar').onclick = () => brifingAyarla(bDurum === 'dar' ? 'acik' : 'dar');
$('brifing-kapat').onclick = () => brifingAyarla('kapali');
brifingAyarla(bDurum);  // ilk görünüm kaydedilir: aynı gün yenilenince dar başlar
brifingGetir(false);

// ---- mesaj gönderme
$('form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const m = $('mesaj').value.trim();
  if (!m || $('gonder').disabled) return;  // tur sürerken Enter ile gelen gönderimi yut
  if (goruntulenen && !(await yeniSohbet())) return;  // eski sohbetin üstüne yazılmaz: sunucu bağlamı da sıfırlanır; olmazsa mesaj kutuda kalır
  if ($('gonder').disabled) return;
  $('mesaj').value = ''; $('gonder').disabled = true; $('geri').hidden = true; yerelTur = true; halka();
  ekle('k', m);
  const once = sonAkis && new Set(sonAkis.filter((o) => o.tur === 'arac').map(aracAnahtar));
  let mesgul = false, makbuz = '';
  try {
    const [kod, v] = await api('/api/mesaj', {metin: m});
    if (kod === 409) { ekle('h', v.hata || 'Meşgul'); mesgul = true; }  // başka sekmede tur sürüyor: yoklama Gönder'i açar
    else {
      if (kod === 200 && once && kah()) {  // bu turda gelen araç makbuzları
        try { await akisGetir(); makbuz = [...new Set(sonAkis.filter((o) => o.tur === 'arac' && !once.has(aracAnahtar(o))).map((o) => o.makbuz || o.arac))].join(', '); } catch (e) { /* makbuzsuz devam */ }
      }
      ekle(kod === 200 ? 'a' : 'h', kod === 200 ? v.cevap : (v.hata || 'Hata'), makbuz); sonCevapVar = kod === 200;
    }
  } catch (err) { ekle('h', 'Sunucuya ulaşılamadı.'); sonCevapVar = false; }
  yerelTur = false; onayIsle(null);
  $('gonder').disabled = mesgul; $('geri').hidden = !sonCevapVar || mesgul; $('geri-durum').textContent = '';
  $('mesaj').focus();
});

$('mesaj').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('form').requestSubmit(); }
});

async function geri(tur, duzeltme) {
  const [, v] = await api('/api/geri_bildirim', {tur: tur, duzeltme: duzeltme});
  $('geri-durum').textContent = v.mesaj || v.hata || '';
}
$('begen').onclick = () => geri('begen');
$('duzelt-ac').onclick = () => { $('duzelt-form').hidden = false; $('duzelt-metin').focus(); };
$('duzelt-form').addEventListener('submit', (e) => {
  e.preventDefault();
  const d = $('duzelt-metin').value.trim();
  if (!d) return;
  geri('duzelt', d); $('duzelt-metin').value = ''; $('duzelt-form').hidden = true;
});
"""

TEMA_JS = r"""'use strict';
// <head>'de eşzamanlı yüklenir: ilk boyamadan önce tema/kip uygulanır (yanıp sönme yok).
// Tablo Python'daki TEMALAR'dır; tema = <html> üstünde CSS değişkenleri (CSSOM, CSP'ye takılmaz).
const TEMALAR = __TABLO__;
const YAZI = {s: 'system-ui,sans-serif', m: 'ui-monospace,Consolas,monospace', r: 'Georgia,serif'};
function temaOku() {  // [Normal seçimi ('sistem' | id), Kâhya teması, kip]; bilinmeyen/eski değer varsayılana düşer
  let t = 'sistem', k = 'klasik-mavi', m = null;
  try {
    t = localStorage.getItem('tema') || t; k = localStorage.getItem('kahya_tema') || k; m = localStorage.getItem('mod');
    if (m === 'jar' + 'vis') { m = 'kahya'; localStorage.setItem('mod', m); }  // eski kip adı sessizce göç eder
  } catch (e) { /* kapalı */ }
  if (t === 'koyu') t = 'klasik-koyu';  // eski Koyu seçimi
  if (t !== 'sistem' && !(TEMALAR[t] && TEMALAR[t].mod === 'normal')) t = 'sistem';
  if (!(TEMALAR[k] && TEMALAR[k].mod === 'kahya')) k = 'klasik-mavi';
  return [t, k, m === 'kahya' ? 'kahya' : 'normal'];
}
function temaUygula(zorla) {
  const [t, k, m0] = temaOku(), m = zorla || m0;
  const id = m === 'kahya' ? k : t !== 'sistem' ? t : matchMedia('(prefers-color-scheme: dark)').matches ? 'klasik-koyu' : 'acik';
  const x = TEMALAR[id], h = document.documentElement;
  for (const [a, d] of [['bg', x.bg], ['yuzey', x.pn], ['cizgi', x.ln], ['yazi', x.tx], ['soluk', x.mu], ['vurgu', x.ac], ['act', x.act],
                        ['font', YAZI[x.f]], ['r', x.r + 'px'], ['cs', x.cizgi]]) h.style.setProperty('--' + a, d);
  h.style.setProperty('color-scheme', id === 'acik' ? 'light' : 'dark');
  h.dataset.tema = id; h.dataset.mod = m;
}
temaUygula();
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => temaUygula());
""".replace("__TABLO__", json.dumps(TEMALAR, ensure_ascii=False))

STATIK = {"/": ("text/html; charset=utf-8", SAYFA), "/app.js": ("text/javascript; charset=utf-8", JS),
          "/stil.css": ("text/css; charset=utf-8", STIL), "/tema.js": ("text/javascript; charset=utf-8", TEMA_JS)}
if gelistirici:
    STATIK.update(gelistirici.STATIK)


AKIS_ALANLAR = {  # tur -> sayı/kısa metin alanları; kullanıcı/asistan metni, araç çıktısı ve arg DEĞERLERİ hiç taşınmaz
    "arac": ("arac", "makbuz"), "arac_red": ("arac", "neden"), "arac_hata": ("arac",), "makbuzsuz_iddia_bloklandi": (),
    "mcp_hata": ("arac",), "onay": ("arac", "karar"), "tavan": (), "brifing": ("mail_basarili",)}
AKIS_AD = re.compile(r"[\w.#-]{1,64}")  # araç/makbuz/arg anahtar adları modelden gelebilir: düz ad değilse taşınmaz


def akis_oku(yol, n=100) -> list:
    """Günlüğün son n satırından izinli olay türlerini beyaz listeyle süzer. shortcut: dosyanın son 256 KB'ı okunur."""
    try:
        with open(yol, "rb") as f:
            f.seek(0, 2)
            bas = max(0, f.tell() - 256 * 1024)
            f.seek(bas)
            satirlar = f.read().decode("utf-8", "replace").splitlines()[1 if bas else 0:]  # ortadan başlayan ilk satır yarımdır
    except OSError:
        return []
    cikti = []
    for s in satirlar[-n:]:
        try:
            o = json.loads(s)
            alanlar = AKIS_ALANLAR.get(o["tur"])
            if alanlar is None:
                continue
            e = {"zaman": str(o["zaman"])[:32], "tur": o["tur"]}
            for a in alanlar:
                v = o.get(a)
                if isinstance(v, int) and not isinstance(v, bool):
                    e[a] = v
                elif not isinstance(v, str):
                    continue
                elif a == "neden":  # "yol izin dışı: <yol>", "'<ad>' izinli araç listesinde yok": iki noktadan sonrası/tırnak içi modelden gelir
                    v = v.split(":")[0]
                    if "'" not in v:
                        e[a] = v[:120]
                elif a in ("arac", "makbuz"):
                    if AKIS_AD.fullmatch(v):
                        e[a] = v
                else:
                    e[a] = v[:120]
            if isinstance(o.get("arg"), dict):  # değerler fetch/mail içeriği taşıyabilir: yalnız anahtar adları
                e["arg_anahtarlar"] = sorted(k for k in o["arg"] if AKIS_AD.fullmatch(k))[:10]
            cikti.append(e)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # bozuk satır akışı düşürmez
    return cikti


class Oturum:
    """Tek harness, tek tur kilidi, bekleyen onay. shortcut: tek bekleyen onay; harness zaten tur başına seri çalışır."""

    def __init__(self, harness):
        self.harness = harness
        self.kilit = threading.Lock()
        self.bekleyen = None  # {"id","arac","arg","neden","olay","karar","son"}
        self.zaman_asimi = ONAY_ZAMAN_ASIMI
        self.bildir = lambda b: None  # onay istenince çağrılır (uygulama akıştan gösterir, yoklama beklemez)
        self._tok = (-1e9, 0)  # (zaman, bugünkü token): bugunku_token dosyanın tamamını okur, 5 sn önbellek
        self.brifingci = None  # main() MCP başladıktan sonra kurar; aynı kilidi paylaşır

    def onayla(self, arac, arg, neden) -> bool:
        b = {"id": uuid.uuid4().hex, "arac": arac, "arg": arg, "neden": neden, "olay": threading.Event(), "karar": False,
             "son": time.monotonic() + self.zaman_asimi}
        self.bekleyen = b
        try:
            self.bildir(b)
            sinyal = b["olay"].wait(self.zaman_asimi)
        finally:
            self.bekleyen = None
        if self.harness:
            self.harness.gunluk.yaz("onay", arac=arac, karar=("onay" if b["karar"] else "red") if sinyal else "zaman_asimi")
        return sinyal and b["karar"]  # zaman aşımında RED; geç gelen onay sayılmaz

    def durum(self) -> dict:
        b, h = self.bekleyen, self.harness
        d = {"mesgul": self.kilit.locked(), "panel_ac": b is not None, "model": None, "kullanici": None, "token": None, "taint": False, "araclar": [],
             "bekleyen": b and {**{k: b[k] for k in ("id", "arac", "arg", "neden")}, "kalan": round(max(0.0, b["son"] - time.monotonic()), 1)}}
        if h:
            d["taint"] = bool(h.son_taint)
            tanim = h.politika.araclar  # bağlanmış MCP sunucuları (gerçekten bağlanan araçlardan) + vault; yalnız kısa adlar
            mcp = sorted({tanim[a].get("mcp") for a in h.mcp_semalari if a in tanim} - {None})
            d["araclar"] = [g for g in mcp + (["vault"] if any(a.startswith("vault") for a in h.araclar) else []) if AKIS_AD.fullmatch(str(g))]
            m, d["kullanici"] = h.politika.p["model"], h.politika.p.get("kullanici_adi")
            d["model"] = m.get("gorunen_ad") or m["ad"]
            if time.monotonic() - self._tok[0] > 5:
                try:  # bozuk/yarım günlük satırı onay yoklamasını düşürmesin
                    self._tok = (time.monotonic(), h.gunluk.bugunku_token())
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            d["token"] = {"bugun": self._tok[1], "tavan": h.politika.p["token_tavani"]["gunluk"]}
        return d

    def yeni(self) -> bool:
        """Yeni sohbet: model bağlamı ve taint sıfırlanır. Çağıran tur kilidini tutar; onay beklerken reddedilir."""
        if self.bekleyen:
            return False
        self.harness.sifirla()
        self.harness.gunluk.yaz("yeni_sohbet")
        return True

    def onay_ver(self, id_, onay) -> bool:
        b = self.bekleyen
        if not b or b["id"] != id_:
            return False
        b["karar"] = onay is True
        b["olay"].set()
        return True


class TekelSunucu(ThreadingHTTPServer):
    """Windows'ta SO_REUSEADDR dolu kapıyı da açar: iki program aynı kapıyı paylaşır, istek yanlış olana gidebilir."""
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if not self.allow_reuse_address:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def sunucu_yap(oturum: Oturum, adres=ADRES, port=PORT, ek_adresler=(), izinli_istemciler=("127.0.0.1",), host_adlari=(),
               statik=None, jeton=None, ek_api=None, maks_govde=MAKS_GOVDE) -> ThreadingHTTPServer:
    """127.0.0.1 sunucusunu döndürür; bağlanabilen ek adres sunucuları .ekler listesindedir (serve_forever çağıranın işi).
    jeton: verilirse her istekte oturum çerezi aranır; çerezi yalnız /?t=<jeton> adresini açan pencere alır.
    ek_api: (metot, yol, sorgu, gövde) -> (kod, nesne); /api/uygulama/ altını karşılar.
    nesne üreteç ise her öğe bir JSON satırı olarak akar (HTTP/1.0: bağlantı kapanınca biter)."""
    statik = STATIK if statik is None else statik
    if adres != "127.0.0.1":  # ana soket yalnız yerel; 0.0.0.0 ve diğer adresler reddedilir
        raise ValueError("web arayüzü yalnız 127.0.0.1'e bağlanabilir")
    for a in (*ek_adresler, *izinli_istemciler):
        if not web_adresi_gecerli(a):
            raise ValueError(f"izin dışı web adresi: {a}")

    class Isleyici(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _ham(self, kod, tur, veri: bytes, basliklar=()):
            self._basliklar(kod, tur, [("Content-Length", str(len(veri))), *basliklar])
            self.wfile.write(veri)

        def _basliklar(self, kod, tur, basliklar=()):
            self.send_response(kod)
            self.send_header("Content-Type", tur)
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            for ad, deger in basliklar:
                self.send_header(ad, deger)
            self.end_headers()

        def _json(self, kod, nesne):
            self._ham(kod, "application/json; charset=utf-8", json.dumps(nesne, ensure_ascii=False).encode())

        def _host_tamam(self) -> bool:  # DNS rebinding savunması
            return self.headers.get("Host") in self.server.hostlar

        def _istemci_tamam(self) -> bool:  # bağlanan eşin IP'si izinli değilse içerik dönmez
            if self.client_address[0] in self.server.istemciler:
                return True
            print(f"web: izinsiz istemci reddedildi: {self.client_address[0]}")
            self._json(403, {"hata": "izinsiz istemci"})
            return False

        def _oturum_tamam(self) -> bool:  # aynı bilgisayardaki başka program ya da kullanıcı arayüzü kullanamasın
            if jeton is None:
                return True
            cerezler = [c.strip() for c in (self.headers.get("Cookie") or "").split(";")]
            if any(hmac.compare_digest(c.encode(), f"kagan={jeton}".encode()) for c in cerezler):
                return True
            self._json(403, {"hata": "oturum yok"})
            return False

        def do_GET(self):
            if not self._istemci_tamam():
                return
            if not self._host_tamam():
                return self._json(403, {"hata": "geçersiz Host"})
            yol = urlsplit(self.path)
            if jeton and yol.path == "/" and hmac.compare_digest((parse_qs(yol.query).get("t") or [""])[0].encode(), jeton.encode()):
                return self._ham(303, "text/plain", b"", [("Location", "/"), ("Set-Cookie", f"kagan={jeton}; HttpOnly; SameSite=Strict; Path=/")])
            if not self._oturum_tamam():
                return
            if ek_api and yol.path.startswith("/api/uygulama/"):
                return self._ek_api("GET", yol.path, parse_qs(yol.query), {})
            if yol.path in statik:
                tur, govde = statik[yol.path]
                return self._ham(200, tur, govde.encode())
            if gelistirici and yol.path == "/api/puanla":
                return self._json(*gelistirici.puanla_liste((parse_qs(yol.query).get("etiket") or [None])[0]))
            if gelistirici and yol.path == "/api/veri":
                return self._json(*gelistirici.veri_liste((parse_qs(yol.query).get("dosya") or [None])[0]))
            if self.path == "/api/brifing":
                return self._json(200, oturum.brifingci.durum(baslat=self.headers.get("Sec-Fetch-Site") != "cross-site") if oturum.brifingci else {"durum": "kapali"})
            if self.path == "/api/durum":
                return self._json(200, oturum.durum())
            if self.path == "/api/akis":
                return self._json(200, {"olaylar": akis_oku(oturum.harness.gunluk.yol) if oturum.harness else []})
            self._json(404, {"hata": "yok"})

        def _ek_api(self, metot, yol, sorgu, govde):
            try:
                kod, nesne = ek_api(metot, yol.removeprefix("/api/uygulama/"), sorgu, govde)
            except Exception as e:  # istek iş parçacığı sessiz ölmesin
                kod, nesne = 500, {"hata": f"iç hata: {type(e).__name__}"}
            if not isinstance(nesne, Generator):
                return self._json(kod, nesne)
            try:
                self._basliklar(kod, "application/x-ndjson; charset=utf-8")
                for o in nesne:
                    self.wfile.write(json.dumps(o, ensure_ascii=False).encode() + b"\n")
            except OSError:  # pencere kapandı ya da sayfa yenilendi
                pass
            finally:
                nesne.close()

        def do_POST(self):
            if not self._istemci_tamam():
                return
            if not self._host_tamam() or self.headers.get("Origin") not in {"http://" + h for h in self.server.hostlar}:
                return self._json(403, {"hata": "geçersiz Origin/Host"})
            if not self._oturum_tamam():
                return
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                return self._json(415, {"hata": "JSON gövde gerekli"})
            try:
                n = int(self.headers.get("Content-Length", ""))
                if not 0 < n <= maks_govde:
                    raise ValueError
                g = json.loads(self.rfile.read(n))
                if not isinstance(g, dict):
                    raise ValueError
            except ValueError:
                return self._json(400, {"hata": "geçersiz JSON gövde"})
            if ek_api and self.path.startswith("/api/uygulama/"):
                return self._ek_api("POST", self.path, {}, g)
            if self.path == "/api/brifing":
                return self._json(200, oturum.brifingci.durum(zorla=True) if oturum.brifingci else {"durum": "kapali"})
            if gelistirici and self.path == "/api/puanla":
                return self._json(*gelistirici.puanla_kaydet(g))
            if gelistirici and self.path == "/api/veri":
                return self._json(*gelistirici.veri_karar(g))
            if self.path == "/api/onay":
                ok = oturum.onay_ver(g.get("id"), g.get("onay"))
                return self._json(200 if ok else 404, {"tamam": ok})
            if self.path not in ("/api/mesaj", "/api/geri_bildirim", "/api/yeni"):
                return self._json(404, {"hata": "yok"})
            if oturum.harness is None:  # uygulamada henüz model seçilmedi
                return self._json(200, {"tamam": True}) if self.path == "/api/yeni" else self._json(409, {"hata": "Önce bir model seçin."})
            if not oturum.kilit.acquire(blocking=False):  # Harness iş parçacığı güvenli değil
                return self._json(409, {"hata": "meşgul: önceki tur sürüyor"})
            try:
                if self.path == "/api/yeni":
                    return self._json(200, {"tamam": True}) if oturum.yeni() else self._json(409, {"hata": "onay bekleniyor"})
                if self.path == "/api/mesaj":
                    metin = g.get("metin")
                    if not isinstance(metin, str) or not metin.strip():
                        return self._json(400, {"hata": "metin gerekli"})
                    try:
                        return self._json(200, {"cevap": oturum.harness.tur(metin)})
                    except ModelHatasi as e:
                        if "context" in e.govde.lower():
                            return self._json(502, {"hata": "Sohbet modelin belleğine sığmıyor. Yeni sohbet başlatın."})
                        return self._json(502, {"hata": f"Model isteği yapamadı: {e}"})
                    except OSError as e:
                        return self._json(502, {"hata": f"Model sunucusuna ulaşılamadı: {getattr(e, 'reason', e)}"})
                tur, duz = g.get("tur"), g.get("duzeltme")
                if tur not in ("begen", "duzelt") or not (duz is None or isinstance(duz, str)) or (tur == "duzelt" and not (duz or "").strip()):
                    return self._json(400, {"hata": "tur begen|duzelt; düzeltme metni gerekli"})
                self._json(200, {"mesaj": oturum.harness.geri_bildirim(tur, duz)})
            except Exception as e:  # istek iş parçacığı sessiz ölmesin
                self._json(500, {"hata": f"iç hata: {type(e).__name__}"})
            finally:
                oturum.kilit.release()

    ana = TekelSunucu((adres, port), Isleyici)
    ana.ekler = []
    for a in ek_adresler:
        try:
            ana.ekler.append(TekelSunucu((a, ana.server_port), Isleyici))
        except OSError as e:  # adres makinede yok (Tailscale kapalı) ya da port dolu: yalnız 127.0.0.1 ile devam
            print(f"UYARI: {a}:{ana.server_port} dinlenemedi ({e}); yalnız 127.0.0.1 ile devam ediliyor.")
    dinlenen = ["127.0.0.1", "localhost", *(s.server_address[0] for s in ana.ekler), *host_adlari]
    hostlar = {f"{h}:{ana.server_port}" for h in dinlenen}
    for s in (ana, *ana.ekler):
        s.hostlar, s.istemciler = hostlar, set(izinli_istemciler)
    return ana


def main():
    politika = Politika()
    model = politika.p["model"]
    if not model.get("ad"):
        raise SystemExit("politikada model.ad boş.")
    oturum = Oturum(None)
    h = Harness(http_istemci(model), onayla=oturum.onayla, politika=politika)
    oturum.harness = h
    wp = politika.web
    srv = sunucu_yap(oturum, ek_adresler=wp["ek_adresler"], izinli_istemciler=wp["izinli_istemciler"], host_adlari=wp["host_adlari"])  # port doluysa burada patlar; MCP alt süreçleri henüz başlamadı
    mcp = {}
    basladi = []  # shutdown() yalnız serve_forever çalışmış sunucularda döner; yoksa sonsuza asılır
    try:
        mcp = mcp_baslat(politika)
        h.mcp_bagla(mcp)
        try:
            brifing_model = http_istemci(model)
        except Exception:  # anahtar yok: brifing modelsiz düz liste olur
            brifing_model = None
        oturum.brifingci = Brifingci(politika, mcp, brifing_model, oturum.kilit, h.gunluk)
        for s in srv.ekler:
            threading.Thread(target=s.serve_forever, daemon=True).start()
            basladi.append(s)
        print(" ".join(f"http://{s.server_address[0]}:{PORT}" for s in (srv, *srv.ekler)), "(durdurmak için Ctrl+C)")
        srv.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        srv.server_close()
        for s in srv.ekler:
            if s in basladi:
                s.shutdown()
            s.server_close()
        for i in mcp.values():
            i.close()


if __name__ == "__main__":
    main()
