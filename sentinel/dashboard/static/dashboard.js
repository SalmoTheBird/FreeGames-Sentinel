const PAGES = {
  overview: ["Übersicht", "Betriebszustand und aktuelle Gratis-Angebote."],
  feed: ["Live Feed", "Verifizierte Angebote durchsuchen und zum Store wechseln."],
  sources: ["Datenquellen", "Erreichbarkeit, Abrufe und Fehler der Spieleplattformen."],
  settings: ["Server-Einstellungen", "Kanäle, Rollen und Benachrichtigungen pro Discord-Server."],
  analytics: ["Analytics", "Angebotsverlauf, geschätzte Ersparnis und Scan-Ergebnisse."],
  logs: ["Systemprotokoll", "Ereignisse und Fehler aus dem laufenden Betrieb. Aktualisiert sich alle 15 Sekunden."],
};

const PLATFORMS = {
  steam: "Steam", epic: "Epic Games Store", gog: "GOG", ubisoft: "Ubisoft Connect",
  ea: "EA App", itch: "itch.io", "itch.io": "itch.io", microsoft: "Microsoft Store",
  xbox: "Xbox", playstation: "PlayStation Store", nintendo: "Nintendo eShop",
  fanatical: "Fanatical", humble: "Humble Bundle", prime: "Prime Gaming",
  prime_gaming: "Prime Gaming", amazon: "Prime Gaming", amazon_prime_gaming: "Prime Gaming",
};

const KINDS = {
  free_to_keep: "Dauerhaft behalten", free_weekend: "Gratis-Wochenende",
  free_trial: "Testversion", free_to_play: "Free-to-play", free_dlc: "Gratis-DLC",
  free_demo: "Demo", giveaway: "Giveaway", subscription_reward: "Abo-Prämie",
  upcoming: "Kommend",
};

const SCANNER = {
  healthy: ["Betriebsbereit", "ok"], ok: ["Betriebsbereit", "ok"],
  operational: ["Betriebsbereit", "ok"], ready: ["Betriebsbereit", "ok"],
  degraded: ["Eingeschränkter Betrieb", "warn"], partial: ["Eingeschränkter Betrieb", "warn"],
  failed: ["Scanbetrieb fehlgeschlagen", "error"], error: ["Scanbetrieb fehlgeschlagen", "error"],
  down: ["Scanbetrieb ausgefallen", "error"], unhealthy: ["Scanbetrieb ausgefallen", "error"],
  offline: ["Scanbetrieb ausgefallen", "error"], stalled: ["Scanbetrieb blockiert", "error"],
  stale: ["Scanbetrieb überfällig", "error"], scanning: ["Scan läuft", "blue"],
  starting: ["Wartet auf den ersten Scan", "blue"], waiting: ["Wartet auf den ersten Scan", "blue"],
  booting: ["Wartet auf den ersten Scan", "blue"], warming_up: ["Wartet auf den ersten Scan", "blue"],
  disabled: ["Deaktiviert", ""],
};

const SOURCE = {
  healthy: ["Erreichbar", "ok"], ok: ["Erreichbar", "ok"], success: ["Erreichbar", "ok"],
  ready: ["Erreichbar", "ok"], degraded: ["Eingeschränkt", "warn"],
  stale: ["Überfällig", "warn"], error: ["Fehler", "error"], failed: ["Fehler", "error"],
  offline: ["Nicht erreichbar", "error"], timeout: ["Zeitüberschreitung", "error"],
  open: ["Schutzpause", "warn"], circuit_open: ["Schutzpause", "warn"],
  backoff: ["Wiederholpause", "warn"], rate_limited: ["Abfragelimit", "warn"],
  disabled: ["Deaktiviert", ""], unavailable: ["Nicht verfügbar", ""],
  experimental: ["Experimentell", "warn"], idle: ["Wartet", ""],
  pending: ["Wartet", ""], waiting: ["Wartet", ""], never: ["Wartet", ""],
  unknown: ["Wartet", ""], blocked: ["Zugriff blockiert", "error"],
};

