"""Nettoyage des articles et découpage en chunks.

Principe (session 5 du cours) : on découpe d'abord sur la structure (les sections de l'article),
puis seulement sur la longueur. Chaque chunk garde le chemin de sa section, ce qui permet de
fabriquer la ligne de contexte de la variante « contexte ».
"""
from __future__ import annotations

import hashlib
import re
from typing import Callable, Iterator

import pandas as pd

from . import config

# Sections sans contenu utile pour répondre à une question.
DROPPED_SECTIONS = {"notes et références", "notes", "références", "voir aussi", "liens externes",
                    "bibliographie", "articles connexes", "annexes", "lien externe", "article connexe"}
HEADING = re.compile(r"^(={2,6})\s*(.+?)\s*\1\s*$", re.MULTILINE)
SENTENCE_END = re.compile(r"(?<=[.!?»])\s+(?=[A-ZÀ-Ý«0-9])")
NOISE = re.compile(r"\[(?:source insuffisante|réf\. nécessaire|réf\. souhaitée|Quand \?|Qui \?)\]")


def clean_text(text: str) -> str:
    """Retire les lignes « Portail … », les balises de maintenance et les espaces en trop."""
    lines = [line for line in text.splitlines() if not line.strip().startswith("Portail d")]
    text = NOISE.sub("", "\n".join(lines))
    return re.sub(r"[ \t ]+", " ", text).strip()


def split_sections(text: str) -> Iterator[tuple[str, str]]:
    """Découpe un article en (chemin de section, texte). L'introduction a un chemin vide."""
    path: list[str] = []
    cursor, dropped_level = 0, None
    matches = list(HEADING.finditer(text)) + [None]
    for match in matches:
        body = text[cursor:match.start() if match else len(text)].strip()
        if body and dropped_level is None:
            yield " > ".join(path), body
        if match is None:
            break
        level, title = len(match.group(1)) - 1, match.group(2)
        if dropped_level is not None and level <= dropped_level:
            dropped_level = None                                   # on sort de la section écartée
        path = path[:level - 1] + [title]
        if dropped_level is None and title.lower() in DROPPED_SECTIONS:
            dropped_level = level
        cursor = match.end()


def pack_sentences(text: str, count_tokens: Callable[[str], int]) -> list[str]:
    """Regroupe les phrases d'une section en morceaux d'environ CHUNK_TOKENS, avec chevauchement."""
    units = [s.strip() for para in text.split("\n") for s in SENTENCE_END.split(para) if s.strip()]
    sizes = [count_tokens(u) for u in units]
    chunks, current, current_size = [], [], 0
    for unit, size in zip(units, sizes):
        if current and current_size + size > config.CHUNK_TOKENS:
            chunks.append(" ".join(u for u, _ in current))
            overlap, kept = 0, []
            for u, s in reversed(current):                         # on reprend les dernières phrases
                if overlap + s > config.CHUNK_OVERLAP_TOKENS:
                    break
                kept.insert(0, (u, s))
                overlap += s
            current, current_size = kept, overlap
        current.append((unit, size))
        current_size += size
    if current:
        chunks.append(" ".join(u for u, _ in current))
    return chunks


def context_line(doc: pd.Series, section: str) -> str:
    """Ligne de contexte d'un chunk, par exemple « Grand Prix automobile de Monaco 1996 | Course »."""
    label = {"grand_prix": "Grand Prix", "saison": "Saison", "pilote": "Pilote", "circuit": "Circuit"}[doc["doc_type"]]
    parts = [f"{label} : {doc['title']}"]
    if pd.notna(doc["season"]) and doc["doc_type"] == "grand_prix":
        parts.append(f"saison {int(doc['season'])}")
    if section:
        parts.append(f"section : {section}")
    return " | ".join(parts)


def chunk_documents(docs: pd.DataFrame, count_tokens: Callable[[str], int]) -> pd.DataFrame:
    """Découpe tous les documents ; renvoie une ligne par chunk, dédoublonnée."""
    rows, seen = [], set()
    for _, doc in docs.iterrows():
        position = 0
        for section, body in split_sections(clean_text(doc["text"])):
            for piece in pack_sentences(body, count_tokens):
                n_tokens = count_tokens(piece)
                digest = hashlib.md5(piece.encode("utf-8")).hexdigest()
                if n_tokens < config.MIN_CHUNK_TOKENS or digest in seen:
                    continue                                       # trop court, ou doublon exact
                seen.add(digest)
                rows.append({
                    "chunk_id": f"{doc['doc_id']}#{position:03d}", "doc_id": doc["doc_id"],
                    "doc_type": doc["doc_type"], "season": doc["season"], "title": doc["title"],
                    "section": section, "context": context_line(doc, section), "text": piece,
                    "n_tokens": n_tokens, "url": doc["url"], "permalink": doc["permalink"]})
                position += 1
    return pd.DataFrame(rows)
