"""
DataForge Knowledge Assistant — Retrieval Module
──────────────────────────────────────────────────
Sends the user query to Azure AI Search using hybrid retrieval
(vector similarity + keyword/full-text search) and returns the
top-k most relevant document chunks.
"""

from openai import AzureOpenAI
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from azure.core.credentials import AzureKeyCredential

from config import (
    TOP_K_RESULTS,
    AZURE_OPENAI_ENDPOINT,
    AZURE_OPENAI_API_KEY,
    AZURE_OPENAI_API_VERSION,
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT,
    AZURE_SEARCH_ENDPOINT,
    AZURE_SEARCH_KEY,
    AZURE_SEARCH_INDEX,
)


def _get_openai_client() -> AzureOpenAI:
    return AzureOpenAI(
        azure_endpoint=AZURE_OPENAI_ENDPOINT,
        api_key=AZURE_OPENAI_API_KEY,
        api_version=AZURE_OPENAI_API_VERSION,
    )


def _get_search_client() -> SearchClient:
    return SearchClient(
        endpoint=AZURE_SEARCH_ENDPOINT,
        index_name=AZURE_SEARCH_INDEX,
        credential=AzureKeyCredential(AZURE_SEARCH_KEY),
    )


def embed_query(client: AzureOpenAI, query: str) -> list[float]:
    """Generate an embedding vector for the user's query."""
    response = client.embeddings.create(
        input=[query],
        model=AZURE_OPENAI_EMBEDDING_DEPLOYMENT,
    )
    return response.data[0].embedding


def hybrid_search(query: str, top_k: int = TOP_K_RESULTS) -> list[dict]:
    """
    Execute hybrid search against Azure AI Search.

    Combines:
      • Full-text keyword search  (on the 'content' field)
      • Vector similarity search  (on the 'content_vector' field)

    Returns a list of dicts: { text, source, score }
    """
    openai_client = _get_openai_client()
    search_client = _get_search_client()

    # Embed the query for vector search
    query_vector = embed_query(openai_client, query)

    # Build a vectorized query object
    vector_query = VectorizedQuery(
        vector=query_vector,
        k_nearest_neighbors=top_k,
        fields="content_vector",
    )

    # Execute hybrid search: keyword (search_text) + vector (vector_queries)
    results = search_client.search(
        search_text=query,                # keyword / full-text part
        vector_queries=[vector_query],     # vector / semantic part
        top=top_k,
        select=["content", "source"],
    )

    # Collect results
    chunks: list[dict] = []
    for result in results:
        chunks.append({
            "text": result["content"],
            "source": result["source"],
            "score": round(result["@search.score"], 4),
        })

    return chunks
