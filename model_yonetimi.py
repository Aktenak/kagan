"""Model yönetimi: Hugging Face'ten indirme, yerel uçları bulma, llama-server'ı açıp kapatma. Yalnız standart kitaplık."""
import ctypes
import hashlib
import json
import msvcrt
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import bulut
from harness import yerel_ac
from mcp_istemci import GUVENLI_ORTAM
from policy import KOK

HF = "https://huggingface.co"
ISTEMCI_ADI = {"User-Agent": "AktenakKagan"}
YILDIRIM_DEPO = "Aktenak/Kagan-Yildirim-4B"
DISK_PAYI = 1024 ** 3  # indirme bitince diskte en az bu kadar yer kalsın
DOSYA_ADI = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.gguf")  # yol ayırıcı yok

# Lisans, boyut ve dosya adları 2026-12-22'de Hugging Face'ten doğrulandı; indirirken boyut ve sha256 yine oradan alınır.
ONERILEN = [
    {"id": "qwen3-4b", "ad": "Qwen3 4B", "yapan": "Alibaba", "depo": "Qwen/Qwen3-4B-GGUF", "dosya": "Qwen3-4B-Q4_K_M.gguf",
     "boyut": 2497280256, "lisans": "Apache 2.0", "lisans_url": "https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/main/LICENSE"},
    {"id": "gemma-4-e2b", "ad": "Gemma 4 E2B", "yapan": "Google", "depo": "ggml-org/gemma-4-E2B-it-GGUF", "dosya": "gemma-4-E2B-it-Q4_0.gguf",
     "boyut": 2841481184, "lisans": "Apache 2.0", "lisans_url": "https://ai.google.dev/gemma/docs/gemma_4_license"},
    {"id": "llama-3.2-3b", "ad": "Llama 3.2 3B", "yapan": "Meta", "depo": "bartowski/Llama-3.2-3B-Instruct-GGUF", "dosya": "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
     "boyut": 2019377696, "lisans": "Llama 3.2 Community License (kullanım koşulları var)", "lisans_url": "https://www.llama.com/llama3_2/license/"},
    {"id": "ministral-3-3b", "ad": "Ministral 3 3B", "yapan": "Mistral AI", "depo": "mistralai/Ministral-3-3B-Instruct-2512-GGUF",
     "dosya": "Ministral-3-3B-Instruct-2512-Q4_K_M.gguf", "boyut": 2147023008, "lisans": "Apache 2.0",
     "lisans_url": "https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512-GGUF"},
]


def yildirim_mi(ad: str) -> bool:
    return "yildirim" in ad.casefold().replace("ı", "i").replace("i̇", "i")


def gorunen_ad(dosya: str) -> str:
    """'Llama-3.2-3B-Instruct-Q4_K_M.gguf' -> 'Llama-3.2-3B-Instruct'; tek satır, en çok 80 karakter."""
    ad = re.sub(r"\.gguf$", "", " ".join(str(dosya).split()), flags=re.IGNORECASE)
    ad = re.sub(r"[-_.](?:I?Q\d\w*|B?F16|F32)$", "", ad, flags=re.IGNORECASE)
    return "".join(c for c in ad if c.isprintable())[:80] or "model"


def gguf_mi(yol) -> bool:
    try:
        with open(yol, "rb") as f:
            return f.read(4) == b"GGUF"
    except OSError:
        return False


def baglam_ayari(yol) -> list:
    """Ekran kartında açılacak modelin bağlam seçenekleri: üst sınırdan başlar, motor karta sığana dek BAGLAM'a kadar küçültür.
    Üst sınır, modelin eğitildiği bağlamı aşmaz; dosyadan okunamazsa sabit BAGLAM."""
    try:
        with open(yol, "rb") as f:
            m = re.search(rb"([a-z0-9_-]+)\.context_length\x04\0\0\0(....)", f.read(1 << 16), re.DOTALL)
    except OSError:
        m = None
    if not m:
        return ["--ctx-size", str(BAGLAM)]
    ust = int.from_bytes(m[2], "little")
    return ["--ctx-size", "0", "--fit-ctx", str(BAGLAM), *(["--override-kv", f"{m[1].decode()}.context_length=int:{EN_COK_BAGLAM}"] if ust > EN_COK_BAGLAM else [])]


