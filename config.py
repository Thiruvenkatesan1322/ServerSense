# Database Configuration
import os

from dotenv import load_dotenv

# Load environment variables from a .env file if present.
load_dotenv()

DB_CONFIG = {
    'host': 'localhost',
    'port': '5432',
    'database': 'nmon_db',
    'user': 'postgres',
    'password': 'your_password'  # Update with your actual password
}

# File paths
NMON_FILES_DIR = r'C:\Users\thiru\OneDrive\Documents\Nmon_Project'

# ═════════════════════════════════════════════════════════════════════════
#  MASTER MODE SWITCH
# ═════════════════════════════════════════════════════════════════════════
# A single switch flips the ENTIRE AI stack between two modes:
#
#   'new' (default) -> GitHub-hosted LLM + GitHub embeddings + Qdrant vector DB
#   'old'           -> Local Ollama LLM + Ollama embeddings + ChromaDB
#
# Set it via SERVERSENSE_MODE in your .env (e.g. SERVERSENSE_MODE=old).
# Everything below (LLM provider, embedding provider, vector DB backend) is
# derived from this one value, so you can always fall back to the old stack.
SERVERSENSE_MODE = os.environ.get('SERVERSENSE_MODE', 'new').strip().lower()
if SERVERSENSE_MODE not in ('new', 'old'):
    SERVERSENSE_MODE = 'new'

_IS_NEW = SERVERSENSE_MODE == 'new'

# ───────────── Derived provider selection ─────────────
# Each can still be force-overridden individually via its own env var, but by
# default they all follow the master switch above.
#   LLM_PROVIDER : 'local' (Ollama) | 'github' (GitHub Models) | 'groq'
#   EMBED_PROVIDER: 'local' (Ollama)     | 'github' (GitHub Models)
#                   | 'openai_compat' (any OpenAI-compatible embeddings server,
#                     e.g. Docker Model Runner / TEI / vLLM)
#   VECTOR_DB    : 'chroma'              | 'qdrant'
LLM_PROVIDER = os.environ.get(
    'LLM_PROVIDER', 'github' if _IS_NEW else 'local'
).strip().lower()
EMBED_PROVIDER = os.environ.get(
    'EMBED_PROVIDER', 'github' if _IS_NEW else 'local'
).strip().lower()
VECTOR_DB = os.environ.get(
    'VECTOR_DB', 'qdrant' if _IS_NEW else 'chroma'
).strip().lower()

# ───────────── Local (Ollama) settings ─────────────
OLLAMA_MODEL = os.environ.get('OLLAMA_MODEL', 'gemma3:1b-it-q4_K_M')
OLLAMA_BASE_URL = os.environ.get('OLLAMA_BASE_URL', 'http://localhost:11434')
# Local embedding model (used when EMBED_PROVIDER == 'local')
OLLAMA_EMBED_MODEL = os.environ.get('OLLAMA_EMBED_MODEL', 'nomic-embed-text')
OLLAMA_EMBED_DIM = int(os.environ.get('OLLAMA_EMBED_DIM', '768'))

# ───────────── Cloud (GitHub Models) settings ─────────────
GITHUB_MODEL = os.environ.get('GITHUB_MODEL', 'openai/gpt-4o')
GITHUB_MODELS_ENDPOINT = os.environ.get(
    'GITHUB_MODELS_ENDPOINT', 'https://models.github.ai/inference'
)
GITHUB_TOKEN = os.environ.get('GITHUB_TOKEN', '')

# ───────────── Groq settings ─────────────
GROQ_MODEL = os.environ.get('GROQ_MODEL', 'llama-3.3-70b-versatile')
GROQ_API_BASE = os.environ.get(
    'GROQ_API_BASE', 'https://api.groq.com/openai/v1'
)
GROQ_API_KEY = os.environ.get('GROQ_API_KEY', '')

