"""Lokalny RAG BM25 dla dokumentów kryzysowych w workspace/docs/."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from langchain_core.tools import tool

WORKSPACE_DIR = Path(__file__).resolve().parents[1] / "workspace"
DOCS_DIR = WORKSPACE_DIR / "docs"
WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True)
class Chunk:
    source: str
    section: str
    text: str
    tokens: list[str]


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for word in WORD_RE.findall(text.lower()):
        tokens.append(word)
        if len(word) > 5:
            tokens.append(word[:5])
    return tokens


def _chunk_document(
    path: Path,
    relative_path: Path,
    max_chars: int = 900,
    overlap: int = 120,
) -> list[Chunk]:
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        return []

    chunks: list[Chunk] = []
    section = path.stem
    lines: list[str] = []

    def flush() -> None:
        text = "\n".join(lines).strip()
        if not text:
            return
        start = 0
        while start < len(text):
            end = min(start + max_chars, len(text))
            if end < len(text):
                boundary = text.rfind("\n", start + max_chars // 2, end)
                if boundary > start:
                    end = boundary
            excerpt = text[start:end].strip()
            if excerpt:
                chunks.append(
                    Chunk(
                        source=f"/docs/{relative_path.as_posix()}",
                        section=section,
                        text=excerpt,
                        tokens=_tokenize(f"{section} {excerpt}"),
                    )
                )
            if end >= len(text):
                break
            start = max(start + 1, end - overlap)

    for line in content.splitlines():
        if line.lstrip().startswith("#"):
            flush()
            section = line.lstrip("#").strip() or path.stem
            lines.clear()
        else:
            lines.append(line)
    flush()
    return chunks


def _load_chunks() -> list[Chunk]:
    if not DOCS_DIR.exists():
        return []

    chunks: list[Chunk] = []
    for path in sorted(DOCS_DIR.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            chunks.extend(_chunk_document(path, path.relative_to(DOCS_DIR)))
    return chunks


def _bm25_search(
    query: str,
    chunks: list[Chunk],
    top_k: int,
) -> list[tuple[float, Chunk]]:
    query_tokens = list(dict.fromkeys(_tokenize(query)))
    if not query_tokens or not chunks:
        return []

    document_count = len(chunks)
    average_length = sum(len(chunk.tokens) for chunk in chunks) / document_count
    document_frequency: Counter[str] = Counter()
    for chunk in chunks:
        document_frequency.update(set(chunk.tokens))

    k1 = 1.5
    b = 0.75
    scored: list[tuple[float, Chunk]] = []
    for chunk in chunks:
        term_frequency = Counter(chunk.tokens)
        document_length = len(chunk.tokens)
        score = 0.0
        for term in query_tokens:
            frequency = term_frequency[term]
            if not frequency:
                continue
            inverse_frequency = math.log(
                1
                + (document_count - document_frequency[term] + 0.5)
                / (document_frequency[term] + 0.5)
            )
            denominator = frequency + k1 * (
                1 - b + b * document_length / max(1.0, average_length)
            )
            score += inverse_frequency * frequency * (k1 + 1) / denominator
        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda result: result[0], reverse=True)
    return scored[:top_k]


@tool
def search_crisis_docs(query: str, top_k: int = 5) -> list[dict]:
    """Wyszukuje dopasowane fragmenty dokumentów /docs/ wraz ze źródłami."""
    normalized_query = query.strip()
    if not normalized_query:
        return [{"status": "invalid_query", "message": "Query must not be empty."}]

    chunks = _load_chunks()
    if not chunks:
        return [
            {
                "status": "unavailable",
                "message": "Brak dokumentów Markdown lub TXT w workspace/docs/.",
            }
        ]

    hits = _bm25_search(normalized_query, chunks, max(1, min(int(top_k), 10)))
    if not hits:
        return [
            {
                "status": "no_match",
                "available_files": sorted({chunk.source for chunk in chunks}),
            }
        ]

    return [
        {
            "source": chunk.source,
            "section": chunk.section,
            "score": round(score, 3),
            "excerpt": chunk.text,
        }
        for score, chunk in hits
    ]


@tool
def list_crisis_docs() -> list[str]:
    """Zwraca ścieżki dostępnych dokumentów w /docs/."""
    if not DOCS_DIR.exists():
        return []
    return [
        f"/docs/{path.relative_to(DOCS_DIR).as_posix()}"
        for path in sorted(DOCS_DIR.rglob("*"))
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}
    ]
