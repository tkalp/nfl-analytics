# NFL Impact Forecasting (V1)

This project builds an **end-to-end data pipeline** for attributing player impact in the NFL using play-by-play data, with an explicit focus on **assumption-driven modeling**, **lineage**, and **versioned metrics**.

V1 answers a simple but foundational question:

> *How do we attribute value to players on a play, knowing the answer is subjective—but still build something defensible, testable, and extensible?*

---

### Why This Exists

Most sports analytics projects jump straight to models.

This project deliberately starts earlier:
- ingestion
- canonicalization
- attribution
- **declared assumptions**
- **metric versioning**

The goal is not to claim truth — it’s to **build a system where truth can evolve**.

---

## High-Level Architecture

```
Raw NFL PBP (nflverse)
↓
Parquet Artifacts (immutable)
↓
Canonical Plays (SQLite)
↓
Play-Level Impact Attribution (versioned)
↓
Season Aggregations / Reporting
```

## Key principles:
- **Idempotent ingestion**
- **Immutable raw data**
- **Explicit impact versions**
- **Reproducible results**

---

## Data Sources

- **Play-by-play**: nflverse (Parquet)
- Future:
  - Rosters
  - Snap counts
  - Contracts / cap data
  - Draft capital

---

## Impact Attribution (V1)

### Metric
- **EPA (Expected Points Added)**

### Attribution Rules (V1)

| Play Type | Attribution |
|----------|------------|
| PASS | 70% QB, 30% Receiver |
| RUSH | 100% Rusher |
| OTHER | Ignored |

This version is stored as:
```
impact_version = "epa_v1_qb70_rec30"
```

These weights are **assumptions**, not claims of truth.

They are:
- consistent
- testable
- versioned
- replaceable

---

## Schema Overview

### `ingestion_batch`
Tracks lineage and idempotency.

### `raw_artifact`
Points to raw Parquet files on disk.

### `plays_canonical`
Normalized play-level table used for all downstream logic.

### `play_impact`
One row per `(play, player, impact_version)`.

Primary key ensures:
- no duplication
- safe re-runs
- version isolation

---

## CLI Usage

```bash
# Initialize database
python -m pipeline.cli init-db

# Ingest play-by-play data
python -m pipeline.cli ingest-pbp --seasons 2023 2024

# Build canonical plays
python -m pipeline.cli build-canonical --seasons 2023 2024

# Compute impact scores (V1)
python -m pipeline.cli compute-impact --seasons 2023 2024

# Full pipeline
python -m pipeline.cli full-run --seasons 2024
```


## Testing Philosophy

Tests focus on invariants, not numbers:

- Impact sums to EPA per play
- Missing players don’t break attribution
- Re-running doesn’t duplicate rows
- Metric versions don’t overwrite each other

```bash
python -m pytest -q
```

## What Comes Next

Planned evolutions:

- Offensive line attribution
- Defensive player impact
- Snap-weighted attribution
- Position-agnostic impact scores
- Multi-year forecasting (5–10 year horizon)

See the accompanying blog post for deeper context and design rationale.

## Disclaimer

This project is not betting advice, not fantasy advice, and not claiming objective truth.

It is an engineering exploration of:

> *How to build analytics systems when assumptions are unavoidable.*
