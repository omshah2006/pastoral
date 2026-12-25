"""Job backends run a frozen commit on a set of seeds and return metrics.

The run protocol is the same everywhere (local CPU now, Google Cloud Batch
later). The project's ``.autoresearch/project.json`` names an entrypoint,
which the backend calls as::

    <entrypoint> --seed N --splits val[,test] --out metrics.jsonl

Each line of the output is ``{"split": ..., "metric": ..., "value": ...}``;
the last value for a (split, metric) pair wins. Lines for splits that were
not requested are dropped, so a test score can never leak into a discovery run.

On macOS each run is boxed in by the system sandbox (``sandbox-exec``):

* It can write only to its own output folder (and its own temporary folder
  inside it). Runs that may see held-back data can't leave a copy anywhere a
  later run could read it.
* It can't read anything in the engine's home folder except its own exported
  code and output: not the database (which holds held-back results), not other
  runs, and not the project's held-back folder, unless the run is one that is
  allowed to see it (replications in open-ended projects, and test scoring).
  Those runs get its path in ``AUTORESEARCH_HELDOUT``.
* It gets a project cache it can read and write (``AUTORESEARCH_CACHE``, with
  ``XDG_CACHE_HOME``, ``HF_HOME`` and ``TORCH_HOME`` pointed inside it), for
  downloaded models and datasets. Runs that may see held-back data get a
  separate cache, so nothing they write reaches an ordinary run.
* With ``"network": false`` in the manifest, it has no network.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from .gitrepo import Repo

MANIFEST = ".autoresearch/project.json"
RUN_POINTER = ".autoresearch/run.json"  # written by the platform: {"config": the JSON config this run uses}
log = logging.getLogger("autoresearch.jobs")


@dataclass(frozen=True)
class JobSpec:
    commit: str
    seeds: tuple[int, ...]
    splits: tuple[str, ...] = ("val",)
    heldout_dir: str | None = None  # the project's held-back data, outside the repository
    heldout_allowed: bool = False  # whether this run may read it
    cache_dir: str | None = None  # the project's caches for downloaded models and data
    project: str | None = None  # the project's name (cloud runs keep its cache and held-back data under it)


class ComputeUnavailable(RuntimeError):
    """The machines to run on are unavailable (a cloud error, quota, no capacity). Not the experiment's result:
    nothing is recorded, and the work waits to be re-queued."""


def _quote(path: Path | str) -> str:
    return json.dumps(str(Path(path).resolve()))  # an SBPL string literal


def sandbox_profile(*, src: Path, out_dir: Path, hidden: Path, heldout: Path | None, heldout_allowed: bool,
                    network: bool, cache: Path | None = None) -> str:
    """A Seatbelt profile for one run. Later rules override earlier ones."""
    writable = [out_dir] + ([cache] if cache is not None else [])
    paths = " ".join(f"(subpath {_quote(p)})" for p in writable)
    rules = [
        "(version 1)",
        "(allow default)",
        "(deny file-write*)",
        f"(allow file-write* {paths} (subpath \"/dev\"))",
        f"(deny file-read* (subpath {_quote(hidden)}))",
        f"(allow file-read* (subpath {_quote(src)}) {paths})",
    ]
    if heldout is not None:
        rules.append(f"({'allow' if heldout_allowed else 'deny'} file-read* (subpath {_quote(heldout)}))")
    if not network:
        rules.append("(deny network*)")
    return "".join(rules)


def sandbox_available() -> bool:
    """Whether sandbox-exec works here (it can't inside another sandbox, and doesn't exist off macOS)."""
    exe = shutil.which("sandbox-exec")
    if exe is None:
        return False
    try:
        return subprocess.run([exe, "-p", "(version 1)(allow default)", "/usr/bin/true"], capture_output=True,
                              timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@dataclass
class SeedOutcome:
    seed: int
    ok: bool
    metrics: dict[str, dict[str, float]] = field(default_factory=dict)  # split -> metric -> value
    error: str | None = None
    log_path: str | None = None


class JobBackend(Protocol):
    async def run(self, repo: Repo, spec: JobSpec) -> list[SeedOutcome]: ...

    async def smoke(self, tree: Path, config: str | None = None) -> tuple[bool, str]:
        """Run a working tree once on seed 0, with ``config`` as its run config. Returns (ran, log tail)."""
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

    def __init__(self, runs_dir: Path, *, max_parallel: int | None = None, python: str | None = None,
                 timeout: float = 3600.0, sandbox: bool | None = None, hidden: Path | None = None):
        self.runs_dir = Path(runs_dir).expanduser().resolve()  # jobs run with cwd set to their source dir
        self.max_parallel = max_parallel or max(1, (os.cpu_count() or 2) - 1)
        self.python = python or sys.executable
        self.timeout = timeout
        self.hidden = Path(hidden).resolve() if hidden else self.runs_dir.parent  # the engine's home folder
        self.sandbox = sandbox_available() if sandbox is None else sandbox
        if not self.sandbox:
            log.warning("experiment runs are not sandboxed: sandbox-exec is unavailable here")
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
        network = manifest.get("network", True) is not False
        return list(await asyncio.gather(*(self._run_seed(src, entry, spec, s, network) for s in spec.seeds)))

    async def smoke(self, tree: Path, config: str | None = None) -> tuple[bool, str]:
        self._bind()
        work = self.runs_dir / "smoke" / f"{tree.name}-{os.getpid()}-{id(tree)}"
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(tree, work / "src", ignore=shutil.ignore_patterns(".git", "__pycache__"))
        if config:
            (work / "src" / RUN_POINTER).write_text(json.dumps({"config": config}) + "\n")
        try:
            manifest = json.loads((work / "src" / MANIFEST).read_text())
            # Projects can declare extra arguments that make the smoke run short (e.g. ["--max-steps", "20"]).
            entry = [str(x) for x in manifest["entrypoint"]] + [str(x) for x in manifest.get("smoke_args", [])]
            if entry[0] in ("python", "python3"):
                entry[0] = self.python
            outcome = await self._run_seed(work / "src", entry, JobSpec("smoke", (0,), ("val",)), 0,
                                           manifest.get("network", True) is not False)
            log = Path(outcome.log_path).read_text(errors="replace") if outcome.log_path else ""
            tail = "\n".join(log.strip().splitlines()[-30:])
            return outcome.ok, tail if not outcome.ok else ""
        except (OSError, KeyError, ValueError) as e:
            return False, f"could not start: {e}"
        finally:
            shutil.rmtree(work, ignore_errors=True)

    async def _run_seed(self, src: Path, entry: list[str], spec: JobSpec, seed: int, network: bool = True) -> SeedOutcome:
        out_dir = src.parent / f"seed{seed}-{'+'.join(spec.splits)}"
        out_dir.mkdir(parents=True, exist_ok=True)
        tmp = out_dir / "tmp"
        tmp.mkdir(exist_ok=True)
        out, log = out_dir / "metrics.jsonl", out_dir / "log.txt"
        out.unlink(missing_ok=True)
        args = [*entry, "--seed", str(seed), "--splits", ",".join(spec.splits), "--out", str(out)]
        env = job_env() | {"TMPDIR": str(tmp)}
        heldout = Path(spec.heldout_dir) if spec.heldout_dir else None
        if heldout is not None and spec.heldout_allowed:
            env["AUTORESEARCH_HELDOUT"] = str(heldout)
        cache = None
        if spec.cache_dir:
            cache = Path(spec.cache_dir) / ("heldout" if spec.heldout_allowed else "open")
            cache.mkdir(parents=True, exist_ok=True)
            env |= {"AUTORESEARCH_CACHE": str(cache), "XDG_CACHE_HOME": str(cache),
                    "HF_HOME": str(cache / "huggingface"), "TORCH_HOME": str(cache / "torch")}
        if self.sandbox:
            profile = sandbox_profile(src=src, out_dir=out_dir, hidden=self.hidden, heldout=heldout,
                                      heldout_allowed=spec.heldout_allowed, network=network, cache=cache)
            args = ["sandbox-exec", "-p", profile, *args]
        async with self._sem:
            with open(log, "wb") as fh:
                proc = await asyncio.create_subprocess_exec(
                    *args, cwd=src, stdout=fh, stderr=asyncio.subprocess.STDOUT, env=env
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

    async def smoke(self, tree: Path, config: str | None = None) -> tuple[bool, str]:
        def read(path: str) -> str:
            if path == RUN_POINTER and config:
                return json.dumps({"config": config})
            return (tree / path).read_text()

        try:
            self.fn(read, 0, "val")
            return True, ""
        except Exception as e:
            return False, repr(e)
