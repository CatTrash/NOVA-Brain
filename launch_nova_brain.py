#!/usr/bin/env python3
"""NOVA Brain — Lanzador de Aplicación de Escritorio (Windows / macOS / Linux).

Uso:
    python launch_nova_brain.py
    python launch_nova_brain.py --port 8765
    python launch_nova_brain.py --mode browser
    python launch_nova_brain.py --mode server-only --port 8888
"""

from __future__ import annotations

import argparse
from functools import partial
import http.server
import mimetypes
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser


APP_DIR = Path(__file__).resolve().parent
DIST_HTML = APP_DIR / "dist" / "nova_brain.html"


class RangeHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    """HTTP handler with Byte-Range support (206 Partial Content) for smooth MP4 seeking."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        # Keep launcher console clean unless NOVA_DEBUG=1
        if os.environ.get("NOVA_DEBUG") == "1":
            super().log_message(format, *args)

    def end_headers(self) -> None:
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "", "/index.html"):
            self.path = "/dist/nova_brain.html"

        range_header = self.headers.get("Range")
        path = self.translate_path(self.path)
        if not range_header or not os.path.isfile(path):
            super().do_GET()
            return

        match = re.match(r"bytes=(\d*)-(\d*)", range_header.strip())
        if not match:
            super().do_GET()
            return

        file_size = os.path.getsize(path)
        start_str, end_str = match.groups()
        start = int(start_str) if start_str else 0
        end = int(end_str) if end_str else file_size - 1
        start = max(0, min(start, file_size - 1))
        end = max(start, min(end, file_size - 1))
        length = end - start + 1

        ctype, _ = mimetypes.guess_type(path)
        self.send_response(206)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.send_header("Content-Length", str(length))
        self.end_headers()

        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(65536, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except BrokenPipeError:
                    break
                remaining -= len(chunk)


def find_free_port(preferred: int, host: str = "127.0.0.1") -> int:
    """Return preferred port if available, otherwise ask OS for an ephemeral port."""
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, port))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    return preferred


def start_local_server(root_dir: Path, host: str, port: int) -> tuple[http.server.ThreadingHTTPServer, int]:
    actual_port = find_free_port(port, host)
    handler = partial(RangeHTTPRequestHandler, directory=str(root_dir))
    server = http.server.ThreadingHTTPServer((host, actual_port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


def try_open_app_mode_browser(url: str) -> bool:
    """Attempt to launch Chrome/Edge/Brave/Chromium in chromeless desktop --app mode."""
    candidates = [
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
        "brave-browser",
    ]
    if sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            ]
        )
    elif os.name == "nt":
        program_files = [
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        for base in program_files:
            if not base:
                continue
            candidates.extend(
                [
                    os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                    os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                    os.path.join(base, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                ]
            )

    for binary in candidates:
        resolved = binary if os.path.isfile(binary) else shutil.which(binary)
        if resolved:
            try:
                subprocess.Popen(
                    [resolved, f"--app={url}", "--window-size=1480,920"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except OSError:
                continue
    return False


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="NOVA Brain — Aplicación de Escritorio para Laboratorio de Redes Neuronales"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Dirección local del servidor (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Puerto HTTP local preferido (default: 8765)")
    parser.add_argument(
        "--mode",
        choices=("auto", "webview", "browser", "server-only"),
        default="auto",
        help="Modo de ventana: auto (pywebview o app-browser), webview, browser o server-only",
    )
    parser.add_argument("--width", type=int, default=1480, help="Ancho inicial de ventana (default: 1480)")
    parser.add_argument("--height", type=int, default=920, help="Alto inicial de ventana (default: 920)")
    parser.add_argument("--title", default="NOVA Brain — Laboratorio de Redes Neuronales", help="Título de la ventana")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not DIST_HTML.is_file():
        print(f"[NOVA Brain] No se encontró {DIST_HTML}.", file=sys.stderr)
        print("Ejecuta primero: python -m road_pilot.viz.nova_brain_builder", file=sys.stderr)
        return 1

    server, port = start_local_server(APP_DIR, args.host, args.port)
    url = f"http://{args.host}:{port}/dist/nova_brain.html"
    print("═══════════════════════════════════════════════════════════")
    print("  NOVA Brain — Laboratorio de Redes Neuronales")
    print(f"  Servidor local activo: {url}")
    print("═══════════════════════════════════════════════════════════")

    if args.mode == "server-only":
        print("Modo servidor activo. Presiona Ctrl+C para salir.")
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
        return 0

    if args.mode in ("auto", "webview"):
        try:
            import webview  # type: ignore[import-not-found]

            print("Abriendo ventana nativa de escritorio (pywebview)...")
            webview.create_window(
                args.title,
                url,
                width=args.width,
                height=args.height,
                min_size=(1080, 680),
                background_color="#070b14",
            )
            webview.start()
            server.shutdown()
            return 0
        except Exception:
            if args.mode == "webview":
                print("[NOVA Brain] pywebview no está instalado. Instala con: pip install pywebview", file=sys.stderr)
                server.shutdown()
                return 1

    print("Abriendo NOVA Brain en modo aplicación de escritorio...")
    if not try_open_app_mode_browser(url):
        webbrowser.open(url)

    print("Presiona Ctrl+C en esta terminal para cerrar el servidor local.")
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\nCerrando NOVA Brain...")
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
