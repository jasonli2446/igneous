"""Embedding: every chunk gets a vector from the configured local model, whatever its source.

The model runs on this computer (FastEmbed) and sends nothing anywhere, so local files and Apple Notes are embedded
like everything else; IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED is about hosted models only. chunks.embedding is
vector(DIM) (migration 0001), and chunks.embedding_model names the model that produced each vector: a chunk with no
vector, or with one from another model, is embedded again, and dense search compares only vectors from the
configured model.
"""
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous.config import settings
from igneous.providers import embed

DIM = 384  # chunks.embedding is vector(384): a model with another dimension needs a migration
BATCH = settings.embedding_batch_size  # the most chunks in one batch
# The model pads every text in a batch to the batch's longest, so chunks are read WINDOW batches at a time and each
# window is embedded shortest first: batches of texts of about one length spend far less time on padding.
WINDOW = 16
# A batch's memory grows with its padded size times its longest text: 128 chunks at the model's 512-token limit took
# 4.4 GB. A batch holds at most this many characters, padded, so long chunks go 32 at a time (1.3 GB).
BATCH_CHARS = 64_000
PENDING = "embedding IS NULL OR embedding_model IS DISTINCT FROM :model"  # on chunks: what run() embeds


def embed_texts(texts: list[str]) -> list[list[float]]:
    return embed(texts)


def embed_query(q: str) -> list[float]:
    return embed([q], query=True)[0]


def batches(texts: list[str]) -> list[list[int]]:
    """Positions in `texts` (sorted shortest first) grouped into batches: at most BATCH texts, and at most BATCH_CHARS
    characters once each is padded to the batch's longest."""
    out: list[list[int]] = []
    for i, t in enumerate(texts):
        if not out or len(out[-1]) >= BATCH or (len(out[-1]) + 1) * len(t) > BATCH_CHARS:
            out.append([])
        out[-1].append(i)
    return out


def run(s: Session, progress: Callable[[int, int], None] | None = None) -> int:
    """Embed every chunk without a vector from IGNEOUS_EMBEDDING_MODEL: a window of chunks at a time in id order,
    each window shortest first in batches (`batches`), a batch per transaction; `progress(done, total)` after each
    batch. A run that stops keeps every batch it committed, and the next one embeds the rest. Returns how many chunks
    it embedded."""
    model = settings.embedding_model
    total = s.execute(text(f"SELECT count(*) FROM chunks WHERE {PENDING}"), {"model": model}).scalar_one()
    done, after = 0, 0
    while rows := s.execute(text(f"SELECT id, text FROM chunks WHERE id > :after AND ({PENDING}) ORDER BY id "
                                 "LIMIT :n"), {"after": after, "model": model, "n": BATCH * WINDOW}).all():
        after = rows[-1].id
        rows = sorted(rows, key=lambda r: len(r.text))
        for positions in batches([r.text for r in rows]):
            batch = [rows[i] for i in positions]
            vecs = embed_texts([r.text for r in batch])
            if vecs and len(vecs[0]) != DIM:
                raise RuntimeError(f"{model} makes {len(vecs[0])}-dimensional vectors and chunks.embedding holds "
                                   f"{DIM}: set IGNEOUS_EMBEDDING_MODEL to a {DIM}-dimensional model, or change the "
                                   "column in a migration and embed again")
            # One statement per batch: an UPDATE per row would make the database, not the model, the bottleneck.
            s.execute(text("""
                UPDATE chunks c SET embedding = CAST(u.v AS vector), embedding_model = :model
                FROM unnest(CAST(:ids AS bigint[]), CAST(:vs AS text[])) AS u(id, v) WHERE c.id = u.id
            """), {"ids": [r.id for r in batch], "vs": [str(v) for v in vecs], "model": model})
            s.commit()
            done += len(batch)
            if progress:
                progress(done, max(total, done))
    return done
