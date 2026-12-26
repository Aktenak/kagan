"""Terminalde Kağan: bulunduğun klasörde açılır, dosyaları listeler, arar ve okur; yazmaz, silmez, komut çalıştırmaz.
Kullanım: kagan   (aynı ayarlar ve modeller: %LOCALAPPDATA%\\Aktenak Kagan ya da KAGAN_VERI)"""
import ctypes
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.request
from functools import partial
from pathlib import Path

import akis
import dosya_araclari
import model_yonetimi as my
from harness import Durduruldu, Gunluk, yerel_ac
from konsol import (BOYUT, ESC, KALIN, KIRMIZI, SARI, SIFIR, SOLUK, VURGU, YESIL, Duzenleyici, Ekran, Konsol, en, kirp, tek_satir, temiz)
from policy import KOK, Politika
from uygulama import Uygulama, klasor_sorunu, veri_klasoru

ARAC_ADI = {"saat": "Saate baktı", "klasor_listele": "Klasörü listeledi", "dosya_ara": "Dosyalarda aradı", "dosya_oku": "Dosyayı okudu",
            "web_ara": "Web'de aradı", "web_oku": "Sayfayı okudu"}
YARDIM = [("/model", "modelleri listeler; /model 2 ikinciyi açar"), ("/ara kelime", "dosyalarda arar, bulduğunu anlatır"), ("/web soru", "önce web'de arar, sonra yanıtlar"),
          ("/ozetle", "uzun sohbeti özetleyip sürdürür (dolunca kendiliğinden)"),
          ("/temizle", "yeni sohbet başlatır"), ("/yardim", "bu liste"), ("/cikis", "kapatır (Ctrl+D)"),
          ("@dosya", "dosya seçtirir ve okutur (Tab tamamlar)"),
          ("Esc", "yanıtı durdurur, satırı siler"), ("Ctrl+J", "yeni satır"), ("↑ ↓", "önceki mesajların")]
# Yalnız bu sözcüklerden oluşan mesaj için dosyaya bakılmaz: küçük model "tamam anladım"ı da proje sorusu sayabiliyor.
SOSYAL = set(map(dosya_araclari.duz, """merhaba merhabalar selam slm sa as nasılsın naber günaydın iyi geceler günler akşamlar teşekkür teşekkürler ederim sağ ol sağol eyvallah
    tamam tamamdır peki anladım oldu harika süper güzel olmuş görüşürüz hoşça kal bye sen kimsin kendini tanıt neler ne yapabilirsin yapabiliyorsun çok evet hayır""".split()))
# "Kağan modeli misin", "yıldırımsın sen", "adın ne": modelin kendisi soruluyor; dosya okununca kimliğini karıştırıyordu.
KIMLIK = re.compile(r"\b(adin|kimsin)\b|(?=.*(yildirim|ka[gğ]an|gemma|aktenak))(?=.*(\bsen\b|s[iuü]n\b))")
DONEN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


class BellekDepo:
    """Terminal sohbeti diske yazılmaz ve uygulamadaki sohbet listesine karışmaz."""
    def yaz(self, c):
        pass

    def oku(self, id_):
        raise ValueError("Bu sohbet kapandı.")


