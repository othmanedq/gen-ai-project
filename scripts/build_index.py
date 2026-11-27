"""Découpe le corpus en chunks et construit l'index vectoriel (Qdrant en mode local).

Usage :
    uv run python scripts/build_index.py

Pour chaque variante (« simple » et « contexte ») :
    1. découpage → data/processed/chunks_<variante>.parquet
    2. embeddings normalisés (multilingual-e5-small, préfixe « passage: »)
    3. écriture dans la collection Qdrant chunks_<variante>, avec les métadonnées pour filtrer
"""
from __future__ import annotations

import random
import time

import pandas as pd
from qdrant_client import QdrantClient, models
from sentence_transformers import SentenceTransformer

import sys
from pathlib import Path

# Rend le paquet f1rag importable même si l'installation « éditable » de l'environnement est ignorée
# (macOS marque parfois les fichiers .pth comme cachés, et Python les saute alors).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag import config
from f1rag.chunking import chunk_documents
from f1rag.retrieval import device, indexed_text


def main() -> None:
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    config.INDEX_DIR.mkdir(parents=True, exist_ok=True)
    docs = pd.read_parquet(config.DOCS_PATH)
    embedder = SentenceTransformer(config.EMBED_MODEL, device=device())
    tokenizer = embedder.tokenizer

    def count_tokens(text: str) -> int:
        return len(tokenizer.encode(text, add_special_tokens=False))

    start = time.perf_counter()
    chunks = chunk_documents(docs, count_tokens)
    print(f"Découpage : {len(docs)} documents → {len(chunks)} chunks en {time.perf_counter() - start:.0f} s")
    print(chunks["n_tokens"].describe().round(0).to_string())
    print(chunks.groupby("doc_type").size().to_string())

    # Lire 20 chunks au hasard est une étape obligatoire du cours : on les écrit dans un fichier.
    random.seed(config.SEED)
    sample = chunks.sample(20, random_state=config.SEED)
    lines = [f"### {r.chunk_id} — {r.context} ({r.n_tokens} tokens)\n\n{r.text}\n" for r in sample.itertuples()]
    (config.PROCESSED_DIR / "20_chunks_au_hasard.md").write_text("\n".join(lines), encoding="utf-8")

    client = QdrantClient(path=str(config.INDEX_DIR / "qdrant"))
    for variant in config.VARIANTS:
        chunks.to_parquet(config.PROCESSED_DIR / f"chunks_{variant}.parquet", index=False)
        start = time.perf_counter()
        vectors = embedder.encode([f"passage: {t}" for t in indexed_text(chunks, variant)], batch_size=32,
                                  normalize_embeddings=True, show_progress_bar=True)
        collection = f"chunks_{variant}"
        if client.collection_exists(collection):
            client.delete_collection(collection)
        client.create_collection(collection, vectors_config=models.VectorParams(
            size=vectors.shape[1], distance=models.Distance.DOT))       # vecteurs normalisés : produit scalaire = cosinus
        payloads = [{"chunk_id": r.chunk_id, "doc_id": r.doc_id, "doc_type": r.doc_type,
                     "season": None if pd.isna(r.season) else int(r.season)} for r in chunks.itertuples()]
        for begin in range(0, len(chunks), 512):
            end = min(begin + 512, len(chunks))
            client.upsert(collection, points=models.Batch(
                ids=list(range(begin, end)), vectors=vectors[begin:end].tolist(), payloads=payloads[begin:end]))
        print(f"Variante « {variant} » : {len(chunks)} vecteurs indexés en {time.perf_counter() - start:.0f} s")
    client.close()


if __name__ == "__main__":
    main()
