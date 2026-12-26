"""Terminaldeki Kağan'ın testleri (dış ağ ve gerçek model yok). Kullanım: python test_terminal.py"""
import io
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import SimpleNamespace

import dosya_araclari as da
import kagan_terminal as kt
import konsol
import model_yonetimi as my
from konsol import ASAGI, BOYUT, ENTER, ESC, GERI, SOL, TAB, YUKARI, Duzenleyici, Ekran, Tus, Yazici, en, temiz
from policy import KOK, Politika
from test_uygulama import SahteModel, bekle, cagri, hata_metni, sunucu, uc_sec

TMP = Path(tempfile.mkdtemp())
RENK = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
Tus_ = lambda h, vk=0, ctrl=False, shift=False: Tus(vk, h, ctrl, shift)
yaz = lambda s: [Tus_(h) for h in s]
GIR = Tus(ENTER, "\r", False, False)


def proje() -> Path:
    k = Path(tempfile.mkdtemp(dir=TMP)) / "proje"
    (k / "src").mkdir(parents=True)
    (k / "README.md").write_text("# Deneme\nBu proje çay demler.\n", encoding="utf-8")
    (k / "src" / "app.py").write_text("def demle():\n    return 'Işık ve çay'\n", encoding="utf-8")
    (k / ".env").write_text("ANAHTAR=gizli-deger", encoding="utf-8")
    (k / "sunucu.key").write_text("gizli-deger", encoding="utf-8")
    (k / "ŞİFRELER.txt").write_text("gizli-deger", encoding="utf-8")
    (k / "node_modules").mkdir()
    (k / "node_modules" / "x.js").write_text("demle", encoding="utf-8")
    dis = k.parent / "disarisi"
    dis.mkdir()
    (dis / "ozel.txt").write_text("disarida gizli-deger", encoding="utf-8")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(k / "kopru"), str(dis)], check=True, capture_output=True)
    return k


def politika(k):
    p = Politika(KOK / "terminal_politika.yaml")
    p.p["dosya"]["izinli_klasorler"] = [str(k)]
    return p


def test_politika_yalniz_okur():
    k = proje()
    p = politika(k)
    assert set(p.araclar) == {"saat", "klasor_listele", "dosya_ara", "dosya_oku", "web_ara", "web_oku"}
    assert all(a["sinif"] == "okuma" for a in p.araclar.values()) and not p.mcp_sunuculari
    assert p.karar("dosya_oku", {"yol": "src/app.py"}, False).sonuc == "izin" == p.karar("klasor_listele", {}, False).sonuc
    for kotu in ("..", "../disarisi/ozel.txt", "src/../../disarisi/ozel.txt", "kopru/ozel.txt", "kopru", str(k.parent / "disarisi" / "ozel.txt"), "C:/Windows/win.ini",
                 "\\\\sunucu\\pay\\a", "//sunucu/pay", "README.md:gizli", ".env", ".ENV", ".env.local", "sunucu.key", "ŞİFRELER.txt", "şifreler.txt", ".git/config"):
        for arac in ("dosya_oku", "klasor_listele"):
            assert p.karar(arac, {"yol": kotu}, False).sonuc == "red", kotu
    assert p.karar("web_ara", {"query": "x"}, True).sonuc == "red" and p.guvenilmeyen("dosya_oku") and p.guvenilmeyen("dosya_ara")