const IMAGE_DOMAINS = [
  "steamstatic.com", "steamusercontent.com", "akamaihd.net", "steampowered.com",
  "epicgames.com", "unrealengine.com", "images.ctfassets.net", "gog.com", "gog-statics.com",
  "itch.zone", "itch.io", "fanatical.com", "humblebundle.com",
  "playstation.com", "playstation.net", "xbox.com", "microsoft.com",
  "microsoftstore.com", "nintendo.com", "nintendo.net", "primegaming.com",
];
const LOG_LEVELS = {
  ERROR: ["Fehler", "error"], WARNING: ["Warnung", "warn"],
  INFO: ["Information", "blue"], DEBUG: ["Debug", ""],
};
const ALERTS = {
  notify_upcoming: "Kommende Angebote",
  notify_end24: "24 Stunden vor Ablauf",
  notify_end1: "Eine Stunde vor Ablauf",
  notify_extended: "Verlängerungen",
  mark_expired: "Beiträge bei Ablauf aktualisieren",
  weekly: "Wöchentliche Zusammenfassung",
  reminders: "Persönliche Erinnerungen",
  enabled: "Benachrichtigungen aktiv",
};

const byId = (id) => document.getElementById(id);
const panel = byId("panel");
const n = new Intl.NumberFormat("de-AT");
const displayNumber = (value) => n.format(Number(value ?? 0));
const platformName = (id) => PLATFORMS[id] ?? id;
let runtime = null;
let zone = "Europe/Vienna";
let page = "";
let instance = 0;
let requestGeneration = 0;
let poll = 0;
let lastRead = 0;
let busy = false;
let activeOffset = 0;

function el(tag, text = null, className = "") {
  const element = document.createElement(tag);
  if (text !== null && text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function empty(message) {
  return el("div", message, "empty");
}

function pill(label, tone = "") {
  return el("span", label, ("pill " + tone).trim());
}

function stateLabel(states, value) {
  return states[value] ?? [value ? String(value).replaceAll("_", " ") : "Unbekannt", ""];
}

function safeUrl(value, image = false) {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password) return null;
    if (image && !IMAGE_DOMAINS.some((domain) => url.hostname === domain || url.hostname.endsWith("." + domain))) {
      return null;
    }
    return url.href;
  } catch {
    return null;
  }
}

function formattedDate(value, short = false) {
  const date = new Date(value);
  if (!value || !Number.isFinite(date.getTime())) return "—";
  return new Intl.DateTimeFormat("de-AT", {
    timeZone: zone, dateStyle: short ? "short" : "medium", timeStyle: "short",
  }).format(date);
}

function asTime(value, short = false) {
  if (!value) return el("span", "—");
  const element = el("time", formattedDate(value, short));
  element.dateTime = value;
  return element;
}

function duration(seconds) {
  const remaining = Math.max(0, Math.floor(seconds));
  const parts = [[86400, "T"], [3600, "Std."], [60, "Min."]]
    .map(([unit, label], index) => {
      const amount = index === 0 ? Math.floor(remaining / unit) : Math.floor(remaining / unit) % (index === 1 ? 24 : 60);
      return amount ? amount + " " + label : "";
    }).filter(Boolean);
  return parts.slice(0, 2).join(" ") || remaining + " Sek.";
}

function updateTimers() {
  const now = Date.now();
  panel.querySelectorAll("time[data-countdown]").forEach((time) => {
    const seconds = Math.ceil((Date.parse(time.dateTime) - now) / 1000);
    time.textContent = seconds > 0 ? time.dataset.countdown + " " + duration(seconds) : time.dataset.after;
  });
  const uptime = byId("uptime");
  if (uptime && runtime) {
    const seconds = Number(runtime.uptime_seconds) + (now - lastRead) / 1000;
    uptime.textContent = duration(seconds);
  }
}

function price(value, currency) {
  try {
    const format = new Intl.NumberFormat("de-AT", {style: "currency", currency});
    return format.format(value / (10 ** format.resolvedOptions().maximumFractionDigits));
  } catch {
    return n.format(value / 100) + " " + currency;
  }
}

async function api(path, options = {}) {
  const response = await fetch(path, {cache: "no-store", ...options});
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    if (typeof data?.detail === "string") throw new Error(data.detail);
    if (Array.isArray(data?.detail)) {
      const fields = data.detail.map((detail) => detail.loc?.at(-1)).filter(Boolean);
      throw new Error("Bitte Eingaben prüfen (" + [...new Set(fields)].join(", ") + ").");
    }
    throw new Error("Dashboard-Anfrage fehlgeschlagen (" + response.status + ").");
  }
  return response.json();
}

