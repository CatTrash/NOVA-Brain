"""Enrutador REST ligero para /api/brain/* usando solo librería estándar de Python."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .memory import BrainMemory
from .reasoner import BrainReasoner


API_PREFIX = "/api/brain/"


class BrainAPI:
    """Expone Memoria + Razonador a través de endpoints JSON locales."""

    def __init__(self, db_path: Path | str) -> None:
        self.memory = BrainMemory(db_path)
        self.reasoner = BrainReasoner(self.memory)

    def close(self) -> None:
        """Cierra la base de datos SQLite subyacente."""
        self.memory.close()

    def _parse_json_body(self, body_bytes: bytes) -> dict[str, Any]:
        if not body_bytes:
            return {}
        try:
            payload = json.loads(body_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"JSON inválido: {exc}") from exc
        if not isinstance(payload, dict):
            raise ValueError("El cuerpo JSON debe ser un objeto.")
        return payload

    def handle_request(
        self,
        method: str,
        raw_path: str,
        body_bytes: bytes = b"",
    ) -> tuple[int, dict[str, Any] | None] | None:
        """Enruta peticiones /api/brain/*; devuelve None si la ruta no pertenece a la API."""
        parts = urlsplit(raw_path)
        path = parts.path.rstrip("/")
        if not (parts.path.startswith(API_PREFIX) or parts.path == "/api/brain"):
            return None

        upper_method = method.upper()
        if upper_method == "OPTIONS":
            return (204, None)

        if path == "/api/brain/status":
            if upper_method != "GET":
                return (405, {"error": "Método no permitido. Usa GET."})
            return (200, self.memory.get_status())

        if path == "/api/brain/graph":
            if upper_method != "GET":
                return (405, {"error": "Método no permitido. Usa GET."})
            query = parse_qs(parts.query)
            raw_limit = query.get("limit", ["60"])[0]
            try:
                limit = int(raw_limit)
                graph = self.memory.get_graph(limit=limit)
            except ValueError as exc:
                return (400, {"error": f"Parámetro 'limit' inválido: {exc}"})
            return (200, graph)

        if path == "/api/brain/unknowns":
            if upper_method != "GET":
                return (405, {"error": "Método no permitido. Usa GET."})
            query = parse_qs(parts.query)
            status_filter = query.get("status", [None])[0]
            try:
                items = self.memory.list_unknowns(status=status_filter)
            except ValueError as exc:
                return (400, {"error": str(exc)})
            return (200, {"count": len(items), "unknowns": items})

        if path == "/api/brain/teach":
            if upper_method != "POST":
                return (405, {"error": "Método no permitido. Usa POST."})
            try:
                payload = self._parse_json_body(body_bytes)
                for req_field in ("subject", "relation", "object"):
                    if req_field not in payload:
                        raise ValueError(f"Falta el campo obligatorio '{req_field}'.")
                result = self.memory.teach_fact(
                    subject=payload["subject"],
                    relation=payload["relation"],
                    obj=payload["object"],
                    frequency=payload.get("frequency", 1.0),
                    confidence=payload.get("confidence", 0.9),
                    source_title=payload.get("source_title", "usuario"),
                    source_type=payload.get("source_type", "manual"),
                )
            except ValueError as exc:
                return (400, {"error": str(exc)})
            return (201, result)

        if path == "/api/brain/ask":
            if upper_method != "POST":
                return (405, {"error": "Método no permitido. Usa POST."})
            try:
                payload = self._parse_json_body(body_bytes)
                question = payload.get("question", "")
                if not isinstance(question, str) or not question.strip():
                    raise ValueError("Falta el campo obligatorio 'question'.")
                result = self.reasoner.ask(question.strip())
            except ValueError as exc:
                return (400, {"error": str(exc)})
            return (200, result)

        if path == "/api/brain/reset":
            if upper_method != "POST":
                return (405, {"error": "Método no permitido. Usa POST."})
            status = self.memory.reset()
            return (
                200,
                {
                    "ok": True,
                    "message": "Memoria reiniciada a estado en blanco.",
                    "status": status,
                },
            )

        return (404, {"error": f"Endpoint no encontrado: {parts.path}"})