def yildirim_tabani(ad: str, yol=None):
    """Köken cümlesindeki taban: dosyanın kendi mimari bilgisinden, dosya yoksa sürümden. Bilinmiyorsa None."""
    if yol:
        try:
            with open(yol, "rb") as f:
                m = re.search(rb"general\.architecture\x08\0\0\0(.)\0{7}([a-z0-9_.-]+)", f.read(1 << 16), re.DOTALL)
        except OSError:
            m = None
        mimari = m[2][:m[1][0]].decode() if m else ""
        if mimari.startswith(("gemma4", "qwen35")):
            return "Gemma 4 E4B" if mimari.startswith("gemma4") else "Qwen3.5-4B"
    s = surum_anahtari(ad + ".")
    return None if s is None else "Gemma 4 E4B" if s[0] >= (0, 9) else "Qwen3.5-4B"


# --- Hugging Face ---
def surum_anahtari(dosya: str):
    """'...-v0.8b-Q4_K_M.gguf' -> ((0, 8), 'b'); sürüm yoksa None. v1.0 > v0.10 > v0.9 > v0.8b > v0.8."""
    m = re.search(r"-v(\d+(?:\.\d+)*)([a-z]?)(?=[-.])", dosya, re.IGNORECASE)
    return (tuple(int(x) for x in m[1].split(".")), m[2].lower()) if m else None


def hf_dosyalar(depo: str) -> dict:
    """{lisans, commit, dosyalar: {ad: {boyut, sha256}}}; sha256'sı bilinmeyen dosya listeye girmez."""
    istek = urllib.request.Request(f"{HF}/api/models/{depo}?blobs=true", headers=ISTEMCI_ADI)
    with urllib.request.urlopen(istek, timeout=20) as y:
        d = json.load(y)
    if not re.fullmatch(r"[0-9a-f]{40}", d["sha"]):
        raise ValueError("depo sürümü okunamadı")
    dosyalar = {}
    for s in d.get("siblings", []):
        sha = (s.get("lfs") or {}).get("sha256") or ""
        if DOSYA_ADI.fullmatch(s["rfilename"]) and re.fullmatch(r"[0-9a-f]{64}", sha) and isinstance(s.get("size"), int):
            dosyalar[s["rfilename"]] = {"boyut": s["size"], "sha256": sha}
    return {"lisans": str((d.get("cardData") or {}).get("license") or "belirtilmemiş"), "commit": d["sha"], "dosyalar": dosyalar}


def indirme_bilgisi(depo: str, dosya: str | None = None) -> dict:
    """dosya=None: depodaki en yüksek sürüm (aynı sürümde Q4_K_M öncelikli)."""
    d = hf_dosyalar(depo)
    if dosya is None:
        adaylar = [a for a in d["dosyalar"] if surum_anahtari(a)]
        if not adaylar:
            raise ValueError("depoda sürümlü model dosyası yok")
        dosya = max(adaylar, key=lambda a: (surum_anahtari(a), "Q4_K_M" in a))
    if dosya not in d["dosyalar"]:
        raise ValueError("dosya depoda bulunamadı")
    return {"depo": depo, "dosya": dosya, "commit": d["commit"], "lisans": d["lisans"], **d["dosyalar"][dosya]}


