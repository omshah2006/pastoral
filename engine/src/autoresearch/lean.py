"""Lean proof checking: agents check their math, and a proof can be a hypothesis's evidence.

The engine runs Lean itself, on this machine, whatever backend runs experiments: a proof check needs no GPU and
gives the same answer every time. One shared Lake project with Mathlib lives in ``<home>/lean/mathproj`` (see
``autoresearch lean-setup`` or the README); its toolchain comes from elan in ``~/.elan``.

A proof counts only if
  * the file compiles with no errors and no ``sorry``,
  * the named theorem has exactly the pre-registered statement (checked in a separate file that imports the proof,
    so the proof file's own notation and ``open``s can't change what the statement means), and
  * it depends on no axioms beyond Lean's standard three.

Lean code can run programs while it compiles (``#eval``, tactics written in Lean, ``initialize``), so every check
runs under the macOS sandbox with no network, writes only to its own temporary folder, and can't read the data
folder beyond the Mathlib project. Commands that run code or step around the kernel are also refused outright.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .jobs import sandbox_available

STANDARD_AXIOMS = frozenset({"propext", "Classical.choice", "Quot.sound"})
ALLOWED_IMPORTS = ("Mathlib", "Batteries", "Aesop", "Std", "Init", "Qq", "Plausible")
# Commands and names that run code at compile time, add declarations without the kernel, or switch the kernel off.
FORBIDDEN = ("#eval", "#exit", "run_cmd", "run_elab", "run_meta", "run_tac", "elab_rules", "elab", "initialize",
             "builtin_initialize", "unsafe", "implemented_by", "extern", "addDecl", "addAndCompile", "modifyEnv",
             "setEnv", "skipKernelTC", "debug.", "IO.", "System.", "native_decide", "ofReduceBool")
MESSAGE = re.compile(r"^(?P<file>[^\n:]+):(?P<line>\d+):(?P<col>\d+): (?P<level>error|warning|info): ", re.M)
AXIOMS = re.compile(r"'(?P<name>[^']+)' (?:depends on axioms: \[(?P<list>[^\]]*)\]|does not depend on any axioms)")
NAME = re.compile(r"^[A-Za-z_À-ɏͰ-Ͽ][\w.'À-ɏͰ-Ͽ₀-ₜ!?]*$")
MAX_SOURCE = 200_000
MAX_OUTPUT = 6_000


class LeanUnavailable(RuntimeError):
    """Lean or the Mathlib project isn't installed."""


@dataclass
class LeanResult:
    ok: bool  # compiled cleanly and, when a theorem was named, proves the statement with standard axioms only
    summary: str
    errors: list[str] = field(default_factory=list)  # Lean's messages, trimmed
    sorry: bool = False
    axioms: list[str] | None = None  # the named theorem's axioms, when it compiled

    def to_dict(self) -> dict:
        return asdict(self)


def forbidden(source: str) -> list[str]:
    """Forbidden commands or names in the source, in the order of FORBIDDEN."""
    found = []
    for word in FORBIDDEN:
        if word[-1] in ".":
            hit = re.search(rf"(?<!\w){re.escape(word)}", source)
        else:
            hit = re.search(rf"(?<!\w){re.escape(word)}(?![\w'])", source)
        if hit:
            found.append(word)
    return found


def bad_imports(source: str) -> list[str]:
    bad = []
    for m in re.finditer(r"^\s*import\s+(.+)$", source, re.M):
        for mod in m.group(1).split():
            if mod.split(".")[0] not in ALLOWED_IMPORTS:
                bad.append(mod)
    return bad


def _messages(output: str) -> list[str]:
    """Split Lean's output into messages, each starting at a 'file:line:col: level:' header."""
    starts = [m.start() for m in MESSAGE.finditer(output)]
    if not starts:
        return [output.strip()] if output.strip() else []
    return [output[a:b].strip() for a, b in zip(starts, starts[1:] + [len(output)])]


