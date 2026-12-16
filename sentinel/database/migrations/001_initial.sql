CREATE TABLE games (
    platform TEXT NOT NULL, product_id TEXT NOT NULL, title TEXT NOT NULL,
    store_url TEXT NOT NULL, PRIMARY KEY (platform, product_id)
);
CREATE TABLE offers (
    id INTEGER PRIMARY KEY,
    platform TEXT NOT NULL, product_id TEXT NOT NULL, kind TEXT NOT NULL, region TEXT NOT NULL,
    currency TEXT NOT NULL, starts_at TEXT, ends_at TEXT, withdrawn_at TEXT,
    first_seen TEXT NOT NULL, checked_at TEXT NOT NULL, original_minor INTEGER,
    title_fold TEXT NOT NULL, payload TEXT NOT NULL,
    FOREIGN KEY (platform, product_id) REFERENCES games(platform, product_id)
);
CREATE INDEX offers_identity ON offers(platform, product_id, region, currency, kind, id DESC);
CREATE INDEX offers_scope ON offers(region, currency, ends_at, starts_at);
CREATE INDEX offers_seen ON offers(first_seen);
CREATE TABLE offer_history (
    id INTEGER PRIMARY KEY, offer_id INTEGER NOT NULL REFERENCES offers(id),
    created_at TEXT NOT NULL, action TEXT NOT NULL, previous_end TEXT, current_end TEXT
);
CREATE TABLE guilds (guild_id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE users (user_id TEXT PRIMARY KEY, locale TEXT NOT NULL);
CREATE TABLE reminders (
    user_id TEXT NOT NULL REFERENCES users(user_id), offer_id INTEGER NOT NULL REFERENCES offers(id),
    due_at TEXT NOT NULL, queued INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, offer_id)
);
CREATE INDEX reminders_due ON reminders(queued, due_at);
CREATE TABLE outbox (
    id INTEGER PRIMARY KEY, event_key TEXT NOT NULL UNIQUE, action TEXT NOT NULL, guild_id TEXT,
    user_id TEXT, offer_id INTEGER REFERENCES offers(id), locale TEXT NOT NULL, channel_id TEXT,
    created_at TEXT NOT NULL, due_at TEXT NOT NULL, in_flight_at TEXT,
    state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
    uncertain INTEGER NOT NULL DEFAULT 0, message_id TEXT, error TEXT
);
CREATE INDEX outbox_due ON outbox(state, due_at);
CREATE INDEX outbox_publication ON outbox(guild_id, offer_id, action, state);
CREATE TABLE source_state (
    name TEXT NOT NULL, region TEXT NOT NULL, currency TEXT NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY (name, region, currency)
);
CREATE TABLE scans (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, region TEXT NOT NULL, currency TEXT NOT NULL,
    source TEXT NOT NULL, ok INTEGER NOT NULL
);
CREATE INDEX scans_scope ON scans(region, currency, created_at);
CREATE TABLE logs (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, level TEXT NOT NULL, component TEXT NOT NULL,
    message TEXT NOT NULL
);
