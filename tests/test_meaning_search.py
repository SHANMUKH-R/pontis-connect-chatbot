"""Search by meaning beside keyword search. The embedding model is replaced by a tiny stand-in."""

import pytest

from pontis_chat.agent.service import ChatService, ChatSettings, attach_meaning_search
from pontis_chat.rag.meaning import EmbeddingUnavailable, MeaningIndex
from pontis_chat.rag.search import SearchHit, merge_ranked

RECYCLING = "https://example.org/recycling/"
ABOUT = "https://example.org/about/"

# Three "meanings". A text's vector counts how many of each group's words it contains, so
# "garbage" lands next to "recycling" although the two share no letters.
_GROUPS = (
    ("recycling", "recycle", "garbage", "reuse", "waste"),
    ("town", "towns", "municipality", "municipalities", "village"),
    ("money", "saved", "cost", "price"),
)


class FakeEmbedder:
    def __init__(self):
        self.calls = 0

    def __call__(self, texts):
        self.calls += 1
        return [[float(sum(text.lower().count(word) for word in group)) for group in _GROUPS] for text in texts]


def down(texts):
    raise EmbeddingUnavailable("APIConnectionError")


@pytest.fixture
def embed():
    return FakeEmbedder()


def with_meaning(kb, embed, mode, cutoff=0.45):
    kb.use_meaning_search(MeaningIndex.build(kb.site.chunks, embed, cutoff=cutoff), mode)
    return kb


def test_a_page_with_none_of_the_question_words_is_found_by_meaning(kb, embed):
    assert kb.search_site("garbage reuse scheme") == []  # keyword search has nothing to match

    hits = with_meaning(kb, embed, "merged").search_site("garbage reuse scheme")

    assert hits[0].chunk.url == RECYCLING
    assert hits[0].found_by == "meaning"


def test_a_page_both_searches_find_ranks_first(kb, embed):
    hits = with_meaning(kb, embed, "merged").search_site("recycling contract for a village")

    assert hits[0].chunk.url == RECYCLING
    assert hits[0].found_by == "both"


def test_unrelated_question_gets_nothing_from_the_meaning_search(kb, embed):
    hits = with_meaning(kb, embed, "merged").search_site("quantum chromodynamics")

    assert hits == []


def test_fallback_mode_asks_the_embedding_model_only_when_the_keyword_match_is_weak(kb, embed):
    with_meaning(kb, embed, "fallback")
    built = embed.calls

    strong = kb.search_site("recycling program eligible")
    assert embed.calls == built  # the best keyword hit holds the question's words
    assert all(hit.found_by == "keyword" for hit in strong)

    weak = kb.search_site("garbage reuse scheme")
    assert embed.calls == built + 1
    assert weak[0].chunk.url == RECYCLING


def test_when_the_embedding_model_is_down_search_carries_on_with_keywords(kb, embed):
    with_meaning(kb, embed, "merged")
    kb.meaning.embed = down

    assert [hit.chunk.url for hit in kb.search_site("recycling")] == [hit.chunk.url for hit in kb.site.search("recycling")]


def test_switched_off_search_is_the_keyword_search_and_needs_no_embedding_model(kb, tmp_path):
    attach_meaning_search(kb, ChatSettings(_env_file=None))

    assert kb.meaning is None
    assert kb.search_site("recycling") == kb.site.search("recycling")


def test_reply_is_marked_when_a_page_came_from_the_meaning_search(kb, embed, tmp_path):
    settings = ChatSettings(_env_file=None, question_log_path=str(tmp_path / "log.jsonl"))

    reply = ChatService(with_meaning(kb, embed, "merged"), settings).answer("garbage reuse scheme")

    assert "found_by_meaning" in reply.flags
    assert reply.sources[0]["url"] == RECYCLING


def test_saved_vectors_are_read_back_and_ignored_once_the_pages_change(kb, kb_dir, embed, tmp_path):
    MeaningIndex.build(kb.site.chunks, embed).save(tmp_path / "vectors", model="stand-in")

    loaded = MeaningIndex.load(tmp_path / "vectors", kb.site.chunks, embed, model="stand-in")
    assert loaded is not None
    assert loaded.search("garbage reuse scheme")[0][1].url == RECYCLING

    assert MeaningIndex.load(tmp_path / "vectors", kb.site.chunks, embed, model="another-model") is None
    assert MeaningIndex.load(tmp_path / "vectors", kb.site.chunks[:-1], embed, model="stand-in") is None
    assert MeaningIndex.load(tmp_path / "missing", kb.site.chunks, embed, model="stand-in") is None


def test_merging_is_by_rank_so_the_two_scales_do_not_matter(kb):
    first, second = kb.site.chunks[0], kb.site.chunks[1]
    by_keyword = [SearchHit(900.0, first), SearchHit(1.0, second)]

    merged = merge_ranked(by_keyword, [(0.99, second)], k=5)

    # `second` is second by keyword and first by meaning: two ranks beat one, whatever the scores.
    assert [hit.chunk.url for hit in merged] == [second.url, first.url]
    assert [hit.found_by for hit in merged] == ["both", "keyword"]


def test_unknown_mode_is_refused(kb, embed):
    with pytest.raises(ValueError, match="mode must be one of"):
        kb.use_meaning_search(MeaningIndex.build(kb.site.chunks, embed), "sometimes")
