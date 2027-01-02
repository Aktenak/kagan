"""Uygulamanın kendi araçları: web arama, sayfa okuma ve çöp kutusuna silme. İzin kararı policy.py'dedir; buraya yalnız izinli çağrı gelir."""
import ctypes
import ipaddress
import os
import re
import socket
import subprocess
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit, urlunsplit

from policy import sade


class _Sonuclar(HTMLParser):
    """lite.duckduckgo.com sonuç sayfası -> [{baslik, adres, ozet}]."""

    def __init__(self):
        super().__init__()
        self.liste, self._alan, self._etiket = [], None, None

    def handle_starttag(self, etiket, oz):
        oz = dict(oz)
        if etiket == "a" and oz.get("class") == "result-link":
            adres = oz.get("href") or ""
            adres = parse_qs(urlsplit(adres).query).get("uddg", [adres])[0]  # yönlendirme adresinin içindeki gerçek adres
            self.liste.append({"baslik": "", "adres": adres, "ozet": ""})
            self._alan, self._etiket = "baslik", "a"
        elif etiket == "td" and oz.get("class") == "result-snippet" and self.liste:
            self._alan, self._etiket = "ozet", "td"

    def handle_endtag(self, etiket):
        if etiket == self._etiket:
            self._alan = self._etiket = None

    def handle_data(self, veri):
        if self._alan:
            self.liste[-1][self._alan] += veri


def sonuclari_ayikla(html: str, n: int) -> list:
    p = _Sonuclar()
    p.feed(html)
    temiz = [{k: " ".join(v.split())[:400] for k, v in s.items()} for s in p.liste]
    return [s for s in temiz if urlsplit(s["adres"]).scheme in ("http", "https") and "duckduckgo.com/y.js" not in s["adres"]][:n]  # y.js: reklam


def web_ara(query: str, max_results: int = 5):
    istek = urllib.request.Request("https://lite.duckduckgo.com/lite/?" + urlencode({"q": query[:300], "kl": "tr-tr", "kp": "-1"}),
                                   headers={"User-Agent": "AktenakKagan"})
    with urllib.request.urlopen(istek, timeout=20) as y:
        html = y.read(2 << 20).decode("utf-8", "replace")
    sonuc = sonuclari_ayikla(html, max(1, min(max_results, 10)))
    if not sonuc and "anomaly" in html:  # bot denetimi: aşmaya çalışmayız, kullanıcıya söyleriz
        raise RuntimeError("Arama servisi şu an isteği kabul etmedi; birkaç dakika sonra yeniden denenebilir.")
    return sonuc or "Sonuç yok."


# --- sayfa okuma: adres kullanıcının mesajından gelir, sayfanın kendisi güvenilmez ---
SAYFA_BAYT, SAYFA_HARF, SAYFA_SURE = 2 << 20, 12000, 25
NAT64 = ipaddress.ip_network("64:ff9b::/96")
METIN_TURU = re.compile(r"text/(?!css|javascript)[\w.+-]+|application/xhtml\+xml")


def genel_ip(a: str) -> bool:
    """Yalnız herkese açık internet adresi; yerel, özel, Tailscale ve IPv6 içine gömülü IPv4 geçmez."""
    ip = ipaddress.ip_address(a.split("%")[0])
    if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip in NAT64):
        return False
    return ip.is_global and not ip.is_multicast


def _genel_ipler(ev: str, port: int) -> list:
    try:
        ipler = list(dict.fromkeys(b[4][0] for b in socket.getaddrinfo(ev, port, type=socket.SOCK_STREAM)))
    except OSError:
        raise RuntimeError("Sayfaya ulaşılamadı: adres bulunamadı.") from None
    if not ipler or not all(genel_ip(i) for i in ipler):
        raise ValueError("Yerel ya da özel ağ adresi açılamaz.")
    return ipler


