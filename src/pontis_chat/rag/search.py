"""Keyword search (BM25) over knowledge-base chunks, with two separate indexes.

Meeting records are indexed apart from current site content so that dated minutes
do not crowd out program pages for everyday questions.
"""

import difflib
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pontis_chat.rag.documents import Chunk, load_chunks
from pontis_chat.rag.meaning import EmbeddingUnavailable

logger = logging.getLogger(__name__)

MEANING_MODES = ("off", "fallback", "merged")
# In "fallback" mode the meaning search runs only when the best keyword result holds fewer than
# this share of the question's distinctive words.
WEAK_MATCH = 0.5
_RANK_OFFSET = 60  # the usual constant for merging two ranked lists by rank

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    ["the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "with", "by", "from", "is", "are", "was", "were", "be", "been", "it", "its", "this", "that", "as", "at", "what", "when", "where", "which", "who", "how", "does", "do", "did", "can", "could", "i", "you", "your", "our", "my", "me", "we", "they", "their", "there", "into", "than", "then", "so", "if", "not", "no", "tell", "please", "any", "some", "have", "has", "had", "will", "would", "should"]
)
# Questions like "What is X?" carry almost no searchable words when X is the organization itself,
# because its name is on every page. Those questions are pointed at the overview pages instead.
_DEFINITIONAL = re.compile(r"^\s*(so )?(what('s| is| are| does| exactly)|who (is|are)|tell me about|explain|describe)\b", re.IGNORECASE)
_DEFINITIONAL_TERMS = ("about", "overview", "mission")
_COMMON_TERM_IDF = 1.0

# Current pages outrank reports, which outrank dated newsletters. One long report produces
# many chunks, so without this prior a short current page rarely makes the top results.
DEFAULT_TYPE_WEIGHTS = {"page": 2.0, "pdf": 1.0, "post": 1.0, "newsletter": 0.8}
TITLE_WEIGHT = 3
HEADING_WEIGHT = 2


