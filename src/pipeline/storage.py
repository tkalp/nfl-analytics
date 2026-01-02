# src/pipeline/storage.py
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional, Tuple

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- Batches = idempotency + lineage
CREATE TABLE IF NOT EXISTS ingestion_batch (
  batch_id         TEXT PRIMARY KEY,        -- uuid
  vendor           TEXT NOT NULL,           -- "nflverse" | etc
  dataset          TEXT NOT NULL,           -- "pbp" | "rosters" | ...
  as_of            TEXT NOT NULL,           -- e.g. "2024" or "2024-01-05"
  source_checksum  TEXT NOT NULL,           -- sha256 of raw artifact you persisted
  status           TEXT NOT NULL DEFAULT 'INGESTED',
  ingested_at      TEXT NOT NULL,           -- ISO timestamp
  UNIQUE (vendor, dataset, as_of, source_checksum)
);

CREATE INDEX IF NOT EXISTS idx_batch_vendor_dataset_asof
  ON ingestion_batch(vendor, dataset, as_of);

-- Raw artifacts: points to the actual raw file(s) on disk (Parquet/JSON/etc)
CREATE TABLE IF NOT EXISTS raw_artifact (
  artifact_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id         TEXT NOT NULL,
  kind             TEXT NOT NULL,           -- "parquet" | "json" | ...
  path             TEXT NOT NULL,           -- local path (later could be s3://...)
  bytes            INTEGER,
  checksum         TEXT NOT NULL,           -- sha256 (usually same as batch checksum)
  created_at       TEXT NOT NULL,
  FOREIGN KEY (batch_id) REFERENCES ingestion_batch(batch_id)
);

CREATE INDEX IF NOT EXISTS idx_raw_artifact_batch
  ON raw_artifact(batch_id);

CREATE TABLE IF NOT EXISTS plays_canonical (
  season INTEGER NOT NULL,
  week INTEGER,
  game_date TEXT,
  game_id TEXT NOT NULL,
  play_id INTEGER NOT NULL,

  posteam TEXT,
  defteam TEXT,

  play_type_raw TEXT,
  play_type TEXT NOT NULL,            -- PASS | RUSH | OTHER

  epa REAL,
  success INTEGER,

  passer_player_id TEXT,
  receiver_player_id TEXT,
  rusher_player_id TEXT,

  penalty INTEGER,
  play_deleted INTEGER,
  aborted_play INTEGER,

  batch_id TEXT NOT NULL,
  loaded_at TEXT NOT NULL,
  is_valid_play INTEGER NOT NULL DEFAULT 0,
  invalid_reasons TEXT NOT NULL DEFAULT '[]',

  PRIMARY KEY (game_id, play_id)
);

CREATE INDEX IF NOT EXISTS idx_plays_canonical_season_week
  ON plays_canonical(season, week);

CREATE INDEX IF NOT EXISTS idx_plays_canonical_players
  ON plays_canonical(passer_player_id, receiver_player_id, rusher_player_id);


-- Attribution rows (derived): one row per (play, entity credited)
CREATE TABLE IF NOT EXISTS play_impact (
  game_id TEXT NOT NULL,
  play_id INTEGER NOT NULL,

  player_id TEXT NOT NULL,
  role TEXT NOT NULL,                 -- QB | WR | RB | OL (later)
  impact_metric TEXT NOT NULL,        -- EPA
  impact_value REAL NOT NULL,

  impact_version TEXT NOT NULL,       -- epa_v1_qb70_rec30
  batch_id TEXT NOT NULL,
  computed_at TEXT NOT NULL,

  PRIMARY KEY (game_id, play_id, player_id, impact_version)
);

CREATE INDEX IF NOT EXISTS idx_attr_season_player
  ON play_impact(game_id, player_id);

CREATE INDEX IF NOT EXISTS idx_play_impact_version_player
  ON play_impact(impact_version, player_id);

CREATE INDEX IF NOT EXISTS idx_play_impact_version_play
  ON play_impact(impact_version, game_id, play_id);

CREATE TABLE IF NOT EXISTS player_season_impact (
  season INTEGER NOT NULL,
  player_id TEXT NOT NULL,
  impact_version TEXT NOT NULL,

  plays INTEGER NOT NULL,
  total_epa REAL NOT NULL,
  epa_per_play REAL NOT NULL,

  qb_epa REAL NOT NULL,
  wr_epa REAL NOT NULL,
  rusher_epa REAL NOT NULL,

  computed_at TEXT NOT NULL,
  batch_id TEXT NOT NULL,

  PRIMARY KEY (season, player_id, impact_version)
);

CREATE INDEX IF NOT EXISTS idx_player_season_impact_version
  ON player_season_impact(impact_version, season);


CREATE TABLE IF NOT EXISTS player_basic_info (
  gsis_id TEXT PRIMARY KEY,
  first_name TEXT,
  last_name TEXT,
  position TEXT,
  height TEXT,
  weight INTEGER,
  birth_date TEXT,
  college TEXT,
  nfl_id TEXT,
  pfr_id TEXT,
  pff_id TEXT
)
"""

@contextmanager
def connect(db_path: str) -> Iterator[sqlite3.Connection]:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db(db_path: str) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA_SQL)

# ---------------------------
# Batch helpers (idempotency)
# ---------------------------

def find_batch_id(
    conn: sqlite3.Connection,
    *,
    vendor: str,
    dataset: str,
    as_of: str,
    source_checksum: str,
) -> Optional[str]:
    row = conn.execute(
        """
        SELECT batch_id
        FROM ingestion_batch
        WHERE vendor = ? AND dataset = ? AND as_of = ? AND source_checksum = ?
        """,
        (vendor, dataset, as_of, source_checksum),
    ).fetchone()
    return str(row["batch_id"]) if row else None

def insert_batch_if_new(
    conn: sqlite3.Connection,
    *,
    batch_id: str,
    vendor: str,
    dataset: str,
    as_of: str,
    source_checksum: str,
    ingested_at: str,
) -> bool:
    """
    Returns True if inserted, False if it already existed (idempotent).
    """
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO ingestion_batch
          (batch_id, vendor, dataset, as_of, source_checksum, status, ingested_at)
        VALUES (?, ?, ?, ?, ?, 'INGESTED', ?)
        """,
        (batch_id, vendor, dataset, as_of, source_checksum, ingested_at),
    )
    return cur.rowcount == 1

def record_raw_artifact(
    conn: sqlite3.Connection,
    *,
    batch_id: str,
    kind: str,
    path: str,
    bytes_size: Optional[int],
    checksum: str,
    created_at: str,
) -> None:
    conn.execute(
        """
        INSERT INTO raw_artifact (batch_id, kind, path, bytes, checksum, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (batch_id, kind, path, bytes_size, checksum, created_at),
    )

def list_batches(conn: sqlite3.Connection, *, vendor: str, dataset: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT *
        FROM ingestion_batch
        WHERE vendor = ? AND dataset = ?
        ORDER BY ingested_at DESC
        """,
        (vendor, dataset),
    ).fetchall()