class Indirici:
    """Aynı anda tek indirme. Yarım dosya '<ad>.<sha>.part' olarak kalır ve sonraki denemede kaldığı yerden sürer."""

    def __init__(self, klasor):
        self.klasor = Path(klasor)
        self.durum = {"durum": "bos"}
        self._iptal = threading.Event()
        self._kilit = threading.Lock()

    def _part(self, b):
        return self.klasor / f"{b['dosya']}.{b['sha256'][:12]}.part"

    def baslat(self, b: dict, bitince=lambda yol: None):
        if not DOSYA_ADI.fullmatch(b["dosya"]):
            raise ValueError("geçersiz dosya adı")
        with self._kilit:
            if self.durum["durum"] in ("iniyor", "dogrulaniyor"):
                raise ValueError("Bir indirme zaten sürüyor.")
            self.klasor.mkdir(parents=True, exist_ok=True)
            part = self._part(b)
            kalan = b["boyut"] - (part.stat().st_size if part.exists() else 0)
            bos = shutil.disk_usage(self.klasor).free
            if bos < kalan + DISK_PAYI:
                raise ValueError(f"Diskte yer yetmiyor: {(kalan + DISK_PAYI) / 1e9:.1f} GB gerekli, {bos / 1e9:.1f} GB boş.")
            self._iptal.clear()
            self.durum = {"durum": "iniyor", "dosya": b["dosya"], "inen": b["boyut"] - kalan, "toplam": b["boyut"]}
        threading.Thread(target=self._calis, args=(b, bitince), daemon=True).start()

    def iptal(self):
        self._iptal.set()

    def _calis(self, b, bitince):
        try:
            part, hedef = self._part(b), self.klasor / b["dosya"]
            self._indir(b, part)
            self.durum = {**self.durum, "durum": "dogrulaniyor"}
            ozet = hashlib.sha256()
            with part.open("rb") as f:
                while parca := f.read(8 << 20):
                    if self._iptal.is_set():
                        raise InterruptedError
                    ozet.update(parca)
            if ozet.hexdigest() != b["sha256"]:
                part.unlink()  # bozuk parça üstünden sürmek yine bozuk olurdu
                raise ValueError("Dosya doğrulanamadı (sha256 tutmadı) ve silindi. Yeniden indir.")
            os.replace(part, hedef)
            self.durum = {**self.durum, "durum": "bitti"}
            bitince(hedef)
        except InterruptedError:
            self.durum = {**self.durum, "durum": "iptal"}
        except PermissionError:
            self.durum = {**self.durum, "durum": "hata", "hata": "Dosya yazılamadı; aynı model şu an kullanılıyor olabilir."}
        except Exception as e:  # iş parçacığı sessiz ölmesin
            self.durum = {**self.durum, "durum": "hata", "hata": str(e) or type(e).__name__}

    def _indir(self, b, part):
        adres = f"{HF}/{b['depo']}/resolve/{b['commit']}/{quote(b['dosya'])}"
        hata_sayisi = 0
        while True:
            inen = part.stat().st_size if part.exists() else 0
            if inen > b["boyut"]:
                part.unlink()
                inen = 0
            self.durum = {**self.durum, "inen": inen}
            if inen == b["boyut"]:
                return
            try:
                istek = urllib.request.Request(adres, headers={**ISTEMCI_ADI, "Range": f"bytes={inen}-"})
                with urllib.request.urlopen(istek, timeout=30) as y:
                    if y.status != 206:  # sunucu aralığı yok saydı: baştan
                        inen = 0
                    with part.open("ab" if inen else "wb") as f:
                        while inen <= b["boyut"] and (parca := y.read(1 << 20)):
                            if self._iptal.is_set():
                                raise InterruptedError
                            f.write(parca)
                            inen += len(parca)
                            hata_sayisi = 0
                            self.durum = {**self.durum, "inen": inen}
                if inen < b["boyut"]:
                    raise ConnectionError("bağlantı erken kapandı")
            except InterruptedError:
                raise
            except OSError as e:  # ağ koptu: kaldığı yerden yeniden dene
                if isinstance(e, urllib.error.HTTPError) and e.code < 500 or getattr(e, "errno", None) == 28:  # 28: disk dolu
                    raise
                hata_sayisi += 1
                if hata_sayisi > 5:
                    raise ConnectionError("Bağlantı koptu. Yeniden başlatınca kaldığı yerden sürer.") from e
                if self._iptal.wait(2 * hata_sayisi):
                    raise InterruptedError from None


