"""Kurulum sürerken Kağan açılırsa bozulmaz. Sahte dosyalar, ayrı AppId ve geçici klasörle dener; kurulu Kağan'a dokunmaz.
Gereken: Inno Setup 6. Kullanım: python paket/test_kurulum.py [denenecek.iss]"""
import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ISS = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("kurulum.iss")).read_text(encoding="utf-8-sig")
ISCC = next(y for y in (Path(os.environ["LOCALAPPDATA"]) / "Programs/Inno Setup 6/ISCC.exe", Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe")) if y.exists())
PROGRAM = Path(os.environ["SYSTEMROOT"]) / "System32" / "PING.EXE"  # kilitlenebilen herhangi bir program
MUTEX = "KaganKurulumTesti"


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as g:
        k = Path(g)
        kaynak, app = k / "cikti/uygulama/Aktenak Kagan", k / "kurulu"
        (kaynak / "_internal").mkdir(parents=True)
        for ad in ("Aktenak Kagan.exe", "kagan.exe"):
            shutil.copy(PROGRAM, kaynak / ad)
        for i in range(8):
            (kaynak / f"_internal/{i}.bin").write_bytes(os.urandom(8_000_000))
        (kaynak / "_internal/z_son.dll").write_bytes(b"son")
        for ad, yol in (("LISANS.txt", Path(__file__).with_name("LISANS.txt")), ("cikti/kagan.ico", Path(__file__).with_name("cikti") / "kagan.ico")):
            shutil.copy(yol, k / ad)
        s = re.sub(r"AppId=.*", "AppId=KaganKurulumTesti", ISS)
        s = re.sub(r"AppMutex=.*", f"AppMutex={MUTEX}", s).replace("Compression=lzma2/max", "Compression=none")
        s = re.sub(r"\[Icons\].*?(?=\[Code\])", "", s, flags=re.DOTALL)  # gerçek kısayolların üstüne yazmasın
        (k / "t.iss").write_text(s, encoding="utf-8-sig")
        subprocess.run([str(ISCC), "/Qp", "/DSurum=9.9.9", str(k / "t.iss")], check=True)
        komut = [str(next((k / "cikti").glob("*-kurulum.exe"))), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", "/TASKS=", f"/DIR={app}"]

        def dosyalar():
            return sorted(str(f.relative_to(app)) for f in app.rglob("*") if f.is_file() and not f.name.startswith("unins"))

        try:
            assert subprocess.run(komut, timeout=60).returncode == 0
            tam = dosyalar()
            assert len(tam) == 11, tam

            # Üstüne kurulum: program yerindeyse yanındaki dosyalar da tamdır.
            p, yarim, yoktu = subprocess.Popen(komut), 0, 0
            while p.poll() is None:
                once = any((app / a).exists() for a in ("Aktenak Kagan.exe", "kagan.exe"))
                son = (app / "_internal/z_son.dll").exists()
                yarim += once and not son and any((app / a).exists() for a in ("Aktenak Kagan.exe", "kagan.exe"))
                yoktu += not once
                time.sleep(0.001)
            assert p.returncode == 0 and dosyalar() == tam
            assert not yarim, f"kurulum sürerken yarım Kağan açılabiliyor ({yarim} kez görüldü)"
            assert yoktu, "ara durum hiç görülmedi, deneme bir şey ölçmedi"

            # Açılmakta olan program (henüz mutex yok, dosyası kilitli): kurulum başlamaz, hiçbir şey silinmez.
            acik = subprocess.Popen([str(app / "Aktenak Kagan.exe"), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL)
            try:
                assert subprocess.run(komut, timeout=60).returncode != 0
                assert dosyalar() == tam
            finally:
                acik.kill()
                acik.wait()

            # Açık program (mutex var).
            m = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX)
            assert subprocess.run(komut, timeout=60).returncode != 0
            assert dosyalar() == tam
            ctypes.windll.kernel32.CloseHandle(m)

            assert subprocess.run(komut, timeout=60).returncode == 0  # kapatınca kurulur
            assert dosyalar() == tam
        finally:
            if (app / "unins000.exe").exists():
                subprocess.run([str(app / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=60)
                time.sleep(2)  # kaldırıcı kendini kopyasından siler
    print("kurulum testi geçti")


if __name__ == "__main__":
    main()