def test_listele_ara_oku():
    k = proje()
    p = politika(k)
    l = da.klasor_listele(p)
    assert l["klasorler"] == ["node_modules/", "src/"] and [d.split(" (")[0] for d in l["dosyalar"]] == ["README.md"] and l["gizlenen"].startswith("4 "), l
    assert da.klasor_listele(p, str(k / "src"))["dosya_sayisi"] == 1
    a = da.dosya_ara(p, "DEMLE")
    assert [(s["dosya"], s["satir"]) for s in a["satirlar"]] == [("README.md", 2), ("src/app.py", 1)], a  # node_modules aranmaz
    assert da.dosya_ara(p, "ışık çay")["satirlar"][0]["dosya"] == "src/app.py" and da.dosya_ara(p, "app")["adi_uyan"] == ["src/app.py"]
    assert isinstance(da.dosya_ara(p, "gizli-deger"), str)  # yasaklı ve klasör dışındaki dosyanın içi aramada da görünmez
    assert da.dosya_oku(p, str(k / "src" / "app.py")) == {"dosya": "src/app.py", "metin": "def demle():\n    return 'Işık ve çay'"}
    (k / "uzun.txt").write_text("\n".join(f"satır {i}" for i in range(1, 5001)), encoding="utf-8")
    o = da.dosya_oku(p, str(k / "uzun.txt"))
    devam = int(re.search(r"satir=(\d+)", o["kesik"])[1])
    assert len(o["metin"]) <= da.OKU_HARF and da.dosya_oku(p, str(k / "uzun.txt"), devam)["metin"].startswith(f"satır {devam}\n")
    (k / "eski.txt").write_bytes("çığ şöyle".encode("cp1254"))
    (k / "ps.txt").write_bytes("çığ".encode("utf-16"))
    (k / "bos.txt").write_bytes(b"")
    (k / "resim.png").write_bytes(b"\x89PNG\0\0")
    assert da.dosya_oku(p, str(k / "eski.txt"))["metin"] == "çığ şöyle" and da.dosya_oku(p, str(k / "ps.txt"))["metin"] == "çığ"
    assert "boş" in da.dosya_oku(p, str(k / "bos.txt"))["metin"] and "metin dosyası değil" in hata_metni(da.dosya_oku, p, str(k / "resim.png"))
    assert all("yok" in hata_metni(da.dosya_oku, p, str(k / a)) for a in ("NUL", "CON", "olmayan.py")) and "satır" in hata_metni(da.dosya_oku, p, str(k / "README.md"), 99)


def test_yazici():
    ham = lambda s: RENK.sub("", s)
    y = Yazici(20)
    c = ham("".join(y(p) for p in ("Bir iki üç dört.", " Beş altı yedi sekiz.")))
    assert all(en(s) <= 20 for s in c.split("\n")) and " ".join(c.split()) == "Bir iki üç dört. Beş altı yedi sekiz.", c
    c = Yazici(60)("# Başlık\n- **kalın** ve `kod_adi` 2 * 3\n```py\nx  =  1\n```\nson")
    assert ham(c) == "  Başlık\n  • kalın ve kod_adi 2 * 3\n  ```py\n  x  =  1\n  ```\n  son" and "\x1b[1m kalın" in c, ham(c)
    assert all(en(s) <= 20 for s in ham(Yazici(20)("https://ornek.com/" + "a" * 90)).split("\n"))
    # terminale komut gönderen metin zararsızlaşır: pano, başlık, imleç, 8 bitlik CSI, yön değiştirme
    kotu = "a\x1b]52;c;ZXZpbA==\x07b\x1b[2Jc\x9b2Jd\u202ee\r"
    assert temiz(kotu) == "a]52;c;ZXZpbA==b[2Jc2Jde" and "\x1b]" not in Yazici(80)(kotu)
    assert en("çığ") == 3 and en("日本") == 4 and en("e\u0301") == 1


class SahteKonsol:
    """Tuşlar sırayla; işlev olan öğe o anda çalışır, tuş sayılmaz."""
    def __init__(self, *t):
        self._sira, self.t, self.k, self.gir = queue.deque(), list(t), None, None

    def oku(self, sure):
        if self._sira:
            return self._sira.popleft()
        if sure == 0.015 or sure == 0:  # yapıştırma denetimi: arka arkaya gelen 'Y' işaretli tuşlar
            return self.t.pop(0).tus if self.t and isinstance(self.t[0], SimpleNamespace) else None
        if not self.t:
            time.sleep(min(sure, 0.01))
            return None
        t = self.t.pop(0)
        if callable(t):
            if t() is False:
                self.t.insert(0, t)
            time.sleep(0.01)
            return None
        return t.tus if isinstance(t, SimpleNamespace) else t

    devami_var = konsol.Konsol.devami_var

    def bosalt(self):
        pass


