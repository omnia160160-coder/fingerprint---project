#!/usr/bin/env python3
"""Portable launcher for OBSIDIAN FORENSIC.

Starts the bundled PostgreSQL, FastAPI backend and the pre-built Next.js
frontend using only the runtimes inside this folder. No Python, Node.js or
PostgreSQL installation is required on the target machine.

Modes
-----
  (no args)   Start the application in the foreground and open the browser.
  --test      Start everything, run an end-to-end self test, then stop.
  --stop      Stop a running instance (backend, web, PostgreSQL).
  --reset     Delete the local database/storage and rebuild the demo corpus.
  --yes       Do not ask for confirmation with --reset.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from http.cookiejar import CookieJar
from pathlib import Path

_HERE = Path(os.path.abspath(__file__)).parent


def _ascii_link_for(root: Path) -> Path | None:
    """Create an ASCII junction to a folder whose path has non-ASCII characters.

    PostgreSQL's Windows tools cannot start when their executable or data path
    contains non-ASCII characters. A junction gives the same files an ASCII
    path without moving or copying anything. Directory junctions do not need
    administrator rights.
    """
    candidates: list[Path] = []
    for variable in ("TEMP", "TMP", "LOCALAPPDATA"):
        base = os.environ.get(variable)
        if base and str(Path(base)).isascii():
            candidates.append(Path(base) / "ObsidianForensicPortable")
    candidates.append(Path(tempfile.gettempdir()) / "ObsidianForensicPortable")
    candidates.append(Path("C:/Temp/ObsidianForensicPortable"))

    digest = hashlib.sha1(str(root).encode("utf-8", "replace")).hexdigest()[:10]
    for base in candidates:
        if not str(base).isascii():
            continue
        try:
            base.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        link = base / f"link_{digest}"
        if link.exists():
            subprocess.run(
                ["cmd", "/c", "rmdir", str(link)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(root)],
            capture_output=True,
            text=True,
            errors="replace",
        )
        if result.returncode == 0 and link.exists() and str(link).isascii():
            return link
    return None


if os.name == "nt" and os.environ.get("OBSIDIAN_PORTABLE_ASCII_LINK") != "1":
    try:
        _real_here = Path(os.path.realpath(_HERE))
        if str(_real_here).isascii():
            _HERE = _real_here
    except OSError:
        pass

if os.name == "nt" and not str(_HERE).isascii():
    if os.environ.get("OBSIDIAN_PORTABLE_ASCII_LINK") != "1":
        _ascii_root = _ascii_link_for(_HERE)
        if _ascii_root is None:
            print("")
            print("ERROR: the folder path contains non-English characters and a temporary")
            print("ASCII path could not be created. Move the folder to a path such as:")
            print("  C:\\Fingerprint_System_Portable")
            print("and run Start.bat again.")
            print("")
            raise SystemExit(2)
        _child_env = os.environ.copy()
        _child_env["OBSIDIAN_PORTABLE_ASCII_LINK"] = "1"
        _code = subprocess.call(
            [sys.executable, str(_ascii_root / "launcher.py"), *sys.argv[1:]],
            cwd=str(_ascii_root),
            env=_child_env,
        )
        raise SystemExit(_code)
    print("")
    print("ERROR: the portable folder still has a non-ASCII path after redirection.")
    print("Move it to a path such as C:\\Fingerprint_System_Portable and try again.")
    print("")
    raise SystemExit(2)

ROOT = _HERE
BACKEND = ROOT / "backend"
WEB = ROOT / "web"
DATA = ROOT / "data"
SAMPLES = DATA / "samples" / "synthetic"
STORAGE = DATA / "storage"
PGDATA = DATA / "pgdata"
LOGS = ROOT / "logs"
RUN = DATA / "run"
TEMP = DATA / "tmp"
SECRET_FILE = DATA / "secret.key"
SEED_MARKER = DATA / ".seeded"

PYTHON = ROOT / "runtime" / "python" / "python.exe"
NODE = ROOT / "runtime" / "node" / "node.exe"
PGBIN = ROOT / "runtime" / "pgsql" / "bin"
PGCTL = PGBIN / "pg_ctl.exe"
POSTGRES = PGBIN / "postgres.exe"
PGISREADY = PGBIN / "pg_isready.exe"
PSQL = PGBIN / "psql.exe"
CREATEDB = PGBIN / "createdb.exe"
INITDB = PGBIN / "initdb.exe"

DB_PORT = 55432
API_PORT = 8000
WEB_PORT = 3000
DB_NAME = "obsidian_forensic"

API_URL = f"http://127.0.0.1:{API_PORT}/api/v1"
WEB_URL = f"http://127.0.0.1:{WEB_PORT}"
DATABASE_URL = f"postgresql+psycopg://postgres@127.0.0.1:{DB_PORT}/{DB_NAME}"

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
CREATE_BREAKAWAY_FROM_JOB = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
DEVNULL = subprocess.DEVNULL


def detached_flags() -> int:
    """Flags that let the database survive the launcher console/tool process."""
    base = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    return base | CREATE_BREAKAWAY_FROM_JOB

PLAIN_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------

def log(message: str = "") -> None:
    print(message, flush=True)


def fail(message: str, code: int = 1) -> "NoReturn":
    log("")
    log("ERROR: " + message)
    log("")
    raise SystemExit(code)


def ensure_layout() -> None:
    for directory in (DATA, STORAGE, LOGS, RUN, TEMP, SAMPLES):
        directory.mkdir(parents=True, exist_ok=True)
    required = {
        "Python runtime": PYTHON,
        "Python packages": ROOT / "runtime" / "python" / "Lib" / "site-packages" / "fastapi" / "__init__.py",
        "Node.js runtime": NODE,
        "Frontend dependencies": WEB / "node_modules" / "next" / "package.json",
        "PostgreSQL pg_ctl": PGCTL,
        "PostgreSQL initdb": INITDB,
        "PostgreSQL server": POSTGRES,
        "Backend source": BACKEND / "app" / "main.py",
        "Frontend server": WEB / "server.js",
    }
    missing = [name for name, path in required.items() if not path.exists()]
    if missing:
        fail(
            "The portable folder is incomplete. Missing: "
            + ", ".join(missing)
            + ". Copy the whole Fingerprint_System_Portable folder again."
        )


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex((host, port)) == 0


def wait_for(predicate, timeout: float, interval: float = 1.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if predicate():
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


def http_ok(url: str, timeout: float = 3.0) -> bool:
    try:
        with PLAIN_OPENER.open(url, timeout=timeout) as response:
            return 200 <= response.status < 500
    except Exception:
        return False


def wait_for_http(url: str, timeout: float) -> bool:
    return wait_for(lambda: http_ok(url), timeout, 1.0)


def tail(path: Path, lines: int = 25) -> str:
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(content[-lines:])
    except Exception:
        return "(log file not available)"


def read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii").strip())
    except Exception:
        return None


def process_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if not IS_WINDOWS:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    result = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
        capture_output=True,
        text=True,
        creationflags=CREATE_NO_WINDOW,
    )
    return str(pid) in result.stdout


def kill_pid(pid: int | None, tree: bool = True) -> None:
    if not pid:
        return
    if IS_WINDOWS:
        args = ["taskkill", "/PID", str(pid)]
        if tree:
            args.append("/T")
        args.append("/F")
        subprocess.run(args, stdout=DEVNULL, stderr=DEVNULL, creationflags=CREATE_NO_WINDOW)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def terminate(proc: subprocess.Popen | None, name: str) -> None:
    if proc is None:
        return
    if proc.poll() is not None:
        return
    log(f"Stopping {name} ...")
    try:
        proc.terminate()
        proc.wait(timeout=6)
    except Exception:
        kill_pid(proc.pid)
        try:
            proc.wait(timeout=4)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Environment and secret
# ---------------------------------------------------------------------------

def get_secret() -> str:
    if SECRET_FILE.exists():
        value = SECRET_FILE.read_text(encoding="ascii").strip()
        if len(value) >= 32:
            return value
    value = secrets.token_urlsafe(48)
    SECRET_FILE.write_text(value, encoding="ascii")
    return value


def child_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "APP_NAME": "OBSIDIAN FORENSIC",
            "ENVIRONMENT": "portable",
            "SECRET_KEY": get_secret(),
            "ACCESS_TOKEN_EXPIRE_MINUTES": "720",
            "DATABASE_URL": DATABASE_URL,
            "STORAGE_ROOT": str(STORAGE),
            "MAX_UPLOAD_MB": "15",
            "CORS_ORIGINS": "http://localhost:3000,http://127.0.0.1:3000",
            "COOKIE_SECURE": "false",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
            "PYTHONUNBUFFERED": "1",
            "PYTHONPATH": str(BACKEND),
            "TEMP": str(TEMP),
            "TMP": str(TEMP),
            "TMPDIR": str(TEMP),
            "NODE_ENV": "production",
            "NEXT_TELEMETRY_DISABLED": "1",
        }
    )
    return env


def run_logged(
    command: list[str],
    logfile: Path,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> int:
    logfile.parent.mkdir(parents=True, exist_ok=True)
    with logfile.open("ab") as handle:
        handle.write(("\n$ " + " ".join(command) + "\n").encode("utf-8", "replace"))
        handle.flush()
        try:
            result = subprocess.run(
                command,
                cwd=str(cwd) if cwd else None,
                env=env,
                stdout=handle,
                stderr=subprocess.STDOUT,
                stdin=DEVNULL,
                timeout=timeout,
                creationflags=CREATE_NO_WINDOW,
            )
            return int(result.returncode)
        except subprocess.TimeoutExpired:
            handle.write(b"\n[TIMEOUT]\n")
            return 124
        except FileNotFoundError as exc:
            handle.write((f"\n[NOT FOUND] {exc}\n").encode("utf-8", "replace"))
            return 127


# ---------------------------------------------------------------------------
# PostgreSQL
# ---------------------------------------------------------------------------

def pg_ready() -> bool:
    result = subprocess.run(
        [
            str(PGISREADY),
            "-h",
            "127.0.0.1",
            "-p",
            str(DB_PORT),
            "-U",
            "postgres",
            "-d",
            "postgres",
        ],
        stdout=DEVNULL,
        stderr=DEVNULL,
        creationflags=CREATE_NO_WINDOW,
    )
    return result.returncode == 0


def init_pgdata() -> None:
    if (PGDATA / "PG_VERSION").exists():
        return
    log("Initialising the portable PostgreSQL cluster (first run only) ...")
    PGDATA.mkdir(parents=True, exist_ok=True)
    code = run_logged(
        [
            str(INITDB),
            "-D",
            str(PGDATA),
            "-U",
            "postgres",
            "-A",
            "trust",
            "-E",
            "UTF8",
            "--locale=C",
        ],
        LOGS / "postgres-init.log",
    )
    if code != 0:
        fail("PostgreSQL initialisation failed. See logs\\postgres-init.log")

    config = PGDATA / "postgresql.conf"
    text = config.read_text(encoding="utf-8", errors="replace")
    if f"port = {DB_PORT}" not in text:
        with config.open("a", encoding="ascii") as handle:
            handle.write(
                "\n# Portable runtime settings\n"
                f"port = {DB_PORT}\n"
                "listen_addresses = '127.0.0.1'\n"
            )


def start_pg() -> None:
    if pg_ready():
        if pg_is_ours():
            return
        fail(
            f"Port {DB_PORT} is already in use by another PostgreSQL cluster. "
            "Close it, or change the portable port settings, then try again."
        )
    init_pgdata()

    pid_file = PGDATA / "postmaster.pid"
    if pid_file.exists():
        status = subprocess.run(
            [str(PGCTL), "status", "-D", str(PGDATA)],
            stdout=DEVNULL,
            stderr=DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
        if status.returncode != 0:
            try:
                pid_file.unlink()
            except OSError:
                pass

    if port_open(DB_PORT):
        fail(
            f"Port {DB_PORT} is already in use by another PostgreSQL instance. "
            "Close it or run Stop.bat, then try again."
        )

    log(f"Starting PostgreSQL on 127.0.0.1:{DB_PORT} ...")
    log_path = LOGS / "postgres.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # pg_ctl gives the postmaster its own hidden console. This keeps it alive
    # while Start.bat is open, avoids inheriting this script's console (which
    # would forward Ctrl+C / console-close events and crash background
    # workers), and redirecting to DEVNULL prevents the shell from hanging on
    # inherited output handles.
    try:
        subprocess.run(
            [str(PGCTL), "start", "-D", str(PGDATA), "-l", str(log_path), "-w"],
            stdout=DEVNULL,
            stderr=DEVNULL,
            stdin=DEVNULL,
            timeout=150,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        pass
    if not wait_for(pg_ready, 60, 1.0):
        fail(
            "PostgreSQL did not start. See logs\\postgres.log\n"
            + tail(log_path)
        )


def stop_pg() -> None:
    if not PGDATA.exists():
        return
    if not pg_ready():
        return
    log("Stopping PostgreSQL ...")
    try:
        result = subprocess.run(
            [str(PGCTL), "stop", "-D", str(PGDATA), "-m", "fast", "-w"],
            stdout=DEVNULL,
            stderr=DEVNULL,
            timeout=35,
            creationflags=CREATE_NO_WINDOW,
        )
        if result.returncode == 0:
            return
    except subprocess.TimeoutExpired:
        pass

    # Fallback: terminate the postmaster recorded in postmaster.pid.
    pid = None
    try:
        pid = int((PGDATA / "postmaster.pid").read_text(encoding="ascii").splitlines()[0])
    except Exception:
        pass
    if pid:
        kill_pid(pid)
    wait_for(lambda: not pg_ready(), 15, 1.0)


def psql_scalar(sql: str, database: str = DB_NAME) -> str:
    result = subprocess.run(
        [
            str(PSQL),
            "-h",
            "127.0.0.1",
            "-p",
            str(DB_PORT),
            "-U",
            "postgres",
            "-d",
            database,
            "-tAc",
            sql,
        ],
        capture_output=True,
        text=True,
        env=child_env(),
        creationflags=CREATE_NO_WINDOW,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "psql failed")
    return result.stdout.strip()


def database_exists() -> bool:
    return psql_scalar(
        f"SELECT 1 FROM pg_database WHERE datname = '{DB_NAME}'", database="postgres"
    ) == "1"


def pg_is_ours() -> bool:
    """True only when the server on DB_PORT is the cluster inside this folder."""
    try:
        current = Path(psql_scalar("SHOW data_directory", database="postgres")).resolve()
        return current == PGDATA.resolve()
    except Exception:
        return False


def ensure_database() -> None:
    start_pg()

    if not database_exists():
        log(f"Creating database {DB_NAME} ...")
        code = run_logged(
            [
                str(CREATEDB),
                "-h",
                "127.0.0.1",
                "-p",
                str(DB_PORT),
                "-U",
                "postgres",
                DB_NAME,
            ],
            LOGS / "createdb.log",
            env=child_env(),
        )
        if code != 0:
            fail("Could not create the application database. See logs\\createdb.log")

    log("Applying database migrations ...")
    code = run_logged(
        [str(PYTHON), "-m", "alembic", "upgrade", "head"],
        LOGS / "alembic.log",
        cwd=BACKEND,
        env=child_env(),
        timeout=300,
    )
    if code != 0:
        fail("Database migration failed. See logs\\alembic.log\n" + tail(LOGS / "alembic.log"))

    try:
        fingerprint_count = int(psql_scalar("SELECT count(*) FROM fingerprints") or 0)
    except Exception:
        fingerprint_count = 0

    if fingerprint_count < 12 or not SEED_MARKER.exists():
        log("Preparing the synthetic demo corpus (this can take a few minutes) ...")
        code = run_logged(
            [str(PYTHON), "-m", "scripts.seed"],
            LOGS / "seed.log",
            cwd=BACKEND,
            env=child_env(),
            timeout=None,
        )
        if code != 0:
            fail("Demo data preparation failed. See logs\\seed.log\n" + tail(LOGS / "seed.log"))
        SEED_MARKER.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="ascii")
    else:
        log(f"Existing demo database found ({fingerprint_count} specimens).")


# ---------------------------------------------------------------------------
# Backend and frontend processes
# ---------------------------------------------------------------------------

def start_backend() -> subprocess.Popen:
    if port_open(API_PORT):
        fail(
            f"Port {API_PORT} is already in use. Close the other program "
            "or run Stop.bat, then try again."
        )
    log(f"Starting API on http://127.0.0.1:{API_PORT} ...")
    out = (LOGS / "backend.out.log").open("ab", buffering=0)
    err = (LOGS / "backend.err.log").open("ab", buffering=0)
    proc = subprocess.Popen(
        [
            str(PYTHON),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(API_PORT),
        ],
        cwd=str(BACKEND),
        env=child_env(),
        stdout=out,
        stderr=err,
        stdin=DEVNULL,
        close_fds=True,
        creationflags=CREATE_NO_WINDOW,
    )
    (RUN / "backend.pid").write_text(str(proc.pid), encoding="ascii")
    if not wait_for_http(f"{API_URL}/health", 120):
        if proc.poll() is None:
            terminate(proc, "API")
        fail(
            "The API did not become ready. See logs\\backend.err.log\n"
            + tail(LOGS / "backend.err.log")
        )
    return proc


def start_web() -> subprocess.Popen:
    if port_open(WEB_PORT):
        fail(
            f"Port {WEB_PORT} is already in use. Close the other program "
            "or run Stop.bat, then try again."
        )
    log(f"Starting web interface on {WEB_URL} ...")
    env = child_env()
    env.update({"PORT": str(WEB_PORT), "HOSTNAME": "127.0.0.1"})
    out = (LOGS / "web.out.log").open("ab", buffering=0)
    err = (LOGS / "web.err.log").open("ab", buffering=0)
    proc = subprocess.Popen(
        [str(NODE), str(WEB / "server.js")],
        cwd=str(WEB),
        env=env,
        stdout=out,
        stderr=err,
        stdin=DEVNULL,
        close_fds=True,
        creationflags=CREATE_NO_WINDOW,
    )
    (RUN / "web.pid").write_text(str(proc.pid), encoding="ascii")
    if not wait_for_http(WEB_URL, 90):
        if proc.poll() is None:
            terminate(proc, "web interface")
        fail(
            "The web interface did not become ready. See logs\\web.err.log\n"
            + tail(LOGS / "web.err.log")
        )
    return proc


def stop_app_processes() -> None:
    for name in ("web", "backend"):
        pid = read_pid(RUN / f"{name}.pid")
        if process_alive(pid):
            log(f"Stopping {name} ...")
            kill_pid(pid)
        try:
            (RUN / f"{name}.pid").unlink()
        except OSError:
            pass


def stop_all() -> None:
    stop_app_processes()
    stop_pg()


def already_running() -> bool:
    return http_ok(f"{API_URL}/health") and http_ok(WEB_URL)


def open_browser() -> None:
    try:
        webbrowser.open_new_tab(WEB_URL)
    except Exception:
        pass


def banner() -> None:
    log("")
    log("=" * 64)
    log("  OBSIDIAN FORENSIC - Portable Edition")
    log("=" * 64)
    log(f"  Web interface : {WEB_URL}")
    log(f"  API docs      : http://127.0.0.1:{API_PORT}/docs")
    log(f"  Database      : PostgreSQL 16 on 127.0.0.1:{DB_PORT}")
    log("")
    log("  Demo accounts:")
    log("    admin@obsidianforensic.dev   / Admin#2026")
    log("    analyst@obsidianforensic.dev / Analyst#2026")
    log("    viewer@obsidianforensic.dev  / Viewer#2026")
    log("")
    log("  Keep this window open while using the application.")
    log("  Press Ctrl+C to stop all services.")
    log("=" * 64)
    log("")


# ---------------------------------------------------------------------------
# End-to-end self test
# ---------------------------------------------------------------------------

class HttpSession:
    def __init__(self) -> None:
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(self.jar),
        )

    def request(
        self,
        url: str,
        method: str = "GET",
        *,
        payload: object | None = None,
        raw: bytes | None = None,
        content_type: str | None = None,
        timeout: float = 120,
    ) -> tuple[int, dict[str, str], bytes]:
        headers: dict[str, str] = {}
        data: bytes | None = None
        if raw is not None:
            data = raw
            if content_type:
                headers["Content-Type"] = content_type
        elif payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return (
                    response.status,
                    {k.lower(): v for k, v in response.headers.items()},
                    response.read(),
                )
        except urllib.error.HTTPError as exc:
            return (
                exc.code,
                {k.lower(): v for k, v in exc.headers.items()},
                exc.read(),
            )

    def json(self, url: str, method: str = "GET", payload: object | None = None):
        status, headers, body = self.request(url, method, payload=payload)
        try:
            data = json.loads(body.decode("utf-8"))
        except Exception:
            data = None
        return status, headers, data, body


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]):
    boundary = "----ObsidianPortable" + uuid.uuid4().hex
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n"
            ).encode("utf-8")
        )
    for name, (filename, content, mime) in files.items():
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f"Content-Type: {mime}\r\n\r\n"
            ).encode("utf-8")
        )
        chunks.append(content)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def run_self_test() -> int:
    failures: list[tuple[str, str]] = []
    session = HttpSession()

    def check(name: str, fn):
        try:
            detail = fn()
            log(f"[PASS] {name}" + (f"  ({detail})" if detail else ""))
        except Exception as exc:
            failures.append((name, str(exc)))
            log(f"[FAIL] {name}: {exc}")

    def api(path: str, method: str = "GET", payload: object | None = None):
        return session.json(f"{API_URL}{path}", method, payload)

    def require(condition: bool, message: str) -> None:
        if not condition:
            raise AssertionError(message)

    state: dict[str, object] = {}

    def health():
        status, _, data, body = api("/health")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(data and data.get("database", {}).get("ok") is True, "database is not healthy")
        require(data and data.get("storage", {}).get("ok") is True, "storage is not healthy")
        return f"{data.get('app')} {data.get('version')}, DB OK, storage OK"

    def login():
        status, _, data, body = api(
            "/auth/login",
            "POST",
            {"email": "admin@obsidianforensic.dev", "password": "Admin#2026"},
        )
        require(status == 200, f"HTTP {status}: {body[:300]!r}")
        require(data and data.get("user", {}).get("email") == "admin@obsidianforensic.dev", "unexpected user")
        require("admin" in (data.get("user", {}).get("roles") or []), "admin role missing")
        return data["user"]["display_name"]

    def me():
        status, _, data, body = api("/auth/me")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(data and data.get("email") == "admin@obsidianforensic.dev", "session cookie not accepted")
        return data.get("display_name")

    def dashboard():
        status, _, data, body = api("/dashboard")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(data and int(data.get("total_fingerprints", 0)) >= 12, "expected seeded specimens")
        return f"{data.get('total_fingerprints')} specimens, {data.get('total_minutiae')} minutiae"

    def specimens():
        status, _, data, body = api("/fingerprints?page_size=100&status=active")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        items = data.get("items") or []
        require(len(items) >= 12, f"expected >=12 specimens, got {len(items)}")
        by_source = {item.get("source_sample_id"): item for item in items}
        left = by_source.get("SYN-LOOP-01-1") or items[0]
        right = by_source.get("SYN-LOOP-01-2") or items[1]
        state["left"] = left
        state["right"] = right
        return f"{len(items)} active records"

    def specimen_detail():
        left = state["left"]
        status, _, data, body = api(f"/fingerprints/{left['id']}")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(data and data.get("latest_analysis"), "analysis missing")
        require(int(data.get("minutiae_count") or 0) > 0, "no minutiae stored")
        assets = data.get("assets") or []
        require(bool(assets), "no assets stored")
        state["asset"] = next(
            (a for a in assets if a.get("asset_type") == "original"), assets[0]
        )
        return f"{data.get('fingerprint_code')}: {data.get('minutiae_count')} minutiae, {data.get('pattern_label')}"

    def asset():
        asset_info = state["asset"]
        status, headers, body = session.request(f"{API_URL}/assets/{asset_info['id']}")
        require(status == 200, f"HTTP {status}")
        require(headers.get("content-type", "").startswith("image/"), "asset is not an image")
        require(len(body) > 1000, "asset is unexpectedly small")
        return f"{headers.get('content-type')}, {len(body) // 1024} KB"

    def comparison():
        left = state["left"]
        right = state["right"]
        status, _, data, body = api(
            "/comparisons",
            "POST",
            {"left_fingerprint_id": left["id"], "right_fingerprint_id": right["id"]},
        )
        require(status == 201, f"HTTP {status}: {body[:300]!r}")
        require(data is not None and float(data.get("score") or 0) > 0, "empty score")
        require(data.get("decision"), "decision missing")
        require(isinstance(data.get("correspondences"), list), "correspondences missing")
        state["comparison"] = data
        return f"score {data.get('score')}, {data.get('decision')}, {len(data.get('correspondences') or [])} pairs"

    def comparison_detail():
        comparison = state["comparison"]
        status, _, data, body = api(f"/comparisons/{comparison['id']}")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(data and data.get("id") == comparison["id"], "comparison id mismatch")
        require(
            abs(float(data.get("score") or 0) - float(comparison.get("score") or 0)) < 0.001,
            "stored score changed",
        )
        require(data.get("correspondences"), "stored correspondences missing")
        return f"{len(data.get('correspondences'))} stored pairs"

    def search():
        left = state["left"]
        status, _, data, body = api(
            "/search", "POST", {"fingerprint_id": left["id"], "top_k": 5}
        )
        require(status == 201, f"HTTP {status}: {body[:300]!r}")
        results = data.get("results") or []
        require(bool(results), "no ranked candidates returned")
        require(results[0].get("candidate"), "candidate payload missing")
        state["search"] = data
        return f"{len(results)} candidates, best {results[0].get('score')}"

    def search_detail():
        job = state["search"]
        status, _, data, body = api(f"/search/{job['id']}")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(data and data.get("id") == job["id"], "search job id mismatch")
        require(data.get("results"), "stored search results missing")
        return f"{len(data.get('results'))} stored candidates"

    def settings_overview():
        status, _, data, body = api("/settings")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(data and data.get("thresholds"), "threshold profiles missing")
        require(data.get("retention_policies"), "retention policies missing")
        require(data.get("users"), "users missing")
        system = data.get("system") or {}
        require(system.get("database") == "connected", "settings database status is not connected")
        require((system.get("storage") or {}).get("ok") is True, "settings storage status is not OK")
        return f"{len(data['thresholds'])} threshold profiles, {len(data['users'])} users"

    def audit_log():
        status, _, data, body = api("/settings/audit?page_size=10")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(data and int(data.get("total") or 0) > 0, "audit log is empty")
        require(data.get("items"), "audit items missing")
        return f"{data.get('total')} audit entries"

    def cases():
        status, _, data, body = api("/cases")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        require(isinstance(data.get("items"), list), "case list missing")
        return f"{len(data.get('items') or [])} cases"

    def auth_guard():
        guest = HttpSession()
        status, _, data, body = guest.json(
            f"{API_URL}/auth/login",
            "POST",
            {"email": "admin@obsidianforensic.dev", "password": "definitely-wrong"},
        )
        require(status == 401, f"wrong password returned HTTP {status}")
        status, _, _, _ = guest.json(f"{API_URL}/fingerprints?page_size=1")
        require(status == 401, f"anonymous read returned HTTP {status}")

        viewer = HttpSession()
        status, _, data, body = viewer.json(
            f"{API_URL}/auth/login",
            "POST",
            {"email": "viewer@obsidianforensic.dev", "password": "Viewer#2026"},
        )
        require(status == 200, f"viewer login HTTP {status}: {body[:200]!r}")
        status, _, _, _ = viewer.json(f"{API_URL}/fingerprints?page_size=1")
        require(status == 200, f"viewer read returned HTTP {status}")
        status, _, _, _ = viewer.json(f"{API_URL}/settings")
        require(status == 403, f"viewer settings access returned HTTP {status}")
        status, _, _, _ = viewer.json(
            f"{API_URL}/comparisons",
            "POST",
            {
                "left_fingerprint_id": state["left"]["id"],
                "right_fingerprint_id": state["right"]["id"],
            },
        )
        require(status == 403, f"viewer comparison returned HTTP {status}")
        return "wrong password 401, viewer read 200 / write 403"

    def reports():
        status, _, data, body = api("/reports?page_size=20")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        items = data.get("items") or []
        require(bool(items), "no reports found")
        report_id = items[0]["id"]
        status, headers, body = session.request(f"{API_URL}/reports/{report_id}/pdf")
        require(status == 200, f"HTTP {status}")
        require(headers.get("content-type", "").startswith("application/pdf"), "not a PDF")
        require(body[:4] == b"%PDF", "invalid PDF header")
        return f"{len(items)} reports, PDF {len(body) // 1024} KB"

    def encyclopedia():
        status, _, data, body = api("/encyclopedia")
        require(status == 200, f"HTTP {status}: {body[:200]!r}")
        items = data.get("items") if isinstance(data, dict) else data
        require(bool(items), "no encyclopedia articles")
        return f"{len(items)} articles"

    def upload():
        sample = SAMPLES / "SYN-LOOP-01_imp1.png"
        require(sample.exists(), "sample image missing")
        content = sample.read_bytes()
        fields = {
            "source_dataset": "PORTABLE-TEST",
            "source_sample_id": f"PORTABLE-TEST-{uuid.uuid4().hex[:12]}",
            "source_license": "Synthetic / generated for this project",
            "consent_reference": "Automated portable self-test; no human subject",
            "notes": "Temporary record created by launcher.py --test",
            "analyze": "true",
        }
        body, content_type = multipart(
            fields, {"file": (sample.name, content, "image/png")}
        )
        status, headers, raw = session.request(
            f"{API_URL}/fingerprints",
            "POST",
            raw=body,
            content_type=content_type,
        )
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            data = None
        require(status == 201, f"HTTP {status}: {raw[:300]!r}")
        fingerprint = (data or {}).get("fingerprint") or {}
        require(bool(fingerprint.get("id")), "upload response has no fingerprint")
        require(int(fingerprint.get("minutiae_count") or 0) > 0, "uploaded image produced no minutiae")
        analysis = fingerprint.get("latest_analysis") or {}
        require(
            analysis.get("status") in {"completed", "insufficient"},
            f"unexpected analysis status: {analysis.get('status')}",
        )
        # Keep the demo database tidy: archive the temporary record.
        session.request(f"{API_URL}/fingerprints/{fingerprint['id']}", "DELETE")
        return f"{fingerprint.get('fingerprint_code')}: {fingerprint.get('minutiae_count')} minutiae, {analysis.get('status')}"

    def web_pages():
        paths = [
            "/",
            "/login",
            "/dashboard",
            "/analysis",
            "/comparison",
            "/database",
            "/search",
            "/reports",
            "/encyclopedia",
            "/settings",
        ]
        checked = 0
        for path in paths:
            status, headers, body = session.request(f"{WEB_URL}{path}")
            require(status == 200, f"{path} returned HTTP {status}")
            require(
                headers.get("content-type", "").startswith("text/html"),
                f"{path} did not return HTML",
            )
            require(len(body) > 500, f"{path} returned an empty page")
            checked += 1
        return f"{checked} pages rendered"

    def proxy():
        status, headers, data, body = session.json(f"{WEB_URL}/api/v1/health")
        require(status == 200, f"proxy health HTTP {status}: {body[:200]!r}")
        require(data and data.get("database", {}).get("ok") is True, "proxy DB health failed")

        proxy_session = HttpSession()
        status, headers, data, body = proxy_session.json(
            f"{WEB_URL}/api/v1/auth/login",
            "POST",
            {"email": "admin@obsidianforensic.dev", "password": "Admin#2026"},
        )
        require(status == 200, f"proxy login HTTP {status}: {body[:200]!r}")
        cookies = {cookie.name for cookie in proxy_session.jar}
        require("obsidian_session" in cookies, "session cookie was not set through the proxy")
        status, _, data, body = proxy_session.json(f"{WEB_URL}/api/v1/auth/me")
        require(status == 200 and data and data.get("email"), "cookie not honoured through proxy")
        return "Next.js rewrites + HttpOnly cookie OK"

    check("API health", health)
    check("Admin login", login)
    check("Authenticated session", me)
    check("Dashboard", dashboard)
    check("Specimen database", specimens)
    check("Specimen detail", specimen_detail)
    check("Protected image asset", asset)
    check("Pair comparison", comparison)
    check("Stored comparison detail", comparison_detail)
    check("Candidate search", search)
    check("Stored search detail", search_detail)
    check("Settings overview", settings_overview)
    check("Audit log", audit_log)
    check("Cases", cases)
    check("Authentication and roles", auth_guard)
    check("PDF reports", reports)
    check("Encyclopedia", encyclopedia)
    check("Image upload + analysis", upload)
    check("Web pages", web_pages)
    check("Web-to-API proxy", proxy)

    log("")
    if failures:
        log(f"SELF TEST FAILED: {len(failures)} check(s) failed.")
        for name, error in failures:
            log(f"  - {name}: {error}")
        return 1
    log("SELF TEST PASSED: all checks succeeded.")
    return 0


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------

def run_normal(no_browser: bool) -> int:
    if already_running():
        log("OBSIDIAN FORENSIC is already running. Opening the browser ...")
        open_browser()
        return 0
    if port_open(API_PORT) or port_open(WEB_PORT):
        fail(
            f"Port {API_PORT} or {WEB_PORT} is already in use. "
            "Close the other application, or run Stop.bat if this is a previous instance."
        )
    if port_open(DB_PORT) and not pg_ready():
        fail(
            f"Port {DB_PORT} is already in use by another application. "
            "Close it, then try again."
        )

    start_pg()
    ensure_database()
    backend = start_backend()
    web = start_web()

    banner()
    if not no_browser:
        open_browser()

    try:
        while True:
            time.sleep(1)
            if backend.poll() is not None:
                fail(
                    "The API process stopped unexpectedly. See logs\\backend.err.log\n"
                    + tail(LOGS / "backend.err.log")
                )
            if web.poll() is not None:
                fail(
                    "The web interface process stopped unexpectedly. See logs\\web.err.log\n"
                    + tail(LOGS / "web.err.log")
                )
    except KeyboardInterrupt:
        log("")
        log("Shutdown requested.")
        return 0
    finally:
        terminate(web, "web interface")
        terminate(backend, "API")
        stop_pg()
        stop_app_processes()


def run_test() -> int:
    if port_open(API_PORT) or port_open(WEB_PORT):
        fail(
            f"The self test needs ports {API_PORT} and {WEB_PORT} to be free. "
            "Run Stop.bat first, then try again."
        )
    if port_open(DB_PORT) and not pg_ready():
        fail(
            f"Port {DB_PORT} is already in use by another application. "
            "Close it, then try again."
        )
    start_pg()
    ensure_database()
    backend = None
    web = None
    try:
        backend = start_backend()
        web = start_web()
        return run_self_test()
    finally:
        terminate(web, "web interface")
        terminate(backend, "API")
        stop_pg()
        stop_app_processes()


def run_reset(assume_yes: bool) -> int:
    if not assume_yes:
        log("This will delete the local portable database and stored assets,")
        log("then rebuild the synthetic demo corpus. Continue? [y/N]")
        answer = sys.stdin.readline().strip().lower()
        if answer not in {"y", "yes"}:
            log("Cancelled.")
            return 0

    stop_all()
    for path in (PGDATA, STORAGE, TEMP):
        if path.exists():
            log(f"Deleting {path} ...")
            shutil.rmtree(path, ignore_errors=True)
    for path in (SEED_MARKER, SECRET_FILE):
        try:
            path.unlink()
        except OSError:
            pass
    STORAGE.mkdir(parents=True, exist_ok=True)
    TEMP.mkdir(parents=True, exist_ok=True)

    start_pg()
    ensure_database()
    stop_pg()
    log("")
    log("Reset complete. Run Start.bat to launch the application.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="OBSIDIAN FORENSIC portable launcher",
        add_help=True,
    )
    parser.add_argument("--test", action="store_true", help="run the end-to-end self test")
    parser.add_argument("--stop", action="store_true", help="stop all portable services")
    parser.add_argument("--reset", action="store_true", help="rebuild the demo database")
    parser.add_argument("--yes", action="store_true", help="skip the reset confirmation")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    args = parser.parse_args()

    ensure_layout()

    if args.stop:
        stop_all()
        log("All portable services are stopped.")
        return 0
    if args.reset:
        return run_reset(args.yes)
    if args.test:
        return run_test()
    return run_normal(args.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
