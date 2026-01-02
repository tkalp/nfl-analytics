from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pipeline.storage import connect
import numpy as np
import json

PBP_COLUMNS = [
    "season", "week", "game_date", "game_id", "play_id",
    "posteam", "defteam",
    "play_type",
    "epa", "success",
    "passer_player_id", "receiver_player_id", "rusher_player_id",
    "penalty", "play_deleted", "aborted_play",
    "play", "pass", "rush",   # useful for normalization safety
]


def build_plays_canonical(db_path: str, raw_dir: str, season: int) -> None:
    raw_path = Path(raw_dir) / f"season={season}" / "pbp.parquet"
    df = pd.read_parquet(raw_path, columns=PBP_COLUMNS)

    # Basic normalization
    df = df.rename(columns={
        "play_type": "play_type_raw",
    })

    # Normalize play_type
    df["play_type"] = "OTHER"
    df.loc[df["pass"] == 1, "play_type"] = "PASS"
    df.loc[df["rush"] == 1, "play_type"] = "RUSH"

    # Compute is_valid_play (v1)
    base_valid = (
        (df["play"] == 1) &
        (df["play_deleted"] != 1) &
        (df["aborted_play"] != 1) &
        (df["epa"].notna()) &
        (df["play_type"].isin(["PASS", "RUSH"])) &
        (df["posteam"].notna())
    )

    # Option A: exclude penalties from validity (simple)
    #penalty_excluded = (df["penalty"] == 1)
    df["is_valid_play"] = (base_valid).astype("int64")

    # Optional: track invalid reasons for auditability
    reasons = np.empty(len(df), dtype=object)
    reasons[:] = "[]"

    def add_reason(mask, reason: str):
        nonlocal reasons
        idx = np.where(mask)[0]
        for i in idx:
            arr = json.loads(reasons[i])
            if reason not in arr:
                arr.append(reason)
            reasons[i] = json.dumps(arr)

    add_reason(df["play"] != 1, "not_a_play")
    add_reason(df["play_deleted"] == 1, "deleted")
    add_reason(df["aborted_play"] == 1, "aborted")
    add_reason(df["epa"].isna(), "missing_epa")
    add_reason(~df["play_type"].isin(["PASS", "RUSH"]), "non_offense_play_type")
    add_reason(df["posteam"].isna(), "missing_posteam")
    add_reason(df["penalty"] == 1, "penalty")

    df["invalid_reasons"] = reasons

    batch_id = None
    with connect(db_path) as conn:
        # Get latest batch_id for this season's raw pbp
        cur = conn.execute(
            """
            SELECT batch_id FROM ingestion_batch
            WHERE vendor = 'nflverse' AND dataset = 'pbp' AND as_of = ?
            ORDER BY ingested_at DESC LIMIT 1
            """,
            (str(season),)
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError(f"No ingestion batch found for season {season}")
        batch_id = row[0]

        # Insert into plays_canonical
        loaded_at = datetime.now(timezone.utc).isoformat()
        records = []
        for _, r in df.iterrows():
            records.append((
                r["game_id"],
                r["play_id"],
                r["season"],
                r["week"],
                r["posteam"],
                r["defteam"],
                r["play_type_raw"],
                r["play_type"],
                r["epa"],
                r["success"],
                r["passer_player_id"],
                r["receiver_player_id"],
                r["rusher_player_id"],
                r["penalty"],
                r["play_deleted"],
                r["aborted_play"],
                r['game_date'],
                batch_id,
                loaded_at,
                r["is_valid_play"],
                r["invalid_reasons"],
            ))

        conn.executemany(
            """
            INSERT OR REPLACE INTO plays_canonical (
                game_id, play_id, season, week, posteam, defteam,
                play_type_raw, play_type,
                epa, success,
                passer_player_id, receiver_player_id, rusher_player_id,
                penalty, play_deleted, aborted_play, game_date,
                batch_id, loaded_at, is_valid_play, invalid_reasons
            ) VALUES (?, 
                        ?, ?, ?, ?, ?, 
                        ?, ?, 
                        ?, ?, 
                        ?, ?, ?, 
                        ?, ?, ?, ?,
                        ?, ?, ?, ?)
                """, records
        )