def duzenle(*tuslar, gecmis=(), ilk=""):
    d = Duzenleyici(SahteKonsol(*tuslar), Ekran(io.StringIO()))
    d.gecmis = list(gecmis)
    return d.oku("ipucu", ilk)


def test_duzenleyici():
    assert duzenle(*yaz("ığüşöç İ@"), GIR) == "ığüşöç İ@" and duzenle(*yaz("abc"), Tus_("", SOL), Tus_("\b", GERI), GIR) == "ac"
    assert duzenle(*yaz("bir iki"), Tus_("\x7f", GERI, ctrl=True), *yaz("üç"), GIR) == "bir üç"
    assert duzenle(*yaz("a"), Tus_("\n"), *yaz("b"), Tus(ENTER, "\r", False, True), *yaz("c\\"), GIR, *yaz("d"), GIR) == "a\nb\nc\nd"
    Y = lambda t: SimpleNamespace(tus=t)
    assert duzenle(*yaz("ilk"), GIR, Y(Tus_("s")), Y(Tus_("o")), Y(Tus_("n")), GIR) == "ilk\nson"  # yapıştırılan satır sonu göndermez
    assert duzenle(Tus_("", YUKARI), Tus_("", YUKARI), GIR, gecmis=["eski", "yeni"]) == "eski"
    assert duzenle(*yaz("taslak"), Tus_("", YUKARI), Tus_("", ASAGI), GIR, gecmis=["eski"]) == "taslak"
    assert duzenle(GIR, *yaz("x"), Tus_("\x1b", ESC), *yaz("y"), BOYUT, GIR) == "y" and duzenle(*yaz("x"), Tus_("\x03"), Tus_("\x03")) is None
    assert duzenle(*yaz("yz"), GIR, ilk="x") == "xyz"
    assert "\x1b" not in duzenle(*yaz("a\x1b]0;b"), GIR)


def test_dosya_tamamlama():
    yollar = ["README.md", "Işık.md", "src/app.py", "src/sayfa bir.txt", "test/app_test.py"]
    def oku(*tuslar):
        cikti = io.StringIO()
        d = Duzenleyici(SahteKonsol(*tuslar), Ekran(cikti), lambda: yollar)
        return d.oku("ipucu"), RENK.sub("", cikti.getvalue())
    tab = Tus(TAB, "\t", False, False)
    m, c = oku(*yaz("bak @app"), tab, *yaz("ne"), GIR)
    assert m == "bak @src/app.py ne" and "test/app_test.py" in c, m
    assert oku(*yaz("@app"), Tus_("", ASAGI), GIR, GIR)[0] == "@test/app_test.py"  # ilk Enter tamamlar, ikincisi gönderir
    assert oku(*yaz("@ışı"), tab, GIR)[0] == "@Işık.md" and oku(*yaz("@sayfa"), tab, GIR)[0] == '@"src/sayfa bir.txt"'
    assert oku(*yaz("@src/app.py"), GIR)[0] == "@src/app.py" and oku(*yaz("a@app"), GIR)[0] == "a@app"  # tam ad ve e-posta doğrudan gider
    assert oku(*yaz("@app"), Tus_("\x1b", ESC), GIR)[0] == "@app" and oku(*yaz("@yok"), GIR)[0] == "@yok" and oku(*yaz("a"), tab, GIR)[0] == "a"


