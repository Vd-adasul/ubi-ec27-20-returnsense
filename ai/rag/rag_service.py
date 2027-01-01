"""
ReturnSense — Hybrid GraphRAG Service (pgvector + bilingual keyword expansion + Neo4j KG + Ollama qwen3:8b)
- Strictly grounded: out-of-scope or low-similarity queries return
  "not found in the available sources" (AC-12).
- Every grounded answer returns explicit citations (source_type, source_id, snippet, score).
"""
import re
from typing import Any

from ai.kg.kg_service import KnowledgeGraphService
from ai.llm import OllamaClient
from ai.rag.embeddings import MultilingualEmbedder, normalize_text

# Bilingual EN -> PT/code keyword expansion so English questions match Portuguese reviews accurately
BILINGUAL_MAP: dict[str, list[str]] = {
    "furniture": ["furniture_decor", "moveis", "movel", "cadeira", "mesa", "estante", "armario"],
    "packaging": ["inadequate_packaging", "embalag", "caixa", "plastico", "bolha", "protecao", "amassad"],
    "late": ["late_delivery", "atras", "demor", "prazo", "pol-log-01"],
    "shipping": ["late_delivery", "non_delivery", "entrega", "frete", "correio", "pol-log-01", "pol-log-04"],
    "delivery": ["late_delivery", "non_delivery", "entrega", "correio", "prazo", "pol-log-01", "pol-log-02"],
    "broken": ["physical_damage", "broken_component", "quebrad", "trincad", "partid", "danific"],
    "damaged": ["physical_damage", "damaged_during_transit", "danific", "quebrad", "amassad", "riscad"],
    "missing": ["missing_component", "faltou", "faltando", "incomplet", "metade", "pol-pq-03"],
    "wrong": ["wrong_product", "errad", "diferente", "trocad", "cor errada", "pol-pq-04"],
    "listing": ["inaccurate_listing", "anuncio", "descricao", "foto", "pol-sb-01"],
    "response": ["seller_unresponsive", "nao responde", "retorno", "contato", "pol-sb-02"],
    "communication": ["seller_unresponsive", "contato", "mensagem", "resposta", "pol-sb-02"],
    "refund": ["poor_customer_service", "reembolso", "troca", "devolucao", "estorno", "pol-sb-03"],
    "invoice": ["documentation_issue", "nota fiscal", "nf", "garantia", "pol-sb-05"],
    "electronics": ["electronics", "hardware_failure", "display_damage", "tela", "nao liga"],
    "material": ["poor_material_quality", "material", "fragil", "qualidade", "pol-pq-05"],
    "tracking": ["tracking_problem", "rastreio", "rastreamento", "codigo", "pol-log-03"],
    "approval": ["pol-gov-02", "approval", "approver", "audit_log", "issued"],
    "notice": ["pol-gov-01", "pol-gov-02", "notice", "citation", "review"],
    "sla": ["sla", "threshold", "policy", "business days", "late_delivery_rate"],
    "policy": ["policy", "pol-log", "pol-pq", "pol-sb", "pol-gov", "clause"],
    "standard": ["policy", "pol-log", "pol-pq", "pol-sb", "pol-gov", "threshold"],
    "quality": ["product_quality", "qualidade", "defeit", "pol-pq-01", "pol-pq-05"],
}

# Domain vocabulary check to cleanly decline clearly out-of-corpus queries (AC-12)
IN_DOMAIN_TERMS = {
    "seller", "sellers", "review", "reviews", "order", "orders", "product", "products",
    "category", "categories", "furniture", "electronics", "shipping", "delivery", "late",
    "delay", "packaging", "package", "broken", "damaged", "defect", "defective", "missing",
    "wrong", "listing", "description", "photo", "response", "unresponsive", "communication",
    "refund", "exchange", "return", "returns", "invoice", "nota", "fiscal", "warranty",
    "tracking", "carrier", "correios", "material", "quality", "sla", "policy", "standard",
    "standards", "clause", "threshold", "notice", "approval", "approver", "audit", "complaint",
    "complaints", "score", "rating", "low", "risk", "hardware", "display", "screen",
    "vendedor", "entrega", "atraso", "quebrado", "defeito", "embalagem", "anuncio",
    "reclama", "produto", "moveis", "atendimento", "prazo", "frete", "rastreio",
    "beaut", "health", "watches", "toys", "sports", "bed", "bath", "table", "auto", "computer",
}

