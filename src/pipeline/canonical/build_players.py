from pathlib import Path

import pandas as pd
from pipeline.storage import connect

PLAYER_COLS = [
    "gsis_id",
    "first_name",
    "common_first_name",
    "last_name",
    "position",
    "height",
    "weight",
    "birth_date",
    "college_name",
    "nfl_id",
    "pfr_id",
    "pff_id",
]


def build_players_canonical(db_path: str, raw_dir: str) -> None:
    raw_path = Path(raw_dir) / f"players" / "pbp.parquet"
    df = pd.read_parquet(raw_path, columns=PLAYER_COLS)

    ## Ensure first name is common_first_name if available
    df["first_name"] = df["common_first_name"].combine_first(df["first_name"])
    df = df.drop(columns=["common_first_name"])

    with connect(db_path) as conn:
        df.to_sql("player_basic_info", conn, if_exists="replace", index=False)
