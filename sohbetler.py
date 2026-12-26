"""Sohbet deposu: her sohbet veri/sohbetler/<id>.json. Modelin bağlamı da saklanır; sohbet kaldığı yerden sürer."""
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from policy import sade

KIMLIK = re.compile(r"[0-9a-f]{32}")


def baslik_yap(metin: str) -> str:
    b = " ".join(re.sub(r"^(notlarımda|web'de) ara:\s*", "", metin.strip(), flags=re.IGNORECASE).split()) or " ".join(metin.split())
    b = {"i": "İ", "ı": "I"}.get(b[:1], b[:1].upper()) + b[1:]
    return b if len(b) <= 48 else b[:48].rsplit(" ", 1)[0] + "…"


class Depo:
    def __init__(self, klasor):
        self.klasor = Path(klasor)
        self._kilit = threading.Lock()

    def _yol(self, id_) -> Path:
        if not isinstance(id_, str) or not KIMLIK.fullmatch(id_):
            raise ValueError("Geçersiz sohbet.")
        return self.klasor / f"{id_}.json"

    @staticmethod
    def yeni(baslik: str) -> dict:
        return {"id": uuid.uuid4().hex, "baslik": baslik, "zaman": time.time(), "sabit": False, "goster": [], "mesajlar": [], "makbuzlar": [],
                "sayac": 0, "ozel": False, "taint": False, "yerel": False, "bulut_onay": False}

    def oku(self, id_) -> dict:
        try:
            return json.loads(self._yol(id_).read_text(encoding="utf-8"))
        except (FileNotFoundError, UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("Bu sohbet açılamadı.") from None

    def yaz(self, c: dict):
        yol = self._yol(c["id"])
        with self._kilit:
            self.klasor.mkdir(parents=True, exist_ok=True)
            gecici = yol.with_suffix(".tmp")
            gecici.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
            os.replace(gecici, yol)

    def sil(self, id_):
        self._yol(id_).unlink(missing_ok=True)

    def liste(self, ara: str = "") -> list:
        """Yeniden eskiye. ara: başlıkta ya da mesajlarda geçen kelimelerin hepsi; eşleşen satır 'parca' olarak döner.
        shortcut: her aramada dosyalar okunur; binlerce sohbette yavaşlarsa dizin kur."""
        kelimeler = [k for k in sade(ara).split() if k]
        cikti = []
        for yol in self.klasor.glob("*.json"):
            try:
                c = json.loads(yol.read_text(encoding="utf-8"))
                k = {"id": c["id"], "baslik": c["baslik"], "zaman": c["zaman"], "sabit": bool(c.get("sabit"))}
                if kelimeler:
                    metinler = [m["metin"] for m in c["goster"]]
                    if not all(any(x in sade(m) for m in (c["baslik"], *metinler)) for x in kelimeler):
                        continue
                    if not all(x in sade(c["baslik"]) for x in kelimeler):
                        k["parca"] = next((" ".join(s.split())[:120] for m in metinler for s in m.splitlines() if any(x in sade(s) for x in kelimeler)), "")
                cikti.append(k)
            except (OSError, ValueError, KeyError, TypeError):
                continue  # bozuk dosya listeyi düşürmesin
        return sorted(cikti, key=lambda k: -k["zaman"])
