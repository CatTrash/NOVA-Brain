"""Pruebas automatizadas para NOVA Brain — Módulo Cognitivo (Fase 1).

Solo librería estándar de Python (unittest). Verifica:
1. Cerebro en blanco ("¿Quién eres?" -> known=False + registro en unknowns).
2. Aprendizaje y persistencia real al cerrar y reabrir SQLite.
3. Deducción paso a paso (herencia + transitividad + confianza atenuada).
4. Cero regresiones en dist/nova_brain.html y HTTP 206 Byte-Range,
   además de auditoría AST (cero dependencias externas) y bordes lógicos.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from brain_core.memory import ALLOWED_RELATIONS, BrainMemory, normalize_text  # noqa: E402
from brain_core.reasoner import BrainReasoner, parse_question  # noqa: E402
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


class TestBrainPhase1(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="nova_brain_test_")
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
        status, _, body = _http_request(self.base_url, "GET", path)
        return status, json.loads(body.decode("utf-8"))

    def _post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        status, _, body = _http_request(self.base_url, "POST", path, payload=payload)
        return status, json.loads(body.decode("utf-8"))

    def test_01_blank_brain_honest_unknown_and_auto_resolve(self) -> None:
        """Escenario 1: cerebro en blanco responde honestamente 'no sé' y registra 'yo' en unknowns."""
        st, info = self._get_json("/api/brain/status")
        self.assertEqual(st, 200)
        self.assertEqual(info["concepts_count"], 0)
        self.assertEqual(info["facts_count"], 0)
        self.assertEqual(info["pending_unknowns_count"], 0)
        self.assertGreater(info["db_size_kb"], 0.0)
        self.assertEqual(tuple(info["allowed_relations"]), ALLOWED_RELATIONS)

        st, answer = self._post_json("/api/brain/ask", {"question": "¿Quién eres?"})
        self.assertEqual(st, 200)
        self.assertFalse(answer["known"])
        self.assertEqual(answer["confidence"], 0.0)
        self.assertEqual(answer["reasoning_tree"], [])
        self.assertEqual(answer["missing_concepts"], ["yo"])
        self.assertIn("no lo se", normalize_text(answer["answer_text"]))
        self.assertIn("yo", answer["answer_text"].lower())

        st, unknowns = self._get_json("/api/brain/unknowns?status=pending")
        self.assertEqual(st, 200)
        self.assertEqual(unknowns["count"], 1)
        self.assertEqual(unknowns["unknowns"][0]["missing_concept"], "yo")
        self.assertEqual(unknowns["unknowns"][0]["status"], "pending")

        # Al enseñar un hecho sobre 'yo', el vacío pendiente se marca como resolved
        st, taught = self._post_json(
            "/api/brain/teach",
            {
                "subject": "yo",
                "relation": "es_un",
                "object": "cerebro_simbolico",
                "frequency": 1.0,
                "confidence": 0.95,
                "source_title": "manual_sistema",
                "source_type": "system",
            },
        )
        self.assertEqual(st, 201)
        self.assertEqual(taught["resolved_unknowns"], 1)

        st, pending_after = self._get_json("/api/brain/unknowns?status=pending")
        self.assertEqual(st, 200)
        self.assertEqual(pending_after["count"], 0)

        st, resolved_after = self._get_json("/api/brain/unknowns?status=resolved")
        self.assertEqual(st, 200)
        self.assertEqual(resolved_after["count"], 1)

    def test_02_learning_and_sqlite_persistence(self) -> None:
        """Escenario 2: cerrar y reabrir SQLite conserva todos los hechos, conceptos y fuentes."""
        persist_db = Path(self._tmpdir.name) / "persist.db"
        samples = [
            ("perro", "es_un", "mamifero", 1.0, 0.95, "biologia_basica", "book"),
            ("mamifero", "tiene", "sangre_caliente", 1.0, 0.90, "biologia_basica", "book"),
            ("lluvia", "causa", "piso_mojado", 0.95, 0.92, "manual_vial", "manual"),
            ("piso_mojado", "causa", "frenado_largo", 0.90, 0.85, "manual_vial", "manual"),
        ]

        mem1 = BrainMemory(persist_db)
        for subj, rel, obj, freq, conf, src_title, src_type in samples:
            mem1.teach_fact(subj, rel, obj, freq, conf, src_title, src_type)
        mem1.close()

        # Reabrir una conexión completamente nueva
        with BrainMemory(persist_db) as mem2:
            status = mem2.get_status()
            self.assertEqual(status["facts_count"], 4)
            self.assertEqual(status["concepts_count"], 6)
            self.assertEqual(status["sources_count"], 2)

            dog = mem2.resolve_concept("perro")
            self.assertIsNotNone(dog)
            dog_facts = mem2.get_facts_for_subject(dog["id"])
            self.assertEqual(len(dog_facts), 1)
            self.assertEqual(dog_facts[0]["relation"], "es_un")
            self.assertEqual(dog_facts[0]["object_name"], "mamifero")
            self.assertEqual(dog_facts[0]["source_title"], "biologia_basica")

            wet = mem2.resolve_concept("piso mojado")  # espacio vs guion bajo
            self.assertIsNotNone(wet)
            wet_facts = mem2.get_facts_for_subject(wet["id"])
            self.assertEqual(len(wet_facts), 1)
            self.assertEqual(wet_facts[0]["object_name"], "frenado_largo")

    def test_03_step_by_step_deduction_and_attenuated_confidence(self) -> None:
        """Escenario 3: herencia ('perro tiene sangre_caliente') y transitividad ('lluvia causa frenado_largo')."""
        facts = [
            ("perro", "es_un", "mamifero", 1.0, 0.95, "biologia"),
            ("mamifero", "tiene", "sangre_caliente", 1.0, 0.90, "biologia"),
            ("lluvia", "causa", "piso_mojado", 0.95, 0.92, "vial"),
            ("piso_mojado", "causa", "frenado_largo", 0.90, 0.85, "vial"),
        ]
        for subj, rel, obj, freq, conf, src in facts:
            st, _ = self._post_json(
                "/api/brain/teach",
                {
                    "subject": subj,
                    "relation": rel,
                    "object": obj,
                    "frequency": freq,
                    "confidence": conf,
                    "source_title": src,
                },
            )
            self.assertEqual(st, 201)

        # Herencia: "¿Qué tiene un perro?"
        st, dog_ans = self._post_json("/api/brain/ask", {"question": "¿Qué tiene un perro?"})
        self.assertEqual(st, 200)
        self.assertTrue(dog_ans["known"])
        self.assertEqual(dog_ans["missing_concepts"], [])
        self.assertIn("sangre_caliente", dog_ans["answer_text"])
        expected_dog_conf = round(0.95 * 0.90 * 0.9, 4)
        self.assertAlmostEqual(dog_ans["confidence"], expected_dog_conf, places=4)
        self.assertLess(dog_ans["confidence"], min(0.95, 0.90))
        self.assertEqual(len(dog_ans["reasoning_tree"]), 2)
        self.assertEqual(dog_ans["reasoning_tree"][0]["subject"], "perro")
        self.assertEqual(dog_ans["reasoning_tree"][0]["relation"], "es_un")
        self.assertEqual(dog_ans["reasoning_tree"][0]["object"], "mamifero")
        self.assertEqual(dog_ans["reasoning_tree"][0]["source"], "biologia")
        self.assertEqual(dog_ans["reasoning_tree"][1]["subject"], "mamifero")
        self.assertEqual(dog_ans["reasoning_tree"][1]["relation"], "tiene")
        self.assertEqual(dog_ans["reasoning_tree"][1]["object"], "sangre_caliente")
        self.assertEqual(dog_ans["reasoning_tree"][1]["source"], "biologia")

        # Transitividad: "¿Qué causa la lluvia?"
        st, rain_ans = self._post_json("/api/brain/ask", {"question": "¿Qué causa la lluvia?"})
        self.assertEqual(st, 200)
        self.assertTrue(rain_ans["known"])
        self.assertIn("frenado_largo", rain_ans["answer_text"])
        self.assertIn("piso_mojado", rain_ans["answer_text"])
        expected_rain_conf = round(0.92 * 0.85 * 0.9, 4)
        derived = [c for c in rain_ans["conclusions"] if c["object"] == "frenado largo"]
        self.assertEqual(len(derived), 1)
        self.assertEqual(derived[0]["hops"], 2)
        self.assertEqual(derived[0]["rule"], "transitivity")
        self.assertAlmostEqual(derived[0]["confidence"], expected_rain_conf, places=4)
        self.assertLess(derived[0]["confidence"], min(0.92, 0.85))
        tree_pairs = {(s["subject"], s["relation"], s["object"]) for s in rain_ans["reasoning_tree"]}
        self.assertEqual(
            tree_pairs,
            {
                ("lluvia", "causa", "piso_mojado"),
                ("piso_mojado", "causa", "frenado_largo"),
            },
        )

    def test_04_zero_regressions_html_and_range_206(self) -> None:
        """Escenario 4: dist/nova_brain.html (200) y videos MP4 con HTTP 206 Byte-Range siguen intactos."""
        status_root, _, body_root = _http_request(self.base_url, "GET", "/")
        self.assertEqual(status_root, 200)
        self.assertGreater(len(body_root), 1000)

        status_html, _, body_html = _http_request(self.base_url, "GET", "/dist/nova_brain.html")
        self.assertEqual(status_html, 200)
        self.assertEqual(len(body_html), len(body_root))

        mp4_files = sorted((APP_DIR / "projects" / "manejo-autonomo" / "videos").rglob("*.mp4"))
        self.assertGreater(len(mp4_files), 0, "Debe existir al menos un video MP4 para probar Range 206.")
        rel_mp4 = "/" + mp4_files[0].relative_to(APP_DIR).as_posix()
        status_206, headers_206, body_206 = _http_request(
            self.base_url,
            "GET",
            rel_mp4,
            headers={"Range": "bytes=0-1023"},
        )
        self.assertEqual(status_206, 206)
        self.assertEqual(len(body_206), 1024)
        self.assertTrue(headers_206.get("content-range", "").startswith("bytes 0-1023/"))
        self.assertEqual(headers_206.get("accept-ranges"), "bytes")

    def test_05_cycles_depth_limit_confidence_filter_synonyms_and_reset(self) -> None:
        """Verifica límites anti-ruido: ciclos, máx. 3 saltos, confianza < 0.25, sinónimos y reset."""
        with BrainMemory(":memory:") as mem:
            reasoner = BrainReasoner(mem)

            # Ciclo A -> B -> A no debe entrar en bucle infinito
            mem.teach_fact("nodo_a", "causa", "nodo_b", 1.0, 0.9, "test")
            mem.teach_fact("nodo_b", "causa", "nodo_a", 1.0, 0.9, "test")
            # Cadena de 4 saltos: c0 -> c1 -> c2 -> c3 -> c4 (c4 debe quedar fuera del límite de 3)
            mem.teach_fact("c0", "es_un", "c1", 1.0, 0.95, "test")
            mem.teach_fact("c1", "es_un", "c2", 1.0, 0.95, "test")
            mem.teach_fact("c2", "es_un", "c3", 1.0, 0.95, "test")
            mem.teach_fact("c3", "es_un", "c4", 1.0, 0.95, "test")
            # Hecho con baja confianza (< 0.25) debe ser ignorado
            mem.teach_fact("c0", "tiene", "ruido_debil", 1.0, 0.20, "test")
            # Sinónimo
            mem.add_synonym("can", "perro")
            mem.teach_fact("perro", "es_un", "animal", 1.0, 0.9, "test")

            cyc = reasoner.ask("¿Qué causa nodo_a?")
            self.assertTrue(cyc["known"])
            self.assertEqual([c["object"] for c in cyc["conclusions"]], ["nodo b"])

            chain = reasoner.ask("¿Qué es c0?")
            objs = {c["object"] for c in chain["conclusions"]}
            self.assertEqual(objs, {"c1", "c2", "c3"})
            self.assertNotIn("c4", objs)

            weak = reasoner.ask("¿Qué tiene c0?")
            self.assertFalse(weak["known"])

            syn = reasoner.ask("¿Qué es un can?")
            self.assertTrue(syn["known"])
            self.assertEqual(syn["conclusions"][0]["object"], "animal")

            # Validación de relación inválida
            with self.assertRaises(ValueError):
                mem.teach_fact("x", "relacion_falsa", "y")

        # Validación REST 400 + POST /api/brain/reset
        st_bad, _ = self._post_json(
            "/api/brain/teach",
            {"subject": "x", "relation": "relacion_falsa", "object": "y"},
        )
        self.assertEqual(st_bad, 400)

        st_reset, reset_res = self._post_json("/api/brain/reset", {})
        self.assertEqual(st_reset, 200)
        self.assertTrue(reset_res["ok"])
        self.assertEqual(reset_res["status"]["concepts_count"], 0)
        self.assertEqual(reset_res["status"]["facts_count"], 0)
        self.assertEqual(reset_res["status"]["pending_unknowns_count"], 0)

    def test_06_stdlib_only_imports_and_parser_sanity(self) -> None:
        """Confirma vía AST que brain_core usa únicamente librería estándar de Python."""
        stdlib_names = sys.stdlib_module_names
        for py_file in sorted((APP_DIR / "brain_core").glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, stdlib_names, f"Dependencia externa en {py_file.name}: {top}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, stdlib_names, f"Dependencia externa en {py_file.name}: {top}")

        # Verificación básica del analizador de preguntas en español
        self.assertEqual(parse_question("¿Quién eres?")["concept"], "yo")
        self.assertEqual(parse_question("¿Qué reduce la lluvia?")["relation"], "reduce_o_impide")
        self.assertEqual(parse_question("¿Qué requiere un motor?")["relation"], "requiere")
        self.assertEqual(normalize_text("  ¿Niño_de_Señalización?  "), "niño de señalizacion")


if __name__ == "__main__":
    unittest.main()
