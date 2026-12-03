from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Every setting is IGNEOUS_<NAME> in the environment or in api/.env, wherever the process starts."""
    model_config = SettingsConfigDict(env_prefix="IGNEOUS_", env_file=API_DIR / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://igneous:igneous@localhost:5432/igneous"
    # The Google OAuth client and the key that encrypts stored secrets (google/), the hosted model's key
    # (secrets/), the Enron mailboxes (maildir/), the synthetic persona (persona/) and, unless model_cache_dir names
    # another folder, the local models (models/). A relative path is relative to the api folder.
    data_dir: str = "../data"
    # Where the browser UI lives: the only site whose pages may call the API (igneous/access.py), and where the
    # Google sign-in callback sends you back. The API also answers to this host's name besides localhost.
    web_url: str = "http://localhost:3000"
    # The zone your days are in, an IANA name such as America/Los_Angeles: which day a message, a chat turn or a visit
    # falls on, and the time of day it shows (igneous/when.py). Empty: this computer's zone.
    timezone: str = ""
    # The Local files folders, comma-separated. Empty: the Documents, Desktop, Downloads and iCloud Drive folders
    # that exist (sources.fs_roots).
    filesystem_roots: str = ""
    # Local files and Apple Notes reach a hosted model only with this on as well as listed in llm_sources. Search
    # embeds and reranks every source on this computer either way.
    local_sources_model_enabled: bool = False
    # Drive API page size for files.list and changes.list (1-1000).
    drive_page_size: int = 100
    # Gmail API quota units per minute the connector paces itself to. Google publishes 15,000; a project in
    # Testing mode is cut off near 730, so the default stays under that. Raise it to your project's quota.
    gmail_units_per_min: float = 600
    # The local embedding model. chunks.embedding is vector(384) (migration 0001), so it must make 384-dimensional
    # vectors; changing it to another such model re-embeds every chunk on the next pipeline run (rag/embed.py).
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    # The most chunks embedded in one batch; a batch of long chunks holds fewer (rag/embed.py).
    embedding_batch_size: int = 128
    # Where FastEmbed keeps the embedding and reranker models it downloads. Empty: <data_dir>/models, which a
    # container keeps whenever it keeps the data folder. A relative path is relative to the api folder.
    model_cache_dir: str = ""
    # Ask's local cross-encoder: it scores the retrieved and graph-expanded passages together (at most
    # reranker_pool_size of them, which is also how many passages Ask retrieves) and keeps the best. Off, or when
    # its model can't load, Ask keeps retrieval order and holds places for graph neighbours (rag/qa.py).
    reranker_enabled: bool = True
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    reranker_pool_size: int = 16  # as deep as evidence recall still rose on the baseline (eval/README.md)
    rerank_batch_size: int = 64
    # Kill switch for every outbound model call. Search and the graph still work without it.
    llm_enabled: bool = True
    # Comma-separated source ids (the Sources page shows them) whose records a hosted model may read: Ask, research,
    # extraction, link checks, thread naming. Empty, the default, sends nothing.
    llm_sources: str = ""
    # Ask, research, extraction and the nuanced judgments below.
    llm_model: str = "us.anthropic.claude-sonnet-5-5"
    # High-volume judgments (verifying links, pair same/related, umbrellas, summaries, a question's filters, the names
    # of what you talk about with someone) use the cheap model; nuanced ones (naming threads, picking their records,
    # confirming a merge, whether two identities are one person) use llm_model.
    llm_cheap_model: str = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    # How many times the Anthropic SDK retries a failed hosted call (connection errors, 408, 409, 429, 5xx), with
    # backoff. It is the only retry layer. The research agent's turns take none, to stay within its time budget.
    hosted_retries: int = 2
    # Hosted calls a build makes at once: link checks, same-or-related judgments of thread pairs, thread judgments,
    # extraction. 1 makes them one after another.
    llm_workers: int = Field(4, ge=1)
    # The MCP server's write tools (remember, link): an agent adds facts to the graph, tagged with its name, each one
    # you can undo. Off, the server only reads (`igneous mcp --write` turns them on for one server).
    mcp_write: bool = False

    @field_validator("data_dir", "model_cache_dir")
    @classmethod
    def _relative_to_api(cls, value: str) -> str:
        if not value:
            return value
        path = Path(value).expanduser()
        return str(path if path.is_absolute() else (API_DIR / path).resolve())

    @field_validator("timezone")
    @classmethod
    def _zone_name(cls, value: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        value = value.strip()
        try:
            if value:
                ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"IGNEOUS_TIMEZONE is {value!r}: name a zone such as America/Los_Angeles") from e
        return value

    @property
    def models_dir(self) -> str:
        """The folder FastEmbed downloads its models into: model_cache_dir, or <data_dir>/models."""
        return self.model_cache_dir or str(Path(self.data_dir) / "models")


settings = Settings()
