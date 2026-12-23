"""Maakt per tag een Spotify-playlist. Raakt alleen playlists aan die in onze eigen tabel staan."""
import hashlib

from .db import Fout


def _controleer(db, pid):
    if not db.rij("SELECT 1 FROM playlists WHERE playlist_id=?", pid):
        raise Fout("Gestopt: deze playlist is niet door Noutuspotify gemaakt.")


def werk_bij(db, spotify, voortgang=lambda n, totaal, naam: None):
    telling = {"gemaakt": 0, "bijgewerkt": 0, "verwijderd": 0, "ongewijzigd": 0}
    bibliotheek = spotify.mijn_playlists()

    # 1. Playlists van verwijderde tags opruimen.
    for p in db.rijen("SELECT * FROM playlists WHERE tag_id IS NULL"):
        _controleer(db, p["playlist_id"])
        if p["playlist_id"] in bibliotheek:
            spotify.verwijder_playlist(p["playlist_id"])
            telling["verwijderd"] += 1
        db.doe("DELETE FROM playlists WHERE playlist_id=?", p["playlist_id"])

    # 2. Per tag aanmaken of bijwerken. Het ID blijft gelijk, dus ook de plek in je map.
    tags = db.rijen("""SELECT t.id, c.name || ': ' || t.name naam FROM tags t
                       JOIN categories c ON c.id=t.category_id ORDER BY naam COLLATE NOCASE""")
    for n, tag in enumerate(tags, 1):
        voortgang(n, len(tags), tag["naam"])
        uris = [f"spotify:track:{r['spotify_id']}" for r in db.rijen(
            """SELECT spotify_id FROM songs JOIN song_tags ON song_id=songs.id
               WHERE tag_id=? AND available=1 AND deleted=0 AND spotify_id IS NOT NULL
               ORDER BY liked_at DESC, songs.id""", tag["id"])]
        inhoud = hashlib.sha256("\n".join(uris).encode()).hexdigest()
        p = db.rij("SELECT * FROM playlists WHERE tag_id=?", tag["id"])
        if p and p["playlist_id"] not in bibliotheek:      # zelf weggegooid in Spotify
            db.doe("DELETE FROM playlists WHERE playlist_id=?", p["playlist_id"])
            p = None
        if not p:
            if not uris:
                continue
            pid = spotify.maak_playlist(tag["naam"])
            # Meteen opslaan, zodat het ID ook bij een storing bekend is.
            db.doe("INSERT INTO playlists(playlist_id,tag_id,name) VALUES (?,?,?)", pid, tag["id"], tag["naam"])
            telling["gemaakt"] += 1
        else:
            pid = p["playlist_id"]
            _controleer(db, pid)
            anders = False
            if bibliotheek[pid].get("name") != tag["naam"]:
                spotify.hernoem_playlist(pid, tag["naam"])
                db.doe("UPDATE playlists SET name=? WHERE playlist_id=?", tag["naam"], pid)
                anders = True
            if p["content"] == inhoud and p["snapshot"] and p["snapshot"] == bibliotheek[pid].get("snapshot_id"):
                telling["bijgewerkt" if anders else "ongewijzigd"] += 1
                continue
            telling["bijgewerkt"] += 1
        _controleer(db, pid)
        db.doe("UPDATE playlists SET content='' WHERE playlist_id=?", pid)
        snapshot = spotify.vul_playlist(pid, uris)
        db.doe("UPDATE playlists SET content=?, snapshot=? WHERE playlist_id=?", inhoud, snapshot, pid)
    return telling
