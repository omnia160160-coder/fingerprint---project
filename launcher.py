"""Veridian portable launcher.

Double-click ``Start.bat`` to run.  This script starts the bundled Flask
application on a free local port, opens the default web browser and keeps the
server running until this window is closed.  It uses only the Python runtime
inside the ``runtime`` folder, so nothing has to be installed on the machine.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_DIR = ROOT / "app"
RUNTIME_EXE = ROOT / "runtime" / "python" / "python.exe"
PORT_FILE = APP_DIR / "instance" / ".server_port"


def _is_veridian(port: int) -> bool:
    """Return True when a running Veridian instance answers on this port."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/healthz", timeout=0.8
        ) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read().decode("utf-8"))
            return payload.get("service") == "veridian"
    except Exception:
        return False


def _port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _saved_port() -> int | None:
    """Return the port of this same package if it is still running."""
    try:
        port = int(PORT_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return None
    if _is_veridian(port):
        return port
    try:
        PORT_FILE.unlink()
    except OSError:
        pass
    return None


def _choose_port() -> tuple[int, bool]:
    """Pick a port.  Returns (port, already_running)."""
    requested = os.environ.get("PORT", "").strip()
    if requested:
        try:
            port = int(requested)
        except ValueError:
            raise SystemExit("PORT must be a number.")
        if _is_veridian(port):
            return port, True
        if not _port_is_free(port):
            raise SystemExit(
                f"Port {port} is already used by another application. "
                "Close it or remove the PORT variable and try again."
            )
        return port, False

    saved = _saved_port()
    if saved is not None:
        return saved, True

    for port in range(8000, 8021):
        if _port_is_free(port):
            return port, False
    raise SystemExit("No free local port was found between 8000 and 8020.")


def _open_browser_when_ready(port: int, url: str) -> None:
    for _ in range(200):
        if _is_veridian(port):
            break
        time.sleep(0.25)
    else:
        print(f"  The server did not answer in time. Open {url} manually.")
        return
    if os.environ.get("VERIDIAN_NO_BROWSER") == "1":
        return
    try:
        webbrowser.open(url)
    except Exception:
        print(f"  Could not open a browser automatically. Open {url} manually.")


def main() -> int:
    if not RUNTIME_EXE.exists():
        print("  ERROR: the bundled Python runtime is missing.")
        print("  Make sure the whole Fingerprint_System_Portable folder was copied.")
        return 1
    if not (APP_DIR / "app.py").exists():
        print("  ERROR: the application files are missing from the 'app' folder.")
        return 1

    port, already_running = _choose_port()
    url = f"http://127.0.0.1:{port}"

    print("=" * 66)
    print("  Veridian - Forensic Fingerprint Comparison (Portable)")
    print("=" * 66)
    print(f"  Address : {url}")
    print("  Stop    : close this window, or press Ctrl+C")
    print("  Data    : app\\instance\\forensic.db")
    print("=" * 66)

    if already_running:
        print("  Veridian is already running. Opening it in your browser...")
        if os.environ.get("VERIDIAN_NO_BROWSER") != "1":
            try:
                webbrowser.open(url)
            except Exception:
                pass
        return 0

    os.chdir(APP_DIR)
    if str(APP_DIR) not in sys.path:
        sys.path.insert(0, str(APP_DIR))
    os.environ.setdefault("VERIDIAN_PORTABLE", "1")

    from app import app  # noqa: E402  (import after paths are prepared)

    threading.Thread(
        target=_open_browser_when_ready, args=(port, url), daemon=True
    ).start()

    try:
        PORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        PORT_FILE.write_text(str(port), encoding="utf-8")
    except OSError:
        pass

    print("  Starting the local server...\n")
    try:
        app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False,
                threaded=True)
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        print(f"\n  ERROR: could not start the server: {exc}")
        return 1
    finally:
        try:
            if PORT_FILE.exists() and PORT_FILE.read_text(encoding="utf-8").strip() == str(port):
                PORT_FILE.unlink()
        except OSError:
            pass

    print("\n  Server stopped. Your evidence data is preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
