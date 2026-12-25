"""The agent providers a project can use, whether each is set up, and one-click sign-in.

Signing in is always the user's: Connect starts the provider's own sign-in (a browser page for ChatGPT, Gemini's
"Login with Google" in Terminal), and the provider's CLI keeps the credentials in its own folder. The engine never
sees a password or token. Per-provider settings (a model, a Google Cloud project for Gemini on Workspace) live in
``<data>/agents.json``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from .cli_agents import PROVIDERS

SETTINGS_FILE = "agents.json"
FIELDS = {"codex": ("model",), "gemini": ("model", "project"), "claude": ()}
PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{4,61}[a-z0-9]$")
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,80}$")


def load_settings(home: Path) -> dict:
    try:
        data = json.loads((Path(home) / SETTINGS_FILE).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(home: Path, provider: str, values: dict) -> dict:
    if provider not in FIELDS:
        raise ValueError(f"unknown provider {provider!r}")
    current = load_settings(home)
    mine = dict(current.get(provider) or {})
    for key, value in values.items():
        if key not in FIELDS[provider]:
            raise ValueError(f"{PROVIDERS[provider]} has no setting {key!r}")
        value = str(value or "").strip()
        if key == "project" and value and not PROJECT_RE.match(value):
            raise ValueError("that isn't a Google Cloud project ID")
        if key == "model" and value and not MODEL_RE.match(value):
            raise ValueError("that isn't a model name")
        if value:
            mine[key] = value
        else:
            mine.pop(key, None)
    current[provider] = mine
    path = Path(home) / SETTINGS_FILE
    path.write_text(json.dumps(current, indent=2) + "\n")
    return mine


def _run(argv: list[str], timeout: float = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)
    return p.returncode, (p.stdout + p.stderr).strip()


def _version(exe: str) -> str | None:
    code, out = _run([exe, "--version"])
    return out.splitlines()[0][:80] if code == 0 and out else None


def _codex() -> dict:
    exe = shutil.which("codex")
    if not exe:
        return {"installed": False, "signed_in": False, "detail": "Install the Codex CLI: npm install -g @openai/codex"}
    version = _version(exe)
    if version is None:
        return {"installed": False, "signed_in": False,
                "detail": "The Codex CLI is broken; reinstall it: npm install -g @openai/codex"}
    code, out = _run([exe, "login", "status"])
    signed_in = code == 0 and "logged in" in out.lower() and "not logged in" not in out.lower()
    return {"installed": True, "version": version, "signed_in": signed_in,
            "detail": out.splitlines()[0][:120] if out else ""}


def _gemini(home: Path) -> dict:
    exe = shutil.which("gemini")
    if not exe:
        return {"installed": False, "signed_in": False,
                "detail": "Install the Gemini CLI: npm install -g @google/gemini-cli"}
    gdir = Path(os.environ.get("GEMINI_CLI_HOME") or Path.home()) / ".gemini"
    account = None
    try:
        account = json.loads((gdir / "google_accounts.json").read_text()).get("active")
    except (OSError, ValueError, AttributeError):
        pass
    method = None
    try:
        method = json.loads((gdir / "settings.json").read_text())["security"]["auth"]["selectedType"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    creds = (gdir / "oauth_creds.json").is_file()
    project = (load_settings(home).get("gemini") or {}).get("project")
    detail = (f"Signed in as {account}" if account else "Signed in") if creds else "Not signed in"
    if creds and project:
        detail += f" · Google Cloud project {project}"
    # Gemini checks its sign-in only when it runs, so an expired one shows up as a paused project, not here.
    return {"installed": True, "version": _version(exe), "signed_in": creds, "account": account,
            "method": method, "detail": detail}


def status(home: Path) -> dict:
    settings = load_settings(home)
    claude = shutil.which("claude")
    out = {
        "claude": {"installed": bool(claude), "signed_in": bool(claude), "version": _version(claude) if claude else None,
                   "detail": "Your Claude Code sign-in" if claude else "Install Claude Code"},
        "codex": _codex(),
        "gemini": _gemini(home),
    }
    for name, info in out.items():
        info["name"] = PROVIDERS[name]
        info["settings"] = settings.get(name) or {}
    return out


def sign_in(home: Path, provider: str) -> dict:
    """Start the provider's own sign-in. It finishes in the user's browser (or Terminal); poll ``status``."""
    if provider == "codex":
        exe = shutil.which("codex")
        if not exe:
            raise ValueError("install the Codex CLI first: npm install -g @openai/codex")
        log = open(Path(home) / "codex-login.log", "w")
        subprocess.Popen([exe, "login"], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)  # opens the ChatGPT sign-in page; exits when it's done
        return {"started": True, "how": "Finish signing in to ChatGPT in your browser. For an Enterprise "
                                        "workspace, choose it on the sign-in page."}
    if provider == "gemini":
        exe = shutil.which("gemini")
        if not exe:
            raise ValueError("install the Gemini CLI first: npm install -g @google/gemini-cli")
        project = (load_settings(home).get("gemini") or {}).get("project")
        command = (f"export GOOGLE_CLOUD_PROJECT={shlex.quote(project)}; " if project else "") + shlex.quote(exe)
        script = f'tell application "Terminal" to do script {json.dumps(command)}\ntell application "Terminal" to activate'
        code, out = _run(["osascript", "-e", script])
        if code != 0:
            raise ValueError(f"couldn't open Terminal: {out[:200]}")
        return {"started": True, "how": "In the Terminal window, choose \"Login with Google\" and finish in your "
                                        "browser, then type /quit. For Gemini on Google Workspace, set the Google "
                                        "Cloud project first."}
    if provider == "claude":
        raise ValueError("Claude uses your Claude Code sign-in; run `claude` in Terminal to sign in")
    raise ValueError(f"unknown provider {provider!r}")
