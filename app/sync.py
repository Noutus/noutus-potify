"""Voegt Spotify, de sheet en de lokale database samen. Hier zit geen netwerkcode in."""
from .db import OUDE_VELDEN, VELDEN, Fout
from .matching import TWIJFEL, ZEKER, Index

# De eerste acht kolommen staan in dezelfde volgorde als het tabblad 'Songs',
# zodat je hele rijen kunt kopieren en plakken.
KOLOMMEN = {
    "index": "Index", "artist": "Artist", "title": "Song", "original_artist": "Original Artist",
    "year": "Year", "language": "Language", "genre_old": "Genre", "rating_old": "Rating",
    "tags": "Tags", "status": "Op Spotify", "spotify_link": "Spotify-link",
    "youtube_url": "YouTube-link", "local_path": "Lokaal bestand", "id": "Noutuspotify-ID",
}
DUBBEL = "dubbel van "


def status(song):
    return "ja" if song["available"] else "niet meer" if song["spotify_id"] else "nee"


def _index(db, voorwaarde):
    ix, songs = Index(), {}
    for s in db.rijen(f"SELECT * FROM songs WHERE {voorwaarde}"):
        songs[s["id"]] = s
        ix.voeg_toe(s["id"], s["artist"], s["title"])
    return ix, songs


def verwerk_spotify(db, tracks):
    """Zet Liked Songs in de database en werkt de status bij. Er gaat nooit een nummer verloren."""
    liked = {t["id"] for t in tracks}
    with db:
        bekend = {s["spotify_id"]: s for s in db.rijen("SELECT * FROM songs WHERE spotify_id IS NOT NULL")}
        if not tracks and sum(s["available"] for s in bekend.values()) >= 20:
            raise Fout("Spotify gaf een lege lijst Liked Songs terug. Voor de zekerheid is er niets aangepast.")
        ix, songs = _index(db, "deleted=0")
        nieuw = []
        for t in tracks:
            info = {"available": 1, "liked_at": t["liked_at"], "album": t["album"]}
            if t["id"] in bekend:
                db.zet(bekend[t["id"]]["id"], **info)
                continue
            vrij = lambda s: songs[s]["spotify_id"] not in liked  # nog geen Spotify-nummer, of een oude versie
            match = ix.zoek(t["artist"], t["title"], ZEKER, vrij)
            if match:
                s = songs[match[0]]
                db.zet(s["id"], spotify_id=t["id"], **info, **({} if s["year"] else {"year": t["year"]}))
                s["spotify_id"] = t["id"]
            else:
                nieuw.append(t)
        for t in nieuw:
            sid = db.nieuwe_song(artist=t["artist"], title=t["title"], year=t["year"], album=t["album"],
                                 spotify_id=t["id"], available=1, liked_at=t["liked_at"])
            for ander in ix.zoek(t["artist"], t["title"], TWIJFEL, lambda s: not songs[s]["spotify_id"]):
                db.twijfel(ander, sid)
        weg = [s["id"] for sp, s in bekend.items() if s["available"] and sp not in liked]
        for s in weg:
            db.zet(s, available=0)
    return {"nieuw": len(nieuw), "weg": len(weg)}