def _curl(url: str, sure: float) -> tuple:
    """Tek istek, yönlendirme izlemez: (kod, başlıklar, gövde, kesik). Windows'un kendi curl'ü: sertifikayı Windows denetler,
    eksik ara sertifikayı tamamlar. curl adı yeniden çözmez, denetlenen IP'ye bağlanır: DNS yanıtı sonradan değişse de yerel ağa gidilemez."""
    p = urlsplit(url)
    port = p.port or (443 if p.scheme == "https" else 80)
    ipler = _genel_ipler(p.hostname, port)
    komut = [str(Path(os.environ["SYSTEMROOT"]) / "System32" / "curl.exe"), "-q", "-s", "-g", "-i", "--http1.1", "--noproxy", "*", "--proto", "=http,https",
             "--connect-timeout", "10", "--max-time", str(round(sure, 1)), "-A", "AktenakKagan", "-H", "Accept: text/html,text/plain;q=0.9", "-H", "Accept-Language: tr,en;q=0.7"]
    if ":" not in p.hostname:
        komut += ["--resolve", f"{p.hostname}:{port}:" + ",".join(f"[{i}]" if ":" in i else i for i in ipler)]
    with subprocess.Popen([*komut, "--url", url], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as s:
        ham = s.stdout.read(SAYFA_BAYT)
        kesik = len(ham) == SAYFA_BAYT
        if kesik:
            s.kill()
    kod, baslik = 0, {}
    while (m := re.match(rb"HTTP/[\d.]+ (\d{3})[^\n]*\n(.*?)\r?\n\r?\n", ham, re.DOTALL)):  # 1xx ara yanıtları atlanır
        kod, ham = int(m[1]), ham[m.end():]
        baslik = {a.strip().lower(): d.strip() for a, _, d in (x.partition(":") for x in m[2].decode("latin-1").splitlines())}
        if kod >= 200:
            break
    if kod < 200 or s.returncode and not kesik and not (s.returncode == 28 and len(ham) > 2000):  # 28: süre doldu; gelen kısım okunur
        raise RuntimeError("Sayfaya ulaşılamadı. Adres yanlış, site yanıt vermiyor ya da güvenlik sertifikası geçersiz olabilir.")
    return kod, baslik, ham, kesik or s.returncode == 28


class _Metin(HTMLParser):
    """HTML -> okunur metin. article/main varsa yalnız onların içi (yeterince doluysa)."""
    ATLA = {"script", "style", "noscript", "template", "svg", "nav", "header", "footer", "aside", "iframe", "select", "button"}
    BLOK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "ul", "ol", "blockquote", "pre", "dd", "dt"}

    def __init__(self):
        super().__init__()
        self.hepsi, self.govde, self.baslik = [], [], []
        self._atla, self._ic, self._b = [], 0, False

    def handle_starttag(self, e, oz):
        if e in self.ATLA:
            self._atla.append(e)
        elif e in ("article", "main"):
            self._ic += 1
        elif e == "title" and not self._atla:
            self._b = True
        if e in self.BLOK:
            self._ekle("\n")
        elif e in ("td", "th"):
            self._ekle(" | ")

    def handle_startendtag(self, e, oz):
        if e in self.BLOK:
            self._ekle("\n")

    def handle_endtag(self, e):
        if e in self._atla:  # kapanmamış iç etiketler de biter
            del self._atla[self._atla.index(e):]
        elif e in ("article", "main"):
            self._ic = max(0, self._ic - 1)
        elif e == "title":
            self._b = False
        if e in self.BLOK:
            self._ekle("\n")

    def handle_data(self, v):
        if self._b:
            self.baslik.append(v)
        else:
            self._ekle(v)

    def _ekle(self, v):
        if not self._atla:
            self.hepsi.append(v)
            if self._ic:
                self.govde.append(v)


def _duzelt(parcalar) -> str:
    satirlar = (" ".join(s.split()) for s in "".join(parcalar).split("\n"))
    return "\n".join(s for s in satirlar if s.strip(" |"))


