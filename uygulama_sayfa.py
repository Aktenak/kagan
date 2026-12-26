"""Uygulamanın arayüzü: arayuz/ klasöründeki dosyalar. web.py'nin sayfası (telefon, geliştirici) ayrıdır; yalnız tema tablosu ortaktır."""
import json

import web
from policy import KOK

_oku = lambda ad: (KOK / "arayuz" / ad).read_text(encoding="utf-8")  # noqa: E731
TEMALAR = {k: v for k, v in web.TEMALAR.items() if k != "acik"}  # 'acik' ve 'koyu' stil.css'te
STATIK = {"/": ("text/html; charset=utf-8", _oku("index.html")), "/stil.css": ("text/css; charset=utf-8", _oku("stil.css")),
          "/tema.js": ("text/javascript; charset=utf-8", _oku("tema.js").replace("__TABLO__", json.dumps(TEMALAR, ensure_ascii=False))),
          "/bicim.js": ("text/javascript; charset=utf-8", _oku("bicim.js")), "/uygulama.js": ("text/javascript; charset=utf-8", _oku("uygulama.js"))}
