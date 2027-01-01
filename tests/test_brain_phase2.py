"""Pruebas automatizadas para NOVA Brain — Módulo Cognitivo (Fase 2: Interfaz Visual).

Solo librería estándar de Python (unittest + subprocess para node --check opcional).
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import launch_nova_brain  # noqa: E402


def _http_request(
    base_url: str,
    method: str,
    path: str,
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    req_headers = dict(headers or {})
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = Request(f"{base_url}{path}", data=data, headers=req_headers, method=method)
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, err.read()


class TestBrainPhase2(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="nova_brain_p2_test_")
        self.db_path = Path(self._tmpdir.name) / "data" / "nova_memory.db"
        self.server, self.port = launch_nova_brain.start_local_server(
            APP_DIR,
            "127.0.0.1",
            0,
            db_path=self.db_path,
        )
        self.base_url = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.brain_api.close()
        self._tmpdir.cleanup()

    def _get_json(self, path: str) -> tuple[int, dict]:
        st, _, body = _http_request(self.base_url, "GET", path)
        return st, json.loads(body.decode("utf-8"))

    def _post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        st, _, body = _http_request(self.base_url, "POST", path, payload=payload)
        return st, json.loads(body.decode("utf-8"))

    def test_01_graph_endpoint_blank_and_populated(self) -> None:
        """GET /api/brain/graph devuelve nodos/aristas exactos y respeta limit y validaciones."""
        st, blank = self._get_json("/api/brain/graph")
        self.assertEqual(st, 200)
        self.assertEqual(blank["limit"], 60)
        self.assertEqual(blank["total_concepts"], 0)
        self.assertEqual(blank["nodes"], [])
        self.assertEqual(blank["edges"], [])

        triples = [
            ("yo", "es_un", "cerebro_simbolico", 0.95, "sistema"),
            ("perro", "es_un", "mamifero", 0.95, "biologia"),
            ("mamifero", "tiene", "sangre_caliente", 0.90, "biologia"),
            ("lluvia", "causa", "piso_mojado", 0.92, "vial"),
        ]
        for s, r, o, c, src in triples:
            st_t, _ = self._post_json(
                "/api/brain/teach",
                {"subject": s, "relation": r, "object": o, "confidence": c, "source_title": src},
            )
            self.assertEqual(st_t, 201)

        st, graph = self._get_json("/api/brain/graph?limit=60")
        self.assertEqual(st, 200)
        self.assertEqual(graph["total_concepts"], 7)
        self.assertEqual(len(graph["nodes"]), 7)
        self.assertEqual(len(graph["edges"]), 4)

        for node in graph["nodes"]:
            self.assertTrue({"id", "name", "display_name", "degree"}.issubset(node.keys()))
        for edge in graph["edges"]:
            self.assertTrue(
                {"id", "source_id", "target_id", "relation", "frequency", "confidence", "source_title"}.issubset(
                    edge.keys()
                )
            )

        # Con limit=2, solo aristas cuyos extremos estén dentro de los 2 nodos elegidos
        st_lim, limited = self._get_json("/api/brain/graph?limit=2")
        self.assertEqual(st_lim, 200)
        self.assertEqual(limited["limit"], 2)
        self.assertEqual(limited["total_concepts"], 7)
        self.assertEqual(len(limited["nodes"]), 2)
        selected_ids = {n["id"] for n in limited["nodes"]}
        for edge in limited["edges"]:
            self.assertIn(edge["source_id"], selected_ids)
            self.assertIn(edge["target_id"], selected_ids)

        # Parámetro limit inválido y método no permitido
        for bad in ("limit=0", "limit=-5", "limit=abc"):
            st_bad, _ = self._get_json(f"/api/brain/graph?{bad}")
            self.assertEqual(st_bad, 400)
        st_405, _ = self._post_json("/api/brain/graph", {})
        self.assertEqual(st_405, 405)

    def test_02_stdlib_only_imports_in_brain_core(self) -> None:
        """Confirma vía AST que brain_core/ mantiene cero dependencias externas."""
        stdlib_names = sys.stdlib_module_names
        for py_file in sorted((APP_DIR / "brain_core").glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertIn(alias.name.split(".")[0], stdlib_names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    self.assertIn(node.module.split(".")[0], stdlib_names)

    def test_03_html_ui_integrity_offline_and_js_syntax(self) -> None:
        """Valida integración de Cerebro Cognitivo, cero CDNs/pixelado y sintaxis JS en nova_brain.html."""
        html_path = APP_DIR / "dist" / "nova_brain.html"
        html = html_path.read_text(encoding="utf-8")

        for token in (
            "Cerebro Cognitivo",
            "/api/brain/status",
            "/api/brain/teach",
            "/api/brain/ask",
            "/api/brain/unknowns",
            "/api/brain/reset",
            "/api/brain/graph?limit=60",
            'id="brainGraphCanvas"',
            "Modo seguro sin servidor:",
        ):
            self.assertIn(token, html, f"Falta '{token}' en dist/nova_brain.html")

        self.assertNotIn("image-rendering: pixelated", html.lower())
        self.assertIsNone(re.search(r'<script[^>]+src=["\']https?://', html, re.IGNORECASE))
        self.assertIsNone(re.search(r'<link[^>]+href=["\']https?://', html, re.IGNORECASE))

        node_bin = shutil.which("node")
        if node_bin:
            scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.DOTALL | re.IGNORECASE)
            self.assertGreater(len(scripts), 0)
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
                tf.write(scripts[-1])
                js_tmp = Path(tf.name)
            try:
                proc = subprocess.run([node_bin, "--check", str(js_tmp)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, f"node --check falló: {proc.stderr}")
            finally:
                js_tmp.unlink(missing_ok=True)

    def test_04_zero_regressions_static_and_range_206(self) -> None:
        """Confirma HTTP 200 en dist/nova_brain.html y HTTP 206 Byte-Range en video MP4."""
        st_html, _, body_html = _http_request(self.base_url, "GET", "/dist/nova_brain.html")
        self.assertEqual(st_html, 200)
        self.assertGreater(len(body_html), 1_000_000)

        mp4_files = sorted((APP_DIR / "projects" / "manejo-autonomo" / "videos").rglob("*.mp4"))
        self.assertGreater(len(mp4_files), 0)
        rel_mp4 = "/" + mp4_files[0].relative_to(APP_DIR).as_posix()
        st_206, headers_206, body_206 = _http_request(
            self.base_url,
            "GET",
            rel_mp4,
            headers={"Range": "bytes=0-1023"},
        )
        self.assertEqual(st_206, 206)
        self.assertEqual(len(body_206), 1024)
        self.assertTrue(headers_206.get("content-range", "").startswith("bytes 0-1023/"))


if __name__ == "__main__":
    unittest.main()
