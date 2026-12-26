"""Windows konsolu: tuş okuma, satır düzenleyici ve sona eklenen (pencere büyüyüp küçülünce bozulmayan) yazı. Yalnız standart kitaplık."""
import ctypes
import re
import shutil
import sys
import time
import unicodedata
from collections import deque, namedtuple

from dosya_araclari import duz

Tus = namedtuple("Tus", "vk harf ctrl shift")
BOYUT = Tus(-1, "", False, False)  # pencere boyutu değişti
TAB, ENTER, ESC, GERI, SIL, SOL, YUKARI, SAG, ASAGI, BASA, SONA = 9, 13, 27, 8, 46, 37, 38, 39, 40, 36, 35

SIFIR, SOLUK, KALIN, VURGU, KOD, YESIL, KIRMIZI, SARI = "\x1b[0m", "\x1b[90m", "\x1b[1m", "\x1b[94m", "\x1b[36m", "\x1b[32m", "\x1b[91m", "\x1b[33m"
# Modelden, dosyadan ya da web'den gelen metin terminale komut göndermesin (pano, başlık, imleç) ve yönü ters çevrilip kendini gizlemesin.
TEHLIKELI = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u2028-\u202e\u2066-\u2069]")


def temiz(metin) -> str:
    return TEHLIKELI.sub("", str(metin).replace("\r\n", "\n").replace("\t", "    "))


def tek_satir(metin) -> str:
    return " ".join(temiz(metin).split())


def en(metin: str) -> int:
    """Terminalde kapladığı hücre."""
    return sum(0 if unicodedata.combining(c) or c in "\u200b\u200c\u200d\ufe0e\ufe0f" else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in metin)


def kirp(metin: str, n: int) -> str:
    if en(metin) <= n:
        return metin
    while metin and en(metin) > n - 1:
        metin = metin[:-1]
    return metin + "…"


class _Kayit(ctypes.Structure):  # INPUT_RECORD; KEY_EVENT_RECORD yerleşimi
    _fields_ = [("tur", ctypes.c_uint16), ("_", ctypes.c_uint16), ("basildi", ctypes.c_int32), ("tekrar", ctypes.c_uint16), ("vk", ctypes.c_uint16),
                ("tarama", ctypes.c_uint16), ("harf", ctypes.c_uint16), ("durum", ctypes.c_uint32)]


class Konsol:
    def __init__(self):
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.GetStdHandle.restype = ctypes.c_void_p
        for f in (self.k.GetConsoleMode, self.k.SetConsoleMode, self.k.WaitForSingleObject, self.k.ReadConsoleInputW):
            f.argtypes = [ctypes.c_void_p, *{"GetConsoleMode": [ctypes.c_void_p], "ReadConsoleInputW": [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]}.get(f.__name__, [ctypes.c_uint32])]
        self.gir, self.cik = self.k.GetStdHandle(-10), self.k.GetStdHandle(-11)
        self._eski, self._sira, self._yari = [], deque(), ""

    def __enter__(self):
        for h, kapat, ac in ((self.gir, 0x1 | 0x2 | 0x4 | 0x200, 0x8), (self.cik, 0, 0x1 | 0x4)):  # Ctrl+C tuş olarak gelsin; çıktı renk kodlarını tanısın
            m = ctypes.c_uint32()
            if not self.k.GetConsoleMode(h, ctypes.byref(m)):
                raise OSError("konsol yok")
            self._eski.append((h, m.value))
            self.k.SetConsoleMode(h, m.value & ~kapat | ac)
        return self

    def __exit__(self, *_):
        for h, m in self._eski:
            self.k.SetConsoleMode(h, m)

    def oku(self, sure: float):
        """Sıradaki tuş ya da BOYUT; süre dolarsa None."""
        if self._sira:
            return self._sira.popleft()
        bitis = time.monotonic() + sure
        while self.k.WaitForSingleObject(self.gir, max(0, int((bitis - time.monotonic()) * 1000))) == 0:
            r, n = _Kayit(), ctypes.c_uint32()
            if not self.k.ReadConsoleInputW(self.gir, ctypes.byref(r), 1, ctypes.byref(n)):
                raise EOFError
            if r.tur == 4:
                return BOYUT
            harf = chr(r.harf) if r.harf else ""
            if r.tur != 1 or not r.basildi and not (r.vk == 0x12 and harf):  # Alt bırakılırken gelen harf: Alt+numara ya da klavyede olmayan harf
                continue
            if "\ud800" <= harf <= "\udbff":  # emoji iki parça gelir
                self._yari = harf
                continue
            if "\udc00" <= harf <= "\udfff":
                harf, self._yari = (self._yari + harf).encode("utf-16", "surrogatepass").decode("utf-16", "ignore"), ""
            if not harf and r.vk in (0x10, 0x11, 0x12, 0x14, 0x5B, 0x5C):
                continue
            t = Tus(r.vk, harf, bool(r.durum & 0xC) and not r.durum & 0x3, bool(r.durum & 0x10) or r.vk == ENTER and bool(r.durum & 0x3))  # Alt+Enter da yeni satır; AltGr = Ctrl+Alt: '@' yazmak kısayol sayılmasın
            self._sira.extend([t] * (max(1, r.tekrar) - 1))
            return t
        return None

    def devami_var(self) -> bool:
        """Enter'ın hemen ardından tuş geliyorsa metin yapıştırılıyordur."""
        t = self.oku(0.015)
        if t:
            self._sira.appendleft(t)
        return t is not None and t != BOYUT

    def bosalt(self):
        while self.oku(0):
            pass