def html_metni(html: str) -> tuple:
    p = _Metin()
    p.feed(html)
    p.close()
    govde = _duzelt(p.govde)
    return " ".join("".join(p.baslik).split())[:200], govde if len(govde) >= 300 else _duzelt(p.hepsi)


def adres_duzelt(url: str) -> str:
    """http/https adresini istek için hazırlar (Türkçe harfli alan adı ve yol dahil); uygun değilse ValueError."""
    try:
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or "@" in p.netloc:
            raise ValueError
        ev = p.hostname if ":" in p.hostname else p.hostname.encode("idna").decode().lower().rstrip(".")
        if ":" in ev:
            ev = f"[{ev}]"
        elif re.fullmatch(r"\d+|0x[0-9a-f]*", ev.rpartition(".")[2]):
            ipaddress.IPv4Address(ev)  # 127.1, 0x7f.1 gibi yazımları curl başka adres olarak okur
        guvenli = "/%:=&?~+!$,;'@()*[]"
        return urlunsplit((p.scheme, f"{ev}:{p.port}" if p.port else ev, quote(p.path or "/", guvenli), quote(p.query, guvenli), ""))
    except ValueError:
        raise ValueError("Bu adres açılamaz; yalnız http ve https sayfaları okunur.") from None


def mesajdaki_adresler(metin: str) -> list:
    """Kullanıcının mesajında verdiği bağlantılar. Uzun yapıştırılmış metindeki (ör. mail) bağlantılar kendiliğinden açılmaz."""
    bulunan = re.findall(r"(?:https?://|(?<![\w./@-])www\.)[^\s<>\"'“”’`]+", metin, re.IGNORECASE)
    if len(metin) - sum(map(len, bulunan)) > 1000:
        return []
    temiz = []
    for a in bulunan:
        while a and (a[-1] in ".,;:!?…*_" or a[-1] == ")" and a.count(")") > a.count("(") or a[-1] == "]" and a.count("]") > a.count("[")):
            a = a[:-1]
        a = re.sub("^https?", lambda m: m[0].lower(), a, flags=re.IGNORECASE)
        temiz.append(a if a.startswith("http") else "https://" + a)
    return list(dict.fromkeys(temiz))[:3]


def web_oku(url: str) -> dict:
    """Sayfanın metnini getirir; her yönlendirme baştan denetlenir. Süre sınırı bütün adımların toplamıdır."""
    bitis = time.monotonic() + SAYFA_SURE
    for _ in range(6):
        url = adres_duzelt(url)
        kod, baslik, ham, kesik = _curl(url, max(1, bitis - time.monotonic()))
        if kod not in (301, 302, 303, 307, 308) or not baslik.get("location"):
            break
        url = urljoin(url, baslik["location"].encode("latin-1").decode("utf-8", "replace"))
        if time.monotonic() > bitis:
            raise RuntimeError("Sayfa çok yavaş yanıt verdi; okuma bırakıldı.")
    else:
        raise RuntimeError("Sayfa durmadan başka adrese yönlendiriyor.")
    if kod != 200:
        raise RuntimeError(f"Sayfa açılmadı: site {kod} hatası verdi.")
    tur, _, ek = baslik.get("content-type", "").lower().partition(";")
    if not METIN_TURU.fullmatch(tur.strip()) or baslik.get("content-encoding", "identity") != "identity":
        raise ValueError(f"Bu bağlantı okunabilir bir sayfa değil ({tur.strip()[:60] or 'tür belirtilmemiş'}).")
    m = re.search(r"charset=[\"']?([\w-]+)", ek) or re.search(r"<meta[^>]{0,200}charset=[\"']?([\w-]+)", ham[:4096].decode("latin-1"), re.IGNORECASE)
    try:
        metin = ham.decode(m[1] if m else "utf-8", "replace")
    except LookupError:
        metin = ham.decode("utf-8", "replace")
    ad, metin = html_metni(metin) if "html" in tur else ("", metin.strip())
    if len(metin) < 40:
        raise RuntimeError("Sayfada okunabilir metin bulunamadı; içerik yalnız tarayıcıda yükleniyor olabilir.")
    kesik = kesik or len(metin) > SAYFA_HARF
    return {"baslik": ad or urlsplit(url).hostname, "adres": url, "metin": metin[:SAYFA_HARF], **({"kesik": "Sayfa uzun ya da yavaş; yalnız bir kısmı okundu."} if kesik else {})}


