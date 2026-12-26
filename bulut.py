"""Bulut modelleri: kullanıcının kendi API anahtarı. Anahtar Windows'un kullanıcıya bağlı şifrelemesiyle (DPAPI) saklanır, sayfaya geri verilmez."""
import base64
import ctypes
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from akis import dis_ac

# Adresler 2026-12-26'da geçersiz anahtarla denendi: hepsi OpenAI biçiminde yanıt veriyor.
SERVISLER = [
    {"id": "openai", "ad": "OpenAI", "adres": "https://api.openai.com/v1", "anahtar_url": "https://platform.openai.com/api-keys"},
    {"id": "anthropic", "ad": "Anthropic (Claude)", "adres": "https://api.anthropic.com/v1", "anahtar_url": "https://platform.claude.com/settings/keys"},
    {"id": "google", "ad": "Google Gemini", "adres": "https://generativelanguage.googleapis.com/v1beta/openai", "anahtar_url": "https://aistudio.google.com/apikey"},
    {"id": "openrouter", "ad": "OpenRouter", "adres": "https://openrouter.ai/api/v1", "anahtar_url": "https://openrouter.ai/settings/keys"},
    {"id": "groq", "ad": "Groq", "adres": "https://api.groq.com/openai/v1", "anahtar_url": "https://console.groq.com/keys"},
    {"id": "mistral", "ad": "Mistral", "adres": "https://api.mistral.ai/v1", "anahtar_url": "https://console.mistral.ai/api-keys"},
    {"id": "deepseek", "ad": "DeepSeek", "adres": "https://api.deepseek.com/v1", "anahtar_url": "https://platform.deepseek.com/api_keys"},
]


class _Blok(ctypes.Structure):
    _fields_ = [("boy", ctypes.c_uint32), ("veri", ctypes.POINTER(ctypes.c_char))]


def _dpapi(ad: str, veri: bytes) -> bytes:
    giris, cikis = _Blok(len(veri), ctypes.cast(ctypes.create_string_buffer(veri, len(veri)), ctypes.POINTER(ctypes.c_char))), _Blok()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    if not getattr(crypt, ad)(ctypes.byref(giris), None, None, None, None, 1, ctypes.byref(cikis)):  # 1: pencere açma
        raise OSError("anahtar şifrelenemedi ya da çözülemedi")
    try:
        return ctypes.string_at(cikis.veri, cikis.boy)
    finally:
        k = ctypes.WinDLL("kernel32")
        k.LocalFree.argtypes = [ctypes.c_void_p]
        k.LocalFree(ctypes.cast(cikis.veri, ctypes.c_void_p))


def sifrele(anahtar: str) -> str:
    return base64.b64encode(_dpapi("CryptProtectData", anahtar.encode())).decode()


def coz(sifreli: str) -> str:
    return _dpapi("CryptUnprotectData", base64.b64decode(sifreli)).decode()


def adres_gecerli(adres) -> str:
    """Yalnız https: anahtar düz metin gitmesin."""
    adres = adres.strip().rstrip("/") if isinstance(adres, str) else ""
    p = urlsplit(adres)
    if p.scheme != "https" or not p.hostname or p.username or p.query or p.fragment or not adres.isprintable() or " " in adres:
        raise ValueError("Adres https:// ile başlamalı, ör. https://api.ornek.com/v1")
    return adres


def modeller(adres: str, anahtar: str) -> list:
    basliklar = {"Authorization": f"Bearer {anahtar}", "User-Agent": "AktenakKagan"}
    if urlsplit(adres).hostname == "api.anthropic.com":  # model listesi uyumluluk katmanında değil, asıl API'de
        basliklar = {"x-api-key": anahtar, "anthropic-version": "2023-06-01", "User-Agent": "AktenakKagan"}
    try:
        with dis_ac(urllib.request.Request(adres + "/models", headers=basliklar), timeout=20) as y:
            d = json.loads(y.read(8 << 20))
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            raise ValueError("Servis bu anahtarı kabul etmedi. Anahtarı denetleyip yeniden yapıştır.") from None
        raise ValueError(f"Servis yanıt vermedi (HTTP {e.code}). Adresi denetle.") from None
    except (OSError, ValueError):
        raise ValueError("Servise ulaşılamadı. İnternet bağlantını ve adresi denetle.") from None
    liste = d.get("data") if isinstance(d, dict) else None
    adlar = {m["id"].removeprefix("models/") for m in liste or [] if isinstance(m, dict) and isinstance(m.get("id"), str)
             and m["id"].isprintable() and 0 < len(m["id"]) <= 200}
    sohbet_degil = ("embed", "whisper", "tts", "dall-e", "moderation", "transcribe", "image", "audio", "realtime", "sora", "veo", "imagen")
    adlar = sorted(a for a in adlar if not any(x in a.casefold() for x in sohbet_degil))
    if not adlar:
        raise ValueError("Bu adreste sohbet modeli bulunamadı.")
    return adlar[:1000]