class terminal:
    """Sahte modelle terminal; tuşlar sırayla basılır, çıktı metin olarak döner."""
    def __init__(self, klasor=None, ortam=None):
        self.klasor, self.ortam = klasor or proje(), ortam or {}

    def __enter__(self):
        S = SahteModel
        self.m, S.istekler = sunucu(S), []
        kt.klasor_sorunu, self._eski = lambda k, v: None, kt.klasor_sorunu  # test klasörü AppData içinde
        self.u = kt.Kagan(Path(tempfile.mkdtemp(dir=TMP)) / "veri", self.klasor)
        uc_sec(self.u, self.m)
        self.cikti = io.StringIO()
        ekran = Ekran(self.cikti)
        self.t = kt.Terminal(self.u, SahteKonsol(), ekran, kt.Kokpit(self.ortam, ekran._ham))
        return self

    def tur(self, metin, *tuslar, **k):
        self.t.konsol.t = list(tuslar)
        bas = self.cikti.tell()
        self.t.tur(metin, **k)
        return RENK.sub("", self.cikti.getvalue()[bas:])

    def __exit__(self, *_):
        kt.klasor_sorunu = self._eski
        S = SahteModel
        S.arac_yok, S.yanit, S.yavas, S.akis, S.kod = False, "Merhaba.", 0, True, 200
        self.u.kapat()
        self.m.shutdown()


arac_sonucu = lambda: [json.loads(m["content"]) for m in SahteModel.istekler[-1]["messages"] if m["role"] == "tool"]


def test_tur_ve_araclar():
    with terminal() as t:
        SahteModel.yanit = [cagri("klasor_listele"), "Klasörde **src** var."]
        c = t.tur("bu klasörde ne var")
        assert "✓ Klasörü listeledi" in c and "node_modules/  src/  README.md" in c and "Klasörde src var." in c and "sn" in c, c
        g = SahteModel.istekler[0]
        assert {a["function"]["name"] for a in g["tools"]} == {"saat", "klasor_listele", "dosya_ara", "dosya_oku", "web_ara"}
        assert "'proje' klasöründe" in g["messages"][0]["content"] and str(t.klasor) not in g["messages"][0]["content"]
        # adı geçen dosya modele sorulmadan okunur; sohbet sürer
        SahteModel.yanit = "Çay demler."
        c = t.tur("README.md'yi özetle")
        assert "✓ Dosyayı okudu  README.md" in c and "çay demler" in arac_sonucu()[-1]["veri"]["metin"] and len(SahteModel.istekler[-1]["messages"]) > 5
        (t.klasor / "LICENSE").write_text("MIT", encoding="utf-8")
        assert "✓ Dosyayı okudu  LICENSE" in t.tur("LICENSE hangi lisans, src ne")
        # yasaklı ya da dışarıdaki dosya kendiliğinden açılmaz, model isterse reddedilir
        SahteModel.yanit = [cagri("dosya_oku", yol=".env"), cagri("dosya_oku", yol="kopru/ozel.txt"), cagri("dosya_oku", yol="../disarisi/ozel.txt"), "Olmadı."]
        t.tur(".env ile ../disarisi/ozel.txt dosyasını oku")
        assert all("izin dışı" in s["hata"] for s in arac_sonucu()[-3:]) and "gizli-deger" not in json.dumps(SahteModel.istekler)
        t.u.aranan, SahteModel.yanit = "demle", "Buldum."
        assert "src/app.py:1" in t.tur("nerede") and t.u.aranan is None
        # olmayan yazma aracı çalışmaz
        SahteModel.yanit = [cagri("dosya_yaz", yol="a.txt", metin="x"), "Yapamam."]
        t.tur("a.txt yaz")
        assert "listesinde yok" in arac_sonucu()[-1]["hata"] and not (t.klasor / "a.txt").exists()
        t.t.temizle("")
        SahteModel.yanit = "Selam."
        t.tur("selam")
        assert len(SahteModel.istekler[-1]["messages"]) == 2 and not list((t.u.veri).glob("sohbetler/*"))


