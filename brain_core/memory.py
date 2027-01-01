"""Gestión de memoria persistente en SQLite para NOVA Brain (Fase 1).

Solo librería estándar de Python. Esquema indexado con 5 tablas:
concepts, synonyms, sources, facts y unknowns.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
import threading
import unicodedata
from typing import Any


ALLOWED_RELATIONS: tuple[str, ...] = (
    "es_un",
    "tiene",
    "causa",
    "reduce_o_impide",
    "requiere",
    "ocurre_en",
    "se_usa_para",
    "es_igual_a",
    "se_opone_a",
    "experimento",
)

ALLOWED_SOURCE_TYPES: tuple[str, ...] = (
    "manual",
    "system",
    "book",
    "module",
)

_RELATION_SQL = ", ".join(f"'{rel}'" for rel in ALLOWED_RELATIONS)
_SOURCE_TYPE_SQL = ", ".join(f"'{stype}'" for stype in ALLOWED_SOURCE_TYPES)
_EDGE_PUNCT_RE = re.compile(r'^[¿?¡!.,;:()\[\]{}"\'\s]+|[¿?¡!.,;:()\[\]{}"\'\s]+$')
_SEP_RE = re.compile(r"[\s_]+")
_ENYE_PLACEHOLDER = "\u0000"


def utc_now_iso() -> str:
    """Devuelve timestamp UTC ISO-8601 con precisión de segundos."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_text(text: str) -> str:
    """Normaliza texto en español: minúsculas, espacios simples y sin tildes (conserva 'ñ')."""
    if not isinstance(text, str):
        raise ValueError("El texto debe ser una cadena.")
    cleaned = _EDGE_PUNCT_RE.sub("", text.strip()).lower()
    if not cleaned:
        return ""
    protected = cleaned.replace("ñ", _ENYE_PLACEHOLDER)
    decomposed = unicodedata.normalize("NFD", protected)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    restored = stripped.replace(_ENYE_PLACEHOLDER, "ñ")
    return _SEP_RE.sub(" ", restored).strip()


def _validate_unit_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"'{field_name}' debe ser un número entre 0.0 y 1.0.")
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"'{field_name}' debe ser un número entre 0.0 y 1.0.") from exc
    if not (0.0 <= num <= 1.0):
        raise ValueError(f"'{field_name}' debe estar entre 0.0 y 1.0 (recibido: {num}).")
    return round(num, 6)


