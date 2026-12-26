"""Akan model istemcisi: OpenAI uyumlu uçtan yanıtı parça parça okur, istenince yarıda keser. Dönen nesne akmayan yanıtla aynı biçimdedir."""
import json
import queue
import threading
import time
import urllib.error
import urllib.request

from harness import Durduruldu, ModelHatasi, yerel_ac


class _Yonlenme(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # anahtar başka sunucuya taşınmasın
        return None


def dis_ac(istek, timeout):
    return urllib.request.build_opener(_Yonlenme()).open(istek, timeout=timeout)


def _birlestir(m: dict, d: dict):
    """Akan delta'yı mesaja ekler; araç çağrıları parça parça ve index'le gelir."""
    for alan in ("content", "reasoning_content"):
        if isinstance(d.get(alan), str):
            m[alan] = (m.get(alan) or "") + d[alan]
    for c in d.get("tool_calls") or []:
        liste = m.setdefault("tool_calls", [])
        i = c.get("index")
        i = len(liste) if type(i) is not int else i
        if not 0 <= i <= len(liste) or i >= 32:
            raise ValueError("araç çağrısı sırası bozuk")
        if i == len(liste):
            liste.append({"id": c.get("id") or f"cagri_{i}", "type": "function", "function": {"name": "", "arguments": ""}})
        h = liste[i]
        f = c.get("function") or {}
        h["function"]["name"] += f.get("name") or ""
        h["function"]["arguments"] += f.get("arguments") or ""
        for ek, v in c.items():  # ör. Gemini 'extra_content': sonraki istekte geri verilmezse çağrı reddedilir
            if ek not in ("index", "id", "type", "function"):
                h[ek] = v


def istemci(ayar: dict, ornekleme=None):
    """ayar: base_url, ad, anahtar, dusunme, zaman_asimi, bulut. Dönen cagir(mesajlar, araclar, parca, iptal):
    parca(metin) her parçada o ana dek birikmiş metinle çağrılır; iptal: threading.Event."""
    def istek_at(mesajlar, araclar, kullanim):
        govde = {"model": ayar["ad"], "messages": mesajlar, "stream": True}
        if kullanim:
            govde["stream_options"] = {"include_usage": True}
        if ayar.get("dusunme") is False:
            govde["chat_template_kwargs"] = {"enable_thinking": False}
        if araclar:
            govde["tools"] = araclar
        govde.update(ornekleme or {})
        basliklar = {"Content-Type": "application/json", "User-Agent": "AktenakKagan"}
        if ayar.get("anahtar"):
            basliklar["Authorization"] = f"Bearer {ayar['anahtar']}"
        istek = urllib.request.Request(ayar["base_url"].rstrip("/") + "/chat/completions", data=json.dumps(govde).encode(), headers=basliklar)
        return (dis_ac if ayar.get("bulut") else yerel_ac(istek.full_url))(istek, timeout=ayar.get("zaman_asimi", 120))

    def oku(mesajlar, araclar, iptal, kuyruk):
        """Ayrı iş parçacığı: istem işlenirken okuma bloklanır; durdurma onu beklemesin."""
        try:
            try:
                y = istek_at(mesajlar, araclar, True)
            except urllib.error.HTTPError as e:
                metin = e.read(4000).decode("utf-8", "replace")
                if e.code not in (400, 422) or "stream_options" not in metin:
                    raise ModelHatasi(e.code, metin) from e
                y = istek_at(mesajlar, araclar, False)
            with y:
                if "event-stream" not in (y.headers.get("Content-Type") or ""):  # uç akışı bilmiyor
                    return kuyruk.put(("tam", json.load(y)))
                for satir in y:
                    if iptal.is_set():
                        return  # bağlantı kapanır, motor üretimi bırakır
                    if satir.startswith(b"data:"):
                        veri = satir[5:].strip()
                        if veri == b"[DONE]":
                            break
                        kuyruk.put(("parca", json.loads(veri)))
            kuyruk.put(("bitti", None))
        except urllib.error.HTTPError as e:
            kuyruk.put(("hata", ModelHatasi(e.code, e.read(4000).decode("utf-8", "replace"))))
        except OSError as e:
            kuyruk.put(("hata", e))
        except Exception as e:  # yarım JSON, kopan akış
            kuyruk.put(("hata", OSError(f"yanıt okunamadı ({type(e).__name__})")))

    def cagir(mesajlar, araclar, parca=lambda metin: None, iptal=None):
        iptal = iptal or threading.Event()
        kuyruk = queue.Queue()
        threading.Thread(target=oku, args=(mesajlar, araclar, iptal, kuyruk), daemon=True).start()
        mesaj, kullanim, zaman, bitis, ilk = {"role": "assistant", "content": ""}, {}, {}, None, None
        while True:
            if iptal.is_set():
                raise Durduruldu()
            try:
                tur, d = kuyruk.get(timeout=0.05)
            except queue.Empty:
                continue
            if tur == "hata":
                raise d
            if tur == "tam":
                return d
            if tur == "bitti":
                break
            if d.get("error"):  # akış başladıktan sonra gelen hata 200 içinde taşınır
                raise ModelHatasi(200, json.dumps(d["error"], ensure_ascii=False))
            kullanim, zaman = d.get("usage") or kullanim, d.get("timings") or zaman
            for s in (d.get("choices") or [])[:1]:
                ilk = ilk or time.monotonic()
                bitis = s.get("finish_reason") or bitis
                once = mesaj["content"]
                try:
                    _birlestir(mesaj, s.get("delta") or {})
                except (ValueError, TypeError, AttributeError) as e:
                    raise OSError("model bozuk bir araç çağrısı gönderdi") from e
                if mesaj["content"] != once:
                    parca(mesaj["content"])
        hiz = zaman.get("predicted_per_second")
        if not hiz and ilk and (n := kullanim.get("completion_tokens")) and time.monotonic() - ilk > 0.2:
            hiz = n / (time.monotonic() - ilk)
        return {"choices": [{"message": mesaj, "finish_reason": bitis}], "usage": kullanim, "hiz": hiz}

    return cagir