def verwerk_sheet(db, rijen):
    """Haalt nieuwe rijen op uit de sheet en maakt een plan met wat er teruggeschreven moet worden."""
    plan = {"cellen": [], "verwijder": [], "nieuw": []}
    kop = [str(k).strip() for k in rijen[0]] if rijen else []
    if any(kop) and not {"Artist", "Song"} <= set(kop):
        raise Fout("De eerste rij van het tabblad Noutuspotify mist de kolommen Artist en Song. Zet die kopjes terug.")
    for naam in KOLOMMEN.values():
        if naam not in kop:
            plan["cellen"].append((1, len(kop), naam))
            kop.append(naam)
    plek = {veld: kop.index(naam) for veld, naam in KOLOMMEN.items()}

    def lees(rij):
        return {v: str(rij[k]).strip() if k < len(rij) else "" for v, k in plek.items()}

    aantal_nieuw = aantal_dubbel = 0
    with db:
        alle = {s["id"]: s for s in db.rijen("SELECT * FROM songs")}
        met_tags = {r["song_id"] for r in db.rijen("SELECT DISTINCT song_id FROM song_tags")}
        op_rij, onbekend = {}, []          # op_rij: song-id -> (rijnummer, inhoud)

        def vul_aan(sid, r):
            """De app wint; alleen lege velden worden uit de sheet gevuld."""
            s = alle[sid]
            leeg = {k: r[k] for k in OUDE_VELDEN if r[k] and not s[k]}
            if s["rev"] == s["synced_rev"]:
                leeg |= {k: r[k] for k in VELDEN if r[k] and not s[k]}
                if sid not in met_tags:
                    db.tags_uit_tekst(sid, r["tags"])
            db.zet(sid, **leeg)

        def maak(r, song_id=None):
            sid = db.nieuwe_song(song_id, manual=1, **{k: r[k] for k in VELDEN + OUDE_VELDEN})
            db.tags_uit_tekst(sid, r["tags"])
            return sid

        for nr, ruw in enumerate(rijen[1:], start=2):
            r = lees(ruw)
            sid = r["id"]
            if sid.startswith(DUBBEL):
                continue
            if sid in alle and sid not in op_rij:
                if alle[sid]["deleted"]:
                    plan["verwijder"].append(nr)
                else:
                    vul_aan(sid, r)
                    op_rij[sid] = (nr, r)
            elif r["artist"] and r["title"]:
                if sid and sid not in op_rij:       # database kwijt? dan komt alles terug uit de sheet
                    spotify = r["spotify_link"].rsplit("/", 1)[-1]
                    maak(r, sid)
                    if spotify and not db.rij("SELECT 1 FROM songs WHERE spotify_id=?", spotify):
                        db.zet(sid, spotify_id=spotify, available=int(r["status"] == "ja"))
                    op_rij[sid] = (nr, r)
                    aantal_nieuw += 1
                else:
                    onbekend.append((nr, r))

        # Rijen zonder ID: eerst kijken of we het nummer al kennen, anders toevoegen.
        ix, songs = _index(db, "deleted<2")
        toegevoegd = []
        for nr, r in onbekend:
            match = ix.zoek(r["artist"], r["title"], ZEKER)
            match.sort(key=lambda s: (songs[s]["deleted"], s in op_rij))
            if match:
                sid = match[0]
                alle.setdefault(sid, songs[sid])
                vul_aan(sid, r)
                if sid in op_rij:
                    plan["cellen"].append((nr, plek["id"], DUBBEL + sid))
                    aantal_dubbel += 1
                    continue
                db.zet(sid, manual=1, deleted=0)
            else:
                sid = maak(r)
                songs[sid] = db.rij("SELECT * FROM songs WHERE id=?", sid)
                ix.voeg_toe(sid, r["artist"], r["title"])
                toegevoegd.append((sid, r))
                aantal_nieuw += 1
            op_rij[sid] = (nr, r)
        for sid, r in toegevoegd:
            mag = lambda s: songs[s]["spotify_id"] and not songs[s]["manual"] and not songs[s]["deleted"]
            for ander in ix.zoek(r["artist"], r["title"], TWIJFEL, mag):
                db.twijfel(sid, ander)

        # Nu de database terugschrijven: alleen cellen die echt anders zijn.
        tags, versies = db.tags_als_tekst(), {}
        for s in db.rijen("SELECT * FROM songs WHERE deleted=0 ORDER BY created, rowid"):
            versies[s["id"]] = s["rev"]
            wens = {k: s[k] for k in VELDEN + OUDE_VELDEN} | {
                "tags": tags.get(s["id"], ""), "status": status(s), "id": s["id"],
                "spotify_link": f"https://open.spotify.com/track/{s['spotify_id']}" if s["spotify_id"] else ""}
            if s["id"] in op_rij:
                nr, r = op_rij[s["id"]]
                for veld, waarde in wens.items():
                    if waarde != r[veld] and not (veld in OUDE_VELDEN and r[veld]):
                        plan["cellen"].append((nr, plek[veld], waarde))
            else:
                rij = [""] * len(kop)
                for veld, waarde in wens.items():
                    rij[plek[veld]] = waarde
                plan["nieuw"].append(rij)
        for s in db.rijen("SELECT id, rev FROM songs WHERE deleted>0"):
            versies[s["id"]] = s["rev"]
    return plan, versies, {"nieuw": aantal_nieuw, "dubbel": aantal_dubbel}


def bevestig(db, versies):
    """Pas na een geslaagde schrijfactie: deze versies staan nu in de sheet."""
    with db:
        for sid, rev in versies.items():
            db.doe("UPDATE songs SET synced_rev=? WHERE id=? AND synced_rev<>?", rev, sid, rev)
