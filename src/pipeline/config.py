from dataclasses import dataclass
import os
from dotenv import load_dotenv

load_dotenv()

@dataclass(frozen=True)
class Config:
    db_path: str = os.getenv("DB_PATH", "pipeline.db")

def get_config() -> Config:
    cfg = Config()
    return cfg
