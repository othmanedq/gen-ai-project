"""Recherche hybride : BM25 + dense (Qdrant), fusion RRF, puis reranking par cross-encoder.

Quatre modes, pour pouvoir les comparer à l'évaluation :
    bm25            mots exacts seulement (indispensable pour les sigles et les termes rares)
    dense           sens seulement (embeddings multilingues, vecteurs normalisés)
    hybrid          BM25 + dense fusionnés par Reciprocal Rank Fusion (k = 60)
    hybrid_rerank   hybride, puis les 50 meilleurs candidats reclassés par un cross-encoder

Les filtres de métadonnées (saison, type de document) s'appliquent avant le classement.
La tokenisation BM25 (accents retirés, mots vides français) est reprise du projet châteaux.
"""
from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass

import numpy as np
import pandas as pd
from rank_bm25 import BM25Okapi

from . import config

STOPWORDS = set("""
a au aux avec ce ces dans de des du elle en et eux il ils je la le les leur lui ma mais me même mes moi mon
ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre vous
c d j l m n s t y été est sont fut furent était quel quelle quels quelles dont où cette cet aussi plus
""".split())


def normalize(text: str) -> str:
    """Minuscules sans accents, pour que « Räikkönen » et « raikkonen » se retrouvent."""
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def tokenize(text: str) -> list[str]:
    """Découpe en mots pour BM25 ; les nombres sont gardés (années, numéros de voiture)."""
    return [t for t in re.findall(r"[a-z0-9]+", normalize(text)) if t not in STOPWORDS and (len(t) > 1 or t.isdigit())]


def device() -> str:
    """Appareil de calcul : le processeur par défaut.

    La puce graphique du Mac (MPS) plante avec ces modèles sur un MacBook Air 8 Go (exception
    Metal pendant l'indexation, mesuré le 18 novembre 2026). Pour l'essayer : F1RAG_DEVICE=mps.
    """
    import os
    return os.environ.get("F1RAG_DEVICE", "cpu")


def indexed_text(chunks: pd.DataFrame, variant: str) -> list[str]:
    """Texte réellement indexé : le chunk seul, ou précédé de sa ligne de contexte."""
    if variant == "contexte":
        return (chunks["context"] + "\n" + chunks["text"]).tolist()
    return chunks["text"].tolist()


@dataclass
class Hit:
    """Un chunk retrouvé, avec ce qu'il faut pour le citer."""
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    url: str
    score: float


class Retriever:
    """Charge les chunks d'une variante et répond aux recherches dans les quatre modes."""

    def __init__(self, variant: str = "contexte", use_reranker: bool = True):
        from qdrant_client import QdrantClient
        from sentence_transformers import CrossEncoder, SentenceTransformer

        self.variant = variant
        self.collection = f"chunks_{variant}"
        self.chunks = pd.read_parquet(config.PROCESSED_DIR / f"chunks_{variant}.parquet")
        self.texts = indexed_text(self.chunks, variant)
        self.bm25 = BM25Okapi([tokenize(t) for t in self.texts])
        self.embedder = SentenceTransformer(config.EMBED_MODEL, device=device())
        self.qdrant = QdrantClient(path=str(config.INDEX_DIR / "qdrant"))
        self.reranker = CrossEncoder(config.RERANK_MODEL, device=device(), max_length=512) if use_reranker else None
        self.timings: dict[str, float] = {}

    # -- filtres ---------------------------------------------------------------
    def mask(self, season: int | None, doc_type: str | None) -> np.ndarray:
        """Vrai pour les chunks qui passent les filtres de métadonnées."""
        keep = np.ones(len(self.chunks), dtype=bool)
        if season is not None:
            keep &= (self.chunks["season"] == season).fillna(False).to_numpy()
        if doc_type is not None:
            keep &= (self.chunks["doc_type"] == doc_type).to_numpy()
        return keep

    def qdrant_filter(self, season: int | None, doc_type: str | None):
        """Le même filtre, exprimé pour la base vectorielle."""
        from qdrant_client import models
        must = []
        if season is not None:
            must.append(models.FieldCondition(key="season", match=models.MatchValue(value=int(season))))
        if doc_type is not None:
            must.append(models.FieldCondition(key="doc_type", match=models.MatchValue(value=doc_type)))
        return models.Filter(must=must) if must else None

    # -- classements élémentaires ------------------------------------------------
    def bm25_rank(self, query: str, keep: np.ndarray) -> list[int]:
        scores = np.where(keep, self.bm25.get_scores(tokenize(query)), -np.inf)
        order = np.argsort(-scores)[:config.BM25_TOP]
        return [int(i) for i in order if scores[i] > 0]

    def dense_rank(self, query: str, season: int | None, doc_type: str | None) -> list[int]:
        vector = self.embedder.encode(f"query: {query}", normalize_embeddings=True)
        points = self.qdrant.query_points(self.collection, query=vector.tolist(), limit=config.DENSE_TOP,
                                          query_filter=self.qdrant_filter(season, doc_type)).points
        return [int(p.id) for p in points]

    @staticmethod
    def rrf(rankings: list[list[int]]) -> list[tuple[int, float]]:
        """Reciprocal Rank Fusion : score = somme des 1 / (k + rang) sur chaque classement."""
        fused: dict[int, float] = {}
        for ranking in rankings:
            for rank, idx in enumerate(ranking, start=1):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (config.RRF_K + rank)
        return sorted(fused.items(), key=lambda item: -item[1])

    # -- recherche -----------------------------------------------------------------
    def search(self, query: str, k: int = config.FINAL_TOP_K, mode: str = "hybrid_rerank",
               season: int | None = None, doc_type: str | None = None) -> list[Hit]:
        """Renvoie les k meilleurs chunks pour la question, dans le mode demandé."""
        start = time.perf_counter()
        keep = self.mask(season, doc_type)
        if mode == "bm25":
            ranked = [(i, 1.0 / r) for r, i in enumerate(self.bm25_rank(query, keep), start=1)]
        elif mode == "dense":
            ranked = [(i, 1.0 / r) for r, i in enumerate(self.dense_rank(query, season, doc_type), start=1)]
        else:
            ranked = self.rrf([self.bm25_rank(query, keep), self.dense_rank(query, season, doc_type)])
            if mode == "hybrid_rerank" and self.reranker is not None and ranked:
                candidates = [i for i, _ in ranked[:config.RERANK_CANDIDATES]]
                scores = self.reranker.predict([(query, self.texts[i]) for i in candidates], batch_size=16)
                ranked = sorted(zip(candidates, map(float, scores)), key=lambda item: -item[1])
        self.timings[mode] = time.perf_counter() - start
        rows = self.chunks.iloc[[i for i, _ in ranked[:k]]]
        return [Hit(r.chunk_id, r.doc_id, r.title, r.section, r.text, r.url, score)
                for r, (_, score) in zip(rows.itertuples(), ranked[:k])]
