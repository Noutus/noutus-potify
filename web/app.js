"use strict";
const $ = s => document.querySelector(s);
const KLEUREN = ["#f3a68b", "#8fd0c1", "#f5d26b", "#a9c3f2", "#d9b0e3", "#b9d57e", "#f2b1c6", "#9ed3ea"];
const RIJ = 48;
let data = { songs: [], categories: [], tags: [], matches: [], instellingen: {}, job: {} };
let perId = new Map(), zichtbaar = [], gekozen = new Set(), anker = 0;
const filter = { status: "alles", tags: new Set(), zonder: null, q: "" };

/* ---------- hulpjes ---------- */
// el("button", {class: "x", onclick: f}, "tekst", kind). Tekst wordt nooit als HTML gelezen.
function el(soort, eig = {}, ...kinderen) {
  const e = document.createElement(soort);
  for (const [k, w] of Object.entries(eig)) {
    if (k.startsWith("on")) e[k] = w;
    else if (k === "kleur") e.style.setProperty("--k", w);
    else if (k === "value" || k === "disabled") e[k] = w;
    else if (w != null && w !== false) e.setAttribute(k, w === true ? "" : w);
  }
  e.append(...kinderen.filter(k => k != null && k !== false));
  return e;
}
async function api(pad, body, methode) {
  let r;
  try {
    r = await fetch("/api/" + pad, body === undefined && !methode ? {} : {
      method: methode || "POST", headers: { "Content-Type": "application/json", "X-Noutuspotify": "1" }, body: JSON.stringify(body ?? {}) });
  } catch { throw new Error("Noutuspotify reageert niet. Sluit het venster en start de app opnieuw."); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.fout || `Er ging iets mis (${r.status}).`);
  return j;
}
function meld(tekst, fout = false) { const m = $("#melding"); m.textContent = tekst; m.title = tekst; m.classList.toggle("fout", fout); }
$("#melding").onclick = () => { if ($("#melding").classList.contains("fout")) toonVenster(el("h2", {}, "Er ging iets mis"), el("p", {}, $("#melding").textContent), el("div", { class: "knoppen" }, el("button", { onclick: sluit }, "Sluiten"))); };
const doe = f => async (...a) => { try { await f(...a); } catch (e) { meld(e.message, true); } };
const kleur = catId => KLEUREN[Math.max(0, data.categories.findIndex(c => c.id === catId)) % KLEUREN.length];
const tagsVan = catId => data.tags.filter(t => t.category_id === catId);
const artiest = s => s.artist.split(";").map(a => a.trim()).join(", ");

/* ---------- gegevens ---------- */
async function laad() {
  data = await api("toestand");
  perId = new Map(data.songs.map(s => [s.id, s]));
  for (const s of data.songs) s.zoek = [s.artist, s.title, s.album, s.genre_old].join(" ").toLowerCase();
  gekozen = new Set([...gekozen].filter(id => perId.has(id)));
  filter.tags = new Set([...filter.tags].filter(id => data.tags.some(t => t.id === id)));
  if (filter.zonder && !data.categories.some(c => c.id === filter.zonder)) filter.zonder = null;
  teken();
}
function teken() { tekenBakken(); filterLijst(); tekenPaneel(); }

