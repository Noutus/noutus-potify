import json, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import playlists, sync
from app.db import Database, Fout
from app.matching import Sleutel, vergelijk
from app.server import Kern, maak_app
from app.spotify import SCOPES, Spotify

KOP = list(sync.KOLOMMEN.values())
ID = KOP.index("Noutuspotify-ID")


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "t.db")


def track(i, artiest, titel, **k):
    return {"id": i, "artist": artiest, "title": titel, "album": "A", "year": "2013", "liked_at": f"2020-{i}"} | k


class NepSheet:
    """Doet na wat Google Sheets met een plan doet."""
    def __init__(self, rijen=()):
        self.rijen = [list(r) for r in rijen]

    def sync(self, db):
        plan, versies, telling = sync.verwerk_sheet(db, [list(r) for r in self.rijen])
        for r, k, w in plan["cellen"]:
            while len(self.rijen) < r: self.rijen.append([])
            rij = self.rijen[r - 1]
            rij += [""] * (k + 1 - len(rij))
            rij[k] = w
        for r in sorted(plan["verwijder"], reverse=True): del self.rijen[r - 1]
        self.rijen += plan["nieuw"]
        sync.bevestig(db, versies)
        return plan, telling

    def rij(self, titel): return next(r for r in self.rijen[1:] if r[2] == titel)


class NepSpotify:
    def __init__(self): self.lijsten, self.log, self.n = {"vreemd": {"id": "vreemd", "name": "Van mij", "snapshot_id": "x"}}, [], 0
    def mijn_playlists(self): return {k: dict(v) for k, v in self.lijsten.items()}
    def maak_playlist(self, naam):
        self.n += 1; pid = f"p{self.n}"; self.lijsten[pid] = {"id": pid, "name": naam, "snapshot_id": "0"}; self.log.append(("maak", pid)); return pid
    def hernoem_playlist(self, pid, naam): self.lijsten[pid]["name"] = naam; self.log.append(("hernoem", pid))
    def vul_playlist(self, pid, uris):
        self.lijsten[pid] |= {"uris": uris, "snapshot_id": f"s{len(self.log)}"}; self.log.append(("vul", pid)); return self.lijsten[pid]["snapshot_id"]
    def verwijder_playlist(self, pid): del self.lijsten[pid]; self.log.append(("weg", pid))


@pytest.mark.parametrize("a,b,verwacht", [
    (("zedd;hayley williams", "stay the night"), ("Zedd;Hayley Williams", "Stay The Night (feat. Hayley Williams)"), "zeker"),
    (("queen", "radio ga ga"), ("Queen", "Radio Ga Ga - Remastered 2011"), "zeker"),
    (("tiësto", "c'mon (catch 'em by surprise)"), ("Tiesto", "C’mon (Catch ’Em By Surprise)"), "zeker"),
    (("johnny cash", "hurt"), ("Johnny Cash", "Hurt - Live"), "twijfel"),
    (("alan walker", "faded"), ("improver;taras stanin", "faded"), None),
    (("blink 182", "all the small things"), ("blink-182", "all the small thing"), "twijfel"),
    (("x", "part 1"), ("x", "part 2"), None),
    (("2ne1", "난 바빠"), ("2NE1", "난 바빠"), "zeker"),
    (("beyonce", "halo"), ("beyoncee", "halo"), "twijfel")])
def test_matching(a, b, verwacht):
    assert vergelijk(Sleutel(*a), Sleutel(*b)) == verwacht


def test_spotify_en_sheet_samen(db):
    sync.verwerk_spotify(db, [track("s1", "Zedd", "Stay The Night"), track("s2", "Johnny Cash", "Hurt - Live")])
    oud = lambda *r: ["9", *r]
    s = NepSheet([KOP[:8], oud("zedd", "stay the night", "", "", "en", "Big Room", "3,00"), oud("johnny cash", "hurt", "", "2003"), oud("alleen", "youtube")])
    _, t = s.sync(db)
    assert t["nieuw"] == 2 and s.rijen[0] == KOP
    assert len(db.rijen("SELECT * FROM songs")) == 4
    zedd = db.rij("SELECT * FROM songs WHERE spotify_id='s1'")
    assert (zedd["language"], zedd["genre_old"]) == ("en", "Big Room")
    assert s.rij("youtube")[KOP.index("Op Spotify")] == "nee"
    m = db.rijen("SELECT * FROM matches"); assert len(m) == 1
    db.beoordeel(m[0]["id"], True); s.sync(db)
    assert [r[2] for r in s.rijen[1:]].count("Hurt - Live") == 0
    assert s.rij("hurt")[KOP.index("Op Spotify")] == "ja"
    assert s.rij("hurt")[0] == "9"
    plan, _ = s.sync(db)
    assert plan == {"cellen": [], "verwijder": [], "nieuw": []}