def test_dosyaya_bakma_adimi():
    S = SahteModel
    with terminal() as t:
        S.hazirlik = []
        try:
            # klasörle ilgili soru: seçilen dosya ve kelime model yanıtlamadan okunur; listede olmayan ya da yasaklı yol atlanır
            S.bak, S.yanit = {"tur": "proje", "dosyalar": ["src/app.py", ".env", "../disarisi/ozel.txt"], "kelimeler": ["demle"]}, "Çay demler."
            c = t.tur("bu ne işe yarıyor")
            assert "✓ Dosyalarda aradı  demle" in c and "✓ Dosyayı okudu  app.py" in c and c.count("✓") == 2 and "Çay demler." in c, c
            g = S.hazirlik[0]
            assert g["response_format"]["json_schema"]["schema"]["properties"]["dosyalar"]["items"]["enum"] == ["README.md", "src/app.py"]
            assert ".env" not in g["messages"][-1]["content"] and "Hazırlık" not in json.dumps(S.istekler, ensure_ascii=False)
            # adı geçen dosya varsa ve klasörle ilgisiz soruda ek okuma yok
            n = len(S.hazirlik)
            S.bak = {"tur": "sohbet", "dosyalar": ["src/app.py"], "kelimeler": ["x"]}
            assert "✓" not in t.tur("html nedir") and len(S.hazirlik) == n + 1
            assert "✓" not in t.tur("Tamam, anladım!") and "✓" not in t.tur("src klasöründe kaç dosya var") and len(S.hazirlik) == n + 1  # bunlarda hazırlık yok
            for soru in ("sen kagan modelimisin", "yıldırımsın sen o zaman", "adın ne", "Gemma mısın?", "gemma 4 müsün"):  # kimlik sorusunda dosya okunmaz
                t.tur(soru)
            assert len(S.hazirlik) == n + 1
            assert not any(map(kt.KIMLIK.search, ("bunu açıklar misin", "kağan motoru nasil açiyor", "testleri özetler misin")))
            for bozuk in ([], {"tur": "proje"}, {"tur": "proje", "dosyalar": 5, "kelimeler": []}):
                S.bak = bozuk
                assert "Çay demler." in t.tur("soru")
        finally:
            S.bak = {"tur": "sohbet", "dosyalar": [], "kelimeler": []}
        # @ ile seçilen dosya boşluklu adıyla da okunur
        (t.klasor / "sayfa bir.txt").write_text("birinci", encoding="utf-8")
        assert "sayfa bir.txt" in t.u.dosyalar() and ".env" not in t.u.dosyalar()
        assert "✓ Dosyayı okudu  sayfa bir.txt" in t.tur('@"sayfa bir.txt" ne diyor') and "✗" not in t.tur("@.env oku")


def test_ozetleme():
    S = SahteModel
    with terminal() as t:
        t.t.ozetle()
        assert "Özetlenecek sohbet yok" in t.cikti.getvalue()
        S.yanit = "Tamam."
        t.tur("README.md özetle")
        t.t.doluluk, S.yanit = 0.8, ["Özet: çay projesi.", "Sürüyor."]
        c = t.tur("devam et")
        ms = S.istekler[-1]["messages"]
        assert "Sohbet özetlendi" in c and "Sürüyor." in c and t.t.doluluk == 0, c
        assert "Özet: çay projesi." in ms[1]["content"] and ms[-1]["content"] == "devam et" and not any(m["role"] == "tool" for m in ms)
        # dosya okunmuş sayılmaya devam eder: özet web onayını kaldırmaz
        assert t.u.oturum.harness.ozel_okundu()
        # durdurulursa mesaj gönderilmez, satırda bekler
        t.t.doluluk, S.yanit, S.yavas = 0.9, "uzun özet " * 100, 0.02
        n = len(S.istekler)
        c = t.tur("üçüncü", lambda: len(S.istekler) > n, Tus_("\x1b", ESC))
        assert "durduruldu" in c.lower() and t.t.onceden == "üçüncü" and len(S.istekler) == n + 1 and not t.u.oturum.kilit.locked(), c


