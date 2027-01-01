"""Motor de razonamiento simbólico acotado para NOVA Brain (Fase 1).

100 % determinista, trazable y sin IA generativa.
Reglas activas: consulta directa, transitividad (es_un, causa) y herencia (es_un + tiene).
"""

from __future__ import annotations

from collections import deque
import re
from typing import Any

from .memory import BrainMemory, normalize_text


MAX_HOPS = 3
MIN_CONFIDENCE = 0.25
HOP_DECAY = 0.9

_SELF_PATTERNS = (
    re.compile(r"^quien eres(?: tu)?$"),
    re.compile(r"^que eres(?: tu)?$"),
    re.compile(r"^como te llamas$"),
    re.compile(r"^cual es tu nombre$"),
    re.compile(r"^hablame de ti$"),
    re.compile(r"^quien sos$"),
    re.compile(r"^(?:acerca|sobre) de ti$"),
)

_QUESTION_PATTERNS: tuple[tuple[re.Pattern[str], str | None, str], ...] = (
    (re.compile(r"^que (?:es|son) (.+)$"), "es_un", "definition"),
    (re.compile(r"^que (?:tiene|tienen|posee|poseen) (.+)$"), "tiene", "has"),
    (re.compile(r"^que (?:causa|causan|provoca|provocan|produce|producen|genera|generan) (.+)$"), "causa", "cause"),
    (
        re.compile(r"^que (?:reduce|reducen|impide|impiden|evita|evitan|frena|frenan|disminuye|disminuyen) (.+)$"),
        "reduce_o_impide",
        "reduce",
    ),
    (re.compile(r"^que (?:requiere|requieren|necesita|necesitan) (.+)$"), "requiere", "require"),
    (re.compile(r"^(?:donde|cuando) (?:ocurre|ocurren|sucede|suceden|pasa|pasan) (.+)$"), "ocurre_en", "where"),
    (re.compile(r"^para que (?:se usa|se usan|sirve|sirven) (.+)$"), "se_usa_para", "purpose"),
    (re.compile(r"^a que (?:es igual|equivale|equivalen|son iguales) (.+)$"), "es_igual_a", "equals"),
    (re.compile(r"^(?:a que se opone|a que se oponen|que se opone a) (.+)$"), "se_opone_a", "opposes"),
    (re.compile(r"^que (?:experimento|experimentaron|vivio|vivieron) (.+)$"), "experimento", "experience"),
    (re.compile(r"^(?:que sabes (?:de|sobre)|dime (?:de|sobre)|hablame (?:de|sobre)|explicame|explica) (.+)$"), None, "about"),
)

_LEADING_ARTICLE_RE = re.compile(r"^(?:el|la|los|las|un|una|unos|unas)\s+")
_RELATION_PHRASES: dict[str, str] = {
    "es_un": "es un/una",
    "tiene": "tiene",
    "causa": "causa",
    "reduce_o_impide": "reduce o impide",
    "requiere": "requiere",
    "ocurre_en": "ocurre en",
    "se_usa_para": "se usa para",
    "es_igual_a": "es igual a",
    "se_opone_a": "se opone a",
    "experimento": "experimentó",
}


def _strip_leading_article(text: str) -> str:
    return _LEADING_ARTICLE_RE.sub("", text.strip()).strip()


def parse_question(question: str) -> dict[str, Any]:
    """Interpreta preguntas simples en español devolviendo concepto y relación objetivo."""
    raw = (question or "").strip()
    norm = normalize_text(raw)
    if not norm:
        return {"concept_raw": "", "concept": "", "relation": None, "intent": "empty"}

    for pattern in _SELF_PATTERNS:
        if pattern.match(norm):
            return {"concept_raw": "yo", "concept": "yo", "relation": None, "intent": "self"}

    for pattern, relation, intent in _QUESTION_PATTERNS:
        match = pattern.match(norm)
        if match:
            concept_norm = _strip_leading_article(match.group(1))
            if concept_norm in ("tu", "ti", "usted"):
                concept_norm = "yo"
            return {
                "concept_raw": concept_norm,
                "concept": concept_norm,
                "relation": relation,
                "intent": intent,
            }

    concept_norm = _strip_leading_article(norm)
    return {
        "concept_raw": raw.strip("¿?¡!.,;: "),
        "concept": concept_norm,
        "relation": None,
        "intent": "lookup",
    }


def _chain_confidence(chain: list[dict[str, Any]]) -> float:
    prod = 1.0
    for edge in chain:
        prod *= float(edge["confidence"])
    attenuated = prod * (HOP_DECAY ** (len(chain) - 1))
    return round(attenuated, 4)