function setRuntime(state) {
  runtime = state;
  lastRead = Date.now();
  if (state.timezone) zone = state.timezone;
  const region = byId("region");
  region.textContent = [state.region, state.currency, zone].filter(Boolean).join(" · ");
  region.hidden = false;
}

function setConnection(good, error = "") {
  byId("connection-dot").className = "connection-dot " + (good ? "ok" : "error");
  byId("connection-label").textContent = good ? "Dashboard verbunden" : "Dashboard-Anfrage fehlgeschlagen";
  byId("error").textContent = error;
  byId("error").hidden = !error;
}

function metric(title, value, note = "") {
  const card = el("article", null, "metric");
  card.append(el("div", title, "card-label"), el("strong", value));
  if (note) card.append(el("p", note));
  return card;
}

function offerCard(offer) {
  const card = el("article", null, "offer");
  const cover = el("div", null, "offer-thumb");
  cover.dataset.platform = offer.platform;

  const image = safeUrl(offer.image_url, true);
  if (image) {
    const img = el("img");
    img.alt = "";
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.addEventListener("error", () => img.remove(), {once: true});
    img.src = image;
    cover.append(img);
  }
  cover.append(pill(platformName(offer.platform), "blue"));
  const body = el("div", null, "offer-body");
  const title = el("h3", offer.title);
  if (offer.edition) title.append(el("small", offer.edition));
  const meta = el("div", null, "offer-meta");
  meta.append(pill(KINDS[offer.kind] ?? offer.kind, offer.kind === "free_to_keep" ? "ok" : ""));
  if (offer.current_minor !== null && offer.current_minor !== undefined) {
    const prices = el("span", null, "offer-price");
    if (offer.original_minor > offer.current_minor) prices.append(el("s", price(offer.original_minor, offer.currency)));
    prices.append(document.createTextNode(price(offer.current_minor, offer.currency)));
    meta.append(prices);
  }
  body.append(title, meta);
  if (offer.subscription) body.append(el("p", "Abo erforderlich: " + offer.subscription, "muted"));
  const future = offer.starts_at && Date.parse(offer.starts_at) > Date.now();
  const boundary = future ? offer.starts_at : offer.ends_at;
  if (boundary) {
    const frame = el("p", null, "offer-time muted");
    const time = asTime(boundary);
    time.title = formattedDate(boundary);
    time.dataset.countdown = future ? "Start in" : "Endet in";
    time.dataset.after = future ? "Angebotsbeginn erreicht" : "Abgelaufen";
    frame.append(time);
    body.append(frame);
  }
  const link = safeUrl(offer.url);
  if (link) {
    const anchor = el("a", "Store öffnen ↗");
    anchor.href = link;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    anchor.setAttribute("aria-label", offer.title + " im Store öffnen (neuer Tab)");
    body.append(anchor);
  }
  card.append(cover, body);
  return card;
}

function sourceStatus(source) {
  const value = source.state;
  if (!source.enabled && !["unavailable", "experimental"].includes(value)) return ["Deaktiviert", ""];
  return stateLabel(SOURCE, value);
}

