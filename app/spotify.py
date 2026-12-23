"""Alles wat met Spotify praat.

Veiligheid: de app vraagt GEEN toestemming `user-library-modify` aan. Spotify weigert
daardoor elke wijziging aan je Liked Songs, ook als er een fout in deze code zou zitten.
"""
import base64
import hashlib
import json
import secrets
import threading
import time
from urllib.parse import urlencode

import requests

from .db import Fout

API = "https://api.spotify.com/v1"
ACCOUNTS = "https://accounts.spotify.com"
SCOPES = ("user-library-read playlist-read-private playlist-modify-private playlist-modify-public "
          "user-read-playback-state user-modify-playback-state streaming user-read-email user-read-private")


class Spotify:
    def __init__(self, token_pad, client_id, redirect_uri, sessie=None):
        self.token_pad, self.client_id, self.redirect_uri = token_pad, client_id, redirect_uri
        self.http = sessie or requests.Session()
        self.slot = threading.Lock()
        self.login = None
        self.token = json.loads(token_pad.read_text()) if token_pad.exists() else None

    @property
    def verbonden(self):
        return bool(self.client_id and self.token)

    # --- inloggen (PKCE: er is geen geheim wachtwoord van de app nodig) ---
    def login_url(self):
        if not self.client_id:
            raise Fout("Vul eerst je Spotify Client ID in bij Instellingen.")
        geheim = secrets.token_urlsafe(64)
        self.login = {"state": secrets.token_urlsafe(16), "verifier": geheim}
        uitdaging = base64.urlsafe_b64encode(hashlib.sha256(geheim.encode()).digest()).rstrip(b"=").decode()
        return f"{ACCOUNTS}/authorize?" + urlencode({
            "client_id": self.client_id, "response_type": "code", "redirect_uri": self.redirect_uri,
            "scope": SCOPES, "state": self.login["state"],
            "code_challenge_method": "S256", "code_challenge": uitdaging})

    def rond_login_af(self, code, state):
        login, self.login = self.login, None
        if not login or not code or not secrets.compare_digest(login["state"], state or ""):
            raise Fout("Inloggen is niet gelukt. Probeer het opnieuw vanuit Instellingen.")
        self._bewaar(self._token_aanvraag(grant_type="authorization_code", code=code,
                                          redirect_uri=self.redirect_uri, code_verifier=login["verifier"]))

    def _token_aanvraag(self, **data):
        try:
            r = self.http.post(f"{ACCOUNTS}/api/token", data=data | {"client_id": self.client_id}, timeout=20)
        except requests.RequestException:
            raise Fout("Spotify is niet bereikbaar. Controleer je internetverbinding.") from None
        if r.status_code in (400, 401):
            self.uitloggen()
            raise Fout("Je Spotify-koppeling is verlopen. Log opnieuw in via Instellingen.")
        if not r.ok:
            raise Fout(f"Spotify gaf een fout bij het inloggen ({r.status_code}). Probeer het later opnieuw.")
        return r.json()

    def _bewaar(self, t):
        self.token = {"access": t["access_token"], "tot": time.time() + t["expires_in"] - 60,
                      "refresh": t.get("refresh_token") or (self.token or {}).get("refresh")}
        self.token_pad.write_text(json.dumps(self.token))

    def uitloggen(self):
        self.token = None
        self.token_pad.unlink(missing_ok=True)

    def access_token(self):
        with self.slot:
            if not self.verbonden:
                raise Fout("Spotify is nog niet gekoppeld. Doe dit bij Instellingen.")
            if self.token["tot"] < time.time():
                self._bewaar(self._token_aanvraag(grant_type="refresh_token", refresh_token=self.token["refresh"]))
            return self.token["access"]

    # --- verzoeken ---
    def _vraag(self, methode, pad, **kw):
        for poging in range(5):
            try:
                r = self.http.request(methode, pad if pad.startswith(API) else API + pad, timeout=30,
                                      headers={"Authorization": f"Bearer {self.access_token()}"}, **kw)
            except requests.RequestException:
                raise Fout("Spotify is niet bereikbaar. Controleer je internetverbinding.") from None
            if r.status_code == 429:
                wacht = int(r.headers.get("Retry-After", 5))
                if wacht > 60:
                    raise Fout(f"Spotify vraagt om {wacht // 60 + 1} minuten te wachten. Probeer het daarna opnieuw.")
                time.sleep(wacht + 1)
                continue
            if r.status_code >= 500 and methode == "GET" and poging < 4:
                time.sleep(1 + poging)
                continue
            break
        if r.status_code == 429:
            raise Fout("Spotify krijgt te veel verzoeken. Probeer het over een paar minuten opnieuw.")
        if not r.ok:
            try:
                uitleg = r.json()["error"]["message"]
            except Exception:
                uitleg = ""
            fout = Fout(f"Spotify gaf fout {r.status_code}. {uitleg}".strip())
            fout.status = r.status_code
            raise fout
        return r.json() if r.content and "json" in r.headers.get("Content-Type", "") else {}

    def _alles(self, pad, voortgang=None):
        items, url = [], f"{pad}?limit=50"
        while url:
            pagina = self._vraag("GET", url)
            items += pagina["items"]
            url = pagina.get("next")
            if voortgang:
                voortgang(len(items), pagina.get("total", 0))
        return items

    # --- alleen lezen ---
    def liked_songs(self, voortgang=None):
        uit = {}
        for item in self._alles("/me/tracks", voortgang):
            t = item.get("track") or item.get("item")
            if t and t.get("id"):
                album = t.get("album") or {}
                uit[t["id"]] = {"id": t["id"], "title": t["name"], "album": album.get("name", ""),
                                "artist": ";".join(a["name"] for a in t["artists"]),
                                "year": (album.get("release_date") or "")[:4], "liked_at": item.get("added_at") or ""}
        return list(uit.values())

    def mijn_playlists(self):
        return {p["id"]: p for p in self._alles("/me/playlists") if p}

    # --- playlists wijzigen: alleen aanroepen via playlists.py, dat het ID controleert ---
    def maak_playlist(self, naam):
        return self._vraag("POST", "/me/playlists", json={
            "name": naam, "public": False, "description": "Gemaakt door Noutuspotify. Wijzig de tags in de app."})["id"]

    def hernoem_playlist(self, pid, naam):
        self._vraag("PUT", f"/playlists/{pid}", json={"name": naam})

    def vul_playlist(self, pid, uris):
        r = self._vraag("PUT", f"/playlists/{pid}/items", json={"uris": uris[:100]})
        for i in range(100, len(uris), 100):
            r = self._vraag("POST", f"/playlists/{pid}/items", json={"uris": uris[i:i + 100]})
        return r.get("snapshot_id", "")

    def verwijder_playlist(self, pid):
        self._vraag("DELETE", "/me/library", params={"uris": f"spotify:playlist:{pid}"})

    # --- afspelen ---
    def speel(self, spotify_id, apparaat=None):
        if not apparaat:
            apparaten = [d for d in self._vraag("GET", "/me/player/devices").get("devices", [])
                         if d.get("id") and not d.get("is_restricted")]
            apparaten.sort(key=lambda d: (not d["is_active"], d["type"] != "Computer"))
            if not apparaten:
                raise Fout("Open de Spotify-app op je laptop en probeer het opnieuw. Noutuspotify speelt daarop af.")
            apparaat = apparaten[0]["id"]
        self._vraag("PUT", "/me/player/play", params={"device_id": apparaat},
                    json={"uris": [f"spotify:track:{spotify_id}"]})

    def pauze(self, aan):
        self._vraag("PUT", "/me/player/pause" if aan else "/me/player/play")

    def speler(self):
        s = self._vraag("GET", "/me/player")
        return {"speelt": s.get("is_playing", False), "ms": s.get("progress_ms") or 0,
                "duur": (s.get("item") or {}).get("duration_ms") or 0, "id": (s.get("item") or {}).get("id")}