class Yazici:
    """Akan Markdown'ı sözcük sözcük sarar; yazdığının üstüne dönmez. Yarım gelen satır sonraki parçayla sürer."""
    PAY = 2

    def __init__(self, genislik):
        self.genislik, self.sutun, self.kod, self.stil, self.bosluk, self.satir_basi = genislik, 0, False, "", "", True

    def __call__(self, metin: str) -> str:
        c = []
        for i, satir in enumerate(temiz(metin).split("\n")):
            if i:
                c.append(self._bitir())
            if satir:
                self._satir(satir, c)
        return "".join(c)

    def _bitir(self):
        self.sutun, self.stil, self.bosluk, self.satir_basi = 0, "", "", True
        return SIFIR + "\n"

    def _satir(self, s, c):
        if self.satir_basi:
            if s.lstrip().startswith("```"):
                self.kod, self.stil, self.satir_basi = not self.kod, SOLUK, False
                return self._sozcuk(s.strip(), c)
            elif self.kod:
                self.stil = KOD
            elif m := re.match(r"\s*#{1,6}\s+", s):
                s, self.stil = s[m.end():].replace("**", ""), KALIN
            elif m := re.match(r"(\s*)[-*+]\s+", s):
                s = m[1] + "• " + s[m.end():]
            self.satir_basi = False
        for p in re.findall(r"\s+|\*\*|`|(?:(?!\*\*)[^\s`])+", s):
            if not self.kod and p in ("**", "`"):
                hedef = KALIN if p == "**" else KOD
                if self.stil != KOD or p == "`":
                    self.stil = "" if self.stil == hedef else hedef
                    continue
            if p.isspace():
                self.bosluk += p
                continue
            self._sozcuk(p, c)

    def _sozcuk(self, p, c):
        sinir = max(10, self.genislik - 1)
        if self.sutun and self.sutun + en(self.bosluk) + en(p) > sinir and not self.kod:
            c.append("\n")
            self.sutun, self.bosluk = 0, ""
        for parca in self._bol(self.bosluk + p, sinir):
            if self.sutun + en(parca) > sinir:
                c.append("\n")
                self.sutun = 0
            if not self.sutun:
                c.append(" " * self.PAY)
                self.sutun = self.PAY
            c.append(self.stil + parca + (SIFIR if self.stil else ""))
            self.sutun += en(parca)
        self.bosluk = ""

    def _bol(self, p, sinir):
        """Satıra sığmayan tek sözcük (uzun adres) harf harf bölünür."""
        if self.sutun + en(p) <= sinir:
            return [p]
        parcalar, n = [""], self.sutun or self.PAY
        for h in p:
            if n + en(h) > sinir:
                parcalar.append("")
                n = self.PAY
            parcalar[-1] += h
            n += en(h)
        return parcalar


class Ekran:
    """Altta tek satırlık durum, üstünde yalnız sona eklenen yazı."""

    def __init__(self, cikti=None):
        self.f, self._durum, self.yazici = cikti or sys.stdout, False, None

    @property
    def genislik(self):
        return max(20, shutil.get_terminal_size((80, 24)).columns)

    def _ham(self, s):
        self.f.write(s)
        self.f.flush()

    def durum_sil(self) -> str:
        if not self._durum:
            return ""
        self._durum = False
        return "\r\x1b[J" + (f"\x1b[A\x1b[{self.yazici.sutun + 1}G" if self.yazici and self.yazici.sutun else "")

    def durum(self, metin):
        self._ham(self.durum_sil() + ("\n" if self.yazici and self.yazici.sutun else "") + SOLUK + kirp(metin, self.genislik - 1) + SIFIR)
        self._durum = True

    def yaz(self, satir=""):
        """Tam satır; süren yanıt varsa önce onu bitirir."""
        self._ham(self.durum_sil() + self._yanit_bitir() + satir + "\n")

    def _yanit_bitir(self):
        y, self.yazici = self.yazici, None
        return SIFIR + "\n" if y and y.sutun else ""

    def akit(self, metin):
        s = self.durum_sil()
        if self.yazici is None:
            self.yazici = Yazici(self.genislik)
            s += "\n"
        self.yazici.genislik = self.genislik
        self._ham(s + self.yazici(metin))


