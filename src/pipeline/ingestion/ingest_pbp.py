# src/pipeline/ingest_pbp.py
from __future__ import annotations

from utilities.checksum import sha256_file
from datetime import datetime, timezone
from pathlib import Path
import uuid

import pandas as pd

import nflreadpy  # type: ignore
from pipeline.storage import connect
from models import IngestResult

def upsert_batch(conn, *, batch_id: str, vendor: str, dataset: str, as_of_date: str, checksum: str, ingested_at: str) -> None:
    # if same (vendor,dataset,as_of_date,checksum) already exists, do nothing (idempotent)
    conn.execute(
        """
        INSERT OR IGNORE INTO ingestion_batch
          (batch_id, vendor, dataset, as_of, source_checksum, status, ingested_at)
        VALUES (?, ?, ?, ?, ?, 'INGESTED', ?)
        """,
        (batch_id, vendor, dataset, as_of_date, checksum, ingested_at),
    )

def ingest_pbp_season(db_path: str, season: int, out_dir: str) -> IngestResult:
    out_base = Path(out_dir)
    out_path = out_base / f"season={season}"
    out_path.mkdir(parents=True, exist_ok=True)
    parquet_file = out_path / "pbp.parquet"

    df = nflreadpy.load_pbp(seasons=[season]).to_pandas()

    df.to_parquet(parquet_file, index=False)
    checksum = sha256_file(parquet_file)

    batch_id = str(uuid.uuid4())
    ingested_at = datetime.now(timezone.utc).isoformat()

    with connect(db_path) as conn:
        upsert_batch(
            conn,
            batch_id=batch_id,
            vendor="nflverse",
            dataset="pbp",
            as_of_date=str(season),
            checksum=checksum,
            ingested_at=ingested_at,
        )

    return IngestResult(batch_id=batch_id, season=season, parquet_path=str(parquet_file), checksum=checksum)
