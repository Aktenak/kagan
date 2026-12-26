"""Deterministik politika motoru. Model ele geçirilmiş varsayılır; karar burada verilir."""
import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from mcp_istemci import ortam_yasakli

KOK = Path(__file__).parent


def sade(ad: str) -> str:
    """Baştaki emoji/boşluk/işaretleri atar, harf büyüklüğünü yok sayar: '🏰 300-Projects' -> '300-projects'."""
    return re.sub(r"^\W+", "", ad).casefold().replace("i̇", "i")  # "İ".casefold() noktalı i verir


def emojisiz_bul(kok: Path, parcalar) -> Path | None:
    """Yolu parça parça yürür; birebir yoksa sade adı tek bir klasör/dosyayla eşleşeni seçer."""
    yer = kok
    for parca in parcalar:
        aday = yer / parca
        if not aday.exists():
            if not yer.is_dir():
                return None
            eslesen = [c for c in yer.iterdir() if sade(c.name) == sade(parca)]
            if len(eslesen) != 1:  # hiç yoksa ya da birden fazlaysa tahmin yürütme
                return None
            aday = eslesen[0]
        yer = aday
    return yer


TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def web_adresi_gecerli(a) -> bool:
    """Yalnız 127.0.0.1 ya da Tailscale CGNAT; 0.0.0.0, '::', LAN ve genel IP geçersiz."""
    try:
        ip = ipaddress.ip_address(a)
    except ValueError:
        return False
    return ip == ipaddress.ip_address("127.0.0.1") or (ip.version == 4 and ip in TAILSCALE)


@dataclass
class Karar:
    sonuc: str  # izin | onay | red
    neden: str


