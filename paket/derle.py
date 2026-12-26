"""Kurulum paketini üretir: paket/cikti/AktenakKagan-<sürüm>-kurulum.exe
Gereken: pip install -r requirements.txt pyinstaller==6.22.3 pillow, Inno Setup 6. Kullanım: python paket/derle.py"""
import hashlib
import importlib.metadata as im
import io
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

import yaml
from PIL import Image, ImageDraw

KOK = Path(__file__).resolve().parent.parent
CIKTI = KOK / "paket" / "cikti"
sys.path.insert(0, str(KOK))
from harness import sistem_promptu  # noqa: E402
from uygulama import SURUM  # noqa: E402

# Motor sürümü sabit: yükseltirken etiketi ve GitHub'ın verdiği sha256'yı birlikte değiştir.
MOTOR = "b13605"
MOTOR_SHA = "bd759724743a8cdcada1f6ba3fc907b1930265446ed9bf53bba328decd2670d4"
MOTOR_DOSYA = re.compile(r"(ggml(-base|-vulkan|-cpu-\w+)?|llama|llama-common|llama-server-impl|mtmd|libomp)\.dll|llama-server\.exe|LICENSE.*")
VC = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")  # motor bunlara bağlı; temiz Windows'ta olmayabilir

# İki program aynı klasörü paylaşır: pencere (Aktenak Kagan.exe) ve terminal komutu (kagan.exe).
SPEC = """
HARIC = ["web_gelistirici", "eval", "yildirim", "keyring", "tkinter", "PIL"]
p = Analysis([r"{kok}/uygulama.py"], pathex=[r"{kok}"], datas={veri!r}, excludes=HARIC)
t = Analysis([r"{kok}/kagan_terminal.py"], pathex=[r"{kok}"], excludes=HARIC + ["webview", "clr"])
ortak = dict(exclude_binaries=True, icon=r"{simge}", version=r"{surum}", upx=False)
pencere = EXE(PYZ(p.pure), p.scripts, [], name="Aktenak Kagan", console=False, **ortak)
komut = EXE(PYZ(t.pure), t.scripts, [("X utf8", None, "OPTION")], name="kagan", console=True, **ortak)
COLLECT(pencere, komut, p.binaries, p.datas, t.binaries, t.datas, upx=False, name="Aktenak Kagan")
"""


def indir(adres):
    with urllib.request.urlopen(adres, timeout=120) as y:
        return y.read()


def motor():
    hedef, zipyol = CIKTI / "motor", CIKTI / "motor.zip"
    if not zipyol.exists():
        zipyol.write_bytes(indir(f"https://github.com/ggml-org/llama.cpp/releases/download/{MOTOR}/llama-{MOTOR}-bin-win-vulkan-x64.zip"))
    veri = zipyol.read_bytes()
    if hashlib.sha256(veri).hexdigest() != MOTOR_SHA:
        raise SystemExit(f"motor paketi doğrulanamadı: {zipyol}")
    shutil.rmtree(hedef, ignore_errors=True)
    hedef.mkdir()
    with zipfile.ZipFile(io.BytesIO(veri)) as z:
        for ad in z.namelist():
            if MOTOR_DOSYA.fullmatch(ad):
                (hedef / ad).write_bytes(z.read(ad))
    for ad in VC:
        shutil.copy2(Path(os.environ["SYSTEMROOT"]) / "System32" / ad, hedef / ad)
    (hedef / "LICENSE-llama.cpp").write_bytes(indir(f"https://raw.githubusercontent.com/ggml-org/llama.cpp/{MOTOR}/LICENSE"))


def simge():
    """marka/logo-01.svg yalnız çokgenlerden oluşur: SVG kitaplığı yerine doğrudan çizilir."""
    svg = (KOK / "marka" / "logo-01.svg").read_text(encoding="utf-8")
    x0, y0, w, _ = map(float, re.search(r'viewBox="([^"]+)"', svg)[1].split())
    n = 1024
    g = Image.new("RGBA", (n, n))
    c = ImageDraw.Draw(g)
    for noktalar, renk in re.findall(r'<polygon points="([^"]+)" fill="([^"]+)"', svg):
        c.polygon([((float(a) - x0) * n / w, (float(b) - y0) * n / w) for a, b in (p.split(",") for p in noktalar.split())], fill=renk)
    g.save(CIKTI / "kagan.ico", sizes=[(b, b) for b in (16, 24, 32, 48, 64, 128, 256)])