/* ---------- filters ---------- */
const STATUSSEN = {
  alles: ["Alle nummers", s => !s.deleted], ja: ["Op Spotify", s => !s.deleted && s.status === "ja"],
  weg: ["Niet meer in Liked Songs", s => !s.deleted && s.status === "niet meer"],
  nee: ["Niet op Spotify", s => !s.deleted && s.status === "nee"], verwijderd: ["Verwijderd", s => s.deleted === 1],
};
function kaart(tekst, aantal, aan, onclick, extra = "") {
  return el("button", { class: "kaart " + extra, "aria-pressed": String(aan), onclick }, el("span", { title: tekst }, tekst), el("span", {}, String(aantal)));
}
function tekenBakken() {
  const nav = $("#bakken"), scroll = nav.scrollTop, delen = [];
  const actief = data.songs.filter(s => !s.deleted), telling = new Map();
  for (const s of actief) for (const t of s.tags) telling.set(t, (telling.get(t) || 0) + 1);
  if (data.matches.length) delen.push(kaart("Te controleren", data.matches.length, false, controleer));
  for (const [k, [naam, test]] of Object.entries(STATUSSEN)) {
    const n = data.songs.filter(test).length;
    if (k === "verwijderd" && !n) continue;
    delen.push(kaart(naam, n, filter.status === k, () => { filter.status = k; teken(); }));
  }
  for (const c of data.categories) {
    const tags = tagsVan(c.id), ids = new Set(tags.map(t => t.id));
    delen.push(el("section", { kleur: kleur(c.id) },
      el("div", { class: "tabblad" }, el("h2", {}, c.name), el("button", { class: "tekst", onclick: () => bewerkLabel("categories", c) }, "Wijzig")),
      ...tags.map(t => el("div", { class: "tagrij" },
        kaart(t.name, telling.get(t.id) || 0, filter.tags.has(t.id), () => { filter.tags.has(t.id) ? filter.tags.delete(t.id) : filter.tags.add(t.id); filter.zonder = null; teken(); }),
        el("button", { class: "meer", "aria-label": `Wijzig tag ${t.name}`, title: "Wijzig tag", onclick: () => bewerkLabel("tags", t) }, "✎"))),
      kaart("Nog zonder tag", actief.filter(s => !s.tags.some(t => ids.has(t))).length, filter.zonder === c.id,
        () => { filter.zonder = filter.zonder === c.id ? null : c.id; filter.tags.clear(); teken(); }, "stil"),
      invoer("Nieuwe tag", `tag-${c.id}`, naam => api("tags", { name: naam, category_id: c.id }))));
  }
  delen.push(el("section", {}, invoer("Nieuwe categorie", "cat", naam => api("categories", { name: naam }))));
  nav.replaceChildren(...delen);
  nav.scrollTop = scroll;
}
function invoer(tekst, id, opslaan) {
  const i = el("input", { id: "nieuw-" + id, placeholder: tekst, "aria-label": tekst, maxlength: 60, autocomplete: "off" });
  return el("form", { onsubmit: doe(async e => {
    e.preventDefault();
    if (!i.value.trim()) return;
    await opslaan(i.value); await laad(); document.getElementById(i.id)?.focus();
  }) }, i);
}
function bewerkLabel(soort, item) {
  const wat = soort === "tags" ? "tag" : "categorie", i = el("input", { value: item.name, maxlength: 60, "aria-label": "Naam" });
  toonVenster(el("h2", {}, `Wijzig ${wat}`), i,
    el("p", {}, soort === "tags" ? "Verwijder je deze tag, dan verdwijnt ook de playlist zodra je Playlists bijwerken kiest." : "Verwijder je deze categorie, dan verdwijnen ook alle tags erin. De playlists verdwijnen zodra je Playlists bijwerken kiest."),
    el("div", { class: "knoppen" },
      el("button", { class: "hoofd", onclick: doe(async () => { await api(`${soort}/${item.id}`, { name: i.value }, "PATCH"); sluit(); await laad(); }) }, "Opslaan"),
      el("button", { onclick: doe(async () => { await api(`${soort}/${item.id}`, {}, "DELETE"); sluit(); await laad(); }) }, `Verwijder ${wat}`),
      el("button", { onclick: sluit }, "Annuleren")));
}