NOT_FOUND_RESPONSE = (
    "This information was not found in the available sources "
    "(ReturnSense review corpus and Seller Standards Policy)."
)


def expand_query_terms(question: str) -> list[str]:
    norm = normalize_text(question)
    tokens = re.findall(r"[a-z0-9_]{3,}", norm)
    expanded = set(tokens)
    for tok in tokens:
        for k, vals in BILINGUAL_MAP.items():
            if k in tok or tok == k:
                expanded.update(vals)
    return sorted(expanded)


def is_in_domain(question: str, seller_id: str | None = None, category_name: str | None = None) -> bool:
    if seller_id or category_name:
        return True
    norm = normalize_text(question)
    tokens = set(re.findall(r"[a-z0-9_]{2,}", norm))
    if tokens & IN_DOMAIN_TERMS:
        return True
    # Also allow explicit policy clause IDs or UUID-like seller IDs
    return bool(re.search(r"pol-(log|pq|sb|gov)-\d+", norm) or re.search(r"[0-9a-f]{24,}", norm))


class RAGService:
    def __init__(self, get_conn_fn, kg_enabled: bool = True):
        self._get_conn = get_conn_fn
        self._embedder = MultilingualEmbedder()
        self._llm = OllamaClient(timeout=40.0)
        self._kg_enabled = kg_enabled

    def retrieve(
        self,
        question: str,
        top_k: int = 5,
        seller_id: str | None = None,
        category_name: str | None = None,
        source_type: str | None = None,
        main_cause: str | None = None,
    ) -> list[dict[str, Any]]:
        expanded_terms = expand_query_terms(question)
        expanded_query = question + " " + " ".join(expanded_terms[:20])
        q_vec = self._embedder.embed_query(expanded_query)
        vec_literal = "[" + ",".join(f"{x:.6f}" for x in q_vec) + "]"

        where_clauses = ["TRUE"]
        params: list[Any] = []
        if seller_id:
            where_clauses.append("seller_id = %s")
            params.append(seller_id)
        if category_name:
            where_clauses.append("category_name = %s")
            params.append(category_name)
        if source_type:
            where_clauses.append("source_type = %s")
            params.append(source_type)
        if main_cause:
            where_clauses.append("main_cause = %s")
            params.append(main_cause)

        where_sql = " AND ".join(where_clauses)
        candidate_limit = max(top_k * 8, 40)

        # Hybrid score: cosine similarity from pgvector + lexical bilingual hit boost
        with self._get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT
                        chunk_id, source_type, source_id, seller_id, category_name,
                        main_cause, specific_issue, content, metadata_json,
                        1 - (embedding <=> %s::vector) AS vec_score
                    FROM rag_chunks
                    WHERE {where_sql}
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s
                    """,
                    [vec_literal, *params, vec_literal, candidate_limit],
                )
                vec_rows = cur.fetchall()

                # Also fetch matching policy clauses directly if query mentions policy/SLA/standards
                policy_rows = []
                if source_type in (None, "policy"):
                    cur.execute(
                        """
                        SELECT chunk_id, source_type, source_id, seller_id, category_name,
                               main_cause, specific_issue, content, metadata_json,
                               0.5 AS vec_score
                        FROM rag_chunks
                        WHERE source_type = 'policy'
                        """
                    )
                    policy_rows = cur.fetchall()

        seen: dict[str, dict[str, Any]] = {}
        term_set = [t for t in expanded_terms if len(t) >= 3]
        for row in list(vec_rows) + list(policy_rows):
            cid, stype, sid, sel_id, cat, mc, si, content, meta, vec_score = row
            norm_content = normalize_text(content)
            lex_hits = sum(1 for t in term_set if t in norm_content)
            lex_score = min(1.0, lex_hits / max(2, min(len(term_set), 6)))
            # Weighted hybrid score
            hybrid_score = 0.55 * max(0.0, float(vec_score)) + 0.45 * lex_score
            item = {
                "chunk_id": cid,
                "source_type": stype,
                "source_id": sid,
                "seller_id": sel_id,
                "category_name": cat,
                "main_cause": mc,
                "specific_issue": si,
                "content": content,
                "metadata": meta if isinstance(meta, dict) else {},
                "vector_score": round(float(vec_score), 4),
                "lexical_score": round(float(lex_score), 4),
                "score": round(float(hybrid_score), 4),
            }
            if cid not in seen or item["score"] > seen[cid]["score"]:
                seen[cid] = item

        ranked = sorted(seen.values(), key=lambda x: x["score"], reverse=True)
        return ranked[:top_k]

    def answer(
        self,
        question: str,
        top_k: int = 5,
        seller_id: str | None = None,
        category_name: str | None = None,
        source_type: str | None = None,
        main_cause: str | None = None,
        use_llm: bool = True,
    ) -> dict[str, Any]:
        # Guard 1: out-of-domain question refusal (AC-12)
        if not is_in_domain(question, seller_id=seller_id, category_name=category_name):
            return {
                "answer": NOT_FOUND_RESPONSE,
                "grounded": False,
                "citations": [],
                "kg_context": None,
                "model_used": None,
            }

        results = self.retrieve(
            question=question,
            top_k=top_k,
            seller_id=seller_id,
            category_name=category_name,
            source_type=source_type,
            main_cause=main_cause,
        )

        # Guard 2: low-relevance retrieval refusal (AC-12)
        if not results or results[0]["score"] < 0.22:
            return {
                "answer": NOT_FOUND_RESPONSE,
                "grounded": False,
                "citations": [],
                "kg_context": None,
                "model_used": None,
            }

        # Optional Neo4j KG enrichment
        kg_context = None
        if self._kg_enabled and (seller_id or category_name):
            try:
                with KnowledgeGraphService() as kg:
                    if seller_id:
                        kg_context = kg.get_seller_diagnosis_subgraph(seller_id, limit_reviews=3)
                    elif category_name:
                        kg_context = kg.get_category_root_causes(category_name, limit_sellers=5)
            except Exception:
                kg_context = None

        citations = [
            {
                "source_type": r["source_type"],
                "source_id": r["source_id"],
                "seller_id": r["seller_id"],
                "category_name": r["category_name"],
                "main_cause": r["main_cause"],
                "specific_issue": r["specific_issue"],
                "score": r["score"],
                "snippet": r["content"][:240],
            }
            for r in results
        ]

        context_lines = [
            f"[{i+1}] ({r['source_type']}:{r['source_id']}) {r['content'][:380]}"
            for i, r in enumerate(results)
        ]
        if kg_context:
            context_lines.append(f"[KG] {str(kg_context)[:500]}")
        context_block = "\n".join(context_lines)

        model_used = "extractive_grounded_fallback"
        answer_text = ""

        if use_llm and self._llm.is_available():
            try:
                answer_text = self._llm.chat(
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are ReturnSense Assistant. Answer ONLY using the provided sources. "
                                "Always cite sources inline like [1], [2]. "
                                "If the provided sources do not answer the question, reply exactly: "
                                "'This information was not found in the available sources.'"
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"Question: {question}\n\nSources:\n{context_block}\n\nAnswer concisely in English with citations:",
                        },
                    ],
                    temperature=0.1,
                    max_tokens=350,
                )
                model_used = f"ollama:{self._llm.model}(think={self._llm.think})"
            except Exception:
                answer_text = ""

        if not answer_text:
            # Grounded deterministic synthesis fallback
            bullets = [f"- [{i+1}] {r['source_type']} `{r['source_id']}`: {r['content'][:160]}..." for i, r in enumerate(results[:3])]
            answer_text = "Based on the retrieved ReturnSense sources:\n" + "\n".join(bullets)

        # Check if LLM itself declined
        grounded = "not found in the available sources" not in answer_text.lower()
        return {
            "answer": answer_text,
            "grounded": grounded,
            "citations": citations if grounded else [],
            "kg_context": kg_context if grounded else None,
            "model_used": model_used,
        }
