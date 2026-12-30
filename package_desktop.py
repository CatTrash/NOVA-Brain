#!/usr/bin/env python3
"""NOVA Brain — Empaquetador de Aplicación de Escritorio (NOVA_Brain_Desktop.zip).

Genera un archivo ZIP autocontenido y multiplataforma listo para descargar y
ejecutar con 1 clic en Windows, macOS o Linux, manteniendo un tamaño limpio
(~30–45 MB) y verificando integridad con `zipfile.testzip()`.

Uso:
    python3 package_desktop.py
    python3 package_desktop.py --output /home/antigravity/NOVA_Brain_Desktop.zip
    python3 package_desktop.py --output /home/antigravity/NOVA_Brain_Desktop.zip --copy-to /ruta/destino.zip
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from typing import Dict, List, Optional, Sequence, Tuple


APP_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = APP_DIR.parent / "NOVA_Brain_Desktop.zip"
DEFAULT_ROOT_NAME = "NOVA_Brain"
DEFAULT_MAX_ZIP_MB = 45.0

ROOT_FILES: Tuple[Tuple[str, int], ...] = (
    ("launch_nova_brain.py", 0o755),
    ("NOVA_Brain_Windows.bat", 0o644),
    ("NOVA_Brain_Mac.command", 0o755),
    ("NOVA_Brain_Linux.sh", 0o755),
    ("README.md", 0o644),
    ("LICENSE", 0o644),
    ("requirements.txt", 0o644),
)

SKIP_NAMES = {"__pycache__", ".git", ".DS_Store", "Thumbs.db", ".pytest_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".tmp", ".bak", ".log"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _should_skip(path: Path) -> bool:
    for part in path.parts:
        if part in SKIP_NAMES:
            return True
    return path.suffix.lower() in SKIP_SUFFIXES


def _reencode_mp4(src: Path, dst: Path, crf: int) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(src),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        str(crf),
        "-preset",
        "fast",
        "-movflags",
        "+faststart",
        str(dst),
    ]
    subprocess.run(cmd, check=True)


def _write_entry(
    zf: zipfile.ZipFile,
    src_path: Path,
    arcname: str,
    mode: int = 0o644,
    compress_type: int = zipfile.ZIP_DEFLATED,
    compresslevel: Optional[int] = 6,
) -> None:
    st = src_path.stat()
    mtime = time.localtime(st.st_mtime)
    dt = (
        max(1980, mtime.tm_year),
        mtime.tm_mon,
        mtime.tm_mday,
        mtime.tm_hour,
        mtime.tm_min,
        mtime.tm_sec,
    )
    info = zipfile.ZipInfo(filename=arcname, date_time=dt)
    info.create_system = 3  # Unix permissions preserved on macOS/Linux
    info.external_attr = ((0o100000 | (mode & 0o777)) & 0xFFFF) << 16
    info.compress_type = compress_type
    data = src_path.read_bytes()
    if compress_type == zipfile.ZIP_DEFLATED and compresslevel is not None:
        zf.writestr(info, data, compress_type=compress_type, compresslevel=compresslevel)
    else:
        zf.writestr(info, data, compress_type=compress_type)


def collect_package_files(app_dir: Path) -> Tuple[List[Tuple[Path, str, int]], List[Tuple[Path, str]]]:
    """Return (non_video_entries, video_entries) as (src_path, rel_arc_path[, mode])."""
    entries: List[Tuple[Path, str, int]] = []
    videos: List[Tuple[Path, str]] = []

    for rel, mode in ROOT_FILES:
        src = app_dir / rel
        if not src.is_file():
            raise FileNotFoundError(f"Archivo requerido no encontrado: {src}")
        entries.append((src, rel, mode))

    dist_html = app_dir / "dist" / "nova_brain.html"
    if not dist_html.is_file():
        raise FileNotFoundError(f"Bundle HTML requerido no encontrado: {dist_html}")
    entries.append((dist_html, "dist/nova_brain.html", 0o644))

    projects_json = app_dir / "projects" / "projects.json"
    if not projects_json.is_file():
        raise FileNotFoundError(f"Registro de proyectos no encontrado: {projects_json}")
    entries.append((projects_json, "projects/projects.json", 0o644))

    proj_root = app_dir / "projects" / "manejo-autonomo"
    if not proj_root.is_dir():
        raise FileNotFoundError(f"Carpeta de proyecto no encontrada: {proj_root}")

    for json_file in sorted(proj_root.glob("*.json")):
        if not _should_skip(json_file):
            rel = json_file.relative_to(app_dir).as_posix()
            entries.append((json_file, rel, 0o644))

    tele_root = proj_root / "telemetry"
    if tele_root.is_dir():
        for tele_file in sorted(tele_root.rglob("*.json")):
            if not _should_skip(tele_file):
                rel = tele_file.relative_to(app_dir).as_posix()
                entries.append((tele_file, rel, 0o644))

    vid_root = proj_root / "videos"
    if vid_root.is_dir():
        for vid_file in sorted(vid_root.rglob("*.mp4")):
            if not _should_skip(vid_file):
                rel = vid_file.relative_to(app_dir).as_posix()
                videos.append((vid_file, rel))

    return entries, videos


def _build_zip_archive(
    out_zip: Path,
    root_name: str,
    entries: Sequence[Tuple[Path, str, int]],
    videos: Sequence[Tuple[Path, str]],
) -> None:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = out_zip.with_suffix(out_zip.suffix + ".tmp")
    try:
        with zipfile.ZipFile(tmp_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for src, rel, mode in entries:
                _write_entry(
                    zf,
                    src,
                    f"{root_name}/{rel}",
                    mode=mode,
                    compress_type=zipfile.ZIP_DEFLATED,
                    compresslevel=6,
                )
            for src, rel in videos:
                _write_entry(
                    zf,
                    src,
                    f"{root_name}/{rel}",
                    mode=0o644,
                    compress_type=zipfile.ZIP_STORED,
                    compresslevel=None,
                )
        # Integrity check before replacing target
        with zipfile.ZipFile(tmp_zip, mode="r") as zf_check:
            bad = zf_check.testzip()
            if bad is not None:
                raise RuntimeError(f"Error de integridad ZIP en entrada: {bad}")
        tmp_zip.replace(out_zip)
    finally:
        if tmp_zip.exists():
            tmp_zip.unlink()


def package_desktop(
    app_dir: Path = APP_DIR,
    output_zip: Path = DEFAULT_OUTPUT,
    copy_to: Optional[Path] = None,
    root_name: str = DEFAULT_ROOT_NAME,
    max_zip_mb: float = DEFAULT_MAX_ZIP_MB,
) -> Dict[str, object]:
    entries, orig_videos = collect_package_files(app_dir)
    max_bytes = int(max_zip_mb * 1024 * 1024)
    reencoded_crf: Optional[int] = None

    _build_zip_archive(output_zip, root_name, entries, orig_videos)

    if output_zip.stat().st_size > max_bytes and orig_videos and shutil.which("ffmpeg"):
        with tempfile.TemporaryDirectory(prefix="nova_pkg_vid_") as tmpd:
            tmp_dir = Path(tmpd)
            for crf in (27, 29, 31, 33):
                reencoded_crf = crf
                new_videos: List[Tuple[Path, str]] = []
                for src, rel in orig_videos:
                    dst = tmp_dir / f"crf{crf}" / rel
                    _reencode_mp4(src, dst, crf=crf)
                    new_videos.append((dst, rel))
                _build_zip_archive(output_zip, root_name, entries, new_videos)
                if output_zip.stat().st_size <= max_bytes:
                    break

    # Final verification pass
    with zipfile.ZipFile(output_zip, mode="r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"testzip() falló en: {bad}")
        namelist = zf.namelist()

    zip_sha = sha256_file(output_zip)
    zip_size = output_zip.stat().st_size

    copy_path_str: Optional[str] = None
    if copy_to is not None:
        copy_to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(output_zip, copy_to)
        copy_sha = sha256_file(copy_to)
        if copy_sha != zip_sha:
            raise RuntimeError(f"SHA256 mismatch al copiar ZIP: {zip_sha} vs {copy_sha}")
        copy_path_str = str(copy_to)

    telemetry_count = sum(1 for n in namelist if "/telemetry/" in n and n.endswith(".json"))
    video_count = sum(1 for n in namelist if "/videos/" in n and n.endswith(".mp4"))

    return {
        "zip_path": str(output_zip),
        "copy_path": copy_path_str,
        "root_folder": root_name,
        "size_bytes": zip_size,
        "size_mb": round(zip_size / (1024 * 1024), 2),
        "sha256": zip_sha,
        "file_count": len(namelist),
        "video_count": video_count,
        "telemetry_count": telemetry_count,
        "reencoded_crf": reencoded_crf,
        "testzip": "OK",
    }


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Empaqueta NOVA Brain en un archivo NOVA_Brain_Desktop.zip listo para PC."
    )
    parser.add_argument("--app-dir", type=Path, default=APP_DIR, help="Directorio raíz de nova-brain")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Ruta del archivo ZIP de salida (default: ../NOVA_Brain_Desktop.zip)",
    )
    parser.add_argument(
        "--copy-to",
        type=Path,
        default=None,
        help="Ruta opcional adicional para copiar el ZIP con verificación SHA256 exacta",
    )
    parser.add_argument("--root-name", default=DEFAULT_ROOT_NAME, help="Carpeta raíz dentro del ZIP")
    parser.add_argument(
        "--max-zip-mb",
        type=float,
        default=DEFAULT_MAX_ZIP_MB,
        help="Tamaño máximo objetivo del ZIP en MB (default: 45.0)",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    summary = package_desktop(
        app_dir=args.app_dir,
        output_zip=args.output,
        copy_to=args.copy_to,
        root_name=args.root_name,
        max_zip_mb=args.max_zip_mb,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
