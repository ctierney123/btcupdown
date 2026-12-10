"""Run the study in stages.

Set the thread cap before numeric libraries load.
The panel stage reads one Binance day at a time.
The model stage reads the compact panel only.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import argparse
import json
from pathlib import Path

from btcupdown.config import ProjectPaths

STUDY_VERSION = "2026-12-08a"

TASKS = (
    {
        "name": "5m_point_legacy",
        "horizon": "5m",
        "regime": "point",
        "label_mode": "legacy",
        "split_mode": "locked",
        "full_grid_rf": True,
    },
    {
        "name": "5m_twap60_legacy",
        "horizon": "5m",
        "regime": "twap60",
        "label_mode": "legacy",
        "split_mode": "locked",
        "full_grid_rf": False,
    },
    {
        "name": "5m_twap60_settlement",
        "horizon": "5m",
        "regime": "twap60",
        "label_mode": "settlement",
        "split_mode": "locked",
        "full_grid_rf": False,
    },
    {
        "name": "5m_twap30_legacy",
        "horizon": "5m",
        "regime": "twap30",
        "label_mode": "legacy",
        "split_mode": "internal",
        "full_grid_rf": False,
    },
    {
        "name": "5m_twap30_settlement",
        "horizon": "5m",
        "regime": "twap30",
        "label_mode": "settlement",
        "split_mode": "internal",
        "full_grid_rf": False,
    },
    {
        "name": "15m_point_legacy",
        "horizon": "15m",
        "regime": "point",
        "label_mode": "legacy",
        "split_mode": "locked",
        "full_grid_rf": False,
    },
    {
        "name": "15m_twap60_legacy",
        "horizon": "15m",
        "regime": "twap60",
        "label_mode": "legacy",
        "split_mode": "locked",
        "full_grid_rf": False,
    },
    {
        "name": "15m_twap60_settlement",
        "horizon": "15m",
        "regime": "twap60",
        "label_mode": "settlement",
        "split_mode": "locked",
        "full_grid_rf": False,
    },
    {
        "name": "5m_point_residual",
        "horizon": "5m",
        "regime": "point",
        "label_mode": "residual",
        "split_mode": "locked",
        "full_grid_rf": False,
    },
    {
        "name": "5m_twap60_residual",
        "horizon": "5m",
        "regime": "twap60",
        "label_mode": "residual",
        "split_mode": "locked",
        "full_grid_rf": False,
    },
    {
        "name": "15m_twap60_residual",
        "horizon": "15m",
        "regime": "twap60",
        "label_mode": "residual",
        "split_mode": "locked",
        "full_grid_rf": False,
    },
)

TRANSFERS = (
    ("5m_point_legacy", "minute"),
    ("5m_twap60_legacy", "minute"),
    ("15m_point_legacy", "minute"),
    ("15m_twap60_legacy", "minute"),
)


def run_stage(args: argparse.Namespace) -> int:
    """Run one study stage, or every stage in order."""
    paths = ProjectPaths(Path(args.root).resolve())
    paths.reports_dir.mkdir(parents=True, exist_ok=True)
    paths.study_dir.mkdir(parents=True, exist_ok=True)
    stage = args.stage
    if stage in ("panel", "all"):
        _panel(paths, args.rebuild, args.skip_probe)
    if stage in ("describe", "all"):
        _describe(paths)
    if stage in ("dev", "all"):
        _develop(paths, args.only, args.append)
    if stage in ("lock", "all"):
        _lock(paths)
    if stage in ("report", "all"):
        _report(paths)
    return 0


def _panel(paths: ProjectPaths, rebuild: bool, skip_probe: bool) -> None:
    """Probe P3, then fold the full history when the panel is missing."""
    from btcupdown.study.panel_build import PanelBuilder

    builder = PanelBuilder(paths)
    if not skip_probe:
        builder.probe_p3()
    target = paths.study_dir / "cycles_5m.parquet"
    if target.exists() and not rebuild:
        print("panel exists, skip fold", flush=True)
        return
    builder.build()


def _describe(paths: ProjectPaths) -> None:
    """Write ex-post rates. Refuse a P3 panel that does not match the clock."""
    from btcupdown.study.descriptive import DescriptiveReport
    from btcupdown.study.library import StudyLibrary

    library = StudyLibrary(paths)
    library.load()
    report = DescriptiveReport(
        library.frames["5m"],
        library.scores["5m"],
        library.catalog["5m"],
        library.live["5m"],
    )
    replication = report.replication()
    _gate(replication)
    payload = {
        "version": STUDY_VERSION,
        "replication": replication,
        "horizons": [
            DescriptiveReport(
                library.frames[horizon],
                library.scores[horizon],
                library.catalog[horizon],
                library.live[horizon],
            ).build()
            for horizon in ("5m", "15m")
        ],
    }
    _write(paths.reports_dir / "descriptive.json", payload)
    print(
        f"P3 p90={replication['p3_pi_p90']:.4f} "
        f"end_to_body={replication['p3_end_to_body']:.3f}",
        flush=True,
    )


def _develop(paths: ProjectPaths, only: str, append: bool) -> None:
    """Run the validation horse race. The locked window is not scored.

    --only limits the tasks.
    --append keeps the other tasks already stored in dev_metrics.json.
    """
    from btcupdown.study.library import StudyLibrary
    from btcupdown.study.race import OccurrenceRace

    names = [part for part in only.split(",") if part]
    chosen = [task for task in TASKS if not names or task["name"] in names]
    library = StudyLibrary(paths)
    library.load()
    tasks = []
    for task in chosen:
        horizon = task["horizon"]
        race = OccurrenceRace(
            library.frames[horizon], library.scores[horizon], library.history[horizon]
        )
        tasks.append(race.development(task))
    path = paths.reports_dir / "dev_metrics.json"
    if append and path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))
        if previous.get("version") != STUDY_VERSION:
            raise SystemExit("dev metrics version does not match this code")
        by_name = {row["name"]: row for row in previous["tasks"]}
        for row in tasks:
            by_name[row["name"]] = row
        tasks = [by_name[task["name"]] for task in TASKS if task["name"] in by_name]
    _write(path, {"version": STUDY_VERSION, "tasks": tasks})


def _lock(paths: ProjectPaths) -> None:
    """Score the validation winners once on the later window."""
    from btcupdown.study.library import StudyLibrary
    from btcupdown.study.race import OccurrenceRace

    dev = json.loads((paths.reports_dir / "dev_metrics.json").read_text(encoding="utf-8"))
    if dev.get("version") != STUDY_VERSION:
        raise SystemExit("dev metrics version does not match this code")
    library = StudyLibrary(paths)
    library.load()
    by_name = {row["name"]: row for row in dev["tasks"]}
    locked = []
    transfers = []
    for task in TASKS:
        payload = by_name[task["name"]]
        if payload.get("skipped") or not payload.get("candidates"):
            continue
        horizon = task["horizon"]
        race = OccurrenceRace(
            library.frames[horizon], library.scores[horizon], library.history[horizon]
        )
        locked.append(race.locked(task, payload))
    for source_name, target in TRANSFERS:
        task = next(row for row in TASKS if row["name"] == source_name)
        payload = by_name[source_name]
        if payload.get("skipped") or not payload.get("candidates"):
            continue
        horizon = task["horizon"]
        race = OccurrenceRace(
            library.frames[horizon], library.scores[horizon], library.history[horizon]
        )
        transfers.append(race.transfer(task, payload, target))
    _write(
        paths.reports_dir / "locked_metrics.json",
        {"version": STUDY_VERSION, "tasks": locked, "transfers": transfers},
    )


def _report(paths: ProjectPaths) -> None:
    """Write the single HTML page from the saved JSON files."""
    from btcupdown.study.report_page import ReportPage

    page = ReportPage(paths.reports_dir)
    out = page.write()
    print(f"wrote {out}", flush=True)


def _gate(replication: dict) -> None:
    """Stop when the stored P3 panel does not match the known clock."""
    if replication.get("p3_cycles") != 16128:
        raise SystemExit(f"P3 cycle count is {replication.get('p3_cycles')}")
    p90 = replication.get("p3_pi_p90")
    if p90 is None or not 10.0 <= p90 <= 25.0:
        raise SystemExit(f"P3 p90 is {p90}")


def _write(path: Path, payload: dict) -> None:
    """Write JSON that the report page can read."""
    from btcupdown.study.jsonutil import to_jsonable

    path.write_text(json.dumps(to_jsonable(payload), indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """Parse a study stage and run it."""
    parser = argparse.ArgumentParser(prog="btcupdown study")
    parser.add_argument(
        "stage",
        choices=["panel", "describe", "dev", "lock", "report", "all"],
    )
    parser.add_argument("--root", default=".")
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--skip-probe", action="store_true")
    parser.add_argument("--only", default="")
    parser.add_argument("--append", action="store_true")
    return run_stage(parser.parse_args(argv))