function renderOverview({runtime: state, stats, recent}) {
  setRuntime(state);
  const [label, tone] = stateLabel(SCANNER, state.state);
  const scanner = byId("scanner-state");
  scanner.textContent = label;
  scanner.dataset.tone = tone;
  byId("scanner-detail").textContent = state.last_scan_at
    ? "Letzter Scan am " + formattedDate(state.last_scan_at)
    : "Noch kein Scan abgeschlossen.";
  const next = byId("next-scan");
  if (state.next_scan_at) {
    const time = asTime(state.next_scan_at);
    time.dataset.countdown = "In";
    time.dataset.after = "Jetzt fällig";
    time.title = formattedDate(state.next_scan_at);
    next.replaceChildren(time);
  } else {
    next.textContent = "Nicht geplant";
  }
  const discord = state.discord_connected ? ["Verbunden", "ok"] : state.discord_enabled ? ["Getrennt", "error"] : ["Deaktiviert", ""];
  byId("discord-state").replaceChildren(pill(...discord));
  const guildCount = state.discord_guilds?.length ?? 0;
  byId("discord-detail").textContent = state.discord_connected
    ? guildCount + " Server registriert"
    : state.discord_enabled ? "Automatische Nachrichten warten auf eine Verbindung." : "Der Scanner läuft eigenständig.";
  const active = state.sources.filter((source) => source.enabled);
  const successful = active.filter((source) => sourceStatus(source)[1] === "ok").length;
  const failed = active.some((source) => sourceStatus(source)[1] === "error");
  const sourceTone = successful && successful === active.length ? "ok" : failed ? (successful ? "warn" : "error") : "blue";
  byId("source-facts").replaceChildren(
    pill(successful + " / " + active.length + " Quellen erreichbar", sourceTone),
  );
  byId("metrics").replaceChildren(
    metric("Aktive Gratis-Angebote", displayNumber(stats.active)),
    metric("Heute gefunden", displayNumber(stats.found_today), "Seit 00:00 UTC"),
    metric("Erfasste Angebote", displayNumber(stats.total)),
    metric("Potenzielle Ersparnis", price(stats.savings_minor ?? 0, state.currency), "Gratis-Vollversionen und Giveaways"),
  );
  const fallback = empty("Derzeit sind keine aktiven Angebote für diese Region gespeichert. Neue Treffer erscheinen nach der nächsten erfolgreichen Prüfung.");
  byId("recent").replaceChildren(...(recent.length ? recent.map(offerCard) : [fallback]));
}

function table(headers, rows, label) {
  const frame = el("div", null, "table-frame");
  frame.tabIndex = 0;
  frame.setAttribute("role", "region");
  frame.setAttribute("aria-label", label);
  const grid = el("table");
  const head = grid.createTHead().insertRow();
  for (const header of headers) {
    const column = el("th", header);
    column.scope = "col";
    head.append(column);
  }
  const body = grid.createTBody();
  for (const row of rows) {
    const target = body.insertRow();
    for (const value of row) target.insertCell().append(value ?? "—");
  }
  frame.append(grid);
  return frame;
}

function renderSources(data) {
  setRuntime(data);
  const rows = data.sources.map((source) => {
    const name = el("strong", source.name);
    name.append(el("small", source.platforms.map(platformName).join(", ")));
    const duration = Number.isFinite(source.elapsed_ms) ? displayNumber(Math.round(source.elapsed_ms)) + " ms" : "—";
    const results = el("div");
    results.append(asTime(source.last_success_at, true));
    if (source.last_checked_at) results.append(el("small", "Versuch " + formattedDate(source.last_checked_at, true)));
    const issue = source.error ? el("div", source.error, "error-text") : "—";
    return [name, pill(...sourceStatus(source)), duration, results, displayNumber(source.count), asTime(source.next_check_at, true), issue];
  });
  byId("source-content").replaceChildren(rows.length
    ? table(["Quelle", "Status", "Antwortzeit", "Letzter Erfolg", "Treffer", "Nächste Abfrage", "Hinweis"], rows, "Status aller Datenquellen")
    : empty("Es sind keine Datenquellen registriert."));
}

function option(value, label) {
  const item = el("option", label);
  item.value = value;
  return item;
}

function addOptions(select, values) {
  for (const [value, label] of values) select.append(option(value, label));
}

function pager(container, payload, draw) {
  const actions = [];
  if (payload.offset > 0) {
    const prev = el("button", "← Zurück", "button secondary");
    prev.type = "button";
    prev.addEventListener("click", () => draw(Math.max(0, payload.offset - payload.page_size)));
    actions.push(prev);
  }
  if (payload.more) {
    const next = el("button", "Weiter →", "button secondary");
    next.type = "button";
    next.addEventListener("click", () => draw(payload.offset + payload.page_size));
    actions.push(next);
  }
  container.replaceChildren(...actions);
  container.hidden = !actions.length;
}

function debounce(callback, wait = 280) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => callback(...args), wait);
  };
}

function platformOptions(sources) {
  const ids = [...new Set(sources.flatMap((source) => source.platforms))];
  return ids.sort((a, b) => platformName(a).localeCompare(platformName(b), "de")).map((id) => [id, platformName(id)]);
}

function setupFeed() {
  addOptions(byId("feed-kind"), Object.entries(KINDS));
  addOptions(byId("feed-platform"), platformOptions(runtime?.sources ?? []));
  const view = instance;
  const update = () => {
    if (view === instance) load();
  };
  byId("feed-search").addEventListener("input", debounce(update));
  for (const id of ["feed-platform", "feed-kind", "feed-state"]) byId(id).addEventListener("change", update);
}
function rangeText(offset, count, label) {
  return count ? (offset + 1) + "–" + (offset + count) + " " + label : "Keine " + label;
}

