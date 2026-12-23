"""De lokale database (SQLite). Dit is de plek waar alles samenkomt."""
import re
import secrets
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS songs (
  id TEXT PRIMARY KEY,
  artist TEXT NOT NULL, title TEXT NOT NULL,
  original_artist TEXT NOT NULL DEFAULT '', year TEXT NOT NULL DEFAULT '',
  language TEXT NOT NULL DEFAULT '', album TEXT NOT NULL DEFAULT '',
  genre_old TEXT NOT NULL DEFAULT '', rating_old TEXT NOT NULL DEFAULT '',
  youtube_url TEXT NOT NULL DEFAULT '', local_path TEXT NOT NULL DEFAULT '',
  spotify_id TEXT, available INTEGER NOT NULL DEFAULT 0, liked_at TEXT NOT NULL DEFAULT '',
  manual INTEGER NOT NULL DEFAULT 0,      -- 1 = komt (ook) uit de sheet of is zelf toegevoegd
  deleted INTEGER NOT NULL DEFAULT 0,     -- 1 = verwijderd, 2 = samengevoegd met een ander nummer
  created REAL NOT NULL, rev INTEGER NOT NULL DEFAULT 0, synced_rev INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS een_spotify_id ON songs(spotify_id) WHERE spotify_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS categories (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS tags (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
  name TEXT NOT NULL COLLATE NOCASE, UNIQUE(category_id, name));
CREATE TABLE IF NOT EXISTS song_tags (
  song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
  tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  PRIMARY KEY(song_id, tag_id)) WITHOUT ROWID;
-- Alleen playlists die deze app zelf heeft gemaakt. tag_id wordt leeg als de tag weg is.
CREATE TABLE IF NOT EXISTS playlists (
  playlist_id TEXT PRIMARY KEY, tag_id INTEGER UNIQUE REFERENCES tags(id) ON DELETE SET NULL,
  name TEXT NOT NULL, content TEXT NOT NULL DEFAULT '', snapshot TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS matches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sheet_song TEXT NOT NULL REFERENCES songs(id), spotify_song TEXT NOT NULL REFERENCES songs(id),
  status TEXT NOT NULL DEFAULT 'open', UNIQUE(sheet_song, spotify_song));
"""

VELDEN = ("artist", "title", "original_artist", "year", "language", "youtube_url", "local_path")
OUDE_VELDEN = ("genre_old", "rating_old")


class Fout(Exception):
    """Een fout met een uitleg die de gebruiker mag zien."""


def schone_naam(naam, soort):
    naam = " ".join(str(naam or "").split())
    if not naam:
        raise Fout(f"Geef de {soort} een naam.")
    if re.search(r"[;:]", naam):
        raise Fout(f"Een {soort} mag geen ; of : bevatten, omdat de sheet die tekens als scheiding gebruikt.")
    return naam[:60]


class Database:
    def __init__(self, pad):
        self.lock = threading.RLock()
        self.con = sqlite3.connect(pad, check_same_thread=False, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript(SCHEMA)
        self.diepte = 0
        self.laatste_wijziging = 0.0

    # `with db:` = alles lukt, of niets wordt opgeslagen.
    def __enter__(self):
        self.lock.acquire()
        if self.diepte == 0:
            try:
                self.con.execute("BEGIN IMMEDIATE")
            except BaseException:
                self.lock.release()
                raise
        self.diepte += 1
        return self

    def __exit__(self, soort, *_):
        try:
            self.diepte -= 1
            if self.diepte == 0:
                self.con.execute("ROLLBACK" if soort else "COMMIT")
        finally:
            self.lock.release()

    def rijen(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args)]

    def rij(self, sql, *args):
        r = self.rijen(sql, *args)
        return r[0] if r else None

    def doe(self, sql, *args):
        with self.lock:
            return self.con.execute(sql, args)

    # --- nummers ---
    def nieuwe_song(self, song_id=None, **v):
        v = {k: ("" if w is None else w) for k, w in v.items() if k != "spotify_id"} | (
            {"spotify_id": v["spotify_id"]} if v.get("spotify_id") else {})
        v |= {"id": song_id or secrets.token_hex(5), "created": time.time()}
        self.doe(f"INSERT INTO songs ({','.join(v)}) VALUES ({','.join('?' * len(v))})", *v.values())
        return v["id"]

    def zet(self, song_id, **v):
        if v:
            self.doe(f"UPDATE songs SET {','.join(k + '=?' for k in v)} WHERE id=?", *v.values(), song_id)

    def gewijzigd(self, *song_ids):
        """Markeer als aangepast in de app: dan wint de app van de sheet, ook bij leeggemaakte velden."""
        for s in song_ids:
            self.doe("UPDATE songs SET rev=rev+1 WHERE id=?", s)
        self.laatste_wijziging = time.time()

    def bewerk(self, song_id, velden):
        velden = {k: str(w or "").strip() for k, w in velden.items() if k in VELDEN}
        if any(k in velden and not velden[k] for k in ("artist", "title")):
            raise Fout("Artiest en titel mogen niet leeg zijn.")
        with self:
            self.zet(song_id, **velden)
            self.gewijzigd(song_id)

    def verwijder(self, ids, terug=False):
        with self:
            for s in ids:
                self.doe("UPDATE songs SET deleted=? WHERE id=? AND deleted<2", 0 if terug else 1, s)
                self.gewijzigd(s)

    # --- tags ---
    def categorie(self, naam):
        naam = schone_naam(naam, "categorie")
        with self:
            self.doe("INSERT OR IGNORE INTO categories(name) VALUES (?)", naam)
            return self.rij("SELECT id FROM categories WHERE name=?", naam)["id"]

    def tag(self, categorie_id, naam):
        naam = schone_naam(naam, "tag")
        with self:
            if not self.rij("SELECT id FROM categories WHERE id=?", categorie_id):
                raise Fout("Deze categorie bestaat niet meer.")
            self.doe("INSERT OR IGNORE INTO tags(category_id,name) VALUES (?,?)", categorie_id, naam)
            return self.rij("SELECT id FROM tags WHERE category_id=? AND name=?", categorie_id, naam)["id"]

    def hernoem(self, tabel, id_, naam):
        assert tabel in ("categories", "tags")
        naam = schone_naam(naam, "categorie" if tabel == "categories" else "tag")
        try:
            with self:
                self.doe(f"UPDATE {tabel} SET name=? WHERE id=?", naam, id_)
                self.gewijzigd(*self._songs_van(tabel, id_))
        except sqlite3.IntegrityError:
            raise Fout(f"“{naam}” bestaat al.") from None

    def verwijder_label(self, tabel, id_):
        assert tabel in ("categories", "tags")
        with self:
            songs = self._songs_van(tabel, id_)
            self.doe(f"DELETE FROM {tabel} WHERE id=?", id_)
            self.gewijzigd(*songs)

    def _songs_van(self, tabel, id_):
        kolom = "category_id" if tabel == "categories" else "id"
        return [r["song_id"] for r in self.rijen(
            f"SELECT DISTINCT song_id FROM song_tags JOIN tags ON tags.id=tag_id WHERE tags.{kolom}=?", id_)]

    def koppel(self, song_ids, tag_id, aan):
        with self:
            for s in song_ids:
                if aan:
                    self.doe("INSERT OR IGNORE INTO song_tags VALUES (?,?)", s, tag_id)
                else:
                    self.doe("DELETE FROM song_tags WHERE song_id=? AND tag_id=?", s, tag_id)
            self.gewijzigd(*song_ids)

    def tags_als_tekst(self):
        uit = {}
        for r in self.rijen("""SELECT song_id, c.name c, t.name t FROM song_tags
                JOIN tags t ON t.id=tag_id JOIN categories c ON c.id=t.category_id
                ORDER BY c.name COLLATE NOCASE, t.name COLLATE NOCASE"""):
            uit.setdefault(r["song_id"], []).append(f"{r['c']}: {r['t']}")
        return {k: "; ".join(v) for k, v in uit.items()}

    def tags_uit_tekst(self, song_id, tekst):
        for deel in str(tekst or "").split(";"):
            cat, scheiding, tag = deel.partition(":")
            if scheiding and cat.strip() and tag.strip() and ":" not in tag:
                self.doe("INSERT OR IGNORE INTO song_tags VALUES (?,?)", song_id, self.tag(self.categorie(cat), tag))

    # --- twijfelgevallen ---
    def twijfel(self, sheet_song, spotify_song):
        self.doe("INSERT OR IGNORE INTO matches(sheet_song,spotify_song) VALUES (?,?)", sheet_song, spotify_song)

    def beoordeel(self, match_id, zelfde):
        with self:
            m = self.rij("SELECT * FROM matches WHERE id=? AND status='open'", match_id)
            if not m:
                return
            self.doe("UPDATE matches SET status=? WHERE id=?", "zelfde" if zelfde else "anders", match_id)
            if zelfde:
                self.voeg_samen(m["sheet_song"], m["spotify_song"])

    def voeg_samen(self, blijft, weg):
        with self:
            a = self.rij("SELECT * FROM songs WHERE id=? AND deleted=0", blijft)
            b = self.rij("SELECT * FROM songs WHERE id=? AND deleted=0", weg)
            if not a or not b:
                raise Fout("Een van deze nummers bestaat niet meer.")
            if a["spotify_id"]:
                raise Fout("Dit nummer is al aan een Spotify-nummer gekoppeld.")
            self.zet(weg, spotify_id=None, available=0, deleted=2)
            aanvulling = {k: b[k] for k in VELDEN + OUDE_VELDEN + ("album",) if not a[k] and b[k]}
            self.zet(blijft, spotify_id=b["spotify_id"], available=b["available"], liked_at=b["liked_at"], **aanvulling)
            self.doe("INSERT OR IGNORE INTO song_tags SELECT ?, tag_id FROM song_tags WHERE song_id=?", blijft, weg)
            # Andere open vragen over deze twee nummers zijn nu beantwoord.
            self.doe("""UPDATE matches SET status='anders' WHERE status='open'
                        AND (sheet_song IN (?,?) OR spotify_song IN (?,?))""", blijft, weg, blijft, weg)
            self.gewijzigd(blijft)
