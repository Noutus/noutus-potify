"""Leest en schrijft het tabblad 'Noutuspotify' in je Google Sheet. Andere tabbladen blijven onaangeroerd."""
import re

from .db import Fout

TAB = "Noutuspotify"
API = "https://sheets.googleapis.com/v4/spreadsheets"


def sheet_id_uit(url):
    m = re.search(r"/spreadsheets/d/([\w-]+)", url or "")
    return m.group(1) if m else (url or "").strip()


def kolomletter(i):
    uit = ""
    i += 1
    while i:
        i, rest = divmod(i - 1, 26)
        uit = chr(65 + rest) + uit
    return uit


class Sheet:
    def __init__(self, sheet_id, sleutel_pad, sessie=None):
        self.sheet_id, self.sleutel_pad, self.http = sheet_id, sleutel_pad, sessie

    @property
    def verbonden(self):
        return bool(self.sheet_id and (self.http or self.sleutel_pad.exists()))

    def _vraag(self, methode, pad="", **kw):
        if not self.verbonden:
            raise Fout("Google Sheets is nog niet gekoppeld. Doe dit bij Instellingen.")
        try:
            if not self.http:
                from google.auth.transport.requests import AuthorizedSession
                from google.oauth2.service_account import Credentials
                self.http = AuthorizedSession(Credentials.from_service_account_file(
                    str(self.sleutel_pad), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
            r = self.http.request(methode, f"{API}/{self.sheet_id}{pad}", timeout=60, **kw)
        except Exception as e:
            raise Fout(f"Google Sheets is niet bereikbaar ({type(e).__name__}). Controleer je internet en het sleutelbestand.") from None
        if r.status_code in (403, 404):
            raise Fout("Geen toegang tot de Google Sheet. Deel hem als bewerker met het e-mailadres bij Instellingen, "
                       "en controleer of de Google Sheets API aanstaat.")
        if not r.ok:
            raise Fout(f"Google Sheets gaf fout {r.status_code}. Probeer het zo opnieuw.")
        return r.json()

    def _tab(self):
        info = self._vraag("GET", params={"fields": "sheets.properties(sheetId,title)"})
        for s in info.get("sheets", []):
            if s["properties"]["title"] == TAB:
                return s["properties"]["sheetId"]
        return None

    def lees(self):
        if self._tab() is None:
            self._vraag("POST", ":batchUpdate", json={"requests": [{"addSheet": {"properties": {
                "title": TAB, "gridProperties": {"frozenRowCount": 1}}}}]})
        return self._vraag("GET", f"/values/{TAB}").get("values", [])

    def schrijf(self, plan):
        """plan: {'cellen': [(rij, kolom, waarde)], 'verwijder': [rij], 'nieuw': [[...]]}; rijen tellen vanaf 1."""
        if plan["cellen"]:
            self._vraag("POST", "/values:batchUpdate", json={"valueInputOption": "RAW", "data": [
                {"range": f"{TAB}!{kolomletter(k)}{r}", "values": [[w]]} for r, k, w in plan["cellen"]]})
        if plan["verwijder"]:
            tab = self._tab()
            self._vraag("POST", ":batchUpdate", json={"requests": [
                {"deleteDimension": {"range": {"sheetId": tab, "dimension": "ROWS", "startIndex": r - 1, "endIndex": r}}}
                for r in sorted(plan["verwijder"], reverse=True)]})
        if plan["nieuw"]:
            self._vraag("POST", f"/values/{TAB}!A1:append",
                        params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
                        json={"values": plan["nieuw"]})