# --- bu bilgisayarda çalışan OpenAI uyumlu uçlar ---
UCLAR = {11434: "Ollama", 1234: "LM Studio", 1337: "Jan", 8080: "llama.cpp", 8000: "vLLM"}


def _yerel_json(port: int, yol: str, govde=None, sure=2.0):
    adres = f"http://127.0.0.1:{port}{yol}"
    istek = urllib.request.Request(adres, data=None if govde is None else json.dumps(govde).encode(), headers={"Content-Type": "application/json"})
    with yerel_ac(adres)(istek, timeout=sure) as y:
        return json.loads(y.read(2 << 20))


def _uc(port: int):
    try:
        d = _yerel_json(port, "/v1/models")
        adlar = [m["id"] for m in d["data"] if isinstance(m.get("id"), str) and m["id"].isprintable() and 0 < len(m["id"]) <= 200
                 and "embed" not in m["id"].casefold()][:100]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return {"port": port, "ad": UCLAR.get(port, "OpenAI uyumlu sunucu"), "modeller": adlar} if adlar else None


def uclari_tara(ek_port: int | None = None) -> list:
    """Yalnız 127.0.0.1; bilinen kapılar ve kullanıcının yazdığı kapı."""
    kapilar = [*UCLAR, *([ek_port] if ek_port and ek_port not in UCLAR else [])]
    with ThreadPoolExecutor(len(kapilar)) as h:
        return [u for u in h.map(_uc, kapilar) if u]


def uc_arac_destegi(port: int, ad: str):
    """True/False; uç söylemiyorsa None (ilk araçlı istek reddedilirse araçsız sürer)."""
    try:
        if port == 11434:
            return "tools" in _yerel_json(port, "/api/show", {"model": ad})["capabilities"]
        if port == 1234:
            return "tool_use" in next(m for m in _yerel_json(port, "/api/v0/models")["data"] if m["id"] == ad)["capabilities"]
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        pass
    return None


