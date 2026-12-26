"""Minimal MCP istemcisi: stdio üzerinden satır başına JSON-RPC 2.0. Yalnız yerel alt süreç; ağ yok.

Kullanım: i = MCPIstemci([...komut]); i.baslat(); i.araclar(); i.cagir(ad, arg); i.close()
"""
import json
import os
import queue
import shutil
import subprocess
import threading
import time

PROTOKOL = "2025-06-18"
# Alt sürece yalnız bu değişkenler geçer; sırlar (API anahtarı, token) sızmasın. Gerisi politikadaki 'ortam' ile.
GUVENLI_ORTAM = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "APPDATA", "LOCALAPPDATA",
                 "USERPROFILE", "HOME", "TEMP", "TMP", "PROGRAMFILES", "PROGRAMDATA", "LANG", "LC_ALL")
# Güvenliği zayıflatan/trafiği yönlendiren değişkenler: ne üst ortamdan ne politikadaki 'ortam'dan geçer.
YASAK_ORTAM = frozenset({
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "DDG_ALLOW_PRIVATE_URLS", "DDG_SSL_VERIFY", "DDG_CA_CERTS",
    "DDG_DISABLE_DNS_REBINDING_PROTECTION", "IMAP_TLS_REJECT_UNAUTHORIZED", "CALDAV_INSECURE_TLS",
    "CALDAV_ALLOW_PLAINTEXT", "NODE_TLS_REJECT_UNAUTHORIZED", "NODE_OPTIONS"})


def ortam_yasakli(ad: str) -> bool:
    u = str(ad).upper()
    return u in YASAK_ORTAM or u.startswith("OTEL_")


class MCPHata(Exception):
    """Sunucu başlamadı, zaman aşımı, çöktü ya da hata döndü."""


class MCPIstemci:
    def __init__(self, komut, ortam=None, klasor=None, zaman_asimi=10.0):
        self.komut, self.ortam, self.klasor, self.zaman_asimi = list(komut), ortam, klasor, zaman_asimi
        self.surec = None
        self.satirlar = queue.Queue()
        self.kimlik = 0
        self._araclar = None

    def baslat(self) -> dict:
        yasak = [k for k in (self.ortam or {}) if ortam_yasakli(k)]
        if yasak:
            raise MCPHata(f"yasak ortam değişkeni: {', '.join(yasak)}")
        komut = [shutil.which(self.komut[0]) or self.komut[0], *self.komut[1:]]  # Windows'ta npx.cmd vb. için
        try:
            self.surec = subprocess.Popen(
                komut, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,  # shortcut: stderr atılıyor, hata ayıklarken dosyaya yönlendir
                text=True, encoding="utf-8", bufsize=1, cwd=self.klasor, env={**{k: v for k, v in os.environ.items() if k.upper() in GUVENLI_ORTAM and not ortam_yasakli(k)}, **(self.ortam or {})})
        except OSError as e:
            raise MCPHata(f"sunucu başlatılamadı: {e}") from e
        threading.Thread(target=self._oku, args=(self.surec,), daemon=True).start()
        sonuc = self._istek("initialize", {"protocolVersion": PROTOKOL, "capabilities": {},
                                           "clientInfo": {"name": "harness", "version": "0"}})
        self._yaz({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return sonuc

    def _oku(self, surec):
        for satir in surec.stdout:
            self.satirlar.put(satir)
        self.satirlar.put(None)  # EOF: sunucu kapandı

    def _yaz(self, mesaj):
        if self.surec is None or self.surec.poll() is not None:
            raise MCPHata("sunucu kapalı")
        try:
            self.surec.stdin.write(json.dumps(mesaj, ensure_ascii=False) + "\n")
            self.surec.stdin.flush()
        except OSError as e:
            raise MCPHata(f"sunucuya yazılamadı (çökmüş olabilir): {e}") from e

    def _istek(self, yontem, params=None):
        self.kimlik += 1
        kimlik = self.kimlik
        self._yaz({"jsonrpc": "2.0", "id": kimlik, "method": yontem, "params": params or {}})
        bitis = time.monotonic() + self.zaman_asimi
        while True:
            try:
                satir = self.satirlar.get(timeout=max(bitis - time.monotonic(), 0))
            except queue.Empty:
                self.close()  # asılı sunucu: durum belirsiz, öldür
                raise MCPHata(f"{yontem}: {self.zaman_asimi} sn içinde yanıt yok, sunucu kapatıldı") from None
            if satir is None:
                self.satirlar.put(None)  # sonraki çağrılar da çöküşü görsün
                try:
                    kod = self.surec.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    kod = "?"
                raise MCPHata(f"{yontem}: sunucu çöktü ya da çıktı (çıkış kodu {kod})")
            try:
                m = json.loads(satir)
            except ValueError:
                continue  # sunucunun stdout'a bastığı log satırı
            if not isinstance(m, dict):
                continue
            if "method" in m:  # sunucudan istek/bildirim: desteklemiyoruz
                if "id" in m:
                    self._yaz({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "desteklenmiyor"}})
                continue
            if m.get("id") != kimlik:
                continue
            if "error" in m:
                h = m["error"]
                raise MCPHata(f"{yontem}: {h.get('message', h) if isinstance(h, dict) else h}")
            sonuc = m.get("result") or {}
            if not isinstance(sonuc, dict):
                raise MCPHata(f"{yontem}: geçersiz yanıt, result sözlük değil")
            return sonuc

    def araclar(self) -> list:
        """Sunucunun tools/list çıktısı (ilk çağrıda alınır, sonra önbellekten)."""
        if self._araclar is None:
            liste, imlec = [], None
            while True:
                s = self._istek("tools/list", {"cursor": imlec} if imlec else {})
                t = s.get("tools", [])
                if not isinstance(t, list):
                    raise MCPHata("tools/list: geçersiz yanıt, tools liste değil")
                liste += t
                imlec = s.get("nextCursor")
                if imlec is not None and not isinstance(imlec, str):
                    raise MCPHata("tools/list: geçersiz nextCursor")
                if not imlec:
                    break
            self._araclar = liste
        return self._araclar

    def cagir(self, ad: str, arg: dict) -> str:
        s = self._istek("tools/call", {"name": ad, "arguments": arg})
        # shortcut: yalnız metin parçaları alınıyor, görsel/kaynak parçaları atlanır; gerekirse türe göre genişlet
        parcalar = s.get("content", [])
        if not isinstance(parcalar, list):
            raise MCPHata("tools/call: geçersiz yanıt, content liste değil")
        metin = "\n".join(str(p.get("text", "")) for p in parcalar if isinstance(p, dict) and p.get("type") == "text")
        if s.get("isError"):
            raise MCPHata(f"araç hatası: {metin}")
        return metin

    def close(self):
        s, self.surec = self.surec, None
        if s is None:
            return
        try:
            s.stdin.close()
        except OSError:
            pass
        if os.name == "nt":  # npx.cmd altındaki node ağacı da ölsün
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(s.pid)], capture_output=True)
        s.terminate()
        try:
            s.wait(timeout=2)
        except subprocess.TimeoutExpired:
            s.kill()
