"""The engine's download tool: public files into data/, with sources recorded and the usual traps refused."""

from __future__ import annotations

import hashlib
import http.server
import io
import json
import threading
import zipfile
from pathlib import Path

import pytest

from autoresearch import fetch as fetch_mod
from autoresearch.fetch import FetchError, check_url, dest_path, fetch


@pytest.fixture
def server(tmp_path):
    """A local file server. Local addresses are refused for real downloads, so tests lift that one check."""
    files: dict[str, bytes] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/redirect-local":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data")
                self.end_headers()
                return
            body = files.get(self.path)
            if body is None:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", files
    httpd.shutdown()


@pytest.fixture
def allow_local(monkeypatch):
    real = check_url

    def check(url: str) -> None:
        if "127.0.0.1" in url:
            return
        real(url)

    monkeypatch.setattr(fetch_mod, "check_url", check)


def test_only_public_http_urls_are_allowed():
    for url in ("file:///etc/passwd", "ftp://example.com/x", "http://127.0.0.1:8080/api", "http://localhost/x",
                "http://10.0.0.5/data.zip", "http://169.254.169.254/latest", "http://[::1]/x"):
        with pytest.raises(FetchError):
            check_url(url)


def test_paths_stay_inside_data(tmp_path):
    assert dest_path(tmp_path, "", "https://zenodo.org/records/1/files/witness.zip?download=1")[1] == "data/witness.zip"
    assert dest_path(tmp_path, "ivers/w.json", "https://x.org/a")[1] == "data/ivers/w.json"
    assert dest_path(tmp_path, "data/w.json", "https://x.org/a")[1] == "data/w.json"
    for bad in ("../escape.txt", "/etc/x", "a/../../b", ".hidden"):
        with pytest.raises(FetchError):
            dest_path(tmp_path, bad, "https://x.org/a")


def test_a_download_lands_in_data_with_its_source_recorded(tmp_path, server, allow_local):
    base, files = server
    files["/table.csv"] = b"n,value\n1,0.38\n"
    got = fetch(tmp_path, f"{base}/table.csv")
    assert got["path"] == "data/table.csv"
    assert (tmp_path / "data/table.csv").read_bytes() == files["/table.csv"]
    sources = json.loads((tmp_path / "data/SOURCES.json").read_text())
    assert sources["data/table.csv"]["sha256"] == hashlib.sha256(files["/table.csv"]).hexdigest()
    assert sources["data/table.csv"]["url"] == f"{base}/table.csv"


def test_a_wrong_hash_saves_nothing(tmp_path, server, allow_local):
    base, files = server
    files["/w.json"] = b"[1, 2, 3]"
    with pytest.raises(FetchError, match="SHA-256"):
        fetch(tmp_path, f"{base}/w.json", sha256="0" * 64)
    assert not (tmp_path / "data/w.json").exists()
    got = fetch(tmp_path, f"{base}/w.json", sha256=hashlib.sha256(b"[1, 2, 3]").hexdigest())
    assert got["bytes"] == 9


def test_oversized_files_are_refused(tmp_path, server, allow_local):
    base, files = server
    files["/big.bin"] = b"x" * 5000
    with pytest.raises(FetchError, match="limit"):
        fetch(tmp_path, f"{base}/big.bin", limit=1000)
    assert not (tmp_path / "data/big.bin").exists()


def test_archives_unpack_into_a_folder(tmp_path, server, allow_local):
    base, files = server
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("witness/heights.txt", "1/2\n1/3\n")
        z.writestr("README", "hello")
    files["/release.zip"] = buf.getvalue()
    got = fetch(tmp_path, f"{base}/release.zip", unpack=True)
    assert got["path"] == "data/release"
    assert (tmp_path / "data/release/witness/heights.txt").read_text() == "1/2\n1/3\n"
    assert sorted(got["files"]) == ["README", "witness/heights.txt"]
    assert not (tmp_path / "data/release.zip").exists()


def test_archives_cannot_write_outside_their_folder(tmp_path, server, allow_local):
    base, files = server
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../../evil.py", "print('x')")
    files["/evil.zip"] = buf.getvalue()
    with pytest.raises(FetchError, match="unsafe"):
        fetch(tmp_path, f"{base}/evil.zip", unpack=True)
    assert not (tmp_path / "evil.py").exists()


def test_redirects_to_private_addresses_are_refused(tmp_path, server, allow_local):
    base, _ = server
    with pytest.raises(FetchError, match="not a public address"):
        fetch(tmp_path, f"{base}/redirect-local")


def test_missing_files_report_the_status(tmp_path, server, allow_local):
    base, _ = server
    with pytest.raises(FetchError, match="404"):
        fetch(tmp_path, f"{base}/nope.txt")


def test_downloaded_files_are_committed_with_the_code(tmp_path: Path):
    # data/ is ordinary working-tree content: nothing in the platform's protected folder.
    from autoresearch.prereg import PROTECTED_DIR
    assert not fetch_mod.DATA_DIR.startswith(PROTECTED_DIR.rstrip("/"))


def test_only_design_can_download_and_every_phase_can_read_the_web():
    from autoresearch.claude_agent import PHASE_BUILTINS
    from autoresearch.models import Phase
    from autoresearch.toolserver import mcp_tools_for
    assert "download" in mcp_tools_for("design")
    for phase in ("map", "hypothesize", "analyze", "conclude"):
        assert "download" not in mcp_tools_for(phase)
    for phase, builtins in PHASE_BUILTINS.items():
        assert {"WebSearch", "WebFetch"} <= set(builtins), phase
    assert "Edit" not in PHASE_BUILTINS[Phase.MAP] and "Bash" not in PHASE_BUILTINS[Phase.DESIGN]
