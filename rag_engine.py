"""
DataForge Knowledge Assistant — RAG Engine
────────────────────────────────────────────
Builds context from retrieved chunks, optionally enriches with
web search results, sends query + context to Azure OpenAI
GPT-4o-mini, and returns the generated answer.
"""

import json
import urllib.parse
import urllib.request

from openai import AzureOpenAI

from config import (
    AZURE_OPENAI_ENDPOINT,
    AZURE_OPENAI_API_KEY,
    AZURE_OPENAI_API_VERSION,
    AZURE_OPENAI_GPT_DEPLOYMENT,
    WEB_SEARCH_RESULTS,
)
from retrieval import hybrid_search


# ╔═══════════════════════════════════════════════════════════╗
# ║                      WEB SEARCH                          ║
# ╚═══════════════════════════════════════════════════════════╝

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


def _truncate(text: str, max_len: int) -> str:
    return text if len(text) <= max_len else text[: max_len - 3] + "..."


def _guess_official_link(query: str) -> dict | None:
    q = query.lower()
    for keyword, (name, url) in _TOOL_URLS.items():
        if keyword in q:
            return {
                "title": f"{name} — Official Documentation",
                "snippet": f"Official documentation for {name}.",
                "url": url,
            }
    return None


def web_search(query: str, num_results: int = WEB_SEARCH_RESULTS) -> list[dict]:
    """Search the web via DuckDuckGo Instant Answer API (stdlib only)."""
    results: list[dict] = []
    try:
        encoded = urllib.parse.quote_plus(query)
        api_url = (
            f"https://api.duckduckgo.com/?q={encoded}"
            f"&format=json&no_html=1&skip_disambig=1"
        )
        req = urllib.request.Request(
            api_url, headers={"User-Agent": "DataForgeAssistant/1.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        if data.get("Abstract"):
            results.append({
                "title": data.get("Heading", "Result"),
                "snippet": data["Abstract"],
                "url": data.get("AbstractURL", ""),
            })
        for topic in data.get("RelatedTopics", []):
            if len(results) >= num_results:
                break
            if isinstance(topic, dict) and "Text" in topic:
                results.append({
                    "title": _truncate(topic.get("Text", ""), 120),
                    "snippet": topic.get("Text", ""),
                    "url": topic.get("FirstURL", ""),
                })
            elif isinstance(topic, dict) and "Topics" in topic:
                for sub in topic["Topics"]:
                    if len(results) >= num_results:
                        break
                    if "Text" in sub:
                        results.append({
                            "title": _truncate(sub.get("Text", ""), 120),
                            "snippet": sub.get("Text", ""),
                            "url": sub.get("FirstURL", ""),
                        })
    except Exception:
        pass

    if not results:
        search_url = f"https://duckduckgo.com/?q={urllib.parse.quote_plus(query)}"
        results.append({
            "title": f"Search results for: {query}",
            "snippet": f'Click the link to search for "{query}" on DuckDuckGo.',
            "url": search_url,
        })
        official = _guess_official_link(query)
        if official:
            results.append(official)

    return results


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
    """Hybrid-search RAG engine backed by Azure AI Search + Azure OpenAI GPT-4o-mini."""

    def __init__(self) -> None:
        # Initialise the Azure OpenAI client for answer generation
        self.llm_client = AzureOpenAI(
            azure_endpoint=AZURE_OPENAI_ENDPOINT,
            api_key=AZURE_OPENAI_API_KEY,
            api_version=AZURE_OPENAI_API_VERSION,
        )

    # ──────────────── intent detection ────────────────

    @staticmethod
    def needs_web_search(query: str) -> bool:
        q = query.lower()
        return any(kw in q for kw in _WEB_KEYWORDS)

    # ──────────────── answer generation ────────────────

    def generate_answer(
        self,
        query: str,
        enable_web_search: bool = True,
        chat_history: list[dict] | None = None,
    ) -> dict:
        """
        End-to-end: retrieve from Azure AI Search → (optionally)
        web-search → generate answer via GPT-4o-mini.

        chat_history: list of {"role": "user"|"assistant", "content": str}
        for follow-up question support.

        Returns dict with keys: answer, rag_sources, web_sources.
        """

        # 1. Retrieve relevant chunks from Azure AI Search (hybrid)
        rag_results = hybrid_search(query)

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

        # 4. Build conversation history (last 10 turns)
        history_str = ""
        if chat_history:
            recent = chat_history[-10:]
            turns = []
            for msg in recent:
                role = "User" if msg["role"] == "user" else "Assistant"
                turns.append(f"{role}: {msg['content']}")
            history_str = "\n".join(turns)

        # 5. Build prompt
        parts = [f"CONTEXT:\n{context}"]
        if history_str:
            parts.append(f"\nCONVERSATION HISTORY:\n{history_str}")
        parts.append(f"\nUSER QUESTION:\n{query}")
        user_prompt = "\n".join(parts)

        # 6. Generate via GPT-4o-mini using the Chat Completions API
        try:
            response = self.llm_client.chat.completions.create(
                model=AZURE_OPENAI_GPT_DEPLOYMENT,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
                max_tokens=2048,
            )
            answer = response.choices[0].message.content
        except Exception as exc:
            answer = f"⚠️ Error generating answer: {exc}"

        return {
            "answer": answer,
            "rag_sources": rag_results,
            "web_sources": web_results,
        }
