"""Terminaldeki Kağan'ın klasör araçları: listele, ara, oku. Yalnız okur. İzin kararı policy.py'dedir; listede ve aramada da her yol ona sorulur."""
import os
import re
import time
from pathlib import Path

from policy import sade

ATLA = {"node_modules", "__pycache__", "venv", "dist", "build", "target"}  # aramada girilmez; listede görünür, istenirse listelenir ve okunur
GURULTU = re.compile(r"(^|-)lock\.(json|yaml)$|\.(lock|map)$|\.min\.(js|css)$|^npm-shrinkwrap\.json$", re.IGNORECASE)  # üretilmiş dosyalar aramayı doldurmasın
IKILI = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".bmp", ".mp3", ".mp4", ".wav", ".ogg", ".zip", ".7z", ".gz", ".exe", ".dll", ".pdf", ".docx", ".xlsx", ".pptx",
         ".gguf", ".bin", ".pyc", ".woff", ".woff2", ".ttf", ".otf", ".db", ".sqlite", ".blockmap"}
OKU_HARF, DOSYA_BAYT, ARA_BAYT, ARA_SURE = 12000, 4 << 20, 1 << 20, 10


def _coz(ham: bytes) -> str:
    """UTF-8, BOM'lu UTF-16 (eski PowerShell çıktısı) ya da Windows-1254; metin değilse ValueError."""
    if ham[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return ham.decode("utf-16", "replace")
    if b"\0" in ham[:8192]:
        raise ValueError("Bu bir metin dosyası değil; okunamaz.")
    try:
        return ham.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        if e.start >= len(ham) - 3:  # yalnız sondaki harf boyut sınırında bölündü
            return ham.decode("utf-8-sig", "ignore")
        return ham.decode("cp1254", "replace")


def duz(s: str) -> str:
    """Büyük küçük harf ve I/İ/ı/i ayrımı olmadan karşılaştırmak için."""
    return s.casefold().replace("i̇", "i").replace("ı", "i")


def _oku(yol, sinir) -> bytes:
    with open(yol, "rb") as f:
        return f.read(sinir)


def _boyut(n: int) -> str:
    return f"{n} B" if n < 1024 else f"{n / 1024:.0f} KB" if n < 1 << 20 else f"{n / (1 << 20):.1f} MB"


def klasor_listele(politika, yol=None):
    p = Path(yol) if yol else politika.tam_yol(".")
    if not p.is_dir():
        raise ValueError("Bu bir klasör değil; dosya_oku ile okunabilir." if p.is_file() else "Böyle bir klasör yok.")
    klasorler, dosyalar, gizli = [], [], 0
    for o in sorted(p.iterdir(), key=lambda o: sade(o.name)):
        if not politika.yol_izinli(str(o)):
            gizli += 1
        elif o.is_dir():
            klasorler.append(o.name + "/")
        else:
            dosyalar.append(f"{o.name} ({_boyut(o.stat().st_size)})")
    return {"klasor_sayisi": len(klasorler), "klasorler": klasorler[:100], "dosya_sayisi": len(dosyalar), "dosyalar": dosyalar[:100],
            **({"kesik": "Klasör kalabalık: ilk 100 klasör ve ilk 100 dosya gösterildi."} if max(len(klasorler), len(dosyalar)) > 100 else {}),
            **({"gizlenen": f"{gizli} öğe gösterilmedi: anahtar ya da parola içerebilir veya klasörün dışına çıkıyor."} if gizli else {})}


def _gez(politika, bitis):
    """Açık klasördeki izinli dosyalar: (tam yol, göreli yol). Bağlantı ve junction'lara girmez; süre dolunca durur."""
    kok = politika.tam_yol(".")
    for yer, altlar, dosyalar in os.walk(kok):
        altlar[:] = sorted(a for a in altlar if a.casefold() not in ATLA and not a.startswith("."))
        for ad in sorted(dosyalar):
            if time.monotonic() > bitis:
                return
            yol = Path(yer, ad)
            if not GURULTU.search(ad) and politika.yol_izinli(str(yol)):
                yield yol, yol.relative_to(kok).as_posix()


def dosya_listesi(politika, n=250) -> list:
    """Metin olabilecek dosyaların göreli yolları; kök klasöre yakın olan önce."""
    yollar = []
    for yol, goreli in _gez(politika, time.monotonic() + 2):
        if yol.suffix.lower() not in IKILI:
            yollar.append(goreli)
        if len(yollar) >= 5000:
            break
    return sorted(yollar, key=lambda y: (y.count("/"), y.casefold()))[:n]


def dosya_ara(politika, sorgu):
    """Adı ya da bir satırı sorguyu içeren dosyalar. Birebir geçmiyorsa kelimelerin hepsinin, o da yoksa en çoğunun geçtiği satırlar."""
    aranan = " ".join(duz(sorgu).split())
    if len(aranan) < 2:
        raise ValueError("Aranacak metin en az iki harf olmalı.")
    kelimeler, bitis = aranan.split(), time.monotonic() + ARA_SURE
    kokler = [k[:5] for k in kelimeler if len(k) > 2]  # Türkçe ekler ("bildirimler" ~ "bildirim") eşleşmeyi bozmasın
    adlar, tam, kismi, az = [], [], [], []
    for yol, goreli in _gez(politika, bitis):
        if all(k in duz(goreli) for k in kelimeler) and len(adlar) < 20:
            adlar.append(goreli)
        try:
            if yol.stat().st_size > ARA_BAYT:
                continue
            metin = _coz(_oku(yol, ARA_BAYT))
        except (OSError, ValueError):
            continue
        for n, satir in enumerate(metin.splitlines(), 1):
            s, bulunan = duz(satir), {"dosya": goreli, "satir": n, "metin": satir.strip()[:200]}
            if aranan in s:
                tam.append(bulunan)
            elif all(k in s for k in kelimeler):
                kismi.append(bulunan)
            elif (puan := sum(k in s for k in kokler)) and len(az) < 5000:
                az.append((-puan, len(az), bulunan))
            if len(tam) >= 40:
                break
        if len(tam) >= 40:
            break
    kesik = len(tam) >= 40 or time.monotonic() > bitis
    kismi = kismi[:30] or [b for _, _, b in sorted(az)[:30]]
    if not (adlar or tam or kismi):
        return "Eşleşen dosya ya da satır yok." + (" Klasör büyük olduğu için arama yarıda kesildi." if kesik else "")
    return {"adi_uyan": adlar, "satirlar": tam or kismi, **({"kesik": "Çok sonuç var ya da klasör büyük; daha belirgin bir sorgu dene."} if kesik else {})}


def dosya_oku(politika, yol, satir=1, *, harf=lambda: OKU_HARF):
    p = Path(yol)
    if p.is_dir():
        raise ValueError("Bu bir klasör; içini klasor_listele gösterir.")
    if not p.is_file():
        raise ValueError("Bu yolda dosya yok. dosya_ara ya da klasor_listele ile doğru yolu bul.")
    ham = _oku(p, DOSYA_BAYT)
    satirlar, sinir = _coz(ham).splitlines(), harf()
    bas = max(1, satir)
    if satirlar and bas > len(satirlar):
        raise ValueError(f"Dosya {len(satirlar)} satır.")
    parca, toplam, son = [], 0, bas - 1
    for s in satirlar[bas - 1:]:
        if parca and toplam + len(s) > sinir:
            break
        parca.append(s[:sinir])
        toplam += len(s) + 1
        son += 1
    return {"dosya": p.relative_to(politika.tam_yol(".")).as_posix(), "metin": "\n".join(parca) or "(dosya boş)",
            **({"kesik": f"{bas}-{son}. satırlar okundu, dosya {len(satirlar)} satır. Devamı için satir={son + 1} ver."} if son < len(satirlar) else {}),
            **({"buyuk": "Dosya çok büyük; yalnız ilk 4 MB'ı okunabilir."} if len(ham) == DOSYA_BAYT else {})}