YIL = r"(?<!\d)(1\d{3}|20\d\d)(?!\d)"
SORU_SOZU = re.compile(r"kim|hang|nere|nedi|neydi|zaman|yılı|yıll|sene|tarih|olan|için|göre")


def donem_satirlari(metin: str, soru: str) -> list:
    """Soruda tek yıl varsa sayfada o yılı kapsayan dönemlerin satırları ("Ad 1989-1994"): küçük model 1991'i bu aralıktan çıkaramıyor.
    Sorudaki sözcükler sayfada yoksa boş: İzmit sorulunca İzmir'in listesi cevap sanılmasın."""
    yillar, sayfa = set(re.findall(YIL, soru)), sade(metin)
    if len(yillar) != 1 or not all(k[:5] in sayfa for k in re.findall(r"[^\W\d_]{4,}", sade(soru)) if not SORU_SOZU.match(k)):
        return []
    yil, satirlar, bulunan = int(yillar.pop()), metin.split("\n"), []
    for i, s in enumerate(satirlar):
        if len(s) <= 200 and any(int(a) <= yil <= int(b) for a, b in re.findall(YIL + r"(?=.{1,20}?" + YIL + ")", s)):
            adsiz = i and not re.search(r"[^\W\d_]{3,}.*?\d{4}", s)  # Vikipedi tablosu: ad bir üst satırda
            bulunan.append(f"{satirlar[i - 1][:100]} {s}" if adsiz else s)
    return bulunan[:6]


def not_oku(yol: str) -> str:
    """harness.vault_oku'nun uygulama hâli: UTF-8 olmayan not okunur, yanlış yol modele ne yapacağını söyler."""
    try:
        return Path(yol).read_text(encoding="utf-8", errors="replace")[:20000]
    except FileNotFoundError:
        raise FileNotFoundError("Bu yolda not yok. vault_ara ile notu ara, sonra dönen yolu oku.") from None


def cop_kutusuna_tasi(yol: str) -> str:
    """Tek dosyayı Windows çöp kutusuna taşır; kalıcı silme yolu bilerek yok."""
    p = Path(yol)
    if not p.is_file():
        raise ValueError("böyle bir dosya yok (klasör silinemez)")
    if ctypes.windll.kernel32.GetDriveTypeW(p.anchor) != 3:  # sabit disk değilse çöp kutusu yok: kalıcı silinirdi
        raise ValueError("bu sürücüde çöp kutusu yok; dosya silinmedi")

    class Islem(ctypes.Structure):  # SHFILEOPSTRUCTW (64 bit yerleşimi)
        _fields_ = [("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p), ("pTo", ctypes.c_wchar_p),
                    ("fFlags", ctypes.c_uint16), ("iptal", ctypes.c_int), ("esleme", ctypes.c_void_p), ("baslik", ctypes.c_wchar_p)]

    # FO_DELETE; ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI | WANTNUKEWARNING (kalıcı silinecekse Windows yine sorar)
    i = Islem(None, 3, str(p) + "\0", None, 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000, 0, None, None)
    kod = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(i))
    if kod or i.iptal or p.exists():
        raise OSError(f"çöp kutusuna taşınamadı (kod {kod})")
    return f"{p.name} çöp kutusuna taşındı."