async function loadFeed(offset) {
  const entries = {
    query: byId("feed-search").value.trim(),
    platform: byId("feed-platform").value,
    kind: byId("feed-kind").value,
    status: byId("feed-state").value,
    offset: String(offset),
  };
  return api("/api/feed?" + new URLSearchParams(Object.entries(entries).filter(([, value]) => value)));
}

function renderFeed(data) {
  const cards = data.offers.map(offerCard);
  byId("feed-count").textContent = rangeText(data.offset, cards.length, "Angebote");
  byId("feed-results").replaceChildren(...(cards.length ? cards : [empty("Keine Angebote für diese Auswahl gefunden.")]));
  pager(byId("feed-pager"), data, (offset) => load({offset}));
}

function setupLogs() {
  const view = instance;
  const update = () => {
    if (view === instance) load();
  };
  byId("log-search").addEventListener("input", debounce(update));
  byId("log-level").addEventListener("change", update);
}

async function loadLogs(offset) {
  const params = new URLSearchParams({offset: String(offset)});
  const level = byId("log-level").value;
  const query = byId("log-search").value.trim();
  if (level) params.set("level", level);
  if (query) params.set("query", query);
  return api("/api/logs?" + params);
}

function renderLogs(data) {
  const rows = data.entries.map((entry) => [
    asTime(entry.created_at, true), pill(...stateLabel(LOG_LEVELS, entry.level)),
    entry.component, el("div", entry.message, "log-message"),
  ]);
  byId("log-count").textContent = rangeText(data.offset, rows.length, "Ereignisse");
  byId("log-results").replaceChildren(rows.length ? table(["Zeitpunkt", "Stufe", "Quelle", "Ereignis"], rows, "Systemprotokoll") : empty("Keine passenden Protokolleinträge."));
  pager(byId("log-pager"), data, (offset) => load({offset}));
}

function group(title, fields) {
  const section = el("section", null, "card");
  section.append(el("h2", title), fields);
  return section;
}

function barGraph(title, series, label, describe = "Angebote") {
  const chart = el("div", null, "bar-list");
  const max = Math.max(1, ...series.map((item) => item.count));
  for (const entry of series) {
    const row = el("div", null, "bar-row");
    const bar = el("meter", null, "bar-track");
    bar.max = max;
    bar.value = entry.count;
    bar.setAttribute("aria-hidden", "true");
    row.append(el("span", label(entry)), bar, el("strong", displayNumber(entry.count)));
    chart.append(row);
  }
  const body = el("div");
  body.append(series.length ? el("p", describe, "figure-meta") : el("p", "Noch keine Einträge.", "figure-meta"), chart);
  return group(title, body);
}

function renderAnalytics(stats) {
  byId("analysis-metrics").replaceChildren(
    metric("Angebote insgesamt", displayNumber(stats.total)),
    metric("Geschätzte Gesamtersparnis", price(stats.savings_minor ?? 0, runtime?.currency ?? "EUR")),
    metric("Erfolgreiche Abrufe", displayNumber(stats.scan_success)),
    metric("Fehlgeschlagene Abrufe", displayNumber(stats.scan_error)),
  );
  const days = [...stats.per_day].sort((a, b) => b.period.localeCompare(a.period)).slice(0, 14);
  const months = [...stats.per_month].sort((a, b) => b.period.localeCompare(a.period)).slice(0, 12);
  byId("analysis-graphs").replaceChildren(
    barGraph("Angebote nach Plattform", stats.per_platform, (entry) => platformName(entry.platform)),
    barGraph("Angebote nach Tag", days, (entry) => entry.period, "Letzte 14 Tage mit erfassten Angeboten · UTC"),
    barGraph("Angebote nach Monat", months, (entry) => entry.period, "Letzte 12 Monate mit erfassten Angeboten · UTC"),
    barGraph("Quellenabrufe", [{period: "Erfolgreich", count: stats.scan_success}, {period: "Fehlerhaft", count: stats.scan_error}], (entry) => entry.period, "Seit Beginn der Aufzeichnung"),
  );
}