def test_spotify_na_sheet_koppelt_ook(db):
    s = NepSheet([KOP[:8], ["", "zedd", "stay the night"], ["", "johnny cash", "hurt"]]); s.sync(db)
    sync.verwerk_spotify(db, [track("s1", "Zedd", "Stay The Night"), track("s2", "Johnny Cash", "Hurt - Live")])
    assert len(db.rijen("SELECT * FROM songs")) == 3 and len(db.rijen("SELECT * FROM matches")) == 1


def test_unlike_blijft_bewaard_en_nieuwe_versie_koppelt(db):
    sync.verwerk_spotify(db, [track("s1", "a", "x"), track("s2", "b", "y")])
    c = db.categorie("Mood"); sid = db.rij("SELECT id FROM songs WHERE spotify_id='s1'")["id"]
    db.koppel([sid], db.tag(c, "Blij"), True)
    assert sync.verwerk_spotify(db, [track("s2", "b", "y")])["weg"] == 1
    assert sync.status(db.rij("SELECT * FROM songs WHERE id=?", sid)) == "niet meer"
    sync.verwerk_spotify(db, [track("s2", "b", "y"), track("s9", "a", "x")])
    assert db.rij("SELECT * FROM songs WHERE id=?", sid)["spotify_id"] == "s9"


def test_lege_lijst_van_spotify_wist_niets(db):
    sync.verwerk_spotify(db, [track(f"s{i}", f"a{i}", f"x{i}") for i in range(30)])
    with pytest.raises(Fout): sync.verwerk_spotify(db, [])
    assert db.rij("SELECT sum(available) n FROM songs")["n"] == 30


def test_app_wint_maar_lege_velden_komen_uit_sheet(db):
    s = NepSheet([KOP, ["", "a", "x"]]); s.sync(db)
    yt = KOP.index("YouTube-link"); sid = s.rijen[1][ID]
    s.rijen[1][1] = "handmatig anders"; s.rijen[1][yt] = "https://youtu.be/abc"; s.sync(db)
    song = db.rij("SELECT * FROM songs WHERE id=?", sid)
    assert song["artist"] == "a" == s.rijen[1][1] and song["youtube_url"] == "https://youtu.be/abc"
    db.bewerk(sid, {"youtube_url": ""}); s.sync(db)
    assert s.rijen[1][yt] == "" and not db.rij("SELECT * FROM songs WHERE id=?", sid)["youtube_url"]


def test_dubbele_rij_blijft_staan_en_vult_aan(db):
    sync.verwerk_spotify(db, [track("s1", "Zedd", "Clarity")]); s = NepSheet(); s.sync(db)
    s.rijen.append(["5", "zedd", "clarity", "", "2012", "en", "House", "3,25"]); s.sync(db); s.sync(db)
    assert len(s.rijen) == 3 and s.rijen[2][ID].startswith("dubbel van ") and s.rijen[1][6] == "House"
    assert len(db.rijen("SELECT * FROM songs")) == 1


def test_verwijderen_en_herstel(db):
    sync.verwerk_spotify(db, [track("s1", "a", "x")]); s = NepSheet(); s.sync(db)
    sid = s.rijen[1][ID]; db.verwijder([sid]); s.sync(db); assert len(s.rijen) == 1
    sync.verwerk_spotify(db, [track("s1", "a", "x")]); s.sync(db); assert len(s.rijen) == 1
    db.verwijder([sid], terug=True); s.sync(db); assert len(s.rijen) == 2


def test_database_kwijt_komt_terug_uit_sheet(db, tmp_path):
    sync.verwerk_spotify(db, [track("s1", "a", "x")]); sid = db.rij("SELECT id FROM songs")["id"]
    db.koppel([sid], db.tag(db.categorie("Mood"), "Blij"), True); s = NepSheet(); s.sync(db)
    nieuw = Database(tmp_path / "n.db"); s.sync(nieuw)
    assert nieuw.tags_als_tekst() == {sid: "Mood: Blij"}
    sync.verwerk_spotify(nieuw, [track("s1", "a", "x")]); assert len(nieuw.rijen("SELECT * FROM songs")) == 1


def test_verkeerde_kop_stopt(db):
    with pytest.raises(Fout): NepSheet([["iets", "anders"]]).sync(db)