LLM_RATE_LIMIT_MAX_RETRIES = int(os.environ.get('LLM_RATE_LIMIT_MAX_RETRIES', '5'))
LLM_RATE_LIMIT_BACKOFF_SECONDS = float(
    os.environ.get('LLM_RATE_LIMIT_BACKOFF_SECONDS', '5')
)
LLM_RATE_LIMIT_MAX_WAIT_SECONDS = float(
    os.environ.get('LLM_RATE_LIMIT_MAX_WAIT_SECONDS', '60')
)
# GitHub-hosted embedding model (used when EMBED_PROVIDER == 'github')
GITHUB_EMBED_MODEL = os.environ.get('GITHUB_EMBED_MODEL', 'openai/text-embedding-3-small')
GITHUB_EMBED_DIM = int(os.environ.get('GITHUB_EMBED_DIM', '1536'))

# ───────────── OpenAI-compatible embedding server (EMBED_PROVIDER=='openai_compat') ─────────────
# Works with Docker Model Runner, HuggingFace TEI, vLLM, LocalAI, etc. — anything
# that exposes an OpenAI-style POST /v1/embeddings endpoint. No rate limits when
# self-hosted, so this is the recommended way to seed large volumes.
#
# Docker Model Runner example (arctic-embed-l-v2 via vLLM):
#   docker model pull ai/snowflake-arctic-embed-l-v2-vllm
#   -> endpoint http://localhost:12434/engines/v1, model ai/snowflake-arctic-embed-l-v2-vllm, 1024 dims
EMBED_OPENAI_BASE_URL = os.environ.get(
    'EMBED_OPENAI_BASE_URL', 'http://localhost:12434/engines/v1')
EMBED_OPENAI_MODEL = os.environ.get(
    'EMBED_OPENAI_MODEL', 'ai/snowflake-arctic-embed-l-v2-vllm')
EMBED_OPENAI_API_KEY = os.environ.get('EMBED_OPENAI_API_KEY', 'not-needed')
EMBED_OPENAI_DIM = int(os.environ.get('EMBED_OPENAI_DIM', '1024'))

# ───────────── Active embedding dimensions ─────────────
# The vector size Qdrant/Chroma collections must be created with. Follows the
# active EMBED_PROVIDER so the modes never collide on vector size.
if EMBED_PROVIDER == 'github':
    EMBEDDING_DIM = GITHUB_EMBED_DIM
elif EMBED_PROVIDER == 'openai_compat':
    EMBEDDING_DIM = EMBED_OPENAI_DIM
else:
    EMBEDDING_DIM = OLLAMA_EMBED_DIM

# ───────────── Qdrant settings (used when VECTOR_DB == 'qdrant') ─────────────
QDRANT_URL = os.environ.get('QDRANT_URL', '').strip()  # e.g. https://xyz.qdrant.io
QDRANT_HOST = os.environ.get('QDRANT_HOST', 'localhost')
QDRANT_PORT = int(os.environ.get('QDRANT_PORT', '6333'))
QDRANT_API_KEY = os.environ.get('QDRANT_API_KEY', '').strip()
# Prefix keeps 'new'-mode collections separate from any legacy Chroma names.
QDRANT_COLLECTION_PREFIX = os.environ.get('QDRANT_COLLECTION_PREFIX', 'nmon_')

# ───────────── Neo4j knowledge graph settings ─────────────
NEO4J_URI = os.environ.get('NEO4J_URI', 'bolt://localhost:7687')
NEO4J_USER = os.environ.get('NEO4J_USER', 'neo4j')
NEO4J_PASSWORD = os.environ.get('NEO4J_PASSWORD', '')
NEO4J_DATABASE = os.environ.get('NEO4J_DATABASE', 'neo4j')

# ───────────── ChromaDB settings (used when VECTOR_DB == 'chroma') ─────────────
CHROMA_HOST = os.environ.get('CHROMA_HOST', 'localhost')
CHROMA_PORT = int(os.environ.get('CHROMA_PORT', '8000'))

# ───────────── Shared generation settings ─────────────
LLM_TEMPERATURE = float(os.environ.get('LLM_TEMPERATURE', '0.7'))
LLM_MAX_TOKENS = int(os.environ.get('LLM_MAX_TOKENS', '800'))