/* ---------- lijst (tekent alleen de rijen die in beeld zijn) ---------- */
function filterLijst() {
  const woorden = filter.q.toLowerCase().split(/\s+/).filter(Boolean), test = STATUSSEN[filter.status][1];
  // Tags binnen een categorie: een ervan is genoeg. Tussen categorieen: allemaal nodig.
  const groepen = data.categories.map(c => tagsVan(c.id).map(t => t.id).filter(t => filter.tags.has(t))).filter(g => g.length);
  const zonder = filter.zonder && new Set(tagsVan(filter.zonder).map(t => t.id));
  zichtbaar = data.songs.filter(s => test(s) && woorden.every(w => s.zoek.includes(w))
    && groepen.every(g => g.some(t => s.tags.includes(t))) && !(zonder && s.tags.some(t => zonder.has(t))));
  $("#hoogte").style.height = zichtbaar.length * RIJ + "px";
  $("#aantal").textContent = `${zichtbaar.length} ${zichtbaar.length === 1 ? "nummer" : "nummers"}` + (gekozen.size > 1 ? `, ${gekozen.size} geselecteerd` : "");
  tekenRijen(); tekenLeeg();
}
function tekenRijen() {
  const lijst = $("#lijst"), van = Math.max(0, Math.floor(lijst.scrollTop / RIJ) - 5), tot = Math.min(zichtbaar.length, van + Math.ceil(lijst.clientHeight / RIJ) + 10);
  const tagInfo = new Map(data.tags.map(t => [t.id, t]));
  $("#rijen").style.top = van * RIJ + "px";
  $("#rijen").replaceChildren(...zichtbaar.slice(van, tot).map((s, k) => {
    const i = van + k;
    return el("div", { class: `rij${gekozen.has(s.id) ? " gekozen" : ""}${speler.song?.id === s.id ? " speelt" : ""}`, role: "option", "aria-selected": String(gekozen.has(s.id)),
      onclick: e => kies(i, e), ondblclick: () => speelIndex(i) },
      el("button", { class: "speel", "aria-label": `Speel ${s.title}`, tabindex: -1, disabled: !bron(s), onclick: e => { e.stopPropagation(); speelIndex(i); } }, "▶"),
      el("div", { class: "naam" }, el("div", { class: "titel", title: s.title }, s.title), el("div", { class: "artiest", title: artiest(s) }, artiest(s))),
      el("div", { class: "labels" }, ...s.tags.map(t => tagInfo.get(t)).filter(Boolean).sort((a, b) => a.category_id - b.category_id).map(t => el("span", { class: "label", kleur: kleur(t.category_id) }, t.name))),
      el("div", { class: "status" + (s.status === "niet meer" ? " weg" : "") }, { ja: "Spotify", "niet meer": "Niet meer", nee: s.youtube_url ? "YouTube" : s.local_path ? "Bestand" : "" }[s.status]));
  }));
}
function tekenLeeg() {
  const v = $("#leeg"), ins = data.instellingen;
  v.hidden = zichtbaar.length > 0;
  if (!v.hidden) v.replaceChildren(...(data.songs.length
    ? [el("h2", {}, "Geen nummers met deze filters"), el("p", {}, "Zet een filter uit of pas je zoekopdracht aan."), el("button", { onclick: () => { Object.assign(filter, { status: "alles", zonder: null, q: "" }); filter.tags.clear(); $("#zoek").value = ""; teken(); } }, "Alle filters wissen")]
    : ins.spotify || ins.google
      ? [el("h2", {}, "Nog geen nummers"), el("p", {}, "Haal je Liked Songs en je sheet op."), el("button", { class: "hoofd", onclick: () => $("#sync").click() }, "Synchroniseren")]
      : [el("h2", {}, "Koppel je muziek"), el("p", {}, "Koppel Spotify en je Google Sheet. Daarna staan al je nummers hier bij elkaar en kun je ze taggen."), el("button", { class: "hoofd", onclick: instellingen }, "Koppelen")]));
}
function kies(i, e = {}) {
  const id = zichtbaar[i]?.id;
  if (!id) return;
  if (e.shiftKey) { if (!e.ctrlKey) gekozen.clear(); for (let k = Math.min(i, anker); k <= Math.max(i, anker); k++) if (zichtbaar[k]) gekozen.add(zichtbaar[k].id); }
  else if (e.ctrlKey || e.metaKey) { gekozen.has(id) ? gekozen.delete(id) : gekozen.add(id); anker = i; }
  else { gekozen = new Set([id]); anker = i; }
  cursor = i; filterLijst(); tekenPaneel();
}
let cursor = 0;
$("#lijst").onscroll = tekenRijen; window.onresize = tekenRijen;
$("#lijst").onkeydown = e => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const i = Math.max(0, Math.min(zichtbaar.length - 1, cursor + (e.key === "ArrowDown" ? 1 : -1))), l = $("#lijst");
    if (i * RIJ < l.scrollTop) l.scrollTop = i * RIJ; else if ((i + 1) * RIJ > l.scrollTop + l.clientHeight) l.scrollTop = (i + 1) * RIJ - l.clientHeight;
    kies(i, { shiftKey: e.shiftKey });
  } else if (e.key === "Enter") speelIndex(cursor);
  else if (e.key === "a" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); gekozen = new Set(zichtbaar.map(s => s.id)); filterLijst(); tekenPaneel(); }
};
let zoekTimer;
$("#zoek").oninput = e => { clearTimeout(zoekTimer); zoekTimer = setTimeout(() => { filter.q = e.target.value; $("#lijst").scrollTop = 0; filterLijst(); }, 120); };