def karakter():
    """Yalnız çalışırken gereken alanlar: tasarım notları, örnekler ve ölçüm bilgisi pakete girmez."""
    k = yaml.safe_load((KOK / "karakter.yaml").read_text(encoding="utf-8"))
    y = {a: k[a] for a in ("degiskenler", "roller", "modlar", "oz", "ses", "koken_cumlesi", "riskli_eylemler", "kesin_hayir")}
    y["kurallar"] = [{a: r[a] for a in ("id", "kural", "mod") if a in r} for r in k["kurallar"]]
    (CIKTI / "karakter.yaml").write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    okunan = yaml.safe_load((CIKTI / "karakter.yaml").read_text(encoding="utf-8"))
    for mod in k["modlar"]:
        if sistem_promptu(k, "sahip", "kendi", mod) != sistem_promptu(okunan, "sahip", "kendi", mod):
            raise SystemExit("kırpılan karakter.yaml sistem istemini değiştirdi")


def lisanslar():
    bolum = ["Aktenak Kağan şu açık kaynak bileşenleri içerir. Kendi lisansları geçerlidir.\n"]
    for ad in ("pywebview", "pythonnet", "clr_loader", "bottle", "proxy_tools", "typing_extensions", "PyYAML", "cffi", "pycparser", "pyinstaller"):
        d = im.distribution(ad)
        metinler = [f.locate().read_text(encoding="utf-8", errors="replace") for f in d.files or []
                    if re.search(r"(licen[sc]e|copying)[^/\\]*$", str(f), re.IGNORECASE) and ".dist-info" in str(f)]
        bolum.append(f"===== {ad} {d.version} =====\n" + ("\n".join(metinler) or d.metadata.get("License") or d.metadata.get("License-Expression") or d.metadata.get("Home-page") or ""))
    bolum.append("===== Python =====\n" + (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8", errors="replace"))
    for f in sorted((CIKTI / "motor").glob("LICENSE*")):
        bolum.append(f"===== {f.name} =====\n" + f.read_text(encoding="utf-8", errors="replace"))
    (CIKTI / "UCUNCU_TARAF_LISANSLARI.txt").write_text("\n\n".join(bolum), encoding="utf-8-sig")


def surum_bilgisi():
    s = tuple(map(int, SURUM.split("."))) + (0,)
    alan = {"CompanyName": "Aktenak", "FileDescription": "Aktenak Kağan", "FileVersion": SURUM, "ProductName": "Aktenak Kağan", "ProductVersion": SURUM}
    (CIKTI / "surum.txt").write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={s}, prodvers={s}), kids=[StringFileInfo([StringTable('041F04B0', ["
        + ", ".join(f"StringStruct({a!r}, {b!r})" for a, b in alan.items()) + "])]), VarFileInfo([VarStruct('Translation', [0x041F, 1200])])])", encoding="utf-8")


def main():
    CIKTI.mkdir(parents=True, exist_ok=True)
    for adim in (motor, simge, karakter, lisanslar, surum_bilgisi):
        adim()
        print("tamam:", adim.__name__, flush=True)
    veri = [(CIKTI / "motor", "motor"), (CIKTI / "karakter.yaml", "."), (KOK / "uygulama_politika.yaml", "."), (KOK / "terminal_politika.yaml", "."), (KOK / "arayuz", "arayuz"),
            (KOK / "paket" / "LISANS.txt", "."), (CIKTI / "UCUNCU_TARAF_LISANSLARI.txt", ".")]
    spec = CIKTI / "kagan.spec"
    spec.write_text(SPEC.format(kok=str(KOK), veri=[(str(k), h) for k, h in veri], simge=str(CIKTI / "kagan.ico"), surum=str(CIKTI / "surum.txt")), encoding="utf-8")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                    "--distpath", str(CIKTI / "uygulama"), "--workpath", str(CIKTI / "ara"), str(spec)], check=True)
    iscc = next((y for y in (Path(os.environ["LOCALAPPDATA"]) / "Programs/Inno Setup 6/ISCC.exe", Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe")) if y.exists()), None)
    if not iscc:
        raise SystemExit("Inno Setup 6 bulunamadı")
    subprocess.run([str(iscc), "/Qp", f"/DSurum={SURUM}", str(KOK / "paket" / "kurulum.iss")], check=True)
    exe = CIKTI / f"AktenakKagan-{SURUM}-kurulum.exe"
    print(exe, f"{exe.stat().st_size / 1e6:.0f} MB sha256:{hashlib.sha256(exe.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