class Duzenleyici:
    """Çok satırlı giriş. Enter gönderir; Ctrl+J, Shift+Enter ya da satır sonuna \\ yeni satır açar; yapıştırılan satırlar bölünmez.
    dosyalar verilirse @ ile başlayan sözcükte eşleşen dosyalar çıkar: ↑ ↓ seçer, Tab ya da Enter tamamlar."""
    ISARET = "› "

    def __init__(self, konsol, ekran, dosyalar=None):
        self.konsol, self.ekran, self.gecmis = konsol, ekran, []
        self.dosyalar, self.oneri, self.secili = dosyalar, [], 0

    def _oner(self):
        """İmlecin solundaki @sözcük için en çok 5 dosya; adı öyle başlayan önce."""
        m = re.search(r'(?:^|\s)@([^\s"]*)$', self.metin[:self.imlec]) if self.dosyalar else None
        self.oneri, self.secili = [], 0
        if not m:
            return
        if self._yollar is None:
            self._yollar = [(y, duz(y)) for y in self.dosyalar()]
        a = duz(m[1].replace("\\", "/"))
        uyan = [(not s.rpartition("/")[2].startswith(a), a not in s.rpartition("/")[2], i, y) for i, (y, s) in enumerate(self._yollar) if a in s]
        self.oneri = [y for *_, y in sorted(uyan)[:5] if y != m[1]]

    def _tamamla(self):
        bas, yol = self.metin.rfind("@", 0, self.imlec), self.oneri[self.secili]
        self._sil(bas, self.imlec)
        self._ekle((f'@"{yol}"' if re.search(r"\s", yol) else "@" + yol) + " ")

    def _yerlesim(self):
        """[(başlangıç, bitiş)], imlecin satırı ve sütunu."""
        sinir, satirlar, bas, n = self.ekran.genislik - 3, [], 0, 0
        for i, h in enumerate(self.metin):
            if h == "\n":
                satirlar.append((bas, i))
                bas, n = i + 1, 0
            elif n + en(h) > sinir:
                satirlar.append((bas, i))
                bas, n = i, en(h)
            else:
                n += en(h)
        satirlar.append((bas, len(self.metin)))
        satir = max(i for i, (b, _) in enumerate(satirlar) if b <= self.imlec)
        return satirlar, satir, en(self.metin[satirlar[satir][0]:self.imlec])

    def _ciz(self, son=False):
        satirlar, satir, sutun = self._yerlesim()
        boy = max(3, shutil.get_terminal_size((80, 24)).lines - 2)
        ilk = 0 if son else max(0, min(satir - boy // 2, len(satirlar) - boy))  # ekrandan uzun metinde imlecin çevresi görünür
        gorunen = satirlar[ilk:] if son else satirlar[ilk:ilk + boy]
        c = ["\x1b[?25l", f"\x1b[{self._ust}A" if self._ust else "", "\r\x1b[J"]
        for i, (b, e) in enumerate(gorunen):
            c.append(("\n" if i else "") + (VURGU + self.ISARET + SIFIR if i + ilk == 0 else "  ") + self.metin[b:e])
        if not self.metin and self.ipucu and not son:
            c.append(SOLUK + kirp(self.ipucu, self.ekran.genislik - 4) + SIFIR)
        oneri = [] if son else self.oneri
        for i, y in enumerate(oneri):
            c.append(f"\n  {VURGU if i == self.secili else SOLUK}{kirp(temiz(y), self.ekran.genislik - 4)}{SIFIR}")
        geri = len(gorunen) - 1 - (satir - ilk) + len(oneri)
        if son:
            c.append("\n")
        else:
            c.append((f"\x1b[{geri}A" if geri else "") + f"\x1b[{sutun + 3}G")
        self._ust, self._enler = satir - ilk, [en(self.metin[b:e]) + 2 for b, e in gorunen[:satir - ilk]] + [sutun + 2]
        self.ekran._ham("".join(c) + "\x1b[?25h")

    def _ekle(self, s):
        self.metin = self.metin[:self.imlec] + s + self.metin[self.imlec:]
        self.imlec += len(s)

    def _sil(self, bas, son):
        self.metin, self.imlec = self.metin[:bas] + self.metin[son:], bas

    def oku(self, ipucu="", ilk="") -> str | None:
        """Gönderilen metin. Boş satırda Ctrl+C ya da Ctrl+D: None."""
        self.metin, self.imlec, self.ipucu, self._ust = ilk, len(ilk), ipucu, 0
        g, taslak, self._yollar, self.oneri = len(self.gecmis), "", None, []
        self._ciz()
        while True:
            t = self.konsol.oku(3600)
            if t is None:
                continue
            m, i = self.metin, self.imlec
            sozcuk = lambda: len(re.sub(r"\S+\s*$", "", m[:i]))
            if t == BOYUT:  # daralan terminal çizdiğimiz satırları kendi böler: imlecin üstünde kaç satır kaldığını yeniden say
                while self.konsol._sira and self.konsol._sira[0] == BOYUT:
                    self.konsol._sira.popleft()
                w = self.ekran.genislik
                self._ust = sum((n - 1) // w + 1 for n in self._enler[:-1]) + self._enler[-1] // w
            elif self.oneri and (t.vk == TAB or t.harf in ("\t", "\r") and not (t.shift or t.ctrl)):
                self._tamamla()
            elif self.oneri and t.vk in (YUKARI, ASAGI) and not t.harf:
                self.secili = (self.secili + (1 if t.vk == ASAGI else -1)) % len(self.oneri)
                self._ciz()
                continue
            elif self.oneri and t.vk == ESC:
                self.oneri = []
                self._ciz()
                continue
            elif t.vk == TAB or t.harf == "\t" and not self.konsol.devami_var():
                continue
            elif t.vk == ENTER or t.harf in ("\r", "\n"):
                if m[:i].endswith("\\") and t.harf != "\n":
                    self._sil(i - 1, i)
                    self._ekle("\n")
                elif t.shift or t.ctrl or t.harf == "\n" or self.konsol.devami_var():
                    self._ekle("\n")
                elif m.strip():
                    self.imlec = len(m)
                    self._ciz(son=True)
                    if self.gecmis[-1:] != [m]:
                        self.gecmis.append(m)
                    return m.strip()
            elif t.harf in ("\x03", "\x04"):
                if not m:
                    self._ciz(son=True)
                    return None
                if t.harf == "\x03":
                    self._sil(0, len(m))
            elif t.vk == ESC:
                self._sil(0, len(m))
            elif t.vk == GERI or t.harf in ("\x7f", "\x17"):
                self._sil(sozcuk() if t.ctrl or t.harf in ("\x7f", "\x17") else max(0, i - 1), i)
            elif t.vk == SIL and not t.harf:
                self._sil(i, i + 1)
            elif t.harf == "\x15":
                self._sil(0, i)
            elif t.vk == SOL and not t.harf:
                self.imlec = sozcuk() if t.ctrl else max(0, i - 1)
            elif t.vk == SAG and not t.harf:
                self.imlec = i + re.match(r"\s*\S*", m[i:]).end() if t.ctrl else min(len(m), i + 1)
            elif t.vk == BASA and not t.harf or t.harf == "\x01":
                self.imlec = m.rfind("\n", 0, i) + 1
            elif t.vk == SONA and not t.harf or t.harf == "\x05":
                self.imlec = i + len(m[i:].split("\n")[0])
            elif t.vk in (YUKARI, ASAGI) and not t.harf:
                satirlar, satir, sutun = self._yerlesim()
                yeni = satir + (1 if t.vk == ASAGI else -1)
                if 0 <= yeni < len(satirlar):
                    b, e = satirlar[yeni]
                    self.imlec = min(b + sutun, e)
                elif 0 <= (yg := g + (1 if t.vk == ASAGI else -1)) <= len(self.gecmis):
                    taslak = m if g == len(self.gecmis) else taslak
                    g = yg
                    self.metin = taslak if g == len(self.gecmis) else self.gecmis[g]
                    self.imlec = len(self.metin)
            elif t.harf and (h := temiz(t.harf)):
                self._ekle(h)
                if (n := self.konsol.oku(0)) is not None:  # yapıştırırken her harfte çizme
                    self.konsol._sira.appendleft(n)
                    continue
            else:
                continue
            self._oner()
            self._ciz()
