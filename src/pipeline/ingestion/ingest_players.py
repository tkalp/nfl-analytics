from pathlib import Path
from datetime import datetime, timezone

from gotrue import datetime
from utilities.checksum import sha256_file
from models import IngestResult
import nflreadpy
import uuid
from pipeline.storage import connect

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


def ingest_raw_players(db_path: str, out_dir: str) -> IngestResult:
    out_base = Path(out_dir)
    out_path = out_base / f"players"
    out_path.mkdir(parents=True, exist_ok=True)

    ingested_at = datetime.now(timezone.utc).isoformat()
    parquet_file = out_path / f"pbp.parquet"

    # Pull data (nflverse pbp) via nflreadpy
    df = nflreadpy.load_players().to_pandas()

    df.to_parquet(parquet_file, index=False)
    checksum = sha256_file(parquet_file)

    batch_id = str(uuid.uuid4())
    current_year = datetime.now().year

    with connect(db_path) as conn:
        upsert_batch(
            conn,
            batch_id=batch_id,
            vendor="nflverse",
            dataset="players",
            as_of_date=str(current_year),
            checksum=checksum,
            ingested_at=ingested_at,
        )

    return IngestResult(batch_id=batch_id, parquet_path=str(parquet_file), checksum=checksum)