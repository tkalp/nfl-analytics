# src/pipeline/cli.py
from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass
from typing import Sequence

from pipeline.config import get_config
from pipeline.storage import init_db
from pipeline.ingestion import ingest_pbp_season, ingest_raw_players

from pipeline.canonical import build_plays_canonical, build_players_canonical
from pipeline.impact_score import compute_impact_score, compute_season_impact
from pipeline.reporting import report_season

DEFAULT_IMPACT_VERSION = "epa_v1_qb70_rec30"


@dataclass(frozen=True)
class CliConfig:
    db_path: str
    verbose: bool


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s %(message)s")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="nfl-pipeline")
    parser.add_argument("--db", dest="db_path", default=None, help="Path to SQLite DB (overrides config).")
    parser.add_argument("--verbose", action="store_true")

    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db")

    ingest = sub.add_parser("ingest-pbp")
    ingest.add_argument("--seasons", nargs="+", type=int, required=True)
    ingest.add_argument("--out", default="data/raw/pbp")

    canon = sub.add_parser("build-canonical")
    canon.add_argument("--seasons", nargs="+", type=int, required=True)
    canon.add_argument("--raw", default="data/raw/pbp")

    compute = sub.add_parser("compute-impact")
    compute.add_argument("--seasons", nargs="+", type=int, required=True)
    compute.add_argument("--impact-version", default=DEFAULT_IMPACT_VERSION)

    rep = sub.add_parser("report")
    rep.add_argument("--season", type=int, required=True)
    rep.add_argument("--impact-version", default=DEFAULT_IMPACT_VERSION)

    full = sub.add_parser("full-run")
    full.add_argument("--seasons", nargs="+", type=int, required=True)
    full.add_argument("--raw", default="data/raw/pbp")
    full.add_argument("--out", default="data/raw/pbp")
    full.add_argument("--impact-version", default=DEFAULT_IMPACT_VERSION)

    return parser.parse_args(argv)


def resolve_cfg(args: argparse.Namespace) -> CliConfig:
    cfg = get_config()
    db_path = args.db_path or cfg.db_path
    return CliConfig(db_path=db_path, verbose=bool(args.verbose))


def cmd_init_db(cfg: CliConfig) -> int:
    init_db(cfg.db_path)
    logging.info("Initialized DB at %s", cfg.db_path)
    return 0


def cmd_ingest_pbp(cfg: CliConfig, seasons: list[int], out_dir: str) -> int:
    init_db(cfg.db_path)
    for season in seasons:
        logging.info("Ingesting PBP season=%s -> %s", season, out_dir)
        ingest_pbp_season(cfg.db_path, season=season, out_dir=out_dir)

    ingest_raw_players(cfg.db_path, out_dir=out_dir)
    logging.info("PBP ingestion complete.")
    return 0


def cmd_build_canonical(cfg: CliConfig, seasons: list[int], raw_dir: str) -> int:
    init_db(cfg.db_path)
    for season in seasons:
        logging.info("Building canonical plays season=%s from %s", season, raw_dir)
        build_plays_canonical(cfg.db_path, raw_dir=raw_dir, season=season)
    logging.info("Canonical plays built.")
    return 0


def cmd_compute_impact(cfg: CliConfig, seasons: list[int], impact_version: str) -> int:
    init_db(cfg.db_path)
    for season in seasons:
        logging.info("Computing impact season=%s version=%s", season, impact_version)
        compute_impact_score(cfg.db_path, season=season, impact_version=impact_version)
        compute_season_impact(cfg.db_path, season=season, impact_version=impact_version)
    logging.info("Impact computation complete.")
    return 0


def cmd_report(cfg: CliConfig, season: int, impact_version: str) -> int:
    init_db(cfg.db_path)
    print(report_season(cfg.db_path, season=season, impact_version=impact_version))
    return 0


def cmd_full_run(cfg: CliConfig, seasons: list[int], raw_dir: str, out_dir: str, impact_version: str) -> int:
    init_db(cfg.db_path)
    ingest_raw_players(cfg.db_path, out_dir=out_dir)
    build_players_canonical(cfg.db_path, raw_dir=out_dir)
    for season in seasons:
        logging.info("=== Full run season=%s ===", season)
        ingest_pbp_season(cfg.db_path, season=season, out_dir=out_dir)
        build_plays_canonical(cfg.db_path, raw_dir=raw_dir, season=season)
        compute_impact_score(cfg.db_path, season=season, impact_version=impact_version)
        compute_season_impact(cfg.db_path, season=season, impact_version=impact_version)
        print(report_season(cfg.db_path, season=season, impact_version=impact_version))
    logging.info("Full pipeline run complete.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = resolve_cfg(args)
    setup_logging(cfg.verbose)

    try:
        if args.cmd == "init-db":
            return cmd_init_db(cfg)
        if args.cmd == "ingest-pbp":
            return cmd_ingest_pbp(cfg, seasons=args.seasons, out_dir=args.out)
        if args.cmd == "build-canonical":
            return cmd_build_canonical(cfg, seasons=args.seasons, raw_dir=args.raw)
        if args.cmd == "compute-impact":
            return cmd_compute_impact(cfg, seasons=args.seasons, impact_version=args.impact_version)
        if args.cmd == "report":
            return cmd_report(cfg, season=args.season, impact_version=args.impact_version)
        if args.cmd == "full-run":
            return cmd_full_run(cfg, seasons=args.seasons, raw_dir=args.raw, out_dir=args.out, impact_version=args.impact_version)

        logging.error("Unknown command: %s", args.cmd)
        return 2
    except Exception:
        logging.exception("Command failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