# --- llama-server ---
def _is_nesnesi():
    """Uygulama çökse bile llama-server kapansın: kapanınca içindekileri öldüren Windows iş nesnesi."""
    class Temel(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", ctypes.c_uint32), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("e", ctypes.c_uint32), ("f", ctypes.c_size_t), ("g", ctypes.c_uint32), ("h", ctypes.c_uint32)]

    class Genis(ctypes.Structure):
        _fields_ = [("temel", Temel), ("io", ctypes.c_uint64 * 6), ("bellek", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = ctypes.c_void_p
    k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    is_ = k.CreateJobObjectW(None, None)
    b = Genis()
    b.temel.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not is_ or not k.SetInformationJobObject(is_, 9, ctypes.byref(b), ctypes.sizeof(b)):
        raise ctypes.WinError(ctypes.get_last_error())
    return k, is_


BAGLAM, EN_COK_BAGLAM = 16384, 65536  # token. Karta sığdığı kadar büyüğü açılır; işlemcide ve sığmayan modelde küçüğü.
# 64K, Yıldırım'da 16K'dan 1,4 GB fazla ekran kartı belleği istiyor, hızı aynı; 128K 8 GB karta sığmayıp 5 kat yavaşladı (2026-12-26, RTX 5050).


def ram_toplam() -> int:
    class Durum(ctypes.Structure):
        _fields_ = [("boy", ctypes.c_uint32), ("yuk", ctypes.c_uint32), *((a, ctypes.c_uint64) for a in ("toplam", "bos", "c", "d", "e", "f", "g"))]
    d = Durum(ctypes.sizeof(Durum))
    return d.toplam if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(d)) else 0


def sigar_mi(boyut: int, vram: int, ram: int) -> str:
    """kart: tamamı ekran kartı belleğine sığar | yavas: işlemciyle ya da bölünerek çalışır | buyuk: bu bilgisayara büyük.
    Bağlam en küçük (16K) sayılır, yer varsa motor büyütür. Pay: 2,74 GB'lık Yıldırım 16K bağlamla ekran kartında 3,3 GB tuttu (2026-12-26, RTX 5050)."""
    gereken = boyut * 1.05 + 6e8
    if gereken <= vram * 0.9:
        return "kart"
    return "yavas" if gereken <= ram - 4e9 else "buyuk"


GIZLI = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_K32 = ctypes.WinDLL("kernel32")
_K32.OpenProcess.restype = ctypes.c_void_p
_K32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_K32.CloseHandle.argtypes = [ctypes.c_void_p]


def _nvidia_bos(bos: int) -> int:
    """Vulkan'ın boş dediği yer başka programların tuttuğunu saymıyor; NVIDIA'nın kendi aracı sayıyor.
    shortcut: AMD ve Intel'de Vulkan'ın değeri kalır, dolu kart yakalanmayabilir; o kartlarda denenince GPU sayaçlarına geç."""
    try:
        c = subprocess.run([str(Path(os.environ["SYSTEMROOT"]) / "System32" / "nvidia-smi.exe"), "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10, creationflags=GIZLI).stdout
        return max(int(s) << 20 for s in c.split())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return bos


class Motor:
    """Tek llama-server: rastgele kapı, rastgele anahtar, yalnız 127.0.0.1.
    kayit verilirse açılan motor o dosyaya yazılır ve aynı modeli isteyen öbür Kağan (uygulama ya da terminal) ikincisini açmaz, ona bağlanır.
    Motor onu açanındır: açan kapanırsa bağlanan sonraki mesajında kendi motorunu açar."""

    def __init__(self, exe, log_yolu, kayit=None):
        self.exe, self.log_yolu, self.kayit = Path(exe), Path(log_yolu), kayit and Path(kayit)
        self.baglam = BAGLAM  # açık motorun gerçek bağlamı
        self._ortak = None  # bağlanılan motorun süreç tutamacı
        self.yer_sart = False  # ekran kartı doluysa taşırarak açmak yerine hata ver
        self.surec = self.port = self.anahtar = None
        self._is = None
        self.bitti = False  # uygulama kapanıyor: yükleme sürse de yeni süreç açma
        self._vram = None  # ilk (motorun kullandığı) ekran kartının belleği, bayt; kart yoksa 0

    def vram(self) -> int:
        """Bir kez sorulur: kart uygulama açıkken değişmez, uyanış her seferinde sorguyu beklemesin."""
        if self._vram is None:
            self._vram = self._vram_sor()[0]
        return self._vram

    def gpu_var(self) -> bool:
        return self.vram() > 0

    def _vram_sor(self) -> tuple:
        """(toplam, şu an boş) bayt."""
        try:
            c = subprocess.run([str(self.exe), "--list-devices"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=30, creationflags=GIZLI).stdout
        except (OSError, subprocess.TimeoutExpired):
            return 0, 0
        return next(((int(t) << 20, int(b or t) << 20) for t, b in
                     re.findall(r"^\s+\w+\d+: .+\((\d+) MiB(?:, (\d+) MiB free)?", c.partition("Available devices:")[2], re.MULTILINE)), (0, 0))

    # --- motoru paylaşma ---
    @contextmanager
    def _sira(self):
        """İki Kağan aynı anda model açmasın; ikincisi bekler ve açılana bağlanır. Süreç ölürse kilidi Windows bırakır."""
        if not self.kayit:
            yield
            return
        with self.kayit.with_suffix(".kilit").open("wb") as f:
            while True:
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if self.bitti:
                        raise RuntimeError("Kapanıyor.") from None
                    time.sleep(0.2)
            yield

    def _acik_kayit(self):
        """(kayıt, süreç tutamacı): kayıtlı motorun süreci yaşıyorsa; yoksa (None, None)."""
        try:
            k = json.loads(self.kayit.read_text(encoding="utf-8"))
            pid, _ = int(k["pid"]), int(k["port"])
        except (AttributeError, OSError, ValueError, KeyError, TypeError):  # AttributeError: kayit yok
            return None, None
        tutamac = _K32.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
        if tutamac and _K32.WaitForSingleObject(tutamac, 0) == 0x102:  # WAIT_TIMEOUT: hâlâ çalışıyor
            return k, tutamac
        if tutamac:
            _K32.CloseHandle(tutamac)
        return None, None

    def _baglan(self, gguf):
        """Aynı model başka bir Kağan'da açıksa ona bağlanır: GPU'da mı (bool). Açık değilse None; başka model açıksa adını döner."""
        k, tutamac = self._acik_kayit()
        if k is None:
            return None
        try:
            if os.path.normcase(k["model"]) != os.path.normcase(str(gguf)):
                return gorunen_ad(Path(k["model"]).name)
            self.port, self.anahtar = int(k["port"]), bulut.coz(k["anahtar"])
            if not self._baglam_oku():  # anahtarı tanımıyor: kapı başkasına geçmiş
                return None
            self._ortak, tutamac = tutamac, None
            return bool(k.get("gpu"))
        except (OSError, ValueError, KeyError, TypeError):
            return None
        finally:
            if tutamac:
                _K32.CloseHandle(tutamac)

    def _kaydet(self, gguf, gpu):
        if self.kayit and self.surec:
            gecici = self.kayit.with_suffix(".tmp")
            gecici.write_text(json.dumps({"pid": self.surec.pid, "port": self.port, "anahtar": bulut.sifrele(self.anahtar), "model": str(gguf), "gpu": gpu}), encoding="utf-8")
            os.replace(gecici, self.kayit)

    def dokun(self):
        """Motor kullanılıyor: sahibi onu boşta sanıp kapatmasın."""
        try:
            os.utime(self.kayit)
        except (OSError, TypeError):
            pass

    def bosta(self) -> float:
        """Motoru en son herhangi bir Kağan kullanalı kaç saniye oldu."""
        try:
            return time.time() - self.kayit.stat().st_mtime
        except (OSError, AttributeError):
            return float("inf")

    def baslat(self, gguf) -> bool:
        """Modeli açar; GPU ile açıldıysa True, işlemciye düştüyse False döner. İkisi de olmazsa RuntimeError."""
        if not self.exe.is_file():
            raise RuntimeError("Model motoru (llama-server) bulunamadı. Uygulamayı yeniden kur.")
        self.kapat()
        with self._sira():
            baska = self._baglan(gguf)
            if isinstance(baska, bool):
                return baska
            if (baska or self.yer_sart) and self.gpu_var():
                self._yer_denetle(Path(gguf).stat().st_size, baska)
            gpu = self.gpu_var() and self._ac(gguf, ["--load-mode", "dio", *baglam_ayari(gguf)])  # dosya RAM'de ikinci kez durmasın: ~3 GB yerine ~1 GB
            if gpu or self._ac(gguf, ["--device", "none", "--gpu-layers", "0", "--ctx-size", str(BAGLAM)]):
                self._kaydet(gguf, gpu)
                return gpu
        raise RuntimeError(f"Model açılamadı. Bellek yetmiyor ya da dosya desteklenmiyor olabilir. Ayrıntı: {self.log_yolu}")

    def _yer_denetle(self, boyut, baska):
        """Karta tek başına sığan model, kart dolu olduğu için sığmıyorsa açma: taşan model her şeyi yavaşlatır.
        shortcut: 'yine de aç' yok; yavaş da olsa isteyen çıkarsa ekle."""
        toplam, bos = self._vram_sor()
        bos = _nvidia_bos(bos)
        if sigar_mi(boyut, toplam, 0) != "kart" or bos >= boyut:
            return
        gb = lambda b: f"{b / 1e9:.1f}".replace(".", ",")
        kim = (f"{baska} başka bir Kağan penceresinde açık. Orada kapat ya da burada da onu seç." if baska else
               "Başka bir program kartı kullanıyor; açık bir Kağan uygulaması da olabilir. Onu kapatıp yeniden dene.")
        raise RuntimeError(f"Ekran kartında yer yok: bu model {gb(boyut)} GB, boş yer {gb(bos)} GB. {kim}")

    def _ac(self, gguf, ek, sure=300) -> bool:
        self.kapat()
        if self.bitti:
            return False
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.anahtar = secrets.token_hex(24)
        ortam = {k: v for k, v in os.environ.items() if k.upper() in GUVENLI_ORTAM}
        self.log_yolu.parent.mkdir(parents=True, exist_ok=True)
        with self.log_yolu.open("wb") as log:
            self.surec = subprocess.Popen(
                [str(self.exe), "--model", str(gguf), "--host", "127.0.0.1", "--port", str(self.port),
                 "--predict", "4096", "--parallel", "1", "--cache-ram", "0", "--jinja", "--no-webui", "--offline", *ek],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, creationflags=GIZLI,
                env={**ortam, "LLAMA_API_KEY": self.anahtar})  # anahtar komut satırında görünmesin
        if os.name == "nt":
            self._is = self._is or _is_nesnesi()
            self._is[0].AssignProcessToJobObject(self._is[1], int(self.surec._handle))
        bitis = time.monotonic() + sure
        while time.monotonic() < bitis and self.calisiyor():
            try:
                if _yerel_json(self.port, "/health").get("status") == "ok":
                    self._baglam_oku()
                    return True
            except (OSError, ValueError, AttributeError):
                pass
            time.sleep(0.1)
        self.kapat()
        return False

    def _props(self):
        adres = f"http://127.0.0.1:{self.port}/props"
        try:
            with yerel_ac(adres)(urllib.request.Request(adres, headers={"Authorization": f"Bearer {self.anahtar}"}), timeout=10) as y:
                return json.load(y)
        except (OSError, ValueError):
            return None

    def _baglam_oku(self) -> bool:
        p = self._props()
        n = ((p or {}).get("default_generation_settings") or {}).get("n_ctx")
        self.baglam = n if type(n) is int and n > 0 else BAGLAM
        return p is not None

    def arac_destegi(self) -> bool:
        return bool(((self._props() or {}).get("chat_template_caps") or {}).get("supports_tool_calls"))

    def calisiyor(self) -> bool:
        if self._ortak:
            return _K32.WaitForSingleObject(self._ortak, 0) == 0x102
        s = self.surec
        return s is not None and s.poll() is None

    def kapat(self):
        """Kendi motorunu kapatır; başkasınınkinden yalnız ayrılır."""
        t, self._ortak = self._ortak, None
        if t:
            _K32.CloseHandle(t)
        s, self.surec = self.surec, None
        if s is None:
            return
        s.terminate()
        try:
            s.wait(timeout=5)
        except subprocess.TimeoutExpired:
            s.kill()


def motor_yolu(ayar: dict) -> Path:
    """Ayarlar dosyasında 'llama_server' varsa o (ör. kendi CUDA derlemesi), yoksa uygulamayla gelen."""
    if ayar.get("llama_server"):
        return Path(ayar["llama_server"])
    return next((y for y in (KOK / "motor" / "llama-server.exe", KOK / "paket" / "cikti" / "motor" / "llama-server.exe") if y.is_file()),
                KOK / "motor" / "llama-server.exe")
