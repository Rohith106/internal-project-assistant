"""
DataForge Knowledge Assistant — Core Engine
─────────────────────────────────────────────
Contains:
  • Web Search     — DuckDuckGo API (stdlib only)
  • Ingest         — Document loading, chunking, embedding, indexing
  • RAG Engine     — Hybrid FAISS + BM25 retrieval + Gemini generation

Run ingestion:   python engine.py
App imports:     from engine import RAGEngine
"""

import os
import re
import json
import pickle
import urllib.parse
import urllib.request
import sys

import numpy as np
import faiss
from sentence_transformers import SentenceTransformer
from rank_bm25 import BM25Okapi
import google.generativeai as genai

from config import (
    KNOWLEDGE_BASE_DIR,
    VECTORSTORE_DIR,
    CHUNK_SIZE,
    CHUNK_OVERLAP,
    MIN_CHUNK_SIZE,
    EMBEDDING_MODEL,
    GEMINI_MODEL,
    TOP_K_RESULTS,
    SIMILARITY_THRESHOLD,
    BM25_WEIGHT,
    VECTOR_WEIGHT,
)


# ╔═══════════════════════════════════════════════════════════╗
# ║                      WEB SEARCH                          ║
# ╚═══════════════════════════════════════════════════════════╝


def web_search(query: str, num_results: int = 5) -> list[dict]:
    """
    Search the web via DuckDuckGo Instant Answer API.
    Returns a list of dicts with keys: title, snippet, url
    """
    results: list[dict] = []

    try:
        encoded = urllib.parse.quote_plus(query)
        api_url = (
            f"https://api.duckduckgo.com/?q={encoded}"
            f"&format=json&no_html=1&skip_disambig=1"
        )
        req = urllib.request.Request(
            api_url,
            headers={"User-Agent": "DataForgeAssistant/1.0"},
        )

        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        # 1. Abstract (instant answer)
        if data.get("Abstract"):
            results.append(
                {
                    "title": data.get("Heading", "Result"),
                    "snippet": data["Abstract"],
                    "url": data.get("AbstractURL", ""),
                }
            )

        # 2. Related topics
        for topic in data.get("RelatedTopics", []):
            if len(results) >= num_results:
                break
            if isinstance(topic, dict) and "Text" in topic:
                results.append(
                    {
                        "title": _truncate(topic.get("Text", ""), 120),
                        "snippet": topic.get("Text", ""),
                        "url": topic.get("FirstURL", ""),
                    }
                )
            elif isinstance(topic, dict) and "Topics" in topic:
                for sub in topic["Topics"]:
                    if len(results) >= num_results:
                        break
                    if "Text" in sub:
                        results.append(
                            {
                                "title": _truncate(sub.get("Text", ""), 120),
                                "snippet": sub.get("Text", ""),
                                "url": sub.get("FirstURL", ""),
                            }
                        )

        # 3. Infobox
        if not results and data.get("Infobox"):
            content_parts = []
            for item in data["Infobox"].get("content", []):
                label = item.get("label", "")
                value = item.get("value", "")
                if label and value:
                    content_parts.append(f"{label}: {value}")
            if content_parts:
                results.append(
                    {
                        "title": data.get("Heading", query),
                        "snippet": " | ".join(content_parts[:5]),
                        "url": data.get("AbstractURL", ""),
                    }
                )

    except Exception:
        pass  # fall through to fallback

    # Fallback: construct direct search URL
    if not results:
        search_url = (
            f"https://duckduckgo.com/?q={urllib.parse.quote_plus(query)}"
        )
        results.append(
            {
                "title": f"Search results for: {query}",
                "snippet": f'Click the link to search for "{query}" on DuckDuckGo.',
                "url": search_url,
            }
        )
        official = _guess_official_link(query)
        if official:
            results.append(official)

    return results


def _truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