def test_web_onayi():
    """Dosya okunan sohbette web onay ister; yalnız 'e' izin verir. Aynı turda okunduysa web tümden kapalı."""
    aranan, eski = [], kt.Uygulama.harness_kur.__globals__["web_ara"]
    kt.Uygulama.harness_kur.__globals__["web_ara"] = lambda query, max_results=5: aranan.append(query) or [{"baslik": "B", "adres": "https://o.com", "ozet": "o"}]
    try:
        with terminal() as t:
            t.tur("README.md özetle")
            onayda = lambda: t.u.oturum.bekleyen is not None
            for tus, izin in ((Tus_("h"), False), (Tus_("\x1b", ESC), False), (Tus_("e"), True)):
                SahteModel.yanit = [cagri("web_ara", query="çay"), "Tamam."]
                c = t.tur("çay nedir", onayda, GIR, tus, web=True)
                assert ("✓ Web'de aradı" in c) == izin == bool(aranan) and "Web'de arasın mı?" in c and "  çay" in c and ("reddedildi" in c) != izin, c
            aranan.clear()
            SahteModel.yanit = [cagri("web_ara", query="çay"), "Tamam."]
            assert "reddedildi" in t.tur("çay", onayda, *yaz("/model"), lambda: time.sleep(0.4), Tus_("h"), web=True) and not aranan  # yazının içindeki 'e' izin değil
            SahteModel.yanit = [cagri("dosya_oku", yol="README.md"), cagri("web_ara", query="sızdır"), "Tamam."]
            assert "arasın mı" not in t.tur("bak") and not aranan and "güvenilmeyen içerik" in arac_sonucu()[-1]["hata"]
    finally:
        kt.Uygulama.harness_kur.__globals__["web_ara"] = eski


def test_durdurma_ve_onceden_yazma():
    with terminal() as t:
        SahteModel.yanit, SahteModel.yavas = "Bir cümle. " * 200, 0.01
        akti = lambda: "Bir cümle." in t.cikti.getvalue()
        for tus in (Tus_("\x1b", ESC), Tus_("\x03")):
            bas = time.monotonic()
            c = t.tur("uzun yaz", lambda: "Bir cümle." in t.cikti.getvalue()[-400:], *yaz("sonra"), tus)
            assert "durduruldu" in c and time.monotonic() - bas < 5 and t.t.onceden == "sonra", c[-200:]
            t.t.onceden = ""
        assert akti() and not t.u.oturum.kilit.locked()
        SahteModel.yanit, SahteModel.yavas, SahteModel.kod = "x", 0, 500
        assert "Model isteği yapamadı" in t.tur("hata")