/* ---------- paneel rechts: taggen en bewerken ---------- */
function tekenPaneel() {
  const p = $("#paneel"), songs = [...gekozen].map(id => perId.get(id)).filter(Boolean), s = songs[0], ids = songs.map(x => x.id);
  if (!s) return p.replaceChildren(el("h2", {}, "Tags toewijzen"), el("p", {}, "Kies een nummer om het te taggen. Met Shift of Ctrl selecteer je er meer tegelijk."));
  const een = songs.length === 1, delen = [el("h2", {}, een ? s.title : `${songs.length} nummers`)];
  if (een) {
    delen.push(el("p", { class: "onder" }, [artiest(s), s.album, s.year].filter(Boolean).join(", ")));
    if (s.genre_old || s.rating_old) delen.push(el("p", { class: "oud" }, "In je oude lijst: " + [s.genre_old, s.rating_old && `rating ${s.rating_old}`].filter(Boolean).join(", ")));
  }
  if (s.deleted) {
    delen.push(el("button", { class: "hoofd", onclick: doe(async () => { await api("songs/herstel", { songs: ids }); await laad(); }) }, "Terugzetten"));
    return p.replaceChildren(...delen);
  }
  for (const c of data.categories) delen.push(el("fieldset", { kleur: kleur(c.id) }, el("h3", {}, c.name),
    el("div", { class: "keuzes" }, ...tagsVan(c.id).map(t => {
      const n = songs.filter(x => x.tags.includes(t.id)).length, stand = n === songs.length ? "true" : n ? "mixed" : "false";
      return el("button", { "aria-pressed": stand, title: stand === "mixed" ? `${n} van ${songs.length} hebben deze tag` : null, onclick: doe(async () => { await zetTag(songs, t.id, stand !== "true"); }) }, t.name);
    })),
    invoer("Nieuwe tag toewijzen", `paneel-${c.id}`, async naam => { const t = await api("tags", { name: naam, category_id: c.id }); await api("koppel", { songs: ids, tag: t.id, aan: true }); })));
  if (!data.categories.length) delen.push(el("p", {}, "Maak links eerst een categorie, bijvoorbeeld Genre, Mood of Rating."));
  const knoppen = el("div", { class: "knoppen" });
  if (een) {
    const v = {}, veld = (k, naam) => el("label", {}, naam, v[k] = el("input", { value: s[k], autocomplete: "off", spellcheck: "false" }));
    if (s.spotify_id) knoppen.append(el("button", { onclick: () => open(`https://open.spotify.com/track/${s.spotify_id}`) }, "Open in Spotify"));
    else knoppen.append(el("button", { onclick: () => open("https://open.spotify.com/search/" + encodeURIComponent(`${artiest(s)} ${s.title}`)) }, "Zoek op Spotify"));
    delen.push(el("details", {}, el("summary", {}, "Gegevens bewerken"),
      veld("artist", "Artiesten (gescheiden door ;)"), veld("title", "Titel"), veld("original_artist", "Originele artiest"), veld("year", "Jaar"), veld("language", "Taal"), veld("youtube_url", "YouTube-link"),
      el("label", {}, "Lokaal bestand", el("div", { class: "naast" }, v.local_path = el("input", { value: s.local_path }), bladerKnop(v.local_path))),
      el("div", { class: "knoppen" }, el("button", { class: "hoofd", onclick: doe(async () => { await api("songs/" + s.id, Object.fromEntries(Object.entries(v).map(([k, i]) => [k, i.value])), "PATCH"); await laad(); meld("Gegevens opgeslagen"); }) }, "Opslaan"))));
  }
  knoppen.append(el("button", { onclick: () => toonVenster(el("h2", {}, een ? `“${s.title}” verwijderen?` : `${songs.length} nummers verwijderen?`),
    el("p", {}, "Ze verdwijnen uit de app en uit het tabblad Noutuspotify. Je Liked Songs veranderen niet. Via het filter Verwijderd kun je ze terugzetten."),
    el("div", { class: "knoppen" }, el("button", { class: "hoofd", onclick: doe(async () => { await api("songs/verwijder", { songs: ids }); gekozen.clear(); sluit(); await laad(); }) }, "Verwijderen"), el("button", { onclick: sluit }, "Annuleren"))) }, "Verwijderen"));
  const open_ = p.querySelector("details")?.open;
  p.replaceChildren(...delen, knoppen);
  if (open_ && een) p.querySelector("details").open = true;
}
async function zetTag(songs, tag, aan) {
  await api("koppel", { songs: songs.map(s => s.id), tag, aan });
  for (const s of songs) s.tags = aan ? [...new Set([...s.tags, tag])] : s.tags.filter(t => t !== tag);
  teken();
}
const bladerKnop = veld => el("button", { type: "button", onclick: doe(async () => { const r = await api("kies-bestand", {}); if (r.pad) veld.value = r.pad; }) }, "Bladeren");