_TOOL_URLS: dict[str, tuple[str, str]] = {
    "kafka":       ("Apache Kafka", "https://kafka.apache.org/documentation/"),
    "spark":       ("Apache Spark", "https://spark.apache.org/docs/latest/"),
    "airflow":     ("Apache Airflow", "https://airflow.apache.org/docs/"),
    "flink":       ("Apache Flink", "https://flink.apache.org/docs/stable/"),
    "snowflake":   ("Snowflake", "https://docs.snowflake.com/"),
    "dbt":         ("dbt", "https://docs.getdbt.com/"),
    "terraform":   ("Terraform", "https://developer.hashicorp.com/terraform/docs"),
    "kubernetes":  ("Kubernetes", "https://kubernetes.io/docs/home/"),
    "docker":      ("Docker", "https://docs.docker.com/"),
    "redis":       ("Redis", "https://redis.io/docs/"),
    "postgresql":  ("PostgreSQL", "https://www.postgresql.org/docs/"),
    "postgres":    ("PostgreSQL", "https://www.postgresql.org/docs/"),
    "grafana":     ("Grafana", "https://grafana.com/docs/grafana/latest/"),
    "prometheus":  ("Prometheus", "https://prometheus.io/docs/"),
    "elasticsearch": ("Elasticsearch", "https://www.elastic.co/guide/en/elasticsearch/reference/current/index.html"),
    "fastapi":     ("FastAPI", "https://fastapi.tiangolo.com/"),
    "debezium":    ("Debezium", "https://debezium.io/documentation/"),
    "great expectations": ("Great Expectations", "https://docs.greatexpectations.io/"),
    "langchain":   ("LangChain", "https://python.langchain.com/docs/"),
    "pandas":      ("Pandas", "https://pandas.pydata.org/docs/"),
    "numpy":       ("NumPy", "https://numpy.org/doc/stable/"),
    "python":      ("Python", "https://docs.python.org/3/"),
    "streamlit":   ("Streamlit", "https://docs.streamlit.io/"),
    "faiss":       ("FAISS", "https://faiss.ai/"),
    "vault":       ("HashiCorp Vault", "https://developer.hashicorp.com/vault/docs"),
    "istio":       ("Istio", "https://istio.io/latest/docs/"),
    "iceberg":     ("Apache Iceberg", "https://iceberg.apache.org/docs/latest/"),
    "avro":        ("Apache Avro", "https://avro.apache.org/docs/"),
    "parquet":     ("Apache Parquet", "https://parquet.apache.org/docs/"),
    "sagemaker":   ("Amazon SageMaker", "https://docs.aws.amazon.com/sagemaker/"),
    "s3":          ("Amazon S3", "https://docs.aws.amazon.com/s3/"),
    "eks":         ("Amazon EKS", "https://docs.aws.amazon.com/eks/"),
}


def _guess_official_link(query: str) -> dict | None:
    """Return an official documentation link for known tools."""
    q = query.lower()
    for keyword, (name, url) in _TOOL_URLS.items():
        if keyword in q:
            return {
                "title": f"{name} — Official Documentation",
                "snippet": f"Official documentation for {name}.",
                "url": url,
            }
    return None


# ╔═══════════════════════════════════════════════════════════╗
# ║                    DOCUMENT INGESTION                     ║
# ╚═══════════════════════════════════════════════════════════╝


def load_documents(directory: str) -> list[dict]:
    """Load all .md / .txt files from *directory*."""
    documents: list[dict] = []
    for filename in sorted(os.listdir(directory)):
        if filename.endswith((".md", ".txt")):
            filepath = os.path.join(directory, filename)
            with open(filepath, "r", encoding="utf-8") as fh:
                content = fh.read()
            documents.append({"filename": filename, "content": content})
            print(f"  Loaded: {filename}  ({len(content):,} chars)")
    return documents


def chunk_document(text: str, filename: str) -> list[dict]:
    """
    Split *text* into overlapping word-level chunks.
    Splits on markdown headings first, then uses a sliding window.
    """
    sections = re.split(r"(?=\n#{1,3}\s)", text)

    chunks: list[dict] = []
    for section in sections:
        section = section.strip()
        if not section:
            continue

        words = section.split()

        if len(words) <= CHUNK_SIZE:
            if len(words) >= MIN_CHUNK_SIZE:
                chunks.append({"text": section, "source": filename})
        else:
            start = 0
            while start < len(words):
                end = start + CHUNK_SIZE
                chunk_words = words[start:end]
                if len(chunk_words) >= MIN_CHUNK_SIZE:
                    chunks.append(
                        {"text": " ".join(chunk_words), "source": filename}
                    )
                start += CHUNK_SIZE - CHUNK_OVERLAP

    return chunks


