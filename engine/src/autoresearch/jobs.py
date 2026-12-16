"""Job backends run a frozen commit on a set of seeds and return metrics.

The run protocol is the same everywhere (local CPU now, Google Cloud Batch
later). The project's ``.autoresearch/project.json`` names an entrypoint,
which the backend calls as::

    <entrypoint> --seed N --splits val[,test] --out metrics.jsonl

Each line of the output is ``{"split": ..., "metric": ..., "value": ...}``;
the last value for a (split, metric) pair wins. Lines for splits that were
not requested are dropped, so a test score can never leak into a discovery run.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from .gitrepo import Repo

MANIFEST = ".autoresearch/project.json"


@dataclass(frozen=True)
class JobSpec:
    commit: str
    seeds: tuple[int, ...]
    splits: tuple[str, ...] = ("val",)


@dataclass
class SeedOutcome:
    seed: int
    ok: bool
    metrics: dict[str, dict[str, float]] = field(default_factory=dict)  # split -> metric -> value
    error: str | None = None
    log_path: str | None = None


class JobBackend(Protocol):
    async def run(self, repo: Repo, spec: JobSpec) -> list[SeedOutcome]: ...

    async def smoke(self, tree: Path) -> tuple[bool, str]:
        """Run a working tree once on seed 0. Returns (ran, log tail); never metrics."""
        ...


def parse_metrics(path: Path, splits: tuple[str, ...]) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {s: {} for s in splits}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec["split"] in result:
            result[rec["split"]][str(rec["metric"])] = float(rec["value"])
    missing = [s for s in splits if not result[s]]
    if missing:
        raise ValueError(f"no metrics reported for split(s): {', '.join(missing)}")
    return result


def job_env() -> dict[str, str]:
    """A minimal environment for experiment code: no cloud or API credentials."""
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
    env.update(
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED="0",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
    )
    return env


class LocalBackend:
    """Runs seeds as subprocesses on this machine."""

    def __init__(self, runs_dir: Path, *, max_parallel: int | None = None, python: str | None = None, timeout: float = 3600.0):
        self.runs_dir = Path(runs_dir).expanduser().resolve()  # jobs run with cwd set to their source dir
        self.max_parallel = max_parallel or max(1, (os.cpu_count() or 2) - 1)
        self.python = python or sys.executable
        self.timeout = timeout
        self._loop: asyncio.AbstractEventLoop | None = None

    def _bind(self) -> None:
        # asyncio primitives belong to one event loop; recreate them per loop.
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._loop = loop
            self._sem = asyncio.Semaphore(self.max_parallel)
            self._export_locks: dict[str, asyncio.Lock] = {}

    async def run(self, repo: Repo, spec: JobSpec) -> list[SeedOutcome]:
        self._bind()
        src = self.runs_dir / spec.commit[:12] / "src"
        async with self._export_locks.setdefault(spec.commit, asyncio.Lock()):
            if not (src / MANIFEST).exists():
                tmp = src.with_name("src.partial")
                shutil.rmtree(tmp, ignore_errors=True)
                repo.export(spec.commit, tmp)
                tmp.rename(src)
        try:
            manifest = json.loads((src / MANIFEST).read_text())
            entry = [str(x) for x in manifest["entrypoint"]]
        except (OSError, KeyError, ValueError) as e:
            return [SeedOutcome(s, False, error=f"bad {MANIFEST}: {e}") for s in spec.seeds]
        if entry[0] in ("python", "python3"):
            entry[0] = self.python
        return list(await asyncio.gather(*(self._run_seed(src, entry, spec, s) for s in spec.seeds)))

    async def smoke(self, tree: Path) -> tuple[bool, str]:
        self._bind()
        work = self.runs_dir / "smoke" / f"{tree.name}-{os.getpid()}-{id(tree)}"
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(tree, work / "src", ignore=shutil.ignore_patterns(".git", "__pycache__"))
        try:
            manifest = json.loads((work / "src" / MANIFEST).read_text())
            # Projects can declare extra arguments that make the smoke run short (e.g. ["--max-steps", "20"]).
            entry = [str(x) for x in manifest["entrypoint"]] + [str(x) for x in manifest.get("smoke_args", [])]
            if entry[0] in ("python", "python3"):
                entry[0] = self.python
            outcome = await self._run_seed(work / "src", entry, JobSpec("smoke", (0,), ("val",)), 0)
            log = Path(outcome.log_path).read_text(errors="replace") if outcome.log_path else ""
            tail = "\n".join(log.strip().splitlines()[-30:])
            return outcome.ok, tail if not outcome.ok else ""
        except (OSError, KeyError, ValueError) as e:
            return False, f"could not start: {e}"
        finally:
            shutil.rmtree(work, ignore_errors=True)

    async def _run_seed(self, src: Path, entry: list[str], spec: JobSpec, seed: int) -> SeedOutcome:
        out_dir = src.parent / f"seed{seed}-{'+'.join(spec.splits)}"
        out_dir.mkdir(parents=True, exist_ok=True)
        out, log = out_dir / "metrics.jsonl", out_dir / "log.txt"
        out.unlink(missing_ok=True)
        args = [*entry, "--seed", str(seed), "--splits", ",".join(spec.splits), "--out", str(out)]
        async with self._sem:
            with open(log, "wb") as fh:
                proc = await asyncio.create_subprocess_exec(
                    *args, cwd=src, stdout=fh, stderr=asyncio.subprocess.STDOUT, env=job_env()
                )
                try:
                    code = await asyncio.wait_for(proc.wait(), self.timeout)
                except TimeoutError:
                    proc.kill()
                    await proc.wait()
                    return SeedOutcome(seed, False, error=f"timed out after {self.timeout:g}s", log_path=str(log))
        if code != 0:
            tail = log.read_text(errors="replace").strip().splitlines()[-1:] or [""]
            return SeedOutcome(seed, False, error=f"exit code {code}: {tail[0]}", log_path=str(log))
        try:
            metrics = parse_metrics(out, spec.splits)
        except (OSError, ValueError, KeyError) as e:
            return SeedOutcome(seed, False, error=f"could not read metrics: {e}", log_path=str(log))
        return SeedOutcome(seed, True, metrics, log_path=str(log))


MetricFn = Callable[[Callable[[str], str], int, str], dict[str, float]]


class FunctionBackend:
    """Computes metrics with a Python function instead of running code.

    ``fn(read_file, seed, split)`` returns ``{metric: value}``; ``read_file``
    reads a file from the commit being run. Used for tests and simulations.
    """

    def __init__(self, fn: MetricFn):
        self.fn = fn
        self.specs: list[JobSpec] = []

    async def run(self, repo: Repo, spec: JobSpec) -> list[SeedOutcome]:
        self.specs.append(spec)
        cache: dict[str, str] = {}

        def read(path: str) -> str:
            if path not in cache:
                cache[path] = repo.show_file(spec.commit, path)
            return cache[path]

        outcomes = []
        for seed in spec.seeds:
            try:
                metrics = {split: dict(self.fn(read, seed, split)) for split in spec.splits}
                outcomes.append(SeedOutcome(seed, True, metrics))
            except Exception as e:  # experiment code failing is data, not an engine error
                outcomes.append(SeedOutcome(seed, False, error=repr(e)))
        await asyncio.sleep(0)
        return outcomes

    async def smoke(self, tree: Path) -> tuple[bool, str]:
        try:
            self.fn(lambda path: (tree / path).read_text(), 0, "val")
            return True, ""
        except Exception as e:
            return False, repr(e)