/* ---------- vensters ---------- */
const venster = $("#venster"), sluit = () => venster.close();
function toonVenster(...inhoud) { venster.replaceChildren(...inhoud); if (!venster.open) venster.showModal(); }
$("#nieuw").onclick = () => {
  const v = {}, veld = (k, n) => el("label", {}, n, v[k] = el("input", { autocomplete: "off" }));
  toonVenster(el("h2", {}, "Nummer toevoegen"), el("p", {}, "Voor muziek die niet op Spotify staat."), veld("artist", "Artiesten (gescheiden door ;)"), veld("title", "Titel"), veld("youtube_url", "YouTube-link"),
    el("label", {}, "Lokaal bestand", el("div", { class: "naast" }, v.local_path = el("input"), bladerKnop(v.local_path))),
    el("div", { class: "knoppen" }, el("button", { class: "hoofd", onclick: async () => {
      try { const r = await api("songs", Object.fromEntries(Object.entries(v).map(([k, i]) => [k, i.value]))); sluit(); gekozen = new Set([r.id]); await laad(); meld("Nummer toegevoegd"); }
      catch (e) { meld(e.message, true); let f = venster.querySelector(".uitleg"); if (!f) venster.append(f = el("p", { class: "uitleg" })); f.textContent = e.message; }
    } }, "Toevoegen"), el("button", { onclick: sluit }, "Annuleren")));
};
function controleer() {
  const m = data.matches[0];
  if (!m) { sluit(); return; }
  const a = perId.get(m.sheet_song), b = perId.get(m.spotify_song), kies = zelfde => doe(async () => { await api("matches/" + m.id, { zelfde }); await laad(); controleer(); });
  const blok = (kop, s) => el("div", {}, kop, el("strong", {}, s.title), artiest(s), el("br"), [s.album, s.year].filter(Boolean).join(", "));
  toonVenster(el("h2", {}, "Is dit hetzelfde nummer?"), el("p", {}, `Nog ${data.matches.length} te controleren.`),
    el("div", { class: "paar" }, blok("Uit je sheet", a), blok("Uit Spotify", b)),
    el("div", { class: "knoppen" }, el("button", { class: "hoofd", onclick: kies(true) }, "Hetzelfde, voeg samen"), el("button", { onclick: kies(false) }, "Verschillend"),
      el("button", { onclick: () => speelSong(b) }, "Luister"), el("button", { onclick: sluit }, "Later verder")));
}
function instellingen() {
  const i = data.instellingen, cid = el("input", { value: i.spotify_client_id || "", spellcheck: "false" }), sheet = el("input", { value: i.sheet || "" }), sleutel = el("input", { type: "file", accept: ".json" });
  const uitleg = el("p", { role: "alert" });
  const bewaar = async () => { await api("instellingen", { spotify_client_id: cid.value, sheet: sheet.value, google_sleutel: sleutel.files[0] ? await sleutel.files[0].text() : "" }); await laad(); };
  const probeer = f => async () => { try { await f(); } catch (e) { uitleg.textContent = e.message; } };
  toonVenster(el("h2", {}, "Instellingen"), el("p", {}, "In LEESMIJ.md staat stap voor stap waar je deze gegevens vindt."),
    el("h3", {}, "Spotify"), el("p", i.spotify ? { class: "goed" } : {}, i.spotify ? "Gekoppeld" : "Nog niet gekoppeld"),
    el("label", {}, "Client ID", cid), el("p", {}, "Redirect URI voor het Spotify-dashboard: ", el("code", {}, i.redirect)),
    el("button", { onclick: probeer(async () => {
      await bewaar(); await api("spotify/login", {}); uitleg.textContent = "Log in via het browservenster dat net is geopend.";
      const t = setInterval(async () => { await laad(); if (data.instellingen.spotify || !venster.open) { clearInterval(t); if (venster.open) instellingen(); } }, 2000);
    }) }, i.spotify ? "Opnieuw inloggen" : "Inloggen bij Spotify"),
    el("h3", {}, "Google Sheet"), el("p", i.google ? { class: "goed" } : {}, i.google ? "Sleutel en sheet ingesteld" : "Nog niet gekoppeld"),
    el("label", {}, "Link naar je sheet", sheet), el("label", {}, "Sleutelbestand van je serviceaccount (.json)", sleutel),
    i.google_email && el("p", {}, "Deel de sheet als bewerker met ", el("code", {}, i.google_email)), uitleg,
    el("div", { class: "knoppen" }, el("button", { class: "hoofd", onclick: probeer(async () => { const eerst = !i.google_email; await bewaar(); if (eerst && data.instellingen.google_email) instellingen(); else { sluit(); meld("Instellingen opgeslagen"); } }) }, "Opslaan"), el("button", { onclick: sluit }, "Sluiten")));
}
$("#open-instellingen").onclick = instellingen;