def _trim(lines: list[str], src: Path, name: str) -> list[str]:
    out, size = [], 0
    for line in lines:
        line = line.replace(str(src), name)
        if size + len(line) > MAX_OUTPUT:
            out.append(f"... {len(lines) - len(out)} more messages")
            break
        out.append(line)
        size += len(line)
    return out


class LeanChecker:
    def __init__(self, project: Path, *, hidden: Path | None = None, elan_bin: Path | None = None,
                 timeout: float = 900.0, parallel: int = 2, sandbox: bool | None = None):
        self.project = Path(project)
        self.hidden = hidden  # the data folder: unreadable except for the Mathlib project
        self.elan_bin = Path(elan_bin) if elan_bin else Path.home() / ".elan" / "bin"
        self.timeout = timeout
        self._slots = asyncio.Semaphore(parallel)  # each check loads Mathlib: a few GB of memory
        self._sandbox = sandbox
        self._lean_path: str | None = None

    # ------------------------------------------------------------------ setup

    def lean(self) -> str:
        exe = self.elan_bin / "lean"
        return str(exe) if exe.exists() else (shutil.which("lean") or "")

    def available(self) -> bool:
        return bool(self.lean()) and (self.project / "lean-toolchain").is_file() and \
            (self.project / ".lake" / "packages" / "mathlib").is_dir()

    def status(self) -> dict:
        return {"available": self.available(), "project": str(self.project),
                "toolchain": (self.project / "lean-toolchain").read_text().strip()
                if (self.project / "lean-toolchain").is_file() else None}

    async def _base_path(self) -> str:
        """LEAN_PATH for the Mathlib project (its packages' build folders), asked of Lake once."""
        if self._lean_path is None:
            lake = self.elan_bin / "lake"
            proc = await asyncio.create_subprocess_exec(
                str(lake) if lake.exists() else "lake", "env", "printenv", "LEAN_PATH", cwd=self.project,
                env=self._env(), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            out, _ = await asyncio.wait_for(proc.communicate(), 120)
            if proc.returncode != 0:
                raise LeanUnavailable(f"lake couldn't describe the Mathlib project: {out.decode()[-500:]}")
            self._lean_path = out.decode().strip()
        return self._lean_path

    def _env(self, lean_path: str | None = None) -> dict[str, str]:
        env = {"PATH": f"{self.elan_bin}:/usr/bin:/bin", "HOME": str(Path.home()),
               "ELAN_HOME": str(self.elan_bin.parent), "LANG": "C.UTF-8"}
        if lean_path is not None:
            env["LEAN_PATH"] = lean_path
        return env

    def _profile(self, work: Path) -> str:
        q = lambda p: json.dumps(str(Path(p).resolve()))  # noqa: E731 - an SBPL string literal
        rules = ["(version 1)", "(allow default)", "(deny network*)", "(deny file-write*)",
                 f"(allow file-write* (subpath {q(work)}) (subpath \"/dev\"))"]
        if self.hidden is not None:
            rules += [f"(deny file-read* (subpath {q(self.hidden)}))",
                      f"(allow file-read* (subpath {q(self.project)}) (subpath {q(work)}))",
                      "(allow file-read-metadata)"]  # resolving paths needs the parent folders' metadata
        return "".join(rules)

    # ------------------------------------------------------------------ running Lean

    async def _lean(self, work: Path, args: list[str], lean_path: str) -> tuple[int | None, str]:
        """Run lean in the sandbox. Returns (exit code or None on timeout, output)."""
        argv = [self.lean(), *args]
        use_sandbox = sandbox_available() if self._sandbox is None else self._sandbox
        if use_sandbox:
            argv = ["sandbox-exec", "-p", self._profile(work), *argv]
        proc = await asyncio.create_subprocess_exec(
            *argv, cwd=self.project, env=self._env(lean_path), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), self.timeout)
        except TimeoutError:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
            return None, ""
        except asyncio.CancelledError:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
        return proc.returncode, out.decode(errors="replace")

    async def check(self, source: str, *, name: str = "Proof.lean", theorem: str | None = None,
                    statement: str | None = None, opens: list[str] | tuple[str, ...] = ()) -> LeanResult:
        """Compile ``source``. With ``theorem`` and ``statement``, also check it proves exactly that statement."""
        if not self.available():
            raise LeanUnavailable("Lean isn't set up: install elan and the Mathlib project (see the README)")
        if len(source) > MAX_SOURCE:
            return LeanResult(False, f"the file is over {MAX_SOURCE // 1000} kB")
        bad = forbidden(source)
        if bad:
            return LeanResult(False, "the file uses commands that run code or bypass the kernel, which proof "
                                     f"checks don't allow: {', '.join(bad)}")
        bad = bad_imports(source)
        if bad:
            return LeanResult(False, f"only Mathlib (and the libraries it uses) can be imported, not: {', '.join(bad)}")
        if theorem is not None and not NAME.match(theorem):
            return LeanResult(False, f"{theorem!r} isn't a Lean declaration name")
        for ns in opens:
            if not NAME.match(ns):
                return LeanResult(False, f"{ns!r} isn't a namespace name")
        if statement is not None and (forbidden(statement) or ":=" in statement):
            return LeanResult(False, "the statement must be a proposition only, with no commands or ':='")

        base = await self._base_path()
        async with self._slots:
            with tempfile.TemporaryDirectory(prefix="pastoral-lean-") as tmp:
                work = Path(tmp).resolve()
                (work / "src").mkdir()
                (work / "out").mkdir()
                src = work / "src" / "PastoralProof.lean"
                src.write_text(source)
                lean_path = f"{work / 'out'}:{base}"
                code, out = await self._lean(work, ["--root", str(work / "src"), "-o",
                                                    str(work / "out" / "PastoralProof.olean"), str(src)], lean_path)
                if code is None:
                    return LeanResult(False, f"Lean didn't finish within {self.timeout:g}s")
                messages = _messages(out)
                errors = [m for m in messages if ": error: " in m.split("\n", 1)[0]]
                sorry = any("declaration uses 'sorry'" in m or "declaration uses `sorry`" in m for m in messages)
                shown = _trim(messages, src, name)
                if code != 0 or errors:
                    return LeanResult(False, f"{len(errors) or 'the'} Lean error{'s' if len(errors) != 1 else ''}",
                                      shown, sorry)
                if sorry:
                    return LeanResult(False, "the file compiles but uses sorry", shown, True)
                if theorem is None:
                    return LeanResult(True, "the file compiles with no errors and no sorry", shown)

                check = work / "src" / "PastoralCheck.lean"
                lines = ["import PastoralProof", *(f"open {ns}" for ns in opens)]
                if statement is not None:
                    lines.append(f"example : ({statement}) := @{theorem}")
                lines.append(f"#print axioms {theorem}")
                check.write_text("\n".join(lines) + "\n")
                code, out = await self._lean(work, ["--root", str(work / "src"), str(check)], lean_path)
                if code is None:
                    return LeanResult(False, f"Lean didn't finish checking the statement within {self.timeout:g}s",
                                      shown)
                found = AXIOMS.search(out)
                check_errors = [m for m in _messages(out) if ": error: " in m.split("\n", 1)[0]]
                if code != 0 or check_errors or not found:
                    what = (f"{theorem} doesn't prove the pre-registered statement" if statement is not None
                            else f"Lean couldn't find {theorem}")
                    return LeanResult(False, what, shown + _trim(check_errors or _messages(out), check,
                                                                  "statement check"))
                axioms = [a.strip() for a in (found.group("list") or "").split(",") if a.strip()]
                extra = sorted(set(axioms) - STANDARD_AXIOMS)
                if "sorryAx" in axioms:
                    return LeanResult(False, f"{theorem} depends on sorry", shown, True, axioms)
                if extra:
                    return LeanResult(False, f"{theorem} depends on axioms beyond the standard three: "
                                             f"{', '.join(extra)}", shown, False, axioms)
                proved = "proves the pre-registered statement" if statement is not None else "compiles"
                return LeanResult(True, f"{theorem} {proved}, using only standard axioms", shown, False, axioms)