function formLabel(title, field, wide = false) {
  const label = el("label", title, wide ? "wide" : "");
  label.append(field);
  return label;
}

function formInput(settings, key, props = {}) {
  const input = el("input");
  Object.assign(input, {name: key, value: settings[key] ?? "", ...props});
  return input;
}

function formSelect(settings, key, choices) {
  const select = el("select");
  select.name = key;
  addOptions(select, choices);
  select.value = settings[key];
  return select;
}

function checklist(name, choices, checked) {
  const box = el("div", null, "checks");
  for (const [value, title] of choices) {
    const field = el("input");
    Object.assign(field, {type: "checkbox", name, value, checked: checked.has(value)});
    const label = el("label");
    label.append(field, document.createTextNode(title));
    box.append(label);
  }
  return box;
}

function buildSettingsForm(guild, sources) {
  const cfg = guild.settings;
  const form = el("form", null, "settings-form");
  const grid = el("div", null, "settings-grid");
  const server = el("div", null, "form-fields");
  server.append(
    formLabel("Sprache des Bots", formSelect(cfg, "language", [["de", "Deutsch"], ["en", "Englisch"]])),
    formLabel("Nachrichtendesign", formSelect(cfg, "design", [["rich", "Ausführlich"], ["compact", "Kompakt"]])),
    formLabel("Region (Ländercode)", formInput(cfg, "region", {required: true, maxLength: 2, pattern: "[A-Za-z]{2}"})),
    formLabel("Währung (ISO-Code)", formInput(cfg, "currency", {required: true, maxLength: 3, pattern: "[A-Za-z]{3}"})),
    formLabel("IANA-Zeitzone", formInput(cfg, "timezone", {required: true, maxLength: 64, placeholder: "Europe/Vienna"}), true),
  );
  const destination = el("div", null, "form-fields");
  for (const [key, title] of [["channel_id", "Benachrichtigungskanal-ID"], ["role_id", "Optionale Rollen-ID"]]) {
    const hint = key === "role_id" ? "Ohne Rolle" : "Kein Kanal gewählt";
    destination.append(formLabel(title, formInput(cfg, key, {inputMode: "numeric", maxLength: 20, pattern: "[1-9][0-9]{0,19}", placeholder: hint}), true));
  }
  destination.append(el("p", "In Discord den Entwicklermodus aktivieren und im Kontextmenü die Kanal- oder Rollen-ID kopieren.", "muted wide"));
  const available = sources.filter((source) => !["unavailable", "experimental"].includes(source.state) || source.enabled);
  const platforms = platformOptions([...available, {platforms: cfg.platforms ?? []}]);
  const alerts = checklist("alerts", Object.entries(ALERTS), new Set(Object.keys(ALERTS).filter((key) => cfg[key])));
  const terms = el("textarea", (cfg.blacklist ?? []).join("\n"));
  terms.name = "blacklist";
  terms.rows = 7;
  terms.maxLength = 10_099;
  grid.append(
    group("Sprache und Markt", server), group("Discord-Ziel", destination),
    group("Plattformen", platforms.length ? checklist("platforms", platforms, new Set(cfg.platforms)) : empty("Keine Datenquellen verfügbar.")),
    group("Angebotstypen", checklist("kinds", Object.entries(KINDS), new Set(cfg.kinds))),
    group("Benachrichtigungen", alerts), group("Blacklist", formLabel("Ein Begriff pro Zeile", terms)),
  );
  const actions = el("div", null, "form-actions");
  const save = el("button", "Einstellungen speichern", "button primary");
  save.type = "submit";
  const status = el("p", null, "notice");
  status.setAttribute("role", "status");
  status.hidden = true;
  actions.append(save, status);
  form.append(grid, actions);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(form);
    const values = {
      language: data.get("language"),
      design: data.get("design"),
      timezone: data.get("timezone"),
      region: data.get("region").toUpperCase(),
      currency: data.get("currency").toUpperCase(),
      channel_id: data.get("channel_id") || null,
      role_id: data.get("role_id") || null,
      platforms: data.getAll("platforms"),
      kinds: data.getAll("kinds"),
      blacklist: [...new Set(terms.value.split(/\r?\n/).map((term) => term.trim()).filter(Boolean))],
    };
    for (const key of Object.keys(ALERTS)) values[key] = data.getAll("alerts").includes(key);
    const patch = Object.fromEntries(Object.entries(values).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(cfg[key])));
    if (!Object.keys(patch).length) {
      status.hidden = false;
      status.className = "notice";
      status.textContent = "Keine Änderungen.";
      return;
    }
    save.disabled = true;
    try {
      guild.settings = await api("/api/settings/" + encodeURIComponent(guild.id), {
        method: "PATCH",
        headers: {"Content-Type": "application/json", "X-Sentinel-Request": "dashboard"},
        body: JSON.stringify(patch),
      });
      Object.assign(cfg, guild.settings);
      status.className = "notice success";
      status.textContent = "Einstellungen gespeichert.";
    } catch (error) {
      status.className = "notice error";
      status.textContent = error.message;
    } finally {
      status.hidden = false;
      save.disabled = false;
    }
  });
  return form;
}