class Kagan(Uygulama):
    """Uygulamanın motoru, model seçimi ve harness'i; klasör araçları ve politikası terminalin."""
    POLITIKA = "terminal_politika.yaml"

    def __init__(self, veri, klasor):
        super().__init__(veri)
        self.klasor = Path(klasor).resolve()
        self.klasor_sorunu = klasor_sorunu(self.klasor, self.veri)
        self.aranan = None  # /ara: turun ilk adımı bu arama
        self.depo = BellekDepo()
        self.gunluk = Gunluk(self.veri / "log" / "terminal.jsonl")
        self.motor.log_yolu = self.veri / "log" / "motor-terminal.log"
        self.motor.yer_sart = True

    def ayar_yaz(self, **yeni):
        """Ayar dosyası uygulamanındır; açıkken ikisi birden yazarsa biri kaybolur. Terminaldeki seçim bu oturumda kalır."""
        self.ayar.update(yeni)

    def _klasor(self):
        return None if self.klasor_sorunu else str(self.klasor)

    def dosyalar(self):
        """@ ile tamamlanacak yollar; model açılmadan da çalışır."""
        if not self._klasor():
            return []
        p = Politika(KOK / self.POLITIKA)
        p.p["dosya"]["izinli_klasorler"] = [str(self.klasor)]
        return dosya_araclari.dosya_listesi(p, 5000)

    def _klasor_araclari(self, p):
        d = dosya_araclari
        return {"klasor_listele": partial(d.klasor_listele, p), "dosya_ara": partial(d.dosya_ara, p),
                "dosya_oku": partial(d.dosya_oku, p, harf=lambda: 30000 if self.motor.baglam > 32000 else d.OKU_HARF)}

    def _klasor_istemi(self, klasor, klasor_var, bulutta):
        if not klasor_var:
            return "\nBu klasörün dosyalarına erişemezsin" + (": dosyalar bulut modeline kapalı." if klasor and bulutta else ".")
        return (f"\nTerminalde, kullanıcının açtığı '{self.klasor.name}' klasöründe çalışıyorsun. Bu klasör, proje, kod ya da dosyalar hakkındaki her soruda "
                "önce araç çağır, bakmadan yanıtlama: klasörde ne olduğu için klasor_listele, bir dosya için dosya_oku, bir şeyin nerede olduğu için dosya_ara. "
                "dosya_ara'ya kodda geçebilecek kısa bir kelime ver. Dosya yazma, değiştirme, silme ve komut çalıştırma aracın yok: "
                "istenirse araç çağırmadan, bunu yapamadığını tek cümleyle söyle.")

    def _ilk_adim(self, mesajlar, ornekleme):
        """Yanıttan önce hangi dosyalara bakılacağını seçtirir: model kendi hâline bırakılınca dosyaya bakmadan ya da yanlış kelimeyi arayarak yanıtlıyordu
        (16 proje sorusunda 2 doğru, bununla 12-13). Seçim yalnız klasördeki yollardan olabilir ve yine harness'ten geçer."""
        zorunlu = self.web_istegi[0] or self.web_istegi[1]
        y = super()._ilk_adim(mesajlar, ornekleme)
        h = self.oturum.harness
        soz = dosya_araclari.duz(mesajlar[-1]["content"])
        gerek_yok = SOSYAL.issuperset(re.findall(r"\w+", soz)) or KIMLIK.search(soz) or re.search(r"kaç (tane )?dosya|hangi dosyalar|\bne(ler)? var\b", soz)  # listeyi model kendisi doğru istiyor
        if y or zorunlu or gerek_yok or "dosya_oku" not in h.araclar or not (yollar := dosya_araclari.dosya_listesi(h.politika)):
            return y
        sema = {"type": "object", "properties": {
            "tur": {"enum": ["sohbet", "genel_bilgi", "dosya_listesi", "proje"]}, "dosyalar": {"type": "array", "items": {"enum": yollar}, "maxItems": 3},
            "kelimeler": {"type": "array", "items": {"type": "string", "maxLength": 30}, "maxItems": 4}}, "required": ["tur", "dosyalar", "kelimeler"]}
        soru = ("[Hazırlık] Klasördeki dosyalar:\n" + "\n".join(yollar) + "\n\nEn alttaki mesajı henüz yanıtlama, yalnız türünü seç. "
                "sohbet: selam, teşekkür, vedalaşma, hal hatır, senin kim olduğun ya da ne yapabildiğin. "
                "genel_bilgi: bu klasöre bakmadan yanıtlanan bilgi, hesap, yazı ya da genel kodlama sorusu. "
                "dosya_listesi: klasörde hangi dosyaların olduğu ya da kaç tane olduğu. "
                "proje: bu projenin nasıl çalıştığı, bir şeyin nerede ya da nasıl yapıldığı, ayarı, sürümü, bir değeri. "
                "Yalnız proje türünde yanıt için okunması gereken en çok 3 dosyayı seç (en olası önce) ve kodda aranacak İngilizce ya da Türkçe kelimeleri yaz; "
                "öbürlerinde listeler boş kalsın. Yalnız JSON yaz.\n\nMesaj: " + mesajlar[-1]["content"])
        try:  # aynı araçlar ve aynı ön mesajlar: motor konuşmayı baştan okumaz
            y = akis.istemci(self._baglanti, {**(ornekleme or {}), "temperature": 0, "max_tokens": 300, "tool_choice": "none",
                                              "response_format": {"type": "json_schema", "json_schema": {"name": "bak", "schema": sema}}})(
                [*mesajlar[:-1], {"role": "user", "content": soru}], h.arac_semalari, iptal=self.iptal)
            s = json.loads(y["choices"][0]["message"]["content"])
            if s["tur"] != "proje":
                return None
            cagrilar = [("dosya_oku", {"yol": d}) for d in dict.fromkeys(s["dosyalar"]) if d in yollar][:3]
            if (k := " ".join(x for x in s["kelimeler"] if isinstance(x, str))[:120].strip()) and len(k) > 2:
                cagrilar.insert(0, ("dosya_ara", {"sorgu": k}))
        except Durduruldu:
            raise
        except (OSError, ValueError, LookupError, TypeError):  # uç JSON şemasını bilmiyor: model kendi seçsin
            return None
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
            {"id": f"bak{i}", "type": "function", "function": {"name": ad, "arguments": json.dumps(a, ensure_ascii=False)}} for i, (ad, a) in enumerate(cagrilar)]}}],
            "usage": y.get("usage") or {}} if cagrilar else None

    def _ilk_dosyalar(self, soz):
        """Adı mesajda geçen dosyaları uygulama açar: küçük model bazen okumadan yanıtlıyor."""
        h, yollar = self.oturum.harness, []
        aranan, self.aranan = self.aranan, None
        if "dosya_oku" not in h.araclar:
            return []
        if aranan:
            return [("dosya_ara", {"sorgu": aranan})]
        secilen = [a or b for a, b in re.findall(r'(?<!\S)@(?:"([^"\n]+)"|(\S+))', soz)]
        for ad in [*secilen, *re.findall(r"[\w./\\-]*\w", soz)][:60]:
            try:
                if h.politika.yol_izinli(ad) and h.politika.tam_yol(ad).is_file():
                    yollar.append(ad)
            except (OSError, ValueError):
                continue
        return [("dosya_oku", {"yol": y}) for y in dict.fromkeys(yollar)][:max(2, min(len(secilen), 3))]

    def _kaynaklar(self, ad, arg, sonuc):
        """Bulunanı terminal kendisi de gösterir: model listeden öğe atlayabiliyor."""
        if ad == "klasor_listele":
            return [*sonuc["klasorler"], *(d.rpartition(" (")[0] for d in sonuc["dosyalar"])]
        if ad == "dosya_ara" and isinstance(sonuc, dict):
            return [f"{s['dosya']}:{s['satir']}" for s in sonuc["satirlar"]] or sonuc["adi_uyan"]
        return super()._kaynaklar(ad, arg, sonuc)


