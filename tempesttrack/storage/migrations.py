"""Every change of the database structure, in order. Released steps are never edited: add a new one.

Metadata from services lives in titles, title_names, title_genres, external_ids, episodes and
relations. Everything that belongs to the user lives in entries, history, lists, list_items and
settings. Refreshing metadata never touches the second group.

Ids are random and rows carry their time of change and deletion, so that a later synchronisation
between devices can merge them.
"""

STEPS: list[str] = [
    """
    CREATE TABLE titles (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('anime', 'manga', 'tv', 'movie')),
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        year INTEGER, start_date TEXT, end_date TEXT, release_status TEXT, format TEXT, country TEXT,
        units INTEGER, volumes INTEGER, runtime INTEGER, studio TEXT, site_score INTEGER,
        cover_url TEXT, banner_url TEXT, cover_file TEXT,
        next_season INTEGER, next_unit INTEGER, next_at TEXT, page_url TEXT,
        source TEXT NOT NULL,      -- the service of the metadata, or 'manual'
        fetched_at TEXT,
        created_at TEXT NOT NULL
    );
    CREATE INDEX titles_kind ON titles (kind);
    CREATE TABLE title_names (
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE,
        name TEXT NOT NULL, folded TEXT NOT NULL,
        PRIMARY KEY (title_id, name)
    );
    CREATE INDEX title_names_folded ON title_names (folded);
    CREATE TABLE title_genres (
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE, genre TEXT NOT NULL,
        PRIMARY KEY (title_id, genre)
    );
    CREATE TABLE external_ids (
        provider TEXT NOT NULL, kind TEXT NOT NULL, external_id TEXT NOT NULL,
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE,
        PRIMARY KEY (provider, kind, external_id)
    );
    CREATE INDEX external_ids_title ON external_ids (title_id);
    CREATE TABLE episodes (
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE,
        season INTEGER NOT NULL, number INTEGER NOT NULL,
        name TEXT NOT NULL DEFAULT '', air_date TEXT, runtime INTEGER,
        PRIMARY KEY (title_id, season, number)
    );
    CREATE TABLE relations (
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE,
        provider TEXT NOT NULL, external_id TEXT NOT NULL, kind TEXT NOT NULL,
        name TEXT NOT NULL, relation TEXT NOT NULL, cover_url TEXT,
        PRIMARY KEY (title_id, provider, kind, external_id)
    );

    CREATE TABLE entries (
        title_id TEXT PRIMARY KEY REFERENCES titles ON DELETE CASCADE,
        status TEXT NOT NULL CHECK (status IN ('current', 'completed', 'paused', 'dropped', 'planned')),
        progress INTEGER NOT NULL DEFAULT 0,
        volumes INTEGER NOT NULL DEFAULT 0,
        rating INTEGER CHECK (rating BETWEEN 1 AND 100),
        notes TEXT NOT NULL DEFAULT '',
        favorite INTEGER NOT NULL DEFAULT 0,
        repeats INTEGER NOT NULL DEFAULT 0,
        rewatching INTEGER NOT NULL DEFAULT 0,
        round INTEGER NOT NULL DEFAULT 0,          -- which run through the title the progress belongs to
        started TEXT, completed TEXT,
        edits TEXT NOT NULL DEFAULT '{}',          -- corrections of the metadata by the user, as JSON
        added_at TEXT NOT NULL, updated_at TEXT NOT NULL, progressed_at TEXT, deleted_at TEXT
    );
    CREATE TABLE history (
        id TEXT PRIMARY KEY,
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE,
        unit TEXT NOT NULL CHECK (unit IN ('episode', 'chapter', 'movie')),
        season INTEGER,                            -- only for shows with a known list of episodes
        first INTEGER NOT NULL, last INTEGER NOT NULL,
        round INTEGER NOT NULL DEFAULT 0,
        at TEXT,                                   -- NULL: the user knows that, but not when
        created_at TEXT NOT NULL
    );
    CREATE INDEX history_title ON history (title_id, round);
    CREATE INDEX history_at ON history (at);
    CREATE TABLE lists (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        cover_title_id TEXT REFERENCES titles ON DELETE SET NULL,
        layout TEXT NOT NULL DEFAULT 'grid', position INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE list_items (
        list_id TEXT NOT NULL REFERENCES lists ON DELETE CASCADE,
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE,
        position INTEGER NOT NULL, added_at TEXT NOT NULL,
        PRIMARY KEY (list_id, title_id)
    );
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

    CREATE TABLE sync_links (
        service TEXT NOT NULL,
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE,
        remote_id TEXT NOT NULL,
        base_local TEXT NOT NULL, base_remote TEXT NOT NULL,   -- both sides after the last sync, as JSON
        synced_at TEXT NOT NULL,
        PRIMARY KEY (service, title_id)
    );
    CREATE TABLE cache (key TEXT PRIMARY KEY, body TEXT NOT NULL, at REAL NOT NULL);
    """,
    """
    -- Videos in the folders of the user. They can be found again at any time, so this is not part of a backup.
    CREATE TABLE video_files (
        path TEXT PRIMARY KEY, size INTEGER NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('film', 'episode', 'other')),
        title TEXT NOT NULL, key TEXT NOT NULL, year INTEGER,
        season INTEGER NOT NULL, first INTEGER NOT NULL, last INTEGER NOT NULL
    );
    -- Files that the user chose for a title. Empty: the title has none.
    CREATE TABLE video_links (
        title_id TEXT PRIMARY KEY REFERENCES titles ON DELETE CASCADE,
        files TEXT NOT NULL, shift INTEGER NOT NULL DEFAULT 0
    );
    """,
    """
    -- Releases that the user is told about. "spot" is "3", "2:3" with a season, "start", or "at" and the time.
    CREATE TABLE alerts (
        title_id TEXT NOT NULL REFERENCES titles ON DELETE CASCADE,
        spot TEXT NOT NULL, at TEXT NOT NULL, told_at TEXT,
        PRIMARY KEY (title_id, spot)
    );
    """,
    # Came out with 1.4.0 before the sync with TempestPlayer was finished, and stays for the libraries it updated.
    """
    -- What was watched in TempestPlayer, but belongs to no title of the library yet. Waits for the user.
    CREATE TABLE player_waiting (
        kind TEXT NOT NULL CHECK (kind IN ('film', 'episode')), title TEXT NOT NULL, key TEXT NOT NULL, year INTEGER,
        season INTEGER NOT NULL, number INTEGER NOT NULL, finished INTEGER NOT NULL, at TEXT,
        PRIMARY KEY (kind, key, season, number)
    );
    -- What the user answered. Without a title: it is not for the library.
    CREATE TABLE player_links (
        kind TEXT NOT NULL, key TEXT NOT NULL, season INTEGER NOT NULL,
        title_id TEXT REFERENCES titles ON DELETE CASCADE, shift INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (kind, key, season)
    );
    """,
    """
    -- Titles that TempestRead follows online and that AniList does not know, by TempestRead's key for them.
    CREATE TABLE read_links (
        key TEXT PRIMARY KEY,
        title_id TEXT REFERENCES titles ON DELETE CASCADE
    );
    """,
    """
    -- When a service was last asked for the related titles. Not part of a backup: it is simply asked again.
    CREATE TABLE relations_checked (
        title_id TEXT PRIMARY KEY REFERENCES titles ON DELETE CASCADE,
        at TEXT NOT NULL
    );
    INSERT INTO relations_checked
        SELECT id, coalesce(fetched_at, created_at) FROM titles WHERE id IN (SELECT title_id FROM relations);
    """,
    """
    -- The user's other devices that sync directly with this one, see devices/. Not part of a backup.
    CREATE TABLE devices (
        id TEXT PRIMARY KEY, name TEXT NOT NULL,
        address TEXT, port INTEGER,                -- only on the phone: where the computer is
        paired_at TEXT NOT NULL, synced_at TEXT,
        library TEXT, base BLOB                    -- only on the computer: what both had after the last sync
    );
    """,
]