def test_eigen_kolom_en_volgorde_blijven(db):
    s = NepSheet([["Notitie", "Song", "Artist"], ["leuk!", "x", "a"]]); s.sync(db)
    assert s.rijen[0][:3] == ["Notitie", "Song", "Artist"] and s.rijen[1][:3] == ["leuk!", "x", "a"]


def test_playlists(db):
    sync.verwerk_spotify(db, [track("s1", "a", "x"), track("s2", "b", "y")])
    ids = {r["spotify_id"]: r["id"] for r in db.rijen("SELECT * FROM songs")}
    c = db.categorie("Mood"); blij, leeg = db.tag(c, "Blij"), db.tag(c, "Leeg")
    db.koppel(ids.values(), blij, True); sp = NepSpotify()
    assert playlists.werk_bij(db, sp)["gemaakt"] == 1
    assert set(sp.lijsten["p1"]["uris"]) == {"spotify:track:s1", "spotify:track:s2"}
    assert playlists.werk_bij(db, sp)["ongewijzigd"] == 1
    sync.verwerk_spotify(db, [track("s2", "b", "y")]); db.hernoem("tags", blij, "Vrolijk")
    playlists.werk_bij(db, sp)
    assert sp.lijsten["p1"]["uris"] == ["spotify:track:s2"] and sp.lijsten["p1"]["name"] == "Mood: Vrolijk"
    sp.lijsten["p1"]["snapshot_id"] = "handmatig aangepast"
    assert playlists.werk_bij(db, sp)["bijgewerkt"] == 1
    db.verwijder_label("categories", c); playlists.werk_bij(db, sp)
    assert set(sp.lijsten) == {"vreemd"} and all(p != "vreemd" for _, p in sp.log)


def test_geen_schrijfrecht_op_liked_songs():
    assert "user-library-modify" not in SCOPES


class NepAntwoord:
    ok, status_code, content, headers = True, 200, b"{}", {"Content-Type": "application/json"}
    def __init__(self, j): self.j = j
    def json(self): return self.j


def test_spotify_verzoeken(tmp_path):
    log = []
    class Http:
        def request(self, m, url, **k):
            log.append((m, url.split("/v1")[1], k.get("json") or k.get("params"))); return NepAntwoord({"snapshot_id": "z"})
    pad = tmp_path / "tok"; pad.write_text(json.dumps({"access": "a", "refresh": "r", "tot": 9e12}))
    sp = Spotify(pad, "cid", "u", Http())
    assert sp.vul_playlist("P", [str(i) for i in range(230)]) == "z"
    assert [(m, p, len(j["uris"])) for m, p, j in log] == [("PUT", "/playlists/P/items", 100), ("POST", "/playlists/P/items", 100), ("POST", "/playlists/P/items", 30)]
    sp.verwijder_playlist("P"); assert log[-1] == ("DELETE", "/me/library", {"uris": "spotify:playlist:P"})


def test_server(tmp_path):
    kern = Kern(tmp_path); c = maak_app(kern).test_client(); b = {"base_url": "http://127.0.0.1:8765"}; h = {"X-Noutuspotify": "1"}
    assert c.post("/api/categories", json={"name": "Mood"}, **b).status_code == 403
    assert c.get("/api/toestand", base_url="http://kwaad.nl").status_code == 403
    cid = c.post("/api/categories", json={"name": "Mood"}, headers=h, **b).json["id"]
    tid = c.post("/api/tags", json={"name": "Blij", "category_id": cid}, headers=h, **b).json["id"]
    sid = c.post("/api/songs", json={"artist": "a", "title": "x"}, headers=h, **b).json["id"]
    c.post("/api/koppel", json={"songs": [sid], "tag": tid, "aan": True}, headers=h, **b)
    assert c.get("/api/toestand", **b).json["songs"][0]["tags"] == [tid]
    assert c.post("/api/tags", json={"name": "a;b", "category_id": cid}, headers=h, **b).status_code == 400


def test_snel_genoeg_met_veel_nummers(db):
    import time
    t = time.time(); s = NepSheet([KOP[:8]] + [["", f"artiest {i % 900}", f"nummer {i} titel"] for i in range(3400)]); s.sync(db)
    sync.verwerk_spotify(db, [track(f"s{i}", f"Artiest {i % 900}", f"Nummer {i} Titel") for i in range(3000)]); s.sync(db)
    assert len(db.rijen("SELECT id FROM songs")) == 3400 and time.time() - t < 20