/* ---------- taken op de achtergrond ---------- */
let laatsteTaak = null;
$("#sync").onclick = doe(async () => { await api("sync", {}); volg(); });
$("#playlists").onclick = doe(async () => { await api("playlists", {}); volg(); });
let volgTimer;
async function volg() {
  clearTimeout(volgTimer);
  let t;
  try { t = await api("taak"); } catch (e) { meld(e.message, true); volgTimer = setTimeout(volg, 5000); return; }
  $("#sync").disabled = $("#playlists").disabled = t.bezig;
  if (t.bezig) meld(t.tekst);
  else if (laatsteTaak !== null && t.nr !== laatsteTaak) {
    meld(t.fout || t.tekst, !!t.fout);
    if (!["INPUT"].includes(document.activeElement?.tagName)) await laad(); else setTimeout(laad, 4000);
  }
  if (!t.bezig) laatsteTaak = t.nr;
  volgTimer = setTimeout(volg, t.bezig ? 600 : 4000);
}

/* ---------- speler: Spotify, YouTube of een bestand op je computer ---------- */
const speler = { song: null, soort: null, rij: [], i: 0, loopt: false, begonnen: false, sdk: null, apparaat: null, yt: null, beurt: 0 };
const ytId = u => (u || "").match(/(?:youtu\.be\/|[?&]v=|\/embed\/|\/shorts\/|\/live\/)([\w-]{11})/)?.[1];
function bron(s) { return s.spotify_id && data.instellingen.spotify ? "spotify" : ytId(s.youtube_url) ? "youtube" : s.local_path ? "bestand" : null; }
function speelIndex(i) { speler.rij = zichtbaar.map(s => s.id); speler.i = i; speelSong(zichtbaar[i]); }
function stap(d) {
  for (let i = speler.i + d; i >= 0 && i < speler.rij.length; i += d) { const s = perId.get(speler.rij[i]); if (s && bron(s)) { speler.i = i; return speelSong(s); } }
}
const speelSong = doe(async s => {
  if (!s) return;
  const soort = bron(s), beurt = ++speler.beurt;
  if (!soort) throw new Error("Dit nummer heeft geen Spotify-koppeling, YouTube-link of bestand om af te spelen.");
  $("#audio").pause(); speler.yt?.stopVideo?.();
  if (speler.soort === "spotify" && soort !== "spotify" && speler.loopt) await api("speler/pauze", {}).catch(() => {});
  Object.assign(speler, { song: s, soort, loopt: true, begonnen: false });
  $("#speler").hidden = false; $("#video").hidden = soort !== "youtube"; $("#tijd").value = 0;
  $("#nu strong").textContent = s.title; $("#nu span").textContent = artiest(s); toonPauze(); tekenRijen();
  try {
    if (soort === "spotify") {
      speler.sdk?.activateElement?.();
      try { await api("speler/speel", { id: s.spotify_id, apparaat: speler.apparaat }); }
      catch (e) { if (!speler.apparaat) throw e; speler.apparaat = null; await api("speler/speel", { id: s.spotify_id }); }
    } else if (soort === "youtube") await speelYoutube(ytId(s.youtube_url), beurt);
    else { $("#audio").src = "/lokaal/" + s.id; await $("#audio").play().catch(e => { if (e.name !== "AbortError") throw new Error("Dit bestand kan niet worden afgespeeld. Controleer of het nog op dezelfde plek staat."); }); }
  } catch (e) { speler.loopt = false; toonPauze(); throw e; }
});
function toonPauze() { $("#pauze").textContent = speler.loopt ? "⏸" : "▶"; $("#pauze").setAttribute("aria-label", speler.loopt ? "Pauzeren" : "Verder spelen"); }
$("#pauze").onclick = doe(async () => {
  if (!speler.song) return;
  const aan = !speler.loopt;
  if (speler.soort === "spotify") await api("speler/" + (aan ? "verder" : "pauze"), {});
  else if (speler.soort === "youtube") aan ? speler.yt.playVideo() : speler.yt.pauseVideo();
  else aan ? await $("#audio").play() : $("#audio").pause();
  speler.loopt = aan; toonPauze();
});
$("#vorige").onclick = () => stap(-1); $("#volgende").onclick = () => stap(1);
$("#audio").onended = () => stap(1);
$("#audio").ontimeupdate = e => { if (speler.soort === "bestand" && e.target.duration) $("#tijd").value = e.target.currentTime / e.target.duration; };

