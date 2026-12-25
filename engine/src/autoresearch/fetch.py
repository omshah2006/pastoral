"""Downloads for agents: the engine fetches a file from the public web into a hypothesis's working tree.

Agents can't run code or reach the network themselves, so the engine does it for them. It downloads into the
worktree's ``data/`` folder, so the agent can read the file, commit it with its code, and every run gets the same
bytes. ``data/SOURCES.json`` records where each file came from and its SHA-256.

Guards:

* http and https only, and only to public addresses: a host that resolves to a loopback, private, link-local or
  otherwise non-global address is refused, at the first request and at every redirect. That keeps an agent from
  reaching the engine's own API or anything else on this machine or network.
* At most ``MAX_BYTES`` per download, and the same total after unpacking an archive.
* Archives (zip, tar, tar.gz, tgz, tar.bz2, tar.xz) are unpacked only on request, with no absolute paths, no
  ``..``, and no links.
* With ``sha256`` given, a file whose hash doesn't match is discarded.

Models and datasets too large to commit belong in the run's own cache instead: runs have the network and
``AUTORESEARCH_CACHE``.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import shutil
import socket
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

DATA_DIR = "data"
SOURCES = f"{DATA_DIR}/SOURCES.json"
MAX_BYTES = 100 * 1024 * 1024
TIMEOUT = 120.0
USER_AGENT = "autoresearch-engine/0.1"
ARCHIVES = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")


class FetchError(Exception):
    pass


def check_url(url: str) -> None:
    """Refuse anything but http(s) to a host whose every address is public."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise FetchError(f"only http and https URLs can be downloaded, not {parts.scheme or 'no scheme'!r}")
    host = parts.hostname
    if not host:
        raise FetchError(f"{url} has no host")
    try:
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80),
                                   type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise FetchError(f"can't resolve {host}: {e.strerror or e}") from None
    for info in infos:
        addr = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if not addr.is_global:
            raise FetchError(f"{host} resolves to {addr}, which is not a public address; only public sites can "
                             "be downloaded")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802 (urllib's name)
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_CheckedRedirects())


def dest_path(root: Path, path: str, url: str) -> tuple[Path, str]:
    """Where in ``data/`` a download goes: ``path`` if given, else the URL's file name. Never outside ``data/``."""
    name = path.strip() or PurePosixPath(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).name
    if not name:
        raise FetchError("the URL names no file; give a path such as \"witness.json\"")
    rel = PurePosixPath(name)
    if rel.parts and rel.parts[0] == DATA_DIR:
        rel = PurePosixPath(*rel.parts[1:])
    if rel.is_absolute() or ".." in rel.parts or not rel.parts or rel.name.startswith("."):
        raise FetchError(f"{path!r} isn't a plain path inside {DATA_DIR}/")
    full = (root / DATA_DIR / rel).resolve()
    if not full.is_relative_to((root / DATA_DIR).resolve()):
        raise FetchError(f"{path!r} isn't a plain path inside {DATA_DIR}/")
    return full, f"{DATA_DIR}/{rel.as_posix()}"


def _download(url: str, out: Path, limit: int) -> tuple[str, int, str]:
    check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    digest, size = hashlib.sha256(), 0
    try:
        with _opener().open(req, timeout=TIMEOUT) as resp, out.open("wb") as fh:
            declared = resp.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > limit:
                raise FetchError(f"the file is {int(declared) / 1e6:.0f} MB; downloads are limited to "
                                 f"{limit / 1e6:.0f} MB (fetch larger data at run time into AUTORESEARCH_CACHE)")
            while chunk := resp.read(1 << 16):
                size += len(chunk)
                if size > limit:
                    raise FetchError(f"the file is over {limit / 1e6:.0f} MB, the download limit (fetch larger "
                                     "data at run time into AUTORESEARCH_CACHE)")
                digest.update(chunk)
                fh.write(chunk)
            final = resp.geturl()
    except urllib.error.HTTPError as e:
        raise FetchError(f"the server answered {e.code} {e.reason}") from None
    except urllib.error.URLError as e:
        reason = e.reason
        if isinstance(reason, FetchError):
            raise reason from None
        raise FetchError(f"couldn't download {url}: {reason}") from None
    except (TimeoutError, OSError) as e:
        raise FetchError(f"couldn't download {url}: {e}") from None
    return digest.hexdigest(), size, final