class BrainMemory:
    """Memoria simbólica persistente basada en SQLite."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path_str = str(db_path)
        self.is_memory_db = self.db_path_str == ":memory:"
        self.db_path = Path(self.db_path_str) if not self.is_memory_db else Path(":memory:")
        if not self.is_memory_db:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path_str, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._init_schema()

    def __enter__(self) -> "BrainMemory":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        """Cierra la conexión SQLite de forma segura."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None  # type: ignore[assignment]

    def _init_schema(self) -> None:
        self._conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS concepts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_concepts_name ON concepts(name);

            CREATE TABLE IF NOT EXISTS synonyms (
                alias TEXT PRIMARY KEY,
                concept_id INTEGER NOT NULL,
                FOREIGN KEY (concept_id) REFERENCES concepts(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_synonyms_concept_id ON synonyms(concept_id);

            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                source_type TEXT NOT NULL CHECK (source_type IN ({_SOURCE_TYPE_SQL})),
                created_at TEXT NOT NULL,
                UNIQUE(title, source_type)
            );

            CREATE TABLE IF NOT EXISTS facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                relation TEXT NOT NULL CHECK (relation IN ({_RELATION_SQL})),
                object_id INTEGER NOT NULL,
                frequency REAL NOT NULL CHECK (frequency >= 0.0 AND frequency <= 1.0),
                confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
                source_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                last_used_at TEXT NOT NULL,
                FOREIGN KEY (subject_id) REFERENCES concepts(id) ON DELETE CASCADE,
                FOREIGN KEY (object_id) REFERENCES concepts(id) ON DELETE CASCADE,
                FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE RESTRICT
            );
            CREATE INDEX IF NOT EXISTS idx_facts_subject_rel ON facts(subject_id, relation);
            CREATE INDEX IF NOT EXISTS idx_facts_object_rel ON facts(object_id, relation);
            CREATE INDEX IF NOT EXISTS idx_facts_confidence ON facts(confidence);

            CREATE TABLE IF NOT EXISTS unknowns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_text TEXT NOT NULL,
                missing_concept TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'resolved')),
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_unknowns_status_concept ON unknowns(status, missing_concept);
            """
        )
        self._conn.commit()

    def _resolve_concept_unlocked(self, raw_text: str) -> dict[str, Any] | None:
        key = normalize_text(raw_text)
        if not key:
            return None
        row = self._conn.execute(
            """
            SELECT c.id, c.name, c.display_name, c.created_at
            FROM synonyms s
            JOIN concepts c ON c.id = s.concept_id
            WHERE s.alias = ?
            """,
            (key,),
        ).fetchone()
        if row is not None:
            return dict(row)
        row = self._conn.execute(
            "SELECT id, name, display_name, created_at FROM concepts WHERE name = ?",
            (key,),
        ).fetchone()
        return dict(row) if row is not None else None

    def resolve_concept(self, raw_text: str) -> dict[str, Any] | None:
        """Consulta de solo lectura: busca por sinónimo y luego por nombre normalizado."""
        with self._lock:
            return self._resolve_concept_unlocked(raw_text)

    def _get_or_create_concept_unlocked(self, raw_text: str) -> dict[str, Any]:
        display = raw_text.strip()
        key = normalize_text(display)
        if not key:
            raise ValueError("El concepto no puede estar vacío.")
        existing = self._resolve_concept_unlocked(display)
        if existing is not None:
            return existing
        now = utc_now_iso()
        cur = self._conn.execute(
            "INSERT INTO concepts (name, display_name, created_at) VALUES (?, ?, ?)",
            (key, display, now),
        )
        return {
            "id": int(cur.lastrowid),
            "name": key,
            "display_name": display,
            "created_at": now,
        }

    def get_or_create_concept(self, raw_text: str) -> dict[str, Any]:
        """Resuelve un concepto existente (o sinónimo) o lo crea preservando display_name."""
        with self._lock:
            concept = self._get_or_create_concept_unlocked(raw_text)
            self._conn.commit()
            return concept

    def add_synonym(self, alias: str, canonical_concept: str) -> dict[str, Any]:
        """Registra un alias normalizado apuntando al concepto canónico."""
        alias_key = normalize_text(alias)
        if not alias_key:
            raise ValueError("El alias de sinónimo no puede estar vacío.")
        with self._lock:
            target = self._get_or_create_concept_unlocked(canonical_concept)
            self._conn.execute(
                """
                INSERT INTO synonyms (alias, concept_id)
                VALUES (?, ?)
                ON CONFLICT(alias) DO UPDATE SET concept_id = excluded.concept_id
                """,
                (alias_key, target["id"]),
            )
            self._conn.commit()
            return {"alias": alias_key, "concept_id": target["id"], "concept": target["name"]}

    def _get_or_create_source_unlocked(self, title: str = "usuario", source_type: str = "manual") -> dict[str, Any]:
        clean_title = (title or "usuario").strip() or "usuario"
        clean_type = (source_type or "manual").strip().lower()
        if clean_type not in ALLOWED_SOURCE_TYPES:
            raise ValueError(
                f"source_type inválido: '{source_type}'. Permitidos: {', '.join(ALLOWED_SOURCE_TYPES)}."
            )
        row = self._conn.execute(
            "SELECT id, title, source_type, created_at FROM sources WHERE title = ? AND source_type = ?",
            (clean_title, clean_type),
        ).fetchone()
        if row is not None:
            return dict(row)
        now = utc_now_iso()
        cur = self._conn.execute(
            "INSERT INTO sources (title, source_type, created_at) VALUES (?, ?, ?)",
            (clean_title, clean_type, now),
        )
        return {
            "id": int(cur.lastrowid),
            "title": clean_title,
            "source_type": clean_type,
            "created_at": now,
        }

    def get_or_create_source(self, title: str = "usuario", source_type: str = "manual") -> dict[str, Any]:
        """Obtiene o registra una fuente documental."""
        with self._lock:
            source = self._get_or_create_source_unlocked(title, source_type)
            self._conn.commit()
            return source

    def teach_fact(
        self,
        subject: str,
        relation: str,
        obj: str,
        frequency: float = 1.0,
        confidence: float = 0.9,
        source_title: str = "usuario",
        source_type: str = "manual",
    ) -> dict[str, Any]:
        """Guarda o actualiza un hecho y resuelve dudas pendientes sobre ese sujeto."""
        if not isinstance(subject, str) or not normalize_text(subject):
            raise ValueError("El campo 'subject' no puede estar vacío.")
        if not isinstance(obj, str) or not normalize_text(obj):
            raise ValueError("El campo 'object' no puede estar vacío.")
        if not isinstance(relation, str):
            raise ValueError("El campo 'relation' debe ser una cadena.")
        clean_relation = normalize_text(relation).replace(" ", "_")
        if clean_relation not in ALLOWED_RELATIONS:
            raise ValueError(
                f"Relación inválida: '{relation}'. Permitidas: {', '.join(ALLOWED_RELATIONS)}."
            )
        freq = _validate_unit_float(frequency, "frequency")
        conf = _validate_unit_float(confidence, "confidence")

        with self._lock:
            subj = self._get_or_create_concept_unlocked(subject)
            target_obj = self._get_or_create_concept_unlocked(obj)
            source = self._get_or_create_source_unlocked(source_title, source_type)
            now = utc_now_iso()

            existing = self._conn.execute(
                """
                SELECT id, created_at FROM facts
                WHERE subject_id = ? AND relation = ? AND object_id = ? AND source_id = ?
                """,
                (subj["id"], clean_relation, target_obj["id"], source["id"]),
            ).fetchone()

            if existing is not None:
                fact_id = int(existing["id"])
                created_at = str(existing["created_at"])
                self._conn.execute(
                    """
                    UPDATE facts
                    SET frequency = ?, confidence = ?, last_used_at = ?
                    WHERE id = ?
                    """,
                    (freq, conf, now, fact_id),
                )
            else:
                created_at = now
                cur = self._conn.execute(
                    """
                    INSERT INTO facts (
                        subject_id, relation, object_id,
                        frequency, confidence, source_id,
                        created_at, last_used_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (subj["id"], clean_relation, target_obj["id"], freq, conf, source["id"], now, now),
                )
                fact_id = int(cur.lastrowid)

            # Resolve pending unknowns matching subject or any synonym pointing to it
            alias_rows = self._conn.execute(
                "SELECT alias FROM synonyms WHERE concept_id = ?",
                (subj["id"],),
            ).fetchall()
            match_keys = {normalize_text(subject), subj["name"]}
            match_keys.update(str(r["alias"]) for r in alias_rows)
            placeholders = ", ".join("?" for _ in match_keys)
            resolve_cur = self._conn.execute(
                f"""
                UPDATE unknowns
                SET status = 'resolved'
                WHERE status = 'pending' AND missing_concept IN ({placeholders})
                """,
                tuple(match_keys),
            )
            resolved_count = int(resolve_cur.rowcount)
            self._conn.commit()

            return {
                "id": fact_id,
                "subject_id": subj["id"],
                "subject": subj["name"],
                "subject_name": subj["display_name"],
                "relation": clean_relation,
                "object_id": target_obj["id"],
                "object": target_obj["name"],
                "object_name": target_obj["display_name"],
                "frequency": freq,
                "confidence": conf,
                "source_id": source["id"],
                "source_title": source["title"],
                "source_type": source["source_type"],
                "created_at": created_at,
                "last_used_at": now,
                "resolved_unknowns": resolved_count,
            }

    def get_facts_for_subject(
        self,
        subject_id: int,
        relation: str | None = None,
        min_confidence: float = 0.25,
    ) -> list[dict[str, Any]]:
        """Recupera hechos directos del concepto ordenados por confianza."""
        params: list[Any] = [int(subject_id), float(min_confidence)]
        rel_clause = ""
        if relation is not None:
            rel_clause = "AND f.relation = ?"
            params.append(relation)

        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT
                    f.id,
                    f.subject_id,
                    sc.name AS subject,
                    sc.display_name AS subject_name,
                    f.relation,
                    f.object_id,
                    oc.name AS object,
                    oc.display_name AS object_name,
                    f.frequency,
                    f.confidence,
                    f.source_id,
                    src.title AS source_title,
                    src.source_type AS source_type,
                    f.created_at,
                    f.last_used_at
                FROM facts f
                JOIN concepts sc ON sc.id = f.subject_id
                JOIN concepts oc ON oc.id = f.object_id
                JOIN sources src ON src.id = f.source_id
                WHERE f.subject_id = ? AND f.confidence >= ? {rel_clause}
                ORDER BY f.confidence DESC, f.frequency DESC, f.id DESC
                """,
                tuple(params),
            ).fetchall()
            return [dict(r) for r in rows]

    def touch_facts(self, fact_ids: list[int]) -> None:
        """Actualiza last_used_at de los hechos usados en un razonamiento."""
        unique_ids = sorted({int(fid) for fid in fact_ids})
        if not unique_ids:
            return
        now = utc_now_iso()
        placeholders = ", ".join("?" for _ in unique_ids)
        with self._lock:
            self._conn.execute(
                f"UPDATE facts SET last_used_at = ? WHERE id IN ({placeholders})",
                tuple([now, *unique_ids]),
            )
            self._conn.commit()

    def record_unknown(self, question_text: str, missing_concept: str) -> dict[str, Any]:
        """Registra un vacío de conocimiento pendiente sin duplicar entradas idénticas."""
        clean_q = (question_text or "").strip()
        missing_key = normalize_text(missing_concept)
        if not missing_key:
            raise ValueError("missing_concept no puede estar vacío.")

        with self._lock:
            existing = self._conn.execute(
                """
                SELECT id, question_text, missing_concept, status, created_at
                FROM unknowns
                WHERE question_text = ? AND missing_concept = ? AND status = 'pending'
                """,
                (clean_q, missing_key),
            ).fetchone()
            if existing is not None:
                return dict(existing)

            now = utc_now_iso()
            cur = self._conn.execute(
                """
                INSERT INTO unknowns (question_text, missing_concept, status, created_at)
                VALUES (?, ?, 'pending', ?)
                """,
                (clean_q, missing_key, now),
            )
            self._conn.commit()
            return {
                "id": int(cur.lastrowid),
                "question_text": clean_q,
                "missing_concept": missing_key,
                "status": "pending",
                "created_at": now,
            }

    def list_unknowns(self, status: str | None = None) -> list[dict[str, Any]]:
        """Lista los vacíos de conocimiento registrados."""
        with self._lock:
            if status is not None:
                clean_status = status.strip().lower()
                if clean_status not in ("pending", "resolved"):
                    raise ValueError("status debe ser 'pending' o 'resolved'.")
                rows = self._conn.execute(
                    """
                    SELECT id, question_text, missing_concept, status, created_at
                    FROM unknowns
                    WHERE status = ?
                    ORDER BY created_at DESC, id DESC
                    """,
                    (clean_status,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, question_text, missing_concept, status, created_at
                    FROM unknowns
                    ORDER BY created_at DESC, id DESC
                    """
                ).fetchall()
            return [dict(r) for r in rows]

    def get_graph(self, limit: int = 60) -> dict[str, Any]:
        """Devuelve nodos y aristas más conectados/recientes para el mapa mental 2D."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("El parámetro 'limit' debe ser un entero positivo (>= 1).")
        safe_limit = min(limit, 500)

        with self._lock:
            total_concepts = int(self._conn.execute("SELECT COUNT(*) FROM concepts").fetchone()[0])
            node_rows = self._conn.execute(
                """
                SELECT
                    c.id,
                    c.name,
                    c.display_name,
                    COUNT(DISTINCT f.id) AS degree,
                    COALESCE(MAX(f.last_used_at), c.created_at) AS last_activity
                FROM concepts c
                LEFT JOIN facts f ON f.subject_id = c.id OR f.object_id = c.id
                GROUP BY c.id
                ORDER BY degree DESC, last_activity DESC, c.id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()

            nodes = [
                {
                    "id": int(r["id"]),
                    "name": str(r["name"]),
                    "display_name": str(r["display_name"]),
                    "degree": int(r["degree"]),
                }
                for r in node_rows
            ]

            edges: list[dict[str, Any]] = []
            if nodes:
                node_ids = [n["id"] for n in nodes]
                placeholders = ", ".join("?" for _ in node_ids)
                edge_rows = self._conn.execute(
                    f"""
                    SELECT
                        f.id,
                        f.subject_id AS source_id,
                        f.object_id AS target_id,
                        f.relation,
                        f.frequency,
                        f.confidence,
                        src.title AS source_title
                    FROM facts f
                    JOIN sources src ON src.id = f.source_id
                    WHERE f.subject_id IN ({placeholders})
                      AND f.object_id IN ({placeholders})
                    ORDER BY f.confidence DESC, f.last_used_at DESC, f.id DESC
                    """,
                    tuple([*node_ids, *node_ids]),
                ).fetchall()
                edges = [
                    {
                        "id": int(r["id"]),
                        "source_id": int(r["source_id"]),
                        "target_id": int(r["target_id"]),
                        "relation": str(r["relation"]),
                        "frequency": float(r["frequency"]),
                        "confidence": float(r["confidence"]),
                        "source_title": str(r["source_title"]),
                    }
                    for r in edge_rows
                ]

        return {
            "limit": safe_limit,
            "total_concepts": total_concepts,
            "nodes": nodes,
            "edges": edges,
        }

    def get_status(self) -> dict[str, Any]:
        """Devuelve estadísticas actuales de la memoria SQLite."""
        with self._lock:
            concepts_count = int(self._conn.execute("SELECT COUNT(*) FROM concepts").fetchone()[0])
            synonyms_count = int(self._conn.execute("SELECT COUNT(*) FROM synonyms").fetchone()[0])
            sources_count = int(self._conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0])
            facts_count = int(self._conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0])
            pending_unknowns_count = int(
                self._conn.execute("SELECT COUNT(*) FROM unknowns WHERE status = 'pending'").fetchone()[0]
            )
            resolved_unknowns_count = int(
                self._conn.execute("SELECT COUNT(*) FROM unknowns WHERE status = 'resolved'").fetchone()[0]
            )

        db_size_kb = 0.0
        if not self.is_memory_db and self.db_path.exists():
            db_size_kb = round(self.db_path.stat().st_size / 1024.0, 2)

        return {
            "concepts_count": concepts_count,
            "synonyms_count": synonyms_count,
            "sources_count": sources_count,
            "facts_count": facts_count,
            "pending_unknowns_count": pending_unknowns_count,
            "resolved_unknowns_count": resolved_unknowns_count,
            "db_path": self.db_path_str,
            "db_size_kb": db_size_kb,
            "allowed_relations": list(ALLOWED_RELATIONS),
        }

    def reset(self) -> dict[str, Any]:
        """Reinicia todas las tablas de la memoria a estado en blanco."""
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute("DELETE FROM facts")
                self._conn.execute("DELETE FROM unknowns")
                self._conn.execute("DELETE FROM synonyms")
                self._conn.execute("DELETE FROM concepts")
                self._conn.execute("DELETE FROM sources")
                seq_exists = self._conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'"
                ).fetchone()
                if seq_exists is not None:
                    self._conn.execute("DELETE FROM sqlite_sequence")
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        return self.get_status()
