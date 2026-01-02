from dataclasses import dataclass
from typing import Optional

@dataclass(frozen=True)
class IngestResult:
    batch_id: str
    parquet_path: str
    checksum: str
    season: Optional[int] = None