class BrainReasoner:
    """Razonador simbólico acotado (máx. 3 saltos, confianza >= 0.25, sin ciclos)."""

    def __init__(
        self,
        memory: BrainMemory,
        max_hops: int = MAX_HOPS,
        min_confidence: float = MIN_CONFIDENCE,
        hop_decay: float = HOP_DECAY,
    ) -> None:
        self.memory = memory
        self.max_hops = int(max_hops)
        self.min_confidence = float(min_confidence)
        self.hop_decay = float(hop_decay)

    def _compute_confidence(self, chain: list[dict[str, Any]]) -> float:
        prod = 1.0
        for edge in chain:
            prod *= float(edge["confidence"])
        return round(prod * (self.hop_decay ** (len(chain) - 1)), 4)

    def _collect_transitive_chains(
        self,
        start_id: int,
        relation: str,
        max_depth: int,
    ) -> list[list[dict[str, Any]]]:
        """BFS acotado sin ciclos para relaciones transitivas ('es_un', 'causa')."""
        chains: list[list[dict[str, Any]]] = []
        queue: deque[tuple[int, list[dict[str, Any]], frozenset[int]]] = deque(
            [(start_id, [], frozenset({start_id}))]
        )
        while queue:
            current_id, path, visited = queue.popleft()
            if len(path) >= max_depth:
                continue
            edges = self.memory.get_facts_for_subject(
                current_id,
                relation=relation,
                min_confidence=self.min_confidence,
            )
            for edge in edges:
                next_id = int(edge["object_id"])
                if next_id in visited:
                    continue
                new_path = [*path, edge]
                chains.append(new_path)
                if len(new_path) < max_depth:
                    queue.append((next_id, new_path, visited | {next_id}))
        return chains

    def _gather_candidates(self, concept_id: int, target_relation: str | None) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []

        # Regla 1: Consulta directa
        direct_facts = self.memory.get_facts_for_subject(
            concept_id,
            relation=target_relation,
            min_confidence=self.min_confidence,
        )
        for fact in direct_facts:
            candidates.append(
                {
                    "relation": fact["relation"],
                    "object_id": fact["object_id"],
                    "object": fact["object"],
                    "object_name": fact["object_name"],
                    "confidence": self._compute_confidence([fact]),
                    "hops": 1,
                    "rule": "direct",
                    "chain": [fact],
                }
            )

        # Regla 2: Transitividad en 'es_un' y 'causa'
        for trans_rel in ("es_un", "causa"):
            if target_relation is None or target_relation == trans_rel:
                for chain in self._collect_transitive_chains(concept_id, trans_rel, self.max_hops):
                    if len(chain) < 2:
                        continue
                    tail = chain[-1]
                    candidates.append(
                        {
                            "relation": trans_rel,
                            "object_id": tail["object_id"],
                            "object": tail["object"],
                            "object_name": tail["object_name"],
                            "confidence": self._compute_confidence(chain),
                            "hops": len(chain),
                            "rule": "transitivity",
                            "chain": chain,
                        }
                    )

        # Regla 3: Herencia de propiedades (A es_un* B + B tiene C -> A tiene C)
        if (target_relation is None or target_relation == "tiene") and self.max_hops >= 2:
            ancestor_chains = self._collect_transitive_chains(concept_id, "es_un", self.max_hops - 1)
            for es_chain in ancestor_chains:
                ancestor_id = int(es_chain[-1]["object_id"])
                visited = {concept_id, *(int(e["object_id"]) for e in es_chain)}
                prop_facts = self.memory.get_facts_for_subject(
                    ancestor_id,
                    relation="tiene",
                    min_confidence=self.min_confidence,
                )
                for prop in prop_facts:
                    prop_obj_id = int(prop["object_id"])
                    if prop_obj_id in visited:
                        continue
                    full_chain = [*es_chain, prop]
                    candidates.append(
                        {
                            "relation": "tiene",
                            "object_id": prop["object_id"],
                            "object": prop["object"],
                            "object_name": prop["object_name"],
                            "confidence": self._compute_confidence(full_chain),
                            "hops": len(full_chain),
                            "rule": "inheritance",
                            "chain": full_chain,
                        }
                    )

        # Deduplicación por (relation, object_id) priorizando mayor confianza y menos saltos
        best: dict[tuple[str, int], dict[str, Any]] = {}
        for item in candidates:
            key = (item["relation"], int(item["object_id"]))
            prev = best.get(key)
            if prev is None:
                best[key] = item
            else:
                curr_rank = (item["confidence"], -item["hops"])
                prev_rank = (prev["confidence"], -prev["hops"])
                if curr_rank > prev_rank:
                    best[key] = item

        result = list(best.values())
        result.sort(key=lambda c: (-c["confidence"], c["hops"], c["relation"], c["object"]))
        return result

    def _build_answer_text(
        self,
        subject_display: str,
        target_relation: str | None,
        conclusions: list[dict[str, Any]],
    ) -> str:
        if target_relation is not None and conclusions:
            rel_phrase = _RELATION_PHRASES.get(target_relation, target_relation)
            parts = []
            for c in conclusions:
                pct = f"{c['confidence'] * 100:.1f}%"
                if c["hops"] == 1:
                    parts.append(f"{c['object_name']} (hecho directo, confianza {pct})")
                else:
                    parts.append(
                        f"{c['object_name']} (deducido en {c['hops']} saltos vía {c['rule']}, confianza {pct})"
                    )
            return f"Según mi memoria, {subject_display} {rel_phrase}: {', '.join(parts)}."

        parts = []
        for c in conclusions:
            rel_phrase = _RELATION_PHRASES.get(c["relation"], c["relation"])
            pct = f"{c['confidence'] * 100:.1f}%"
            if c["hops"] == 1:
                parts.append(f"{rel_phrase} {c['object_name']} ({pct})")
            else:
                parts.append(f"{rel_phrase} {c['object_name']} (deducido, {c['hops']} saltos, {pct})")
        return f"Sobre '{subject_display}', sé que: {'; '.join(parts)}."

    def ask(self, question: str) -> dict[str, Any]:
        """Responde una pregunta con razonamiento trazable o admite honestamente que no sabe."""
        parsed = parse_question(question)
        concept_query = parsed["concept"]
        target_relation = parsed["relation"]

        if not concept_query:
            return {
                "question": question,
                "parsed": parsed,
                "known": False,
                "answer_text": "No entendí sobre qué concepto deseas preguntar. Escribe un concepto claro.",
                "confidence": 0.0,
                "conclusions": [],
                "reasoning_tree": [],
                "missing_concepts": [],
            }

        concept = self.memory.resolve_concept(concept_query)
        if concept is None:
            display_missing = parsed["concept_raw"] or concept_query
            self.memory.record_unknown(question, concept_query)
            return {
                "question": question,
                "parsed": parsed,
                "known": False,
                "answer_text": f"No lo sé. Todavía no tengo hechos guardados sobre '{display_missing}'.",
                "confidence": 0.0,
                "conclusions": [],
                "reasoning_tree": [],
                "missing_concepts": [concept_query],
            }

        conclusions_raw = self._gather_candidates(int(concept["id"]), target_relation)
        effective_relation = target_relation

        # Si preguntan "¿Qué es X?" y X existe pero sin 'es_un', ofrecer resumen directo
        if not conclusions_raw and parsed["intent"] == "definition" and target_relation == "es_un":
            conclusions_raw = self._gather_candidates(int(concept["id"]), None)
            effective_relation = None

        if not conclusions_raw:
            self.memory.record_unknown(question, concept["name"])
            if target_relation is not None:
                answer = (
                    f"No lo sé. Conozco '{concept['display_name']}', pero todavía no tengo hechos "
                    f"válidos (confianza >= {self.min_confidence}) para responder sobre '{target_relation}'."
                )
            else:
                answer = f"No lo sé. Todavía no tengo hechos guardados sobre '{concept['display_name']}'."
            return {
                "question": question,
                "parsed": parsed,
                "known": False,
                "answer_text": answer,
                "confidence": 0.0,
                "conclusions": [],
                "reasoning_tree": [],
                "missing_concepts": [concept["name"]],
            }

        # Construir árbol de razonamiento paso a paso y lista pública de conclusiones
        reasoning_tree: list[dict[str, Any]] = []
        seen_fact_ids: set[int] = set()
        public_conclusions: list[dict[str, Any]] = []

        for item in conclusions_raw:
            chain_fact_ids = [int(edge["id"]) for edge in item["chain"]]
            public_conclusions.append(
                {
                    "subject": concept["display_name"],
                    "relation": item["relation"],
                    "object": item["object"],
                    "object_name": item["object_name"],
                    "confidence": item["confidence"],
                    "hops": item["hops"],
                    "rule": item["rule"],
                    "chain_fact_ids": chain_fact_ids,
                }
            )
            for edge in item["chain"]:
                fid = int(edge["id"])
                if fid in seen_fact_ids:
                    continue
                seen_fact_ids.add(fid)
                reasoning_tree.append(
                    {
                        "step": len(reasoning_tree) + 1,
                        "fact_id": fid,
                        "subject": edge["subject_name"],
                        "relation": edge["relation"],
                        "object": edge["object_name"],
                        "frequency": edge["frequency"],
                        "confidence": edge["confidence"],
                        "source": edge["source_title"],
                        "source_type": edge["source_type"],
                        "rule": item["rule"],
                    }
                )

        self.memory.touch_facts(list(seen_fact_ids))
        answer_text = self._build_answer_text(
            concept["display_name"],
            effective_relation,
            public_conclusions,
        )

        return {
            "question": question,
            "parsed": parsed,
            "known": True,
            "answer_text": answer_text,
            "confidence": public_conclusions[0]["confidence"],
            "conclusions": public_conclusions,
            "reasoning_tree": reasoning_tree,
            "missing_concepts": [],
        }