def ingest() -> None:
    """Run the full ingestion pipeline: load → chunk → embed → index."""
    print("=" * 60)
    print("  DataForge Knowledge Base — Ingestion Pipeline")
    print("=" * 60)

    # 1. Load documents
    print("\n[1/5] Loading documents …")
    documents = load_documents(KNOWLEDGE_BASE_DIR)
    print(f"      → {len(documents)} documents loaded\n")

    # 2. Chunk
    print("[2/5] Chunking documents …")
    all_chunks: list[dict] = []
    for doc in documents:
        doc_chunks = chunk_document(doc["content"], doc["filename"])
        all_chunks.extend(doc_chunks)
        print(f"  {doc['filename']:45s} → {len(doc_chunks):4d} chunks")
    print(f"      → {len(all_chunks)} total chunks\n")

    # 3. Embed
    print(f"[3/5] Loading embedding model: {EMBEDDING_MODEL} …")
    model = SentenceTransformer(EMBEDDING_MODEL)

    print("      Generating embeddings …")
    texts = [c["text"] for c in all_chunks]
    embeddings = model.encode(
        texts, show_progress_bar=True, convert_to_numpy=True
    )
    embeddings = embeddings.astype(np.float32)
    faiss.normalize_L2(embeddings)
    print(f"      → Embedding matrix shape: {embeddings.shape}\n")

    # 4. Build FAISS index
    print("[4/5] Building FAISS index …")
    dimension = embeddings.shape[1]
    index = faiss.IndexFlatIP(dimension)
    index.add(embeddings)
    print(f"      → Index size: {index.ntotal} vectors, dim={dimension}\n")

    # 5. Build BM25 index
    print("[5/5] Building BM25 index …")
    tokenised = [t.lower().split() for t in texts]
    bm25 = BM25Okapi(tokenised)

    # Persist
    os.makedirs(VECTORSTORE_DIR, exist_ok=True)

    faiss.write_index(index, os.path.join(VECTORSTORE_DIR, "index.faiss"))

    with open(os.path.join(VECTORSTORE_DIR, "chunks.pkl"), "wb") as fh:
        pickle.dump(all_chunks, fh)

    with open(os.path.join(VECTORSTORE_DIR, "bm25.pkl"), "wb") as fh:
        pickle.dump(bm25, fh)

    print("\n" + "=" * 60)
    print("  Ingestion complete!")
    print(f"  • {len(all_chunks)} chunks indexed")
    print(f"  • Embedding dimension: {dimension}")
    print(f"  • Saved to: {VECTORSTORE_DIR}")
    print("=" * 60)


# ╔═══════════════════════════════════════════════════════════╗
# ║                       RAG ENGINE                          ║
# ╚═══════════════════════════════════════════════════════════╝

_WEB_KEYWORDS: list[str] = [
    "link", "url", "website", "official doc", "documentation for",
    "download", "install", "github", "tutorial", "what is",
    "how to use", "getting started", "latest version", "compare",
    "alternative", "vs ", "versus", "provide link", "give me link",
    "official site",
]

_SYSTEM_PROMPT = """\
You are **DataForge Knowledge Assistant** — an AI helper for the
DataForge Real-Time Data Platform at Meridian Financial Services.

RULES
1. Answer **only** from the CONTEXT below (project docs + web results).
2. Prioritise **project documentation** over web results.
3. **Cite sources** — mention the document filename or URL.
4. When web results include URLs, present them as clickable Markdown links.
5. If the context is insufficient, say so clearly; do NOT hallucinate.
6. Be concise, use bullet points, code blocks, and tables where helpful.
7. When the user asks for a link or documentation about a tool/technology,
   provide the official URL from web results and a brief description.
"""


