# Noutuspotify

Verzamelt je Liked Songs en je Google Sheet op één plek, laat je nummers taggen en maakt per tag een Spotify-playlist.

## Starten

1. Zet de map op een vaste plek, bijvoorbeeld in Documents.
2. Dubbelklik op `start.bat`. De eerste keer duurt dit ongeveer een minuut. Je hebt Python 3.10 of nieuwer nodig.

## Eenmalig koppelen

### Spotify

1. Ga naar https://developer.spotify.com/dashboard en log in met je Premium-account.
2. Kies **Create app**. Naam en omschrijving mag je zelf bedenken.
3. Vul als Redirect URI precies dit in: `http://127.0.0.1:8765/callback`
4. Vink **Web API** en **Web Playback SDK** aan en sla op.
5. Kopieer de **Client ID**. De Client Secret heb je niet nodig.
6. Plak de Client ID in Noutuspotify bij **Instellingen** en kies **Inloggen bij Spotify**.

### Google Sheet

De app krijgt een eigen Google-account (een "serviceaccount") en ziet alleen bestanden die je ermee deelt.

1. Ga naar https://console.cloud.google.com en maak een nieuw project.
2. Zoek bovenin naar **Google Sheets API** en zet die aan (**Enable**).
3. Ga naar **IAM & Admin > Service Accounts** en maak een serviceaccount. Rollen kun je overslaan.
4. Open het account, ga naar **Keys > Add key > Create new key** en kies **JSON**. Er wordt een bestand gedownload.
5. Plak bij **Instellingen** de link naar je sheet, kies dat bestand en sla op. Je ziet daarna een e-mailadres.
6. Open je sheet, kies **Delen** en voeg dat e-mailadres toe als **Bewerker**.
7. Kies in de app **Synchroniseren**.

## Zo werkt het

**Tabblad Noutuspotify.** De app maakt dit tabblad zelf en schrijft alleen daarin. De eerste acht kolommen zijn gelijk aan die van `Songs`, dus je kunt hele rijen kopiëren en plakken.

- Laat de kolom `Noutuspotify-ID` leeg bij nieuwe rijen. De app vult die in.
- De app wint bij verschillen. Alleen velden die in de app nog leeg zijn, worden uit de sheet aangevuld.
- Plak je een nummer dat al bestaat, dan blijft je rij staan met "dubbel van ..." erachter.
- Een nummer verwijderen doe je in de app. Verwijder je alleen de rij, dan komt die terug.
- Genre en Rating uit je oude lijst zie je als geheugensteun bij een nummer. Het zijn geen tags.
- Wijzigingen gaan vanzelf naar de sheet zodra je 15 seconden niets hebt aangepast, en bij het afsluiten.

**Playlists.** Een playlist heet `Categorie: Tag` en is privé. Sleep hem één keer in een map in Spotify. Het ID blijft gelijk, dus hij blijft daar staan. Alleen nieuwe tags moet je er nog bij slepen. Een tag zonder nummers uit je Liked Songs krijgt nog geen playlist.

**Veiligheid.** De app wijzigt alleen playlists waarvan het ID in de eigen database staat. Voor je Liked Songs vraagt hij alleen leesrechten, dus Spotify weigert elke wijziging daaraan.

**Afspelen.** Spotify-nummers spelen in de app. Lukt dat niet, dan bedient Noutuspotify je gewone Spotify-app. Die moet dan open staan. YouTube-links en lokale bestanden spelen altijd in de app.

**Sneltoetsen in de lijst.** Pijltjes: vorige of volgende. Shift of Ctrl: meer nummers kiezen. Ctrl+A: alles kiezen. Enter of dubbelklik: afspelen.

## Belangrijk

- In de map `data` staan je database, je sleutels en je playlist-ID's. Deel die map niet. Hij staat in `.gitignore`.
- Raak je de database kwijt, dan komen nummers en tags terug uit de sheet, maar de playlist-ID's niet. De app maakt dan nieuwe playlists en laat de oude staan.

## Code

| Bestand | Doet |
|---|---|
| `main.py` | Start de app en opent het venster |
| `app/db.py` | Lokale database |
| `app/matching.py` | Bepaalt of twee nummers hetzelfde zijn |
| `app/sync.py` | Voegt Spotify, sheet en database samen |
| `app/spotify.py`, `app/sheet.py` | Praten met Spotify en Google |
| `app/playlists.py` | Maakt en ververst playlists |
| `app/server.py` | Verbindt het scherm met de rest |
| `web/` | Het scherm |

Tests draaien: `.venv\Scripts\python -m pip install pytest` en daarna `.venv\Scripts\python -m pytest`.