def _is_archive(name: str) -> bool:
    return name.lower().endswith(ARCHIVES)


def _unpack(archive: Path, into: Path, limit: int) -> list[str]:
    """Extract safely; returns the files written, relative to ``into``."""
    into.mkdir(parents=True, exist_ok=True)
    root = into.resolve()
    written: list[str] = []
    total = 0

    def target(name: str) -> Path:
        rel = PurePosixPath(name)
        if rel.is_absolute() or ".." in rel.parts:
            raise FetchError(f"the archive has an unsafe path: {name}")
        full = (root / rel).resolve()
        if not full.is_relative_to(root):
            raise FetchError(f"the archive has an unsafe path: {name}")
        return full

    def copy(src, dest: Path) -> None:
        """Copy, counting real bytes (an archive's declared sizes can lie)."""
        nonlocal total
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as fh:
            while chunk := src.read(1 << 16):
                total += len(chunk)
                if total > limit:
                    raise FetchError(f"the archive unpacks to over {limit / 1e6:.0f} MB, the download limit")
                fh.write(chunk)

    if archive.name.lower().endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise FetchError(f"the archive contains a link: {info.filename}")
                dest = target(info.filename)
                with z.open(info) as src:
                    copy(src, dest)
                written.append(dest.relative_to(root).as_posix())
    else:
        with tarfile.open(archive) as t:
            for member in t.getmembers():
                if member.isdir():
                    continue
                if not member.isfile():
                    raise FetchError(f"the archive contains a link or special file: {member.name}")
                dest = target(member.name)
                src = t.extractfile(member)
                if src is None:
                    continue
                with src:
                    copy(src, dest)
                written.append(dest.relative_to(root).as_posix())
    return written


def fetch(root: Path, url: str, *, path: str = "", sha256: str = "", unpack: bool = False,
          limit: int = MAX_BYTES) -> dict:
    """Download ``url`` into ``root/data/``. Blocking: call it in a thread."""
    url = url.strip()
    dest, rel = dest_path(root, path, url)
    expected = sha256.strip().lower()
    if expected and (len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected)):
        raise FetchError("sha256 must be 64 hex characters")
    with tempfile.TemporaryDirectory(prefix="autoresearch-fetch-") as tmp:
        part = Path(tmp) / "download"
        digest, size, final = _download(url, part, limit)
        if expected and digest != expected:
            raise FetchError(f"the SHA-256 is {digest}, not the {expected} you gave; nothing was saved")
        if unpack:
            if not _is_archive(dest.name) and not _is_archive(PurePosixPath(urllib.parse.urlsplit(final).path).name):
                raise FetchError("unpack=true needs a .zip or .tar archive")
            folder = dest
            for suffix in sorted(ARCHIVES, key=len, reverse=True):
                if dest.name.lower().endswith(suffix):
                    folder = dest.with_name(dest.name[: -len(suffix)])
                    break
            # Open by the name it came with, so tarfile and zipfile see the right kind.
            named = Path(tmp) / (dest.name if _is_archive(dest.name)
                                 else PurePosixPath(urllib.parse.urlsplit(final).path).name)
            part.rename(named)
            files = _unpack(named, folder, limit)
            rel = folder.relative_to(root.resolve()).as_posix()
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(part), dest)
            files = [dest.name]
    entry = {"url": url, "sha256": digest, "bytes": size,
             "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if final != url:
        entry["final_url"] = final
    if unpack:
        entry["unpacked"] = files
    sources_file = root / SOURCES
    sources = {}
    if sources_file.is_file():
        try:
            sources = json.loads(sources_file.read_text())
        except json.JSONDecodeError:
            sources = {}
    sources[rel] = entry
    sources_file.parent.mkdir(parents=True, exist_ok=True)
    sources_file.write_text(json.dumps(sources, indent=2, sort_keys=True) + "\n")
    shown = files[:40]
    return {"path": rel, "sha256": digest, "bytes": size, "files": shown,
            "more_files": max(0, len(files) - len(shown)),
            "note": f"Saved under {rel} and recorded in {SOURCES}. It is part of the working tree: read it with "
                    "Read, and `commit` it with your code so every run gets the same bytes."}