const laadScript = src => new Promise((goed, mis) => document.head.append(el("script", { src, onload: goed, onerror: () => mis(new Error("YouTube is niet bereikbaar. Controleer je internetverbinding.")) })));
async function speelYoutube(id, beurt) {
  if (!window.YT?.Player) {
    const klaar = new Promise(r => window.onYouTubeIframeAPIReady = r);
    await laadScript("https://www.youtube.com/iframe_api"); await klaar;
  }
  if (beurt !== speler.beurt) return;
  if (speler.yt) return speler.yt.loadVideoById(id);
  await new Promise(goed => speler.yt = new YT.Player("yt", { videoId: id, playerVars: { autoplay: 1, origin: location.origin }, events: {
    onReady: e => { e.target.playVideo(); goed(); },
    onStateChange: e => { if (speler.soort !== "youtube") return; if (e.data === 0) stap(1); if (e.data === 1 || e.data === 2) { speler.loopt = e.data === 1; toonPauze(); } },
    onError: () => { meld("Deze video kan niet in de app worden afgespeeld. Open hem op YouTube.", true); speler.loopt = false; toonPauze(); } } }));
}
// Voortgang bijhouden en doorgaan naar het volgende nummer.
setInterval(async () => {
  if (speler.soort === "youtube" && speler.yt?.getDuration) $("#tijd").value = speler.yt.getCurrentTime() / (speler.yt.getDuration() || 1);
  if (speler.soort !== "spotify" || !speler.loopt) return;
  const beurt = speler.beurt;
  try {
    const t = await api("speler");
    if (beurt !== speler.beurt || !speler.loopt) return;
    if (t.speelt) { speler.begonnen = true; $("#tijd").value = t.duur ? t.ms / t.duur : 0; }
    else if (speler.begonnen && (t.ms === 0 || t.ms >= t.duur - 1500)) stap(1);
    else if (speler.begonnen) { speler.loopt = false; toonPauze(); }
  } catch { /* volgende keer opnieuw */ }
}, 3000);
// Speelt Spotify in dit venster af. Lukt dat niet, dan bedient de app je gewone Spotify-app.
window.onSpotifyWebPlaybackSDKReady = () => {
  const p = new Spotify.Player({ name: "Noutuspotify", volume: 0.8, getOAuthToken: cb => api("spotify/token").then(r => cb(r.token)).catch(() => {}) });
  p.addListener("ready", ({ device_id }) => speler.apparaat = device_id);
  p.addListener("not_ready", () => speler.apparaat = null);
  for (const f of ["initialization_error", "authentication_error", "account_error"]) p.addListener(f, () => speler.apparaat = null);
  p.connect(); speler.sdk = p;
};
function startSpotifySpeler() { if (!speler.gevraagd && data.instellingen.spotify) { speler.gevraagd = true; laadScript("https://sdk.scdn.co/spotify-player.js").catch(() => {}); } }

/* ---------- start ---------- */
doe(async () => {
  await laad(); await volg(); startSpotifySpeler(); setInterval(startSpotifySpeler, 5000);
  if (data.instellingen.spotify || data.instellingen.google) { await api("sync", {}); volg(); }
})();