class Kokpit:
    """Kokpit paneline durum: working | waiting | done | error | idle | exited. Kokpit dışında hiçbir şey yapmaz.
    KOKPIT_DURUM yoksa (bugünkü Kokpit) yalnız 'bitti' terminal bildirimiyle gider; Claude Code adresine yazmak paneli Claude sanmasına yol açar."""

    def __init__(self, ortam=os.environ, yaz=None):
        self.adres, self.jeton, self.panel = ortam.get("KOKPIT_DURUM", ""), ortam.get("KOKPIT_TOKEN"), ortam.get("KOKPIT_PANE")
        self.yaz, self._sira = yaz or (lambda s: None), None
        if self.jeton and self.panel and re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}/[\w/-]*", self.adres):
            self._sira = queue.Queue()
            self._is = threading.Thread(target=self._gonder, daemon=True)
            self._is.start()

    def __call__(self, durum, neden=None, ayrinti=""):
        ayrinti = tek_satir(ayrinti)[:200]
        if self._sira:
            self._sira.put({"agent": "kagan", "state": durum, "reason": neden, "detail": ayrinti})
        elif self.panel and durum == "done":
            self.yaz(f"\x1b]9;{ayrinti or 'Bitti'}\x07")

    def _gonder(self):
        while (d := self._sira.get()) is not None:
            istek = urllib.request.Request(self.adres, data=json.dumps(d).encode(), method="POST",
                                           headers={"Content-Type": "application/json", "X-Kokpit-Token": self.jeton, "X-Kokpit-Pane": self.panel})
            try:
                yerel_ac(self.adres)(istek, timeout=2).close()
            except (OSError, ValueError):
                pass  # durum göstergesi sohbeti bozmasın

    def kapat(self):
        if self._sira:
            self("exited")
            self._sira.put(None)
            self._is.join(2)


