"""Start Noutuspotify: een lokale server met een eigen venster (via Edge of Chrome)."""
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

from werkzeug.serving import make_server

from app.server import ADRES, POORT, Kern, maak_app

HIER = Path(__file__).resolve().parent


def browser():
    for basis in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
        for deel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            pad = Path(os.environ.get(basis, "")) / deel
            if os.environ.get(basis) and pad.exists():
                return str(pad)
    return shutil.which("msedge") or shutil.which("google-chrome") or shutil.which("chromium")


def open_venster():
    """Opent het venster en wacht tot het dicht is."""
    exe = browser()
    if not exe:
        webbrowser.open(ADRES)
        while True:
            time.sleep(3600)
    subprocess.run([exe, f"--app={ADRES}", f"--user-data-dir={HIER / 'data' / 'venster'}", "--window-size=1360,860",
                    "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
                    "--autoplay-policy=no-user-gesture-required"])


def draait_al():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", POORT)) == 0


if __name__ == "__main__":
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    if draait_al():
        open_venster()
    else:
        kern = Kern(HIER / "data")
        server = make_server("127.0.0.1", POORT, maak_app(kern), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=kern.bewaker, daemon=True).start()
        open_venster()
        kern.sluit_af()
