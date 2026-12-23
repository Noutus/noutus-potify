"""Bepaalt of twee nummers hetzelfde zijn, op basis van artiest en titel."""
import re
import unicodedata
from difflib import SequenceMatcher

ZEKER, TWIJFEL = "zeker", "twijfel"

# Toevoegingen die niets zeggen over welke versie het is.
RUIS = re.compile(r"^(feat|ft|featuring|with|met)\b|\bremaster(ed)?\b|^(mono|stereo)$", re.I)
FEAT = re.compile(r"\s(feat\.?|ft\.?|featuring)\s.*$", re.I)


def norm(tekst):
    tekst = unicodedata.normalize("NFKD", str(tekst or ""))
    tekst = "".join(c for c in tekst if not unicodedata.combining(c))
    tekst = unicodedata.normalize("NFC", tekst).lower()
    tekst = tekst.replace("ø", "o").replace("æ", "ae").replace("&", " and ")
    tekst = re.sub(r"['’‘`´]", "", tekst)
    return " ".join(re.sub(r"[\W_]+", " ", tekst).split())


def artiesten(tekst):
    return frozenset(n for n in (norm(a) for a in str(tekst or "").split(";")) if n)


def titel_delen(titel):
    """'Faded (feat. X) - Live' -> ('faded', ('live',))"""
    titel = str(titel or "")
    haakjes = re.findall(r"[(\[]([^)\]]*)[)\]]", titel)
    rest = re.sub(r"[(\[][^)\]]*[)\]]", " ", titel)
    basis, *streepjes = re.split(r"\s[-–—]\s", rest)
    basis = norm(FEAT.sub("", basis))
    versies = tuple(sorted(norm(d) for d in haakjes + streepjes if norm(d) and not RUIS.search(d.strip())))
    return (basis, versies) if basis else (norm(titel), ())


def lijkt(a, b):
    return SequenceMatcher(None, a, b).ratio()


class Sleutel:
    def __init__(self, artiest, titel):
        self.artiesten = artiesten(artiest)
        self.basis, self.versies = titel_delen(titel)


def vergelijk(a, b):
    if a.artiesten & b.artiesten:
        if a.basis == b.basis:
            return ZEKER if a.versies == b.versies else TWIJFEL
        zelfde_cijfers = re.findall(r"\d+", a.basis) == re.findall(r"\d+", b.basis)
        if zelfde_cijfers and lijkt(a.basis, b.basis) >= 0.85:
            return TWIJFEL
    elif a.basis == b.basis and a.versies == b.versies:
        if lijkt(" ".join(sorted(a.artiesten)), " ".join(sorted(b.artiesten))) >= 0.8:
            return TWIJFEL
    return None


class Index:
    """Zoekt snel kandidaten, zodat niet elk nummer met elk nummer vergeleken wordt."""

    def __init__(self):
        self.sleutels, self.op_artiest, self.op_titel = {}, {}, {}

    def voeg_toe(self, song_id, artiest, titel):
        s = Sleutel(artiest, titel)
        self.sleutels[song_id] = s
        for a in s.artiesten:
            self.op_artiest.setdefault(a, []).append(song_id)
        self.op_titel.setdefault(s.basis, []).append(song_id)

    def zoek(self, artiest, titel, niveau, mag=lambda song_id: True):
        s = Sleutel(artiest, titel)
        kandidaten = dict.fromkeys(self.op_titel.get(s.basis, []))
        if niveau == TWIJFEL:
            for a in s.artiesten:
                kandidaten.update(dict.fromkeys(self.op_artiest.get(a, [])))
        return [k for k in kandidaten if mag(k) and vergelijk(s, self.sleutels[k]) == niveau]