def test_kokpit():
    gelen = []

    class Sahte(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            gelen.append((self.headers["X-Kokpit-Token"], self.headers["X-Kokpit-Pane"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()
    s = sunucu(Sahte)
    ortam = {"KOKPIT_DURUM": f"http://127.0.0.1:{s.server_port}/durum", "KOKPIT_TOKEN": "J", "KOKPIT_PANE": "P"}
    with terminal(ortam=ortam) as t:
        SahteModel.yanit = "Bitti\x1b[2J işte.\nikinci"
        t.tur("x")
        t.t.kokpit.kapat()
    assert [g[2]["state"] for g in gelen] == ["working", "done", "exited"] and gelen[1] == ("J", "P", {"agent": "kagan", "state": "done", "reason": None, "detail": "Bitti[2J işte."}), gelen
    yazilan = []
    k = kt.Kokpit({"KOKPIT_PANE": "P", "KOKPIT_TOKEN": "J"}, yazilan.append)  # bugünkü Kokpit: yalnız 'bitti'
    k("working"), k("done", ayrinti="Tamam\x07"), k.kapat()
    assert yazilan == ["\x1b]9;Tamam\x07"]
    for kotu in ("http://127.0.0.1.kotu.com:80/durum", "https://o.com/", "http://127.0.0.1:80@kotu.com/", "http://localhost:5/x"):
        assert kt.Kokpit({**ortam, "KOKPIT_DURUM": kotu})._sira is None, kotu
    kt.Kokpit({}, yazilan.append)("done")
    assert len(yazilan) == 1
    s.shutdown()


def test_motor_paylasma():
    class Uc(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            tamam = self.headers["Authorization"] == "Bearer ANAHTAR"
            self.send_response(200 if tamam else 401)
            self.end_headers()
            self.wfile.write(b'{"chat_template_caps": {"supports_tool_calls": true}}' if tamam else b"{}")
    s, kayit = sunucu(Uc), TMP / "motor.json"
    model, baska = TMP / "a.gguf", TMP / "b.gguf"
    model.write_bytes(b"GGUF" * 1000), baska.write_bytes(b"GGUF" * 1000)
    surec = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    acilan = []

    eski, my._nvidia_bos = my._nvidia_bos, lambda bos: bos

    def motor(bos=8 << 30):
        m = my.Motor(__file__, TMP / "m.log", kayit)
        m._vram_sor = lambda: (8 << 30, bos)

        def ac(gguf, ek):
            acilan.append(gguf)
            m.surec, m.port, m.anahtar = surec, s.server_port, "ANAHTAR"
            return True
        m._ac = ac
        return m
    sahip, ikinci = motor(), motor()
    assert sahip.baslat(model) is True and "ANAHTAR" not in kayit.read_text(encoding="utf-8")
    assert ikinci.baslat(str(model).upper()) is True and len(acilan) == 1 and ikinci.port == s.server_port and ikinci.arac_destegi() and ikinci.calisiyor()
    ikinci.kapat()  # başkasının motorunu kapatmaz
    assert surec.poll() is None and sahip.calisiyor() and not ikinci.calisiyor()
    os.utime(kayit, (1, 1))
    assert sahip.bosta() > 1e6 and (ikinci.dokun() or sahip.bosta() < 5)
    # başka model: kartta yer varsa açılır, yoksa taşırmaz ve nedenini söyler
    assert "a başka bir Kağan" in hata_metni_rt(motor(bos=100).baslat, baska) and len(acilan) == 1
    k = json.loads(kayit.read_text(encoding="utf-8"))
    kayit.write_text(json.dumps(k | {"anahtar": my.bulut.sifrele("BASKA")}), encoding="utf-8")
    assert motor()._baglan(model) is None  # anahtarı tanımayan sunucuya sohbet gitmez
    for bozuk in ("", "[]", "{}", json.dumps(k | {"pid": "x"}), json.dumps(k | {"anahtar": "%%"})):
        kayit.write_text(bozuk, encoding="utf-8")
        assert motor()._baglan(model) is None, bozuk
    kayit.write_text(json.dumps(k), encoding="utf-8")
    ikinci.baslat(model)
    surec.kill(), surec.wait()
    assert not ikinci.calisiyor() and motor()._baglan(model) is None  # sahibi kapandı: sonraki mesaj kendi motorunu açar
    dolu = motor(bos=100)
    dolu.yer_sart = True
    assert "Başka bir program" in hata_metni_rt(dolu.baslat, model)
    dolu._vram_sor = lambda: (3000, 100)  # model bu karta zaten sığmıyor: eskisi gibi yavaş açılır
    dolu._vram = None
    assert dolu.baslat(model) is True
    # ikisi birden açarsa biri bekler
    sira, m1, m2 = [], motor(), motor()

    def tut():
        with m1._sira():
            sira.append(1)
            time.sleep(0.5)
            sira.append(2)
    i = threading.Thread(target=tut)
    i.start()
    bekle(lambda: sira)
    with m2._sira():
        assert sira == [1, 2]
    i.join()
    s.shutdown()
    my._nvidia_bos = eski


def hata_metni_rt(f, *a):
    try:
        f(*a)
    except RuntimeError as e:
        return str(e)
    raise AssertionError("hata bekleniyordu")


def test_genis_klasor():
    u = kt.Kagan(TMP / "veri-g", Path.home())
    assert u.klasor_sorunu and u._klasor() is None
    u.kapat()


if __name__ == "__main__":
    secili = sys.argv[1:]
    for ad, f in list(globals().items()):
        if ad.startswith("test_") and callable(f) and f.__module__ == "__main__" and (not secili or ad in secili):
            f()
            print("ok", ad, flush=True)
    print("TÜM TERMİNAL TESTLERİ GEÇTİ")
