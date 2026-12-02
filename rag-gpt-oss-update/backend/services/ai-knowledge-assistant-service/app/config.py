"""AI Knowledge Assistant Service configuration (environment variables only; no secrets in code)."""

from pydantic import Field, SecretStr

from insurance_shared.common import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "ai-knowledge-assistant-service"

    # ---- Document storage and ingestion ----
    files_dir: str = Field("/srv/files", description="Where uploaded originals are kept (a Docker volume)")
    max_upload_mb: int = 10
    chunk_target_chars: int = 1800  # ≈ 450 tokens
    chunk_overlap_chars: int = 250  # ≈ 60 tokens of overlap between neighbouring chunks
    chunk_min_chars: int = 200

    # ---- Embeddings ----
    embedding_provider: str = Field("local", description="local (fastembed, BAAI/bge-small-en-v1.5) or hashing")
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_cache_dir: str | None = None  # defaults to FASTEMBED_CACHE_PATH

    # ---- Retrieval ----
    retrieval_top_k: int = 6
    retrieval_candidates: int = 20  # per method, before fusion
    min_vector_similarity: float | None = None  # None = the embedder's own default
    max_context_chars: int = 12000  # ≈ 3,000 tokens of retrieved text sent to the model

    # ---- LLM ----
    # Which API to call: "anthropic" (Claude) or "openai_compatible" (gpt-oss-20b via OpenRouter, Groq, Ollama, …).
    rag_llm_provider: str = "anthropic"
    anthropic_api_key: SecretStr | None = None  # provider "anthropic": empty = extractive mode (passages only)
    llm_api_key: SecretStr | None = None  # provider "openai_compatible": the provider's key (not needed for Ollama)
    llm_base_url: str | None = None  # provider "openai_compatible", e.g. https://openrouter.ai/api/v1
    rag_llm_reasoning_effort: str | None = None  # gpt-oss: low | medium | high (sent only when set)
    rag_llm_model: str = "claude-sonnet-5-5"
    rag_llm_fallback_model: str | None = "claude-haiku-5-5"
    rag_llm_max_tokens: int = 1200
    rag_llm_timeout_s: float = 30.0
    rag_llm_max_retries: int = 2
    rag_prompt_version: str = "v1"

    # ---- Guardrails and retention ----
    max_question_chars: int = 1000
    daily_question_limit: int = 100  # per user
    query_retention_days: int = 90
