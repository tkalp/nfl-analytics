from __future__ import annotations
from .storage import connect

def report_season(db_path: str, season: int, impact_version: str) -> str:
    with connect(db_path) as conn:
        # counts
        plays_total = conn.execute(
            "SELECT COUNT(*) AS n FROM plays_canonical WHERE season = ?",
            (season,)
        ).fetchone()["n"]

        plays_valid = conn.execute(
            """
            SELECT COUNT(*) AS n
            FROM plays_canonical
            WHERE season = ?
              AND epa IS NOT NULL
              AND (play_deleted IS NULL OR play_deleted != 1)
              AND (aborted_play IS NULL OR aborted_play != 1)
              AND (penalty IS NULL OR penalty != 1)
            """,
            (season,)
        ).fetchone()["n"]

        impact_rows = conn.execute(
            """
            SELECT COUNT(*) AS n
            FROM play_impact pi
            JOIN plays_canonical pc ON pc.game_id = pi.game_id AND pc.play_id = pi.play_id
            WHERE pc.season = ?
              AND pi.impact_version = ?
            """,
            (season, impact_version)
        ).fetchone()["n"]

        top = conn.execute(
            """
            SELECT
              player_id,
              SUM(impact_value) AS total_impact,
              COUNT(*) AS plays_credited,
              (SUM(impact_value) * 1.0) / COUNT(*) AS impact_per_play
            FROM play_impact pi
            JOIN plays_canonical pc ON pc.game_id = pi.game_id AND pc.play_id = pi.play_id
            WHERE pc.season = ?
              AND pi.impact_version = ?
            GROUP BY player_id
            ORDER BY total_impact DESC
            LIMIT 30
            """,
            (season, impact_version)
        ).fetchall()


        ## Join Player Ids with Names
        top_with_names = []
        for row in top:
            player_row = conn.execute(
                """
                SELECT first_name, last_name
                FROM player_basic_info
                WHERE gsis_id = ?
                """,
                (row["player_id"],)
            ).fetchone()
            first_name = player_row["first_name"] if player_row else "Unknown"
            last_name = player_row["last_name"] if player_row else "Player"
            full_name = f"{first_name} {last_name}"
            top_with_names.append({
                "player_id": row["player_id"],
                "full_name": full_name,
                "total_impact": row["total_impact"],
                "plays_credited": row["plays_credited"],
                "impact_per_play": row["impact_per_play"],
            })

    lines = []
    lines.append(f"=== Season {season} Report ===")
    lines.append(f"plays_canonical total: {plays_total}")
    lines.append(f"plays_valid (v1 filter): {plays_valid}")
    lines.append(f"play_impact rows ({impact_version}): {impact_rows}")
    lines.append("")
    lines.append("Top 30 players by total impact (EPA attribution):")
    lines.append("rank player_name         player_id                total_epa    plays   epa/play")
    for i, r in enumerate(top_with_names, start=1):
        lines.append(f"{i:>4} {r['full_name']:<20}  {r['player_id']:<22}  {r['total_impact']:+9.2f}  {r['plays_credited']:>5}  {r['impact_per_play']:+7.3f}")
    return "\n".join(lines)