class RAGEngine:
    """Hybrid-search RAG engine backed by FAISS + BM25 + Gemini."""

    def __init__(self, gemini_api_key: str) -> None:
        self.embed_model = SentenceTransformer(EMBEDDING_MODEL)

        self.index = faiss.read_index(
            os.path.join(VECTORSTORE_DIR, "index.faiss")
        )

        with open(os.path.join(VECTORSTORE_DIR, "chunks.pkl"), "rb") as fh:
            self.chunks: list[dict] = pickle.load(fh)

        with open(os.path.join(VECTORSTORE_DIR, "bm25.pkl"), "rb") as fh:
            self.bm25: BM25Okapi = pickle.load(fh)

        genai.configure(api_key=gemini_api_key)
        self.llm = genai.GenerativeModel(GEMINI_MODEL)

    # ──────────────── intent detection ────────────────

    @staticmethod
    def needs_web_search(query: str) -> bool:
        q = query.lower()
        return any(kw in q for kw in _WEB_KEYWORDS)

    # ──────────────── hybrid search ────────────────

    def hybrid_search(
        self, query: str, top_k: int = TOP_K_RESULTS
    ) -> list[dict]:
        """Return top-k chunks ranked by combined vector + BM25 score."""

        # Vector search
        q_emb = self.embed_model.encode([query], convert_to_numpy=True)
        q_emb = q_emb.astype(np.float32)
        faiss.normalize_L2(q_emb)
        vec_scores, vec_ids = self.index.search(q_emb, top_k)

        # BM25 search
        tokens = query.lower().split()
        bm25_scores = self.bm25.get_scores(tokens)
        bm25_top = np.argsort(bm25_scores)[::-1][:top_k]

        # Merge scores
        combined: dict[int, float] = {}

        for rank, idx in enumerate(vec_ids[0]):
            if 0 <= idx < len(self.chunks):
                combined[int(idx)] = (
                    combined.get(int(idx), 0.0)
                    + VECTOR_WEIGHT * float(vec_scores[0][rank])
                )

        max_bm25 = float(bm25_scores.max()) if bm25_scores.max() > 0 else 1.0
        for idx in bm25_top:
            norm_score = float(bm25_scores[idx]) / max_bm25
            combined[int(idx)] = (
                combined.get(int(idx), 0.0) + BM25_WEIGHT * norm_score
            )

        ranked = sorted(combined.items(), key=lambda x: x[1], reverse=True)[
            :top_k
        ]

        results: list[dict] = []
        for idx, score in ranked:
            if score >= SIMILARITY_THRESHOLD:
                results.append(
                    {
                        "text": self.chunks[idx]["text"],
                        "source": self.chunks[idx]["source"],
                        "score": round(score, 4),
                    }
                )
        return results

    # ──────────────── answer generation ────────────────

    def generate_answer(
        self,
        query: str,
        enable_web_search: bool = True,
        chat_history: list[dict] | None = None,
    ) -> dict:
        """
        End-to-end: retrieve → (optionally) web-search → generate.

        *chat_history* is a list of {"role": "user"|"assistant", "content": str}
        dicts representing the conversation so far.  The last few turns are
        included in the prompt so the LLM can answer follow-up questions.

        Returns dict with keys: answer, rag_sources, web_sources.
        """

        # 1. RAG retrieval
        rag_results = self.hybrid_search(query)

        # 2. Conditional web search
        web_results: list[dict] = []
        if enable_web_search and (
            self.needs_web_search(query) or len(rag_results) < 2
        ):
            try:
                web_results = web_search(query)
            except Exception:
                web_results = []

        # 3. Assemble context
        ctx_parts: list[str] = []

        if rag_results:
            ctx_parts.append("=== PROJECT DOCUMENTATION ===")
            for i, r in enumerate(rag_results, 1):
                ctx_parts.append(
                    f"\n[{i}] Source: {r['source']}  "
                    f"(relevance {r['score']:.2f})"
                )
                ctx_parts.append(r["text"])

        if web_results:
            ctx_parts.append("\n=== WEB SEARCH RESULTS ===")
            for r in web_results:
                ctx_parts.append(f"\nTitle: {r['title']}")
                ctx_parts.append(f"URL:   {r['url']}")
                ctx_parts.append(f"Snippet: {r['snippet']}")

        context = "\n".join(ctx_parts) if ctx_parts else "(no context found)"

        # 4. Build conversation history string (last 10 turns)
        history_str = ""
        if chat_history:
            recent = chat_history[-10:]
            turns = []
            for msg in recent:
                role = "User" if msg["role"] == "user" else "Assistant"
                turns.append(f"{role}: {msg['content']}")
            history_str = "\n".join(turns)

        # 5. Build prompt
        parts = [_SYSTEM_PROMPT, "", f"CONTEXT:\n{context}"]
        if history_str:
            parts.append(f"\nCONVERSATION HISTORY:\n{history_str}")
        parts.append(f"\nUSER QUESTION:\n{query}\n\nANSWER:\n")
        prompt = "\n".join(parts)

        # 6. Generate
        try:
            response = self.llm.generate_content(prompt)
            answer = response.text
        except Exception as exc:
            answer = f"⚠️ Error generating answer: {exc}"

        return {
            "answer": answer,
            "rag_sources": rag_results,
            "web_sources": web_results,
        }


# ─────────────────── CLI Entry Point ───────────────────

if __name__ == "__main__":
    ingest()