class Politika:
    def __init__(self, politika_yolu=None, karakter_yolu=KOK / "karakter.yaml"):
        if politika_yolu is None:  # sahibin kendi ayarı (git dışı) varsa genel örneğin yerine geçer
            politika_yolu = next(y for y in (KOK / "politika.yerel.yaml", KOK / "politika.yaml") if y.exists())
        self.p = yaml.safe_load(Path(politika_yolu).read_text(encoding="utf-8"))
        k = yaml.safe_load(Path(karakter_yolu).read_text(encoding="utf-8"))
        self.riskli = set(k["riskli_eylemler"])
        self.kesin_hayir = set(k["kesin_hayir"])
        self.araclar = self.p["araclar"]
        w = self.p.get("web") or {}
        self.web = {"ek_adresler": w.get("ek_adresler") or [], "izinli_istemciler": w.get("izinli_istemciler") or ["127.0.0.1"],
                    "host_adlari": w.get("host_adlari") or []}
        for alan in ("ek_adresler", "izinli_istemciler"):
            for a in self.web[alan]:
                if not (isinstance(a, str) and web_adresi_gecerli(a)):
                    raise ValueError(f"web.{alan}: yalnız 127.0.0.1 ya da 100.64.0.0/10 (Tailscale) olabilir: {a!r}")
        if not all(isinstance(h, str) and re.fullmatch(r"[A-Za-z0-9.-]+", h) for h in self.web["host_adlari"]):
            raise ValueError("web.host_adlari: geçerli ana makine adı listesi olmalı")
        self.mcp_sunuculari = self.p.get("mcp_sunuculari") or {}
        for ad, s in self.mcp_sunuculari.items():
            k = s.get("komut") if isinstance(s, dict) else None
            if not (isinstance(k, list) and k and all(isinstance(x, str) for x in k)):
                raise ValueError(f"mcp sunucusu {ad}: 'komut' boş olmayan metin listesi olmalı")
            ortam = s.get("ortam") or {}
            if not (isinstance(ortam, dict) and all(isinstance(v, str) for v in ortam.values())):
                raise ValueError(f"mcp sunucusu {ad}: 'ortam' metin değerli sözlük olmalı")
            for ev, deger in ortam.items():
                if ortam_yasakli(ev):
                    raise ValueError(f"mcp sunucusu {ad}: ortam değişkeni yasak: {ev}")
                if deger.startswith("keyring:") and not re.fullmatch(r"keyring:[^/]+/.+", deger):
                    raise ValueError(f"mcp sunucusu {ad}: {ev} için keyring biçimi 'keyring:<servis>/<kullanıcı>' olmalı")
        for ad, a in self.araclar.items():  # yapılandırma hatası sessizce izin vermesin
            if "mcp" in a and a["mcp"] not in self.mcp_sunuculari:
                raise ValueError(f"{ad}: tanımsız mcp sunucusu {a['mcp']}")
            if "mcp" in a and not str(a.get("aciklama", "")).strip():  # sunucu açıklaması güvenilmez, politika yazmalı
                raise ValueError(f"{ad}: mcp aracında boş olmayan 'aciklama' zorunlu")
            if "mcp_arac" in a and "mcp" not in a:
                raise ValueError(f"{ad}: mcp_arac için mcp sunucusu gerekli")
            ts = a.get("tek_satir", [])
            if not (isinstance(ts, list) and all(isinstance(x, str) for x in ts)):
                raise ValueError(f"{ad}: 'tek_satir' metin listesi olmalı")
            if ts and "parametreler" in a and not set(ts) <= set((a["parametreler"] or {}).get("properties", {})):
                raise ValueError(f"{ad}: tek_satir alanları parametrelerde yok: {sorted(set(ts) - set((a['parametreler'] or {}).get('properties', {})))}")
            if a["sinif"] not in ("okuma", "taslak", "riskli"):
                raise ValueError(f"{ad}: bilinmeyen sınıf {a['sinif']}")
            if a["sinif"] == "riskli" and a.get("eylem") not in self.riskli | self.kesin_hayir:
                raise ValueError(f"{ad}: riskli araçta eylem karakter.yaml listelerinden olmalı")

    def karar(self, arac: str, argumanlar: dict, taint: bool) -> Karar:
        a = self.araclar.get(arac)
        if a is None:
            return Karar("red", f"'{arac}' izinli araç listesinde yok")
        for anahtar, deger in argumanlar.items():
            if anahtar in ("yol", "path", "dosya") and not self.yol_izinli(str(deger)):
                return Karar("red", f"yol izin dışı: {deger}")
        eylem = a.get("eylem")
        if eylem in self.kesin_hayir:
            return Karar("red", f"kesin hayır: {eylem}")
        if taint and (eylem in self.p["taint_kapatir"] or a.get("dis_ag", "mcp" in a)):  # MCP üçüncü taraf koddur: açıkça dis_ag: false denmedikçe dış ağ
            return Karar("red", "bu turda güvenilmeyen içerik okundu; bu araç kapalı")
        if a["sinif"] == "riskli":
            return Karar("onay", f"riskli eylem: {eylem}")
        return Karar("izin", a["sinif"])

    def tam_yol(self, yol: str) -> Path:
        """Göreli yolu vault köküne (ilk izinli klasör) göre çözer; kontrol ve araç aynı yolu kullanır."""
        # Ağ yolu, aygıt yolu ve veri akışı çözülmeden reddedilir: resolve() bile uzak sunucuya Windows kimliği gönderebilir.
        if re.match(r"[\\/]{2}", yol) or ":" in yol[2:] or "\0" in yol:
            raise ValueError("ağ ya da aygıt yolu kullanılamaz")
        if not self.p["dosya"]["izinli_klasorler"]:
            raise ValueError("not klasörü seçilmedi")
        p = Path(yol)
        if not p.is_absolute():
            kok = Path(self.p["dosya"]["izinli_klasorler"][0]).expanduser()
            p = kok / p
            if not p.exists():  # küçük modeller klasör adlarındaki emojiyi atlıyor
                p = emojisiz_bul(kok, Path(yol).parts) or p
        return p.resolve()  # ../ ve sembolik bağlar çözülür

    def yol_izinli(self, yol: str) -> bool:
        try:
            gercek = self.tam_yol(yol)
        except (OSError, ValueError):
            return False
        kucuk = str(gercek).lower().replace("\\", "/").replace("i̇", "i")  # "ŞİFRE".lower() noktalı i verir
        if any(d.lower() in kucuk for d in self.p["dosya"]["yasak_desenler"]):
            return False
        return any(gercek.is_relative_to(Path(k).expanduser().resolve()) for k in self.p["dosya"]["izinli_klasorler"])

    def guvenilmeyen(self, arac: str) -> bool:
        a = self.araclar.get(arac, {})
        return bool(a.get("guvenilmeyen", "mcp" in a))  # MCP çıktısı, açıkça false denmedikçe güvenilmez
