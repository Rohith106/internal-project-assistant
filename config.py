"""
DataForge Knowledge Assistant — Configuration
Loads all settings from environment variables (.env file).
"""

import os
from dotenv import load_dotenv

# Load .env from project root
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

# ──────────────────────────────────────────────
# Paths
# ──────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KNOWLEDGE_BASE_DIR = os.path.join(BASE_DIR, "knowledge_base")

# ──────────────────────────────────────────────
# Chunking
# ──────────────────────────────────────────────
CHUNK_SIZE = 400          # max words per chunk
CHUNK_OVERLAP = 80        # overlap words between consecutive chunks
MIN_CHUNK_SIZE = 40       # discard chunks smaller than this

# ──────────────────────────────────────────────
# Retrieval
# ──────────────────────────────────────────────
TOP_K_RESULTS = 5

# ──────────────────────────────────────────────
# Azure OpenAI
# ──────────────────────────────────────────────
AZURE_OPENAI_ENDPOINT = os.environ["AZURE_OPENAI_ENDPOINT"]
AZURE_OPENAI_API_KEY = os.environ["AZURE_OPENAI_API_KEY"]
AZURE_OPENAI_API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21")
AZURE_OPENAI_GPT_DEPLOYMENT = os.environ["AZURE_OPENAI_GPT_DEPLOYMENT"]
AZURE_OPENAI_EMBEDDING_DEPLOYMENT = os.environ["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"]

# ──────────────────────────────────────────────
# Azure AI Search
# ──────────────────────────────────────────────
AZURE_SEARCH_ENDPOINT = os.environ["AZURE_SEARCH_ENDPOINT"]
AZURE_SEARCH_KEY = os.environ["AZURE_SEARCH_KEY"]
AZURE_SEARCH_INDEX = os.environ.get("AZURE_SEARCH_INDEX", "dataforge-knowledge")

# ──────────────────────────────────────────────
# Web Search
# ──────────────────────────────────────────────
WEB_SEARCH_RESULTS = 5
