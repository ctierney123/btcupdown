"""Command line for the public-data collectors."""

import argparse
from datetime import date, timedelta
from pathlib import Path

from btcupdown.config import PAPER_PRESETS, ProjectPaths
from btcupdown.http.json_client import RetryingJsonClient
from btcupdown.parse.time_units import UtcDateWindow
from btcupdown.pipeline.collect_binance import BinanceCollectJob
from btcupdown.pipeline.collect_polymarket import PolymarketCollectJob
from btcupdown.pipeline.result import CollectResult, ConsoleLog
from btcupdown.sources.kalshi.collect import KalshiCollectJob


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run one command. Return 1 when a collect step fails."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "live-binance":
        return run_live(args)
    if args.command == "study":
        from btcupdown.study.runner import run_stage

        return run_stage(args)
    return run_collect(args)


def build_parser() -> argparse.ArgumentParser:
    """Build the collect and live-binance commands."""
    parser = argparse.ArgumentParser(
        prog="btcupdown",
        description="Download public BTC up/down research data.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="Download archived market data")
    collect.add_argument(
        "--source",
        required=True,
        choices=["binance", "polymarket", "kalshi", "all"],
    )
    collect.add_argument("--start", help="Inclusive UTC start date, YYYY-MM-DD")
    collect.add_argument("--end", help="Inclusive UTC end date, YYYY-MM-DD")
    collect.add_argument("--preset", choices=sorted(PAPER_PRESETS))
    collect.add_argument(
        "--horizon",
        default="both",
        choices=["5m", "15m", "both"],
        help="Polymarket horizon. Ignored for Binance and Kalshi.",
    )
    collect.add_argument(
        "--max-markets",
        type=int,
        default=0,
        help="Cap Polymarket trade files and Kalshi candle files. 0 means no cap.",
    )
    collect.add_argument(
        "--include-makers",
        action="store_true",
        help="Also store resting Polymarket wallets.",
    )
    collect.add_argument(
        "--delete-zip",
        action="store_true",
        help="Delete a Binance daily zip after the bars are written.",
    )
    collect.add_argument("--root", default=".", help="Project directory")
    study = commands.add_parser("study", help="Fold cycles and score early detection")
    study.add_argument(
        "stage",
        choices=["panel", "describe", "dev", "lock", "report", "all"],
    )
    study.add_argument("--root", default=".")
    study.add_argument("--rebuild", action="store_true")
    study.add_argument("--skip-probe", action="store_true")
    study.add_argument("--only", default="")
    study.add_argument("--append", action="store_true")
    live = commands.add_parser("live-binance", help="Record live trades and best quotes")
    live.add_argument("--seconds", type=int, default=0, help="Stop after N seconds. 0 runs until interrupted.")
    live.add_argument("--root", default=".")
    return parser


def run_collect(args: argparse.Namespace) -> int:
    """Run the selected archived collectors."""
    window = resolve_window(args)
    paths = ProjectPaths(Path(args.root).resolve())
    log = ConsoleLog()
    result = CollectResult()
    start_day = window.start.date()
    end_day = (window.end_exclusive - timedelta(days=1)).date()
    if args.source in ("binance", "all"):
        job = BinanceCollectJob(paths, log, delete_zip=args.delete_zip)
        result.add(job.run(start_day, end_day))
    if args.source in ("polymarket", "all"):
        horizons = ["5m", "15m"] if args.horizon == "both" else [args.horizon]
        result.add(
            PolymarketCollectJob(paths, log).run(
                horizons, window, args.include_makers, args.max_markets
            )
        )
    if args.source in ("kalshi", "all"):
        client = RetryingJsonClient(min_interval_seconds=0.2)
        result.add(KalshiCollectJob(client, paths, log).run(window, args.max_markets))
    log.info(
        f"done written={result.written} skipped={result.skipped} failed={result.failed}"
    )
    if result.failed:
        return 1
    return 0


def run_live(args: argparse.Namespace) -> int:
    """Record the public Binance stream."""
    import asyncio

    from btcupdown.sources.binance.live_recorder import BinanceLiveRecorder

    paths = ProjectPaths(Path(args.root).resolve())
    recorder = BinanceLiveRecorder(paths, ConsoleLog())
    asyncio.run(recorder.run(args.seconds))
    return 0


def resolve_window(args: argparse.Namespace) -> UtcDateWindow:
    """Build the UTC window from explicit dates or a paper preset.

    Explicit --start and --end win when both are present.
    """
    if args.start and args.end:
        start = date.fromisoformat(args.start)
        end = date.fromisoformat(args.end)
        return UtcDateWindow(start, end)
    if args.preset:
        start, end = PAPER_PRESETS[args.preset]
        return UtcDateWindow(start, end)
    raise SystemExit("Pass --start and --end, or pass --preset.")
