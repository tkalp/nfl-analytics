from datetime import datetime, timezone
from .storage import connect

IMPACT_VERSION = "epa_v1_qb70_rec30"
IMPACT_METRIC = "EPA"

def compute_impact_score(db_path: str, season: int, impact_version: str = IMPACT_VERSION) -> None:
    with connect(db_path) as conn:
        # Fetch valid PASS/RUSH plays with EPA
        cur = conn.execute(
            """
            SELECT
              game_id,
              play_id,
              play_type,
              epa,
              passer_player_id,
              receiver_player_id,
              rusher_player_id,
              batch_id
            FROM plays_canonical
            WHERE season = ?
              AND epa IS NOT NULL
              AND play_type IN ('PASS','RUSH')
              AND is_valid_play = 1
            """,
            (season,),
        )
        
        plays = cur.fetchall()

        computed_at = datetime.now(timezone.utc).isoformat()
        impact_rows: list[tuple] = []

        for game_id, play_id, play_type, epa, passer_id, receiver_id, rusher_id, batch_id in plays:
            # PASS: 70/30 QB/WR
            if play_type == "PASS":
                if passer_id:
                    impact_rows.append(
                        (game_id, play_id, passer_id, "QB", IMPACT_METRIC, float(epa) * 0.7, impact_version, batch_id, computed_at)
                    )
                if receiver_id:
                    impact_rows.append(
                        (game_id, play_id, receiver_id, "WR", IMPACT_METRIC, float(epa) * 0.3, impact_version, batch_id, computed_at)
                    )

            # RUSH: 100% to rusher (role can be "RUSHER" if you want position-agnostic)
            elif play_type == "RUSH":
                if rusher_id:
                    impact_rows.append(
                        (game_id, play_id, rusher_id, "RUSHER", IMPACT_METRIC, float(epa), impact_version, batch_id, computed_at)
                    )

        conn.executemany(
            """
            INSERT OR REPLACE INTO play_impact (
              game_id, play_id,
              player_id, role,
              impact_metric, impact_value,
              impact_version,
              batch_id,
              computed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            impact_rows,
        )

def compute_season_impact(db_path: str, season: int, impact_version: str = IMPACT_VERSION) -> None:
    with connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT OR REPLACE INTO player_season_impact
            SELECT
            pc.season,
            pi.player_id,
            pi.impact_version,
            COUNT(*) AS plays,
            SUM(pi.impact_value) AS total_epa,
            SUM(pi.impact_value) * 1.0 / COUNT(*) AS epa_per_play,
            SUM(CASE WHEN pi.role = 'QB' THEN pi.impact_value ELSE 0 END) AS qb_epa,
            SUM(CASE WHEN pi.role = 'WR' THEN pi.impact_value ELSE 0 END) AS wr_epa,
            SUM(CASE WHEN pi.role = 'RUSHER' THEN pi.impact_value ELSE 0 END) AS rusher_epa,
            ? AS computed_at,
            MAX(pi.batch_id) AS batch_id
            FROM play_impact pi
            JOIN plays_canonical pc
            ON pc.game_id = pi.game_id AND pc.play_id = pi.play_id
            WHERE pc.season = ?
            GROUP BY pc.season, pi.player_id, pi.impact_version;
            """,
            (datetime.now(timezone.utc).isoformat(), season),
        )