function renderSettings({guilds, runtime: state}) {
  const picker = byId("guild-picker");
  const selected = picker.value;
  picker.replaceChildren();
  picker.disabled = !guilds.length;
  addOptions(picker, guilds.length ? guilds.map((guild) => [guild.id, guild.name ?? "Server " + guild.id]) : [["", "Keine Server verfügbar"]]);
  if (guilds.some((guild) => guild.id === selected)) picker.value = selected;
  const draw = () => {
    const guild = guilds.find((item) => item.id === picker.value);
    byId("settings-content").replaceChildren(guild ? buildSettingsForm(guild, state.sources) : empty("Sobald der Bot einem Discord-Server beitritt oder Server-Einstellungen gespeichert wurden, erscheint der Server hier."));
  };
  picker.onchange = draw;
  draw();
}

async function load({offset = 0, silent = false} = {}) {
  const current = page;
  const generation = ++requestGeneration;
  const view = instance;
  if (!silent) byId("loading").hidden = false;
  byId("refresh").disabled = true;
  busy = true;
  try {
    if (!runtime && !["overview", "sources", "settings"].includes(current)) {
      const state = await api("/api/sources");
      if (view !== instance || generation !== requestGeneration) return;
      setRuntime(state);
      if (current === "feed" && byId("feed-platform").options.length === 1) {
        addOptions(byId("feed-platform"), platformOptions(state.sources));
      }
    }
    const custom = {feed: loadFeed, logs: loadLogs}[current];
    const data = custom ? await custom(offset) : await api("/api/" + current);
    if (view !== instance || generation !== requestGeneration) return;
    if (current === "settings") setRuntime(data.runtime);
    const render = {overview: renderOverview, feed: renderFeed, sources: renderSources, settings: renderSettings, analytics: renderAnalytics, logs: renderLogs}[current];
    render(data);
    activeOffset = offset;
    setConnection(true);
    updateTimers();
  } catch (error) {
    if (view === instance && generation === requestGeneration) setConnection(false, error.message);
  } finally {
    if (view === instance && generation === requestGeneration) {
      busy = false;
      byId("loading").hidden = true;
      byId("refresh").disabled = false;
    }
  }
}

function route(focus = true) {
  const fragment = location.hash.slice(1);
  if (fragment === "content" && page) return;
  const target = Object.hasOwn(PAGES, fragment) ? fragment : "overview";
  if (page === target) return;
  page = target;
  instance++;
  activeOffset = 0;
  const [title, subtitle] = PAGES[page];
  byId("page-title").textContent = title;
  byId("page-subtitle").textContent = subtitle;
  byId("crumb-page").textContent = title;
  document.title = title + " · FreeGames Sentinel";
  document.querySelectorAll("nav [data-page]").forEach((link) => {
    if (link.dataset.page === page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  panel.replaceChildren(byId(page).content.cloneNode(true));
  if (page === "feed") setupFeed();
  if (page === "logs") setupLogs();
  if (focus) byId("page-title").focus();
  clearInterval(poll);
  const intervals = {overview: 30_000, sources: 30_000, logs: 15_000};
  if (intervals[page]) {
    poll = setInterval(() => {
      if (!document.hidden && !busy && (page !== "logs" || activeOffset === 0)) load({silent: true});
    }, intervals[page]);
  }
  load();
}

byId("refresh").addEventListener("click", () => load({offset: activeOffset}));
window.addEventListener("hashchange", () => route());
setInterval(updateTimers, 1000);
route(false);