def stem(token: str) -> str:
    """Fold plurals so "members" matches "member" and "municipalities" matches "municipality"."""
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    return [stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


@dataclass(frozen=True)
class SearchHit:
    score: float
    chunk: Chunk
    found_by: str = "keyword"  # "keyword", "meaning" or "both"


def merge_ranked(by_keyword: list[SearchHit], by_meaning: list[tuple[float, Chunk]], k: int) -> list[SearchHit]:
    """Merge a keyword ranking and a meaning ranking into one, by rank and not by score.

    The two scores are on different scales, so each document earns 1 / (60 + its rank) from each
    list it is in, and the totals are sorted. A document both searches found rises to the top.
    """
    score: dict[str, float] = {}
    chunk: dict[str, Chunk] = {}
    found: dict[str, str] = {}
    for rank, hit in enumerate(by_keyword):
        url = hit.chunk.url
        score[url] = score.get(url, 0.0) + 1 / (_RANK_OFFSET + rank)
        chunk[url], found[url] = hit.chunk, "keyword"
    for rank, (_, passage) in enumerate(by_meaning):
        url = passage.url
        score[url] = score.get(url, 0.0) + 1 / (_RANK_OFFSET + rank)
        found[url] = "both" if url in found else "meaning"
        chunk.setdefault(url, passage)
    best = sorted(score, key=lambda url: score[url], reverse=True)[:k]
    return [SearchHit(score[url], chunk[url], found[url]) for url in best]


class BM25Index:
    def __init__(self, chunks: list[Chunk], *, type_weights: dict[str, float] | None = None, k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.type_weights = type_weights or {}
        self.k1, self.b = k1, b
        self.docs = [
            Counter(tokenize(c.text) + tokenize(c.title) * TITLE_WEIGHT + tokenize(c.heading) * HEADING_WEIGHT)
            for c in chunks
        ]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.average_length = sum(self.lengths) / max(len(self.lengths), 1)
        document_frequency: Counter[str] = Counter()
        for doc in self.docs:
            document_frequency.update(doc.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in document_frequency.items()}
        self._vocabulary = sorted(self.idf)

    def _correct(self, token: str) -> str:
        """Map a misspelled query word to the closest indexed word."""
        if token in self.idf or len(token) < 4:
            return token
        close = difflib.get_close_matches(token, self._vocabulary, n=1, cutoff=0.8)
        return close[0] if close else token

    def query_terms(self, query: str) -> list[str]:
        terms = [self._correct(t) for t in tokenize(query)]
        only_common_terms = all(self.idf.get(t, 0.0) < _COMMON_TERM_IDF for t in terms)
        if _DEFINITIONAL.match(query) and only_common_terms:
            terms.extend(_DEFINITIONAL_TERMS)
        return terms

    def search(self, query: str, k: int = 5) -> list[SearchHit]:
        """Return the best chunk for each of the top ``k`` documents."""
        terms = self.query_terms(query)
        scored: list[tuple[float, int]] = []
        for i, doc in enumerate(self.docs):
            score = 0.0
            for term in terms:
                tf = doc.get(term)
                if tf:
                    norm = tf + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.average_length)
                    score += self.idf[term] * tf * (self.k1 + 1) / norm
            if score:
                scored.append((score * self.type_weights.get(self.chunks[i].doc_type, 1.0), i))
        scored.sort(reverse=True)
        seen: set[str] = set()
        hits: list[SearchHit] = []
        for score, i in scored:
            chunk = self.chunks[i]
            if chunk.url in seen:
                continue
            seen.add(chunk.url)
            hits.append(SearchHit(score, chunk))
            if len(hits) >= k:
                break
        return hits


class KnowledgeBase:
    """The searchable knowledge base: one index for site content, one for meeting records."""

    def __init__(self, chunks: list[Chunk]):
        # A chunk without a source URL cannot be cited, so it is never retrieved.
        chunks = [c for c in chunks if c.url]
        self.chunks = chunks
        self.site = BM25Index([c for c in chunks if not c.is_meeting_record], type_weights=DEFAULT_TYPE_WEIGHTS)
        self.meetings = BM25Index([c for c in chunks if c.is_meeting_record])
        self._by_url: dict[str, list[Chunk]] = {}
        for chunk in chunks:
            self._by_url.setdefault(chunk.url, []).append(chunk)
        # Search by meaning is off unless use_meaning_search() is called.
        self.meaning: Any | None = None
        self.meaning_mode = "off"
        self._meaning_warned = False

    def use_meaning_search(self, index: Any, mode: str) -> None:
        """Search site content by meaning as well as by keyword. ``index`` is a MeaningIndex."""
        if mode not in MEANING_MODES:
            raise ValueError(f"mode must be one of {', '.join(MEANING_MODES)}")
        self.meaning, self.meaning_mode = (index, mode) if mode != "off" else (None, "off")

    def _keyword_match_is_weak(self, query: str, hits: list[SearchHit]) -> bool:
        """True when the best keyword result holds under half of the question's distinctive words."""
        if not hits:
            return True
        terms = self.site.query_terms(query)
        distinctive = [t for t in terms if self.site.idf.get(t, 9.0) >= _COMMON_TERM_IDF] or terms
        if not distinctive:
            return True
        best = hits[0].chunk
        on_page = set(tokenize(best.text)) | set(tokenize(best.title)) | set(tokenize(best.heading))
        return sum(term in on_page for term in distinctive) / len(distinctive) < WEAK_MATCH

    @classmethod
    def from_directory(cls, kb_dir: str | Path) -> "KnowledgeBase":
        return cls(load_chunks(kb_dir))

    def search_site(self, query: str, k: int = 5) -> list[SearchHit]:
        hits = self.site.search(query, k)
        if self.meaning is None:
            return hits
        if self.meaning_mode == "fallback" and not self._keyword_match_is_weak(query, hits):
            return hits
        try:
            by_meaning = self.meaning.search(query, k)
        except EmbeddingUnavailable as error:
            # The embedding model is down: answer from keywords, and say so once in the log.
            if not self._meaning_warned:
                logger.warning("meaning search unavailable (%s); using keyword search only", error)
                self._meaning_warned = True
            return hits
        return merge_ranked(hits, by_meaning, k)

    def search_meetings(self, query: str, k: int = 5, year: str | None = None) -> list[SearchHit]:
        hits = self.meetings.search(query, k if not year else k * 6)
        if year:
            hits = [h for h in hits if h.chunk.year == str(year)]
        return hits[:k]

    def get_document(self, url: str) -> list[Chunk]:
        return self._by_url.get(url, [])

    def has_url(self, url: str) -> bool:
        return url in self._by_url