class Terminal:
    def __init__(self, kagan, konsol, ekran, kokpit):
        self.u, self.konsol, self.ekran, self.kokpit = kagan, konsol, ekran, kokpit
        self.giris = Duzenleyici(konsol, ekran, kagan.dosyalar)
        self.sohbet, self.onceden, self.liste, self.doluluk = None, "", [], 0

    # --- açılış ve komutlar ---
    def baslik(self):
        u, y = self.u, self.ekran.yaz
        y(f"\n{VURGU}◆{SIFIR} {KALIN}Kağan{SIFIR}  {SOLUK}{tek_satir(u.model.get('ad') or 'model seçilmedi')}{SIFIR}")
        y(f"  {SOLUK}{kirp(tek_satir(u.klasor), self.ekran.genislik - 3)}{SIFIR}")
        if u.klasor_sorunu:
            y(f"  {SARI}Burada dosya araçları kapalı: klasör çok geniş ya da sisteme ait. Bir proje klasöründe aç.{SIFIR}")
        if u.model["durum"] == "yok":
            y(f"  {SARI}Açılacak model yok. /model ile listeden seç; liste boşsa Kağan uygulamasından bir model indir.{SIFIR}")
        y()

    def yardim(self, _):
        self.ekran.yaz()
        for k, a in YARDIM:
            self.ekran.yaz(f"  {k:<13}{SOLUK}{a}{SIFIR}")
        self.ekran.yaz(f"\n  {SOLUK}Yalnız okur; dosya değiştirmez, komut çalıştırmaz.{SIFIR}\n")

    def temizle(self, _):
        self.sohbet, self.doluluk = None, 0
        self.ekran._ham("\x1b[2J\x1b[3J\x1b[H")
        self.baslik()

    def model(self, secim):
        u, y = self.u, self.ekran.yaz
        if not secim:
            self.liste = [({"tur": "gguf", "yol": m["yol"]}, m["ad"], f"{m['boyut'] / 1e9:.1f} GB".replace(".", ",")) for m in u.yerel_modeller()]
            self.liste += [({"tur": "uc", "port": c["port"], "ad": m}, m, c["ad"]) for c in my.uclari_tara() for m in c["modeller"]]
            self.liste += [({"tur": "bulut", "hesap": h["id"], "ad": m}, m, f"bulut, {h['ad']}") for h in u.ayar.get("bulut", []) for m in h["modeller"]]
            y()
            for i, (s, ad, ek) in enumerate(self.liste, 1):
                acik = s == u.model.get("secim")
                y(f"  {VURGU if acik else ''}{i:>2}  {tek_satir(ad)}{SIFIR}  {SOLUK}{tek_satir(ek)}{' · seçili' if acik else ''}{SIFIR}")
            return y(f"\n  {SOLUK}Açmak için: /model numara{SIFIR}\n" if self.liste else f"  {SARI}Model yok. Kağan uygulamasından bir model indir.{SIFIR}\n")
        if not self.liste or not secim.isdecimal() or not 1 <= int(secim) <= len(self.liste):
            return y(f"  {SARI}Önce /model yaz, sonra listedeki numarayı ver.{SIFIR}")
        s, ad, _ = self.liste[int(secim) - 1]
        try:
            kod, c = u.post_model_sec(s)
        except ValueError as e:
            kod, c = 400, {"hata": str(e)}
        y(f"  {SARI}{temiz(c['hata'])}{SIFIR}" if kod != 200 else f"  {SOLUK}{tek_satir(ad)} açılıyor; bu seçim yalnız bu terminalde geçerli.{SIFIR}\n")

    def ozetle(self, _=""):
        """True: özetlendi, False: olmadı, None: kullanıcı durdurdu."""
        u, e, sonuc, durdu = self.u, self.ekran, [], False
        if self.sohbet is None:
            return e.yaz(f"  {SOLUK}Özetlenecek sohbet yok.{SIFIR}\n")

        def calis():
            try:
                sonuc.append(u.post_ozetle({"id": self.sohbet}))
            except Exception as h:  # iş parçacığında kaybolmasın
                sonuc.append((400, {"hata": str(h)}))
        is_, bas = threading.Thread(target=calis, daemon=True), time.monotonic()
        is_.start()
        while is_.is_alive():
            t = self.konsol.oku(0.08)
            if t and t != BOYUT and (t.vk == ESC or t.harf == "\x03"):
                u.dur()
                durdu = True
            elif t and t != BOYUT and t.harf:
                self.onceden += temiz(t.harf).replace("\n", " ")
            e.durum(self._durum_yazisi(bas, "Sohbeti özetliyor"))
        kod, c = sonuc[0]
        if kod != 200:
            e.yaz(f"  {SARI}{'Özetleme durduruldu.' if durdu else temiz(c['hata'])}{SIFIR}\n")
            return None if durdu else False
        self.doluluk = 0
        e.yaz(f"  {SOLUK}Sohbet özetlendi, kaldığı yerden sürüyor. Okunan dosyaların içeriği bellekten çıktı.{SIFIR}\n")
        return True

    # --- bir tur ---
    def _durum_yazisi(self, bas, is_):
        if self.u.model["durum"] in ("yukleniyor", "uyaniyor"):
            is_ = "Model açılıyor"
        n = time.monotonic() - bas
        return f"  {DONEN[int(n * 10) % 10]} {is_} · {int(n)} sn · Esc durdurur"

    def _onay(self, o):
        """Yalnız tek başına basılan 'e' izin verir. Kart açılmadan basılan tuşlar sayılmaz."""
        a, y = o["arg"], self.ekran.yaz
        ne = {"web_ara": "Web'de arasın mı?", "web_oku": "Bu sayfayı açsın mı?"}.get(o["arac"], f"{o['arac']} çalışsın mı?")
        self.kokpit("waiting", "izin", ne)
        y(f"\n  {SARI}{KALIN}{ne}{SIFIR}")
        for v in a.values():
            y(f"  {tek_satir(v)}")
        neden = "Bu sohbette dosyan okundu; yukarıdaki metin internete gidecek." if "okundu" in o["neden"] else o["neden"]
        y(f"  {SOLUK}{tek_satir(neden)}{SIFIR}")
        self.ekran.durum("  e izin ver · h reddet")
        time.sleep(0.4)
        self.konsol.bosalt()
        return o["id"]

    def _tek_basildi(self):
        """Kart çıktığında bir şey yazmakta olanın 'e' harfi izin sayılmasın."""
        yazi = False
        while self.konsol.oku(0.3):
            yazi = True
        return not yazi

    def _bulut_onay(self, model):
        self.kokpit("waiting", "izin", "Sohbet buluta gitsin mi?")
        self.ekran.yaz(f"\n  {SARI}{KALIN}Bu sohbet {tek_satir(model)} ile buluta gidecek. Devam edilsin mi?{SIFIR}")
        self.ekran.durum("  e devam et · h vazgeç")
        time.sleep(0.4)
        self.konsol.bosalt()
        while True:
            t = self.konsol.oku(3600)
            if t and (t.vk == ESC or t.harf in tuple("hH\x03") or t.harf in ("e", "E") and self._tek_basildi()):
                self.ekran.yaz()
                return t.harf in ("e", "E")

    def tur(self, metin, web=False, bulut_onay=False):
        u, e = self.u, self.ekran
        if u.model["durum"] == "hata" and u.model.get("secim"):  # ör. kart doluydu: her mesaj yeniden dener
            u.model_ac(u.model["secim"])
        self.kokpit("working")
        if self.doluluk >= 0.75 and self.ozetle() is None:
            self.onceden, u.aranan = metin, None  # yazdığı kaybolmasın
            return self.kokpit("idle")
        try:
            kod, akis = u.post_sohbet({"id": self.sohbet, "metin": metin, "web": web, "bulut_onay": bulut_onay})
        except ValueError as h:
            kod, akis = 400, {"hata": str(h)}
        if kod != 200:
            self.kokpit("error", ayrinti=akis["hata"])
            return e.yaz(f"  {KIRMIZI}{temiz(akis['hata'])}{SIFIR}\n")
        olaylar = queue.Queue()

        def pompala():
            for o in akis:
                olaylar.put(o)
            olaylar.put(None)
        threading.Thread(target=pompala, daemon=True).start()
        bas, is_, onay, akan, bulut = time.monotonic(), "Düşünüyor", None, "", None
        while True:
            try:
                o = olaylar.get_nowait()
            except queue.Empty:
                t = self.konsol.oku(0.08)
                if t is None or t == BOYUT:
                    pass
                elif onay and (t.vk == ESC or t.harf in ("e", "E", "h", "H")):
                    if t.harf not in ("e", "E") or self._tek_basildi():
                        u.oturum.onay_ver(onay, t.harf in ("e", "E"))
                elif t.vk == ESC or t.harf == "\x03":
                    u.dur()
                    is_ = "Duruyor"
                elif not onay and t.harf and (h := temiz(t.harf).replace("\n", " ")):  # yanıt sürerken yazılan, sonraki satırda hazır bekler
                    self.onceden += h
                if not onay:
                    e.durum(self._durum_yazisi(bas, is_))
                continue
            if o is None:
                break
            match o["t"]:
                case "basladi":
                    self.sohbet = o["id"]
                case "metin_bas":
                    akan = ""
                case "metin":
                    akan += o["m"]
                    e.akit(o["m"])
                case "adim" if o["tamam"] is not None:
                    if o["arac"] == "klasor_listele" and o["hedef"] == u.klasor.name:
                        o["hedef"] = ""
                    im, ek = (f"{YESIL}✓", "") if o["tamam"] else (f"{KIRMIZI}✗", " · reddedildi" if o.get("vazgecildi") else " · olmadı")
                    ad = ARAC_ADI.get(o["arac"], o["arac"])
                    e.yaz(f"  {im}{SIFIR} {ad}  {SOLUK}{kirp(tek_satir(o['hedef']) + ek, e.genislik - len(ad) - 8)}{SIFIR}")
                    self._bulunan(o)
                    is_ = "Düşünüyor"
                case "adim":
                    is_ = {"web_ara": "Web'de arıyor", "web_oku": "Sayfayı okuyor", "dosya_ara": "Dosyalarda arıyor"}.get(o["arac"], "Dosyalara bakıyor")
                case "onay":
                    onay = self._onay(o)
                case "onay_bitti":
                    onay = None
                    self.kokpit("working")
                case "bulut_onay":
                    bulut = o["model"]
                case "hata":
                    self.kokpit("error", ayrinti=o["hata"])
                    e.yaz(f"  {KIRMIZI}{temiz(o['hata'])}{SIFIR}\n")
                case "son":
                    self._son(o, akan)
        if bulut:
            if self._bulut_onay(bulut):
                return self.tur(metin, web, True)
            self.kokpit("idle")

    def _bulunan(self, o):
        """Listelenen ya da aramada bulunan adlar, en çok üç satır."""
        adlar, satirlar, sinir = [tek_satir(k) for k in o.get("kaynaklar") or [] if isinstance(k, str)], [""], self.ekran.genislik - 6
        for i, ad in enumerate(adlar):
            ek = ("  " if satirlar[-1] else "") + ad
            if satirlar[-1] and en(satirlar[-1] + ek) > sinir:
                if len(satirlar) == 3:
                    satirlar.append(f"… {len(adlar) - i} tane daha")
                    break
                satirlar.append(ad)
            else:
                satirlar[-1] += ek
        for s in satirlar if adlar else []:
            self.ekran.yaz(f"    {SOLUK}{kirp(s, sinir)}{SIFIR}")

    def _son(self, o, akan):
        e, metin = self.ekran, o["metin"]
        if o["rol"] == "h":
            if o.get("sigmadi"):
                self.doluluk = 1
                metin = "Sohbet modelin belleğine sığmadı. Yeniden sorarsan önce eskisini özetlerim; dosya çok uzunsa parça parça sor."
            self.kokpit("error", ayrinti=metin)
            return e.yaz(f"  {KIRMIZI}{temiz(metin)}{SIFIR}\n")
        self.doluluk = o.get("doluluk") or 0
        if metin.startswith(akan):
            e.akit(metin[len(akan):])
        else:  # denetim yanıtı değiştirdi: akan kısım geçersiz
            e.yaz(f"  {SARI}Yukarıdaki yanıt denetimden geçmedi:{SIFIR}")
            e.akit(metin)
        ek = [x for x in ("durduruldu" if o.get("durdu") else "", f"{o['sure']:.1f} sn".replace(".", ","), f"{o['hiz']:.0f} token/sn" if o.get("hiz") else "",
                          f"bellek %{round(o['doluluk'] * 100)}" if o.get("doluluk", 0) >= 0.5 else "") if x]
        e.yaz(f"\n  {SOLUK}{' · '.join(ek)}{SIFIR}\n")
        self.kokpit("idle" if o.get("durdu") else "done", ayrinti=metin.strip().split("\n")[0])

    def calis(self):
        self.u.acilis()
        self.baslik()
        komutlar = {"/yardim": self.yardim, "/yardım": self.yardim, "/help": self.yardim, "/temizle": self.temizle, "/clear": self.temizle, "/model": self.model,
                    "/ozetle": self.ozetle, "/özetle": self.ozetle}
        while True:
            ilk, self.onceden = self.onceden, ""
            metin = self.giris.oku("Bu klasör hakkında bir şey sor · /yardim", ilk)
            if metin is None or metin in ("/cikis", "/çıkış", "/exit"):
                return
            komut, _, ek = metin.partition(" ")
            if komut == "/web":
                self.tur(ek.strip(), web=True) if ek.strip() else self.ekran.yaz(f"  {SARI}Kullanım: /web sorun{SIFIR}\n")
            elif komut == "/ara":
                if ek.strip():
                    self.u.aranan = ek.strip()[:200]
                    self.tur(f"Bu klasörde '{ek.strip()}' nerede geçiyor? Bulduklarını kısaca açıkla.")
                else:
                    self.ekran.yaz(f"  {SARI}Kullanım: /ara kelime{SIFIR}\n")
            elif komut in komutlar:
                komutlar[komut](ek.strip())
            elif re.fullmatch(r"/\w+", komut):
                self.ekran.yaz(f"  {SARI}Böyle bir komut yok. /yardim listeyi gösterir.{SIFIR}\n")
            else:
                self.tur(metin)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ekran = Ekran()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit("kagan bir terminal penceresinde çalışır; çıktısı dosyaya ya da başka programa yönlendirilemez.")
    acik = ctypes.windll.kernel32.CreateMutexW(None, False, "AktenakKaganTerminal")  # noqa: F841  (kurulum, açık terminalin üstüne yazmasın)
    kagan, kokpit = Kagan(veri_klasoru(), Path.cwd()), Kokpit(yaz=ekran._ham)
    try:
        with Konsol() as konsol:
            Terminal(kagan, konsol, ekran, kokpit).calis()
    finally:
        kokpit.kapat()
        kagan.kapat()


if __name__ == "__main__":
    main()
