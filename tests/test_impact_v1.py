# tests/test_impact_v1.py
from __future__ import annotations

import math
import sqlite3
from sqlite3 import Cursor

from sympy.plotting.textplot import is_valid

from src.pipeline.impact_score import compute_impact_score
from src.pipeline.storage import connect

V1 = "epa_v1_qb70_rec30"

def insert_play(conn: sqlite3.Connection, **kwargs) -> Cursor:
    defaults = dict(
        season=2024,
        week=1,
        game_date="2024-09-01",
        game_id="GAME1",
        play_id=1,
        posteam="KC",
        defteam="BAL",
        play_type_raw="pass",
        play_type="PASS",
        epa=1.0,
        success=1,
        passer_player_id=None,
        receiver_player_id=None,
        rusher_player_id=None,
        penalty=0,
        play_deleted=0,
        aborted_play=0,
        batch_id="BATCH1",
        loaded_at="2025-01-01T00:00:00+00:00",
        is_valid_play=True
    )
    defaults.update(kwargs)

    return conn.execute(
        """
        INSERT OR REPLACE INTO plays_canonical (
          season, week, game_date, game_id, play_id,
          posteam, defteam,
          play_type_raw, play_type,
          epa, success,
          passer_player_id, receiver_player_id, rusher_player_id,
          penalty, play_deleted, aborted_play,
          batch_id, loaded_at, is_valid_play
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            defaults["season"], defaults["week"], defaults["game_date"], defaults["game_id"], defaults["play_id"],
            defaults["posteam"], defaults["defteam"],
            defaults["play_type_raw"], defaults["play_type"],
            defaults["epa"], defaults["success"],
            defaults["passer_player_id"], defaults["receiver_player_id"], defaults["rusher_player_id"],
            defaults["penalty"], defaults["play_deleted"], defaults["aborted_play"],
            defaults["batch_id"], defaults["loaded_at"], defaults["is_valid_play"],
        ),
    )

def fetch_impacts(db_path: str):
    with connect(db_path) as conn:
        return conn.execute("SELECT * FROM play_impact ORDER BY player_id").fetchall()

def sum_impact_for_play(db_path: str, game_id: str, play_id: int, version: str) -> float:
    with connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(impact_value), 0.0) AS s
            FROM play_impact
            WHERE game_id = ? AND play_id = ? AND impact_version = ?
            """,
            (game_id, play_id, version),
        ).fetchone()
        return float(row["s"])

def test_pass_attribution_sums_to_epa(db_path: str):
    with connect(db_path) as conn:
        curs = insert_play(
            conn,
            game_id="G1", 
            play_id=10,
            play_type="PASS",
            epa=2.0,
            passer_player_id="QB1",
            receiver_player_id="WR1",
            is_valid_play=True
        )

    compute_impact_score(db_path, season=2024, impact_version=V1)

    total = sum_impact_for_play(db_path, "G1", 10, V1)
    assert math.isclose(total, 2.0, rel_tol=0, abs_tol=1e-9)

def test_rush_attribution_sums_to_epa(db_path: str):
    with connect(db_path) as conn:
        insert_play(
            conn,
            game_id="G1", play_id=11,
            play_type="RUSH",
            epa=1.25,
            rusher_player_id="RB1",
        )

    compute_impact_score(db_path, season=2024, impact_version=V1)

    total = sum_impact_for_play(db_path, "G1", 11, V1)
    assert math.isclose(total, 1.25, rel_tol=0, abs_tol=1e-9)

def test_pass_missing_receiver_only_qb(db_path: str):
    with connect(db_path) as conn:
        insert_play(
            conn,
            game_id="G2", play_id=20,
            play_type="PASS",
            epa=1.0,
            passer_player_id="QB2",
            receiver_player_id=None,
        )

    compute_impact_score(db_path, season=2024, impact_version=V1)

    impacts = fetch_impacts(db_path)
    assert len(impacts) == 1
    assert impacts[0]["player_id"] == "QB2"

def test_pass_missing_passer_only_receiver(db_path: str):
    with connect(db_path) as conn:
        insert_play(
            conn,
            game_id="G2", play_id=21,
            play_type="PASS",
            epa=1.0,
            passer_player_id=None,
            receiver_player_id="WR2",
        )

    compute_impact_score(db_path, season=2024, impact_version=V1)

    impacts = fetch_impacts(db_path)
    assert len(impacts) == 1
    assert impacts[0]["player_id"] == "WR2"

def test_idempotent_rerun_does_not_duplicate_rows(db_path: str):
    with connect(db_path) as conn:
        insert_play(
            conn,
            game_id="G3", play_id=30,
            play_type="PASS",
            epa=3.0,
            passer_player_id="QB3",
            receiver_player_id="WR3",
        )

    compute_impact_score(db_path, season=2024, impact_version=V1)
    first = fetch_impacts(db_path)

    compute_impact_score(db_path, season=2024, impact_version=V1)
    second = fetch_impacts(db_path)

    assert len(first) == len(second)
    assert [(r["game_id"], r["play_id"], r["player_id"], r["impact_version"]) for r in first] == \
           [(r["game_id"], r["play_id"], r["player_id"], r["impact_version"]) for r in second]

def test_versions_do_not_overwrite_each_other(db_path: str):
    with connect(db_path) as conn:
        insert_play(
            conn,
            game_id="G4",
            play_id=40,
            play_type="PASS",
            epa=1.0,
            passer_player_id="QB4",
            receiver_player_id="WR4",
        )

    compute_impact_score(db_path, season=2024, impact_version="vA")
    compute_impact_score(db_path, season=2024, impact_version="vB")

    with connect(db_path) as conn:
        nA = conn.execute("SELECT COUNT(*) AS n FROM play_impact WHERE impact_version='vA'").fetchone()["n"]
        nB = conn.execute("SELECT COUNT(*) AS n FROM play_impact WHERE impact_version='vB'").fetchone()["n"]

    assert nA == 2
    assert nB == 2
