"""
DataForge Knowledge Assistant — Ingestion Pipeline
────────────────────────────────────────────────────
Reads documents from the knowledge base, splits into chunks,
generates embeddings via Azure OpenAI text-embedding-3-small,
and uploads everything to an Azure AI Search index.

Usage:  python ingestion.py
"""

import os
import re

from openai import AzureOpenAI
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    SearchIndex,
    SearchField,
    SearchFieldDataType,
    SimpleField,
    SearchableField,
    VectorSearch,
    HnswAlgorithmConfiguration,
    VectorSearchProfile,
    SearchableField,
)
from azure.core.credentials import AzureKeyCredential

from config import (
    KNOWLEDGE_BASE_DIR,
    CHUNK_SIZE,
    CHUNK_OVERLAP,
    MIN_CHUNK_SIZE,
    AZURE_OPENAI_ENDPOINT,
    AZURE_OPENAI_API_KEY,
    AZURE_OPENAI_API_VERSION,
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT,
    AZURE_SEARCH_ENDPOINT,
    AZURE_SEARCH_KEY,
    AZURE_SEARCH_INDEX,
)


# ──────────────── Azure clients ────────────────

def _get_openai_client() -> AzureOpenAI:
    """Create an Azure OpenAI client for embeddings."""
    return AzureOpenAI(
        azure_endpoint=AZURE_OPENAI_ENDPOINT,
        api_key=AZURE_OPENAI_API_KEY,
        api_version=AZURE_OPENAI_API_VERSION,
    )


def _get_search_index_client() -> SearchIndexClient:
    """Create a client for managing Azure AI Search indexes."""
    return SearchIndexClient(
        endpoint=AZURE_SEARCH_ENDPOINT,
        credential=AzureKeyCredential(AZURE_SEARCH_KEY),
    )


def _get_search_client() -> SearchClient:
    """Create a client for uploading documents to a search index."""
    return SearchClient(
        endpoint=AZURE_SEARCH_ENDPOINT,
        index_name=AZURE_SEARCH_INDEX,
        credential=AzureKeyCredential(AZURE_SEARCH_KEY),
    )


# ──────────────── Document loading ────────────────

def load_documents(directory: str) -> list[dict]:
    """Load all .md / .txt files from the given directory."""
    documents: list[dict] = []
    for filename in sorted(os.listdir(directory)):
        if filename.endswith((".md", ".txt")):
            filepath = os.path.join(directory, filename)
            with open(filepath, "r", encoding="utf-8") as fh:
                content = fh.read()
            documents.append({"filename": filename, "content": content})
            print(f"  Loaded: {filename}  ({len(content):,} chars)")
    return documents


# ──────────────── Chunking ────────────────

def chunk_document(text: str, filename: str) -> list[dict]:
    """
    Split text into overlapping word-level chunks.
    Respects markdown headings as natural section boundaries.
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


# ──────────────── Embedding ────────────────

def generate_embeddings(
    client: AzureOpenAI, texts: list[str], batch_size: int = 16
) -> list[list[float]]:
    """
    Generate embeddings for a list of texts using Azure OpenAI
    text-embedding-3-small. Processes in batches to stay within limits.
    """
    all_embeddings: list[list[float]] = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        response = client.embeddings.create(
            input=batch,
            model=AZURE_OPENAI_EMBEDDING_DEPLOYMENT,
        )
        # Extract the embedding vectors in order
        batch_embeddings = [item.embedding for item in response.data]
        all_embeddings.extend(batch_embeddings)
        print(f"    Embedded batch {i // batch_size + 1} "
              f"({len(all_embeddings)}/{len(texts)} chunks)")

    return all_embeddings


# ──────────────── Index creation ────────────────

EMBEDDING_DIMENSIONS = 1536  # text-embedding-3-small produces 1536-d vectors


def create_or_update_index(index_client: SearchIndexClient) -> None:
    """
    Create (or overwrite) the Azure AI Search index with fields
    for content, source metadata, and a vector column.
    """
    fields = [
        # Unique document key
        SimpleField(
            name="id",
            type=SearchFieldDataType.String,
            key=True,
            filterable=True,
        ),
        # The chunk text — full-text searchable for keyword retrieval
        SearchableField(
            name="content",
            type=SearchFieldDataType.String,
            analyzer_name="en.microsoft",
        ),
        # Source filename — filterable metadata
        SimpleField(
            name="source",
            type=SearchFieldDataType.String,
            filterable=True,
        ),
        # Vector embedding for semantic / vector search
        SearchField(
            name="content_vector",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            vector_search_dimensions=EMBEDDING_DIMENSIONS,
            vector_search_profile_name="default-vector-profile",
        ),
    ]

    # Configure HNSW vector search
    vector_search = VectorSearch(
        algorithms=[
            HnswAlgorithmConfiguration(name="default-hnsw"),
        ],
        profiles=[
            VectorSearchProfile(
                name="default-vector-profile",
                algorithm_configuration_name="default-hnsw",
            ),
        ],
    )

    index = SearchIndex(
        name=AZURE_SEARCH_INDEX,
        fields=fields,
        vector_search=vector_search,
    )

    # create_or_update_index is idempotent
    index_client.create_or_update_index(index)
    print(f"  Index '{AZURE_SEARCH_INDEX}' created / updated.")


# ──────────────── Upload to index ────────────────

def upload_chunks(
    search_client: SearchClient,
    chunks: list[dict],
    embeddings: list[list[float]],
    batch_size: int = 100,
) -> None:
    """Upload chunk documents with embeddings to Azure AI Search."""
    documents = []
    for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
        documents.append({
            "id": str(i),
            "content": chunk["text"],
            "source": chunk["source"],
            "content_vector": embedding,
        })

    # Upload in batches
    for i in range(0, len(documents), batch_size):
        batch = documents[i : i + batch_size]
        result = search_client.upload_documents(documents=batch)
        succeeded = sum(1 for r in result if r.succeeded)
        print(f"    Uploaded batch {i // batch_size + 1}: "
              f"{succeeded}/{len(batch)} succeeded")


# ──────────────── Main pipeline ────────────────

def ingest() -> None:
    """Run the full ingestion pipeline: load → chunk → embed → upload."""
    print("=" * 60)
    print("  DataForge Knowledge Base — Azure Ingestion Pipeline")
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

    # 3. Generate embeddings via Azure OpenAI
    print(f"[3/5] Generating embeddings ({AZURE_OPENAI_EMBEDDING_DEPLOYMENT}) …")
    openai_client = _get_openai_client()
    texts = [c["text"] for c in all_chunks]
    embeddings = generate_embeddings(openai_client, texts)
    print(f"      → {len(embeddings)} embeddings generated "
          f"(dim={EMBEDDING_DIMENSIONS})\n")

    # 4. Create / update Azure AI Search index
    print("[4/5] Creating Azure AI Search index …")
    index_client = _get_search_index_client()
    create_or_update_index(index_client)

    # 5. Upload chunks + embeddings to the index
    print("\n[5/5] Uploading chunks to Azure AI Search …")
    search_client = _get_search_client()
    upload_chunks(search_client, all_chunks, embeddings)

    print("\n" + "=" * 60)
    print("  Ingestion complete!")
    print(f"  • {len(all_chunks)} chunks indexed")
    print(f"  • Embedding dimension: {EMBEDDING_DIMENSIONS}")
    print(f"  • Index: {AZURE_SEARCH_INDEX}")
    print("=" * 60)


if __name__ == "__main__":
    ingest()
