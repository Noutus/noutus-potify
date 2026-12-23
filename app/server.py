"""De lokale webserver waar het scherm van de app mee praat. Alleen bereikbaar vanaf deze computer."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_file, send_from_directory

from . import playlists, sync
from .db import Database, Fout
from .sheet import Sheet, sheet_id_uit
from .spotify import Spotify

POORT = 8765
ADRES = f"http://127.0.0.1:{POORT}"
WEB = Path(__file__).resolve().parent.parent / "web"


class Kern:
    def __init__(self, data):
        self.data = Path(data)
        self.data.mkdir(parents=True, exist_ok=True)
        self.config_pad = self.data / "config.json"
        self.config = json.loads(self.config_pad.read_text("utf-8")) if self.config_pad.exists() else {}
        self.db = Database(self.data / "noutuspotify.db")
        self.spotify = Spotify(self.data / "spotify_token.json", self.config.get("spotify_client_id", ""), f"{ADRES}/callback")
        self.sheet = Sheet(self.config.get("sheet_id", ""), self.data / "google-sleutel.json")
        self.job = {"bezig": False, "tekst": "", "fout": "", "nr": 0}
        self.slot = threading.Lock()

    def google_email(self):
        try:
            return json.loads(self.sheet.sleutel_pad.read_text("utf-8"))["client_email"]
        except Exception:
            return ""

    def bewaar_config(self, nieuw):
        if nieuw.get("google_sleutel"):
            try:
                sleutel = json.loads(nieuw["google_sleutel"])
                assert sleutel["type"] == "service_account" and sleutel["client_email"] and sleutel["private_key"]
            except Exception:
                raise Fout("Dit is geen geldig sleutelbestand. Kies het .json-bestand van je Google-serviceaccount.") from None
            self.sheet.sleutel_pad.write_text(json.dumps(sleutel), "utf-8")
        client_id = str(nieuw.get("spotify_client_id", "")).strip()
        if client_id != self.spotify.client_id:
            self.spotify.uitloggen()
        self.config |= {"spotify_client_id": client_id, "sheet_id": sheet_id_uit(nieuw.get("sheet", ""))}
        self.config_pad.write_text(json.dumps(self.config, indent=2), "utf-8")
        self.spotify.client_id = client_id
        self.sheet = Sheet(self.config["sheet_id"], self.sheet.sleutel_pad)

    # --- taken op de achtergrond ---
    def start(self, werk, wacht=False):
        if not self.slot.acquire(blocking=wacht):
            raise Fout("Er loopt al een taak. Wacht tot die klaar is.")
        self.job |= {"bezig": True, "fout": "", "tekst": "Bezig"}

        def draai():
            try:
                self.job["tekst"] = werk() or ""
            except Fout as e:
                self.job |= {"fout": str(e), "tekst": ""}
            except Exception as e:
                import traceback
                (self.data / "fouten.log").open("a", encoding="utf-8").write(time.ctime() + "\n" + traceback.format_exc() + "\n")
                self.job |= {"fout": f"Onverwachte fout ({type(e).__name__}). Details staan in data/fouten.log.", "tekst": ""}
            finally:
                self.job |= {"bezig": False, "nr": self.job["nr"] + 1}
                self.slot.release()
        t = threading.Thread(target=draai, daemon=True)
        t.start()
        return t

    def meld(self, tekst):
        self.job["tekst"] = tekst

    def sync_sheet(self):
        self.meld("Google Sheet bijwerken")
        plan, versies, telling = sync.verwerk_sheet(self.db, self.sheet.lees())
        self.sheet.schrijf(plan)
        sync.bevestig(self.db, versies)
        return telling

    def sync_alles(self):
        delen, fouten = [], []
        if self.spotify.verbonden:
            try:
                liked = self.spotify.liked_songs(lambda n, t: self.meld(f"Liked Songs ophalen: {n} van {t}"))
                r = sync.verwerk_spotify(self.db, liked)
                delen.append(f"Spotify: {r['nieuw']} nieuw, {r['weg']} niet meer in Liked Songs")
            except Fout as e:
                fouten.append(str(e))
        if self.sheet.verbonden:
            try:
                r = self.sync_sheet()
                delen.append(f"Sheet: {r['nieuw']} nieuw" + (f", {r['dubbel']} dubbel" if r["dubbel"] else ""))
            except Fout as e:
                fouten.append(str(e))
        if fouten:
            raise Fout(" ".join(fouten + delen))
        return ". ".join(delen) or "Koppel Spotify en Google Sheets bij Instellingen."

    def maak_playlists(self):
        if not self.spotify.verbonden:
            raise Fout("Spotify is nog niet gekoppeld. Doe dit bij Instellingen.")
        t = playlists.werk_bij(self.db, self.spotify, lambda n, tot, naam: self.meld(f"Playlist {n} van {tot}: {naam}"))
        return (f"Playlists: {t['gemaakt']} gemaakt, {t['bijgewerkt']} bijgewerkt, "
                f"{t['verwijderd']} verwijderd, {t['ongewijzigd']} al goed")

    def openstaand(self):
        return bool(self.db.rij("SELECT 1 FROM songs WHERE rev<>synced_rev LIMIT 1"))

    def bewaker(self):
        """Schrijft wijzigingen naar de sheet zodra je 15 seconden niets hebt aangepast."""
        volgende = 0
        while True:
            time.sleep(3)
            nu = time.time()
            if nu > volgende and nu - self.db.laatste_wijziging > 15 and self.sheet.verbonden and self.openstaand():
                volgende = nu + 60
                try:
                    self.start(lambda: self.sync_sheet() and "Wijzigingen opgeslagen in de sheet")
                except Fout:
                    pass

    def sluit_af(self):
        if self.sheet.verbonden and self.openstaand():
            self.start(self.sync_sheet, wacht=True).join(90)

    def toestand(self):
        with self.db.lock:
            tags = {}
            for r in self.db.rijen("SELECT * FROM song_tags"):
                tags.setdefault(r["song_id"], []).append(r["tag_id"])
            songs = self.db.rijen("SELECT * FROM songs WHERE deleted<2 ORDER BY artist COLLATE NOCASE, title COLLATE NOCASE")
            for s in songs:
                s["tags"], s["status"] = tags.get(s["id"], []), sync.status(s)
                for k in ("rev", "synced_rev", "created", "manual"):
                    del s[k]
            return {
                "songs": songs,
                "categories": self.db.rijen("SELECT * FROM categories ORDER BY id"),
                "tags": self.db.rijen("SELECT * FROM tags ORDER BY name COLLATE NOCASE"),
                "matches": self.db.rijen("""SELECT m.* FROM matches m JOIN songs a ON a.id=sheet_song JOIN songs b ON b.id=spotify_song
                                            WHERE status='open' AND a.deleted=0 AND b.deleted=0 AND a.spotify_id IS NULL"""),
                "instellingen": {
                    "spotify_client_id": self.config.get("spotify_client_id", ""), "spotify": self.spotify.verbonden,
                    "sheet": f"https://docs.google.com/spreadsheets/d/{self.config['sheet_id']}/edit" if self.config.get("sheet_id") else "",
                    "google_email": self.google_email(), "google": self.sheet.verbonden, "redirect": f"{ADRES}/callback"},
                "job": self.job}


def maak_app(kern):
    app = Flask(__name__, static_folder=None)
    db = kern.db

    @app.before_request
    def alleen_deze_app():
        # Andere websites in je browser mogen niets aanpassen.
        if request.host not in (f"127.0.0.1:{POORT}", f"localhost:{POORT}"):
            return "Geen toegang", 403
        if request.method != "GET" and request.headers.get("X-Noutuspotify") != "1":
            return "Geen toegang", 403

    @app.errorhandler(Fout)
    def fout(e):
        return jsonify(fout=str(e)), 400

    ok = lambda **kw: jsonify(ok=True, **kw)

    @app.get("/")
    def index():
        return send_from_directory(WEB, "index.html")

    @app.get("/web/<path:naam>")
    def web(naam):
        return send_from_directory(WEB, naam, max_age=0)

    @app.get("/api/toestand")
    def toestand():
        return jsonify(kern.toestand())

    @app.get("/api/taak")
    def taak():
        return jsonify(kern.job)

    @app.post("/api/sync")
    def start_sync():
        kern.start(kern.sync_alles)
        return ok()

    @app.post("/api/playlists")
    def start_playlists():
        kern.start(kern.maak_playlists)
        return ok()

    @app.post("/api/instellingen")
    def instellingen():
        if kern.job["bezig"]:
            raise Fout("Wacht tot de lopende taak klaar is.")
        kern.bewaar_config(request.json)
        return ok()

    @app.post("/api/<any(categories,tags):tabel>")
    def nieuw_label(tabel):
        j = request.json
        return ok(id=db.categorie(j["name"]) if tabel == "categories" else db.tag(j["category_id"], j["name"]))

    @app.route("/api/<any(categories,tags):tabel>/<int:id_>", methods=["PATCH", "DELETE"])
    def label(tabel, id_):
        if request.method == "PATCH":
            db.hernoem(tabel, id_, request.json["name"])
        else:
            db.verwijder_label(tabel, id_)
        return ok()

    @app.post("/api/koppel")
    def koppel():
        j = request.json
        db.koppel(j["songs"], j["tag"], j["aan"])
        return ok()

    @app.post("/api/songs")
    def nieuwe_song():
        velden = {k: str(request.json.get(k) or "").strip() for k in ("artist", "title", "youtube_url", "local_path")}
        if not velden["artist"] or not velden["title"]:
            raise Fout("Vul een artiest en een titel in.")
        with db:
            sid = db.nieuwe_song(manual=1, **velden)
            db.gewijzigd(sid)
        return ok(id=sid)

    @app.patch("/api/songs/<sid>")
    def bewerk(sid):
        db.bewerk(sid, request.json)
        return ok()

    @app.post("/api/songs/<any(verwijder,herstel):actie>")
    def verwijder(actie):
        db.verwijder(request.json["songs"], terug=actie == "herstel")
        return ok()

    @app.post("/api/matches/<int:mid>")
    def match(mid):
        db.beoordeel(mid, bool(request.json["zelfde"]))
        return ok()

    @app.post("/api/kies-bestand")
    def kies_bestand():
        code = ("import tkinter as t, tkinter.filedialog as f; r=t.Tk(); r.withdraw(); r.attributes('-topmost',1);"
                "import sys; sys.stdout.reconfigure(encoding='utf-8');"
                "print(f.askopenfilename(title='Kies een muziekbestand',"
                "filetypes=[('Muziek','*.mp3 *.m4a *.flac *.wav *.ogg *.opus *.aac'),('Alles','*.*')]))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8")
        if r.returncode:
            raise Fout("Het keuzevenster kon niet openen. Plak het pad naar het bestand in het veld.")
        return ok(pad=r.stdout.strip())

    # --- Spotify koppelen ---
    @app.post("/api/spotify/login")
    def login():
        import webbrowser
        webbrowser.open(kern.spotify.login_url())
        return ok()

    @app.get("/callback")
    def callback():
        try:
            kern.spotify.rond_login_af(request.args.get("code"), request.args.get("state"))
            tekst = "Spotify is gekoppeld. Je kunt dit tabblad sluiten en teruggaan naar Noutuspotify."
        except Fout as e:
            tekst = str(e)
        return f"<!doctype html><meta charset=utf-8><title>Noutuspotify</title><p style='font:18px Segoe UI,sans-serif;margin:3rem'>{tekst}"

    # --- afspelen ---
    @app.get("/api/spotify/token")
    def token():
        return ok(token=kern.spotify.access_token())

    @app.post("/api/speler/<any(speel,pauze,verder):actie>")
    def speel(actie):
        if actie == "speel":
            kern.spotify.speel(request.json["id"], request.json.get("apparaat"))
        else:
            kern.spotify.pauze(actie == "pauze")
        return ok()

    @app.get("/api/speler")
    def speler():
        return jsonify(kern.spotify.speler())

    @app.get("/lokaal/<sid>")
    def lokaal(sid):
        s = db.rij("SELECT local_path FROM songs WHERE id=?", sid)
        pad = Path(s["local_path"].strip('"')) if s and s["local_path"] else None
        if not pad or not pad.is_file() or pad.suffix.lower() not in (".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac"):
            return "Bestand niet gevonden", 404
        return send_file(pad, conditional=True)

    return app
