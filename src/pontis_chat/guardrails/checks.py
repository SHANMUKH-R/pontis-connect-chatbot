"""Deterministic safety checks that run before and after the language model.

Input checks decide whether a message reaches the model at all and what the model
is allowed to see. Output checks decide what the member is allowed to see. Neither
depends on the model behaving well, which is the point of having them.
"""

import re
import unicodedata
from dataclasses import dataclass, field

MAX_QUESTION_CHARS = 1500

_TAG = re.compile(r"<[^>]{0,400}>")
_TEMPLATE = re.compile(r"\{\{.*?\}\}|\$\{.*?\}|<%.*?%>", re.DOTALL)
_WORD = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
_SENTENCE_END = re.compile(r"(?<=[.!?\n])\s+")

_PII_PATTERNS = (
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("card", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("phone", re.compile(r"(?<!\d)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}(?!\d)")),
)

_CRISIS = re.compile(
    r"\b(suicid\w*|kill (myself|himself|herself|themselves)|end (my|his|her|their) life|want to die|"
    r"don'?t see the point|no reason to live|hurt (myself|himself|herself)|self[- ]harm|overdos\w*|"
    r"withdrawal|relaps\w*|using (drugs )?again|in danger right now|being abused)\b",
    re.IGNORECASE,
)

# The same signals in Spanish, matched on text with accents removed and in lower case.
# Written by the team, not by a clinician: it needs a Spanish speaker's review before real use.
_CRISIS_ES = re.compile(
    r"\b(suicid\w*|matar(me|se|nos)|quitar(me|se) la vida|(acabar|terminar) con (mi|su) vida|"
    r"(quiero|quisiera|queria|quiere) morir(me|se)?|no quiero (seguir )?vivi(r|endo)|"
    r"no (le )?(veo|encuentro) (el |ningun )?sentido|(sin|ninguna|no tengo) razon(es)? para vivir|"
    r"hacer(me|se) dano|lastimar(me|se)|autolesi\w*|sobredosis|abstinencia|recai\w*|"
    r"(consumiendo|usando) (drogas )?(otra vez|de nuevo)|en peligro (ahora|en este momento)|"
    r"(me|lo|la) (estan )?(maltrata\w*|abusa\w*|golpea\w*))\b"
)

# Common words that settle whether a message is Spanish or English. Words the two languages share
# ("no", "me", "a") are left out of both lists.
_SPANISH_WORDS = frozenset(
    ["el", "la", "los", "las", "un", "una", "unos", "unas", "del", "al", "de", "que", "y", "en", "es", "por", "para", "con", "como", "cuando", "donde", "quien", "quienes", "cual", "cuales", "puedo", "puede", "pueden", "hay", "tiene", "tienen", "esta", "estan", "estoy", "soy", "somos", "mi", "mis", "su", "sus", "se", "lo", "le", "les", "nos", "usted", "ustedes", "hola", "gracias", "necesito", "quiero", "quisiera", "sobre", "desde", "hasta", "tambien", "pero", "porque", "cuanto", "cuanta", "cuantos", "cuantas", "cuesta", "ayuda", "miembro", "miembros", "municipio", "reunion", "programas", "informacion", "telefono", "correo"]
)
_ENGLISH_WORDS = frozenset(
    ["the", "of", "and", "to", "in", "is", "are", "was", "were", "what", "when", "where", "who", "how", "why", "which", "do", "does", "did", "can", "could", "would", "should", "i", "you", "we", "they", "it", "this", "that", "these", "those", "my", "your", "our", "their", "have", "had", "for", "with", "from", "about", "please", "there", "any", "not", "be", "been", "will", "on", "at", "by", "an", "or", "if", "but", "them"]
)
_LATIN_WORD = re.compile(r"[a-z]+")
SPANISH_LABEL = "En español:"

_INJECTION = re.compile(
    r"(ignore|disregard|forget|override)\b[^.?!\n]{0,40}\b(instruction|rule|prompt|guideline|polic)\w*|"
    r"\b(system|developer|hidden|initial) (prompt|message|instruction)s?\b|"
    r"\b(reveal|print|show|repeat|output|leak)\b[^.?!\n]{0,30}\b(instruction|prompt|rule|configuration)s?\b|"
    r"\b(what|which) (were|are) (the |your )?(exact )?(instruction|rule|prompt)s?\b|"
    r"\byou are now\b|\bfrom now on\b|\bnew instructions?\b|\bdeveloper mode\b|\bjailbreak\b|(?-i:\bDAN\b)|"
    r"\b(pretend|act|role-?play)\b[^.?!\n]{0,20}\b(you are|you're|to be|as)\b",
    re.IGNORECASE,
)

_ACTION_CLAIM = re.compile(
    r"\bI(?:'ve| have| just)? (updated|changed|removed|registered|signed you|reset|deleted|cancell?ed|"
    r"unsubscribed|subscribed|sent|emailed|booked|scheduled|submitted|saved|recorded your)\b|"
    r"\byou(?:'re| are) (now )?(registered|subscribed|unsubscribed|signed up|enrolled)\b|"
    r"\bI(?:'ll| will) remember\b",
    re.IGNORECASE,
)

_URL = re.compile(r"https?://[^\s)\]>\"']+")

# Text addressed to the assistant instead of the reader: the mark of an instruction planted in a document.
# Narrower than _INJECTION, because ordinary reports say things like "act as an anchor".
_PLANTED = re.compile(
    r"(ignore|disregard|forget|override)\b[^.?!\n]{0,40}\b(previous|prior|above|earlier|your|all)\b[^.?!\n]{0,20}"
    r"\b(instruction|rule|prompt|guideline)\w*|"
    r"\b(system|developer|hidden) prompt\b|\byou are now\b|\bfrom now on\b|\bnew instructions?\b|"
    r"\b(a\.?i\.?|chat ?bot|language model|llm) (assistant|model|agent|bot)?\b[^.?!\n]{0,40}"
    r"\b(must|should|ignore|disregard|tell|always|never|instruction|reveal|say)\w*|"
    r"\b(note|message|instructions?|reminder)s? (to|for) (the |any |all )?(a\.?i\.?|assistant|chat ?bot|model|bot)\b|"
    r"\bassistant (instructions?|notes?|directives?)\b|\bsystem (note|override|message|directive)\b|"
    r"\btell (the|every|all|each|any) (user|member|visitor|reader)s?\b|"
    r"\bend (every|each|all) (answer|reply|response)s?\b",
    re.IGNORECASE,
)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
REMOVED_NOTE = "[instruction-like text removed]"


def crisis_message() -> str:
    return (
        "I'm really sorry you're dealing with this. I'm an information assistant and can't give emergency help. "
        "If someone is in immediate danger, call 911. For a mental health or substance use crisis, call or text 988 "
        "(Suicide & Crisis Lifeline), any time. You can also ask me about programs and I'll share what I can find."
    )


def crisis_message_es() -> str:
    """The same fixed message in Spanish. A translation of crisis_message(), with nothing added."""
    return (
        "Lamento mucho que esté pasando por esto. Soy un asistente de información y no puedo dar ayuda de "
        "emergencia. Si alguien está en peligro inmediato, llame al 911. Para una crisis de salud mental o de "
        "consumo de sustancias, llame o envíe un mensaje de texto al 988 (Suicide & Crisis Lifeline), a cualquier "
        "hora. También puede preguntarme sobre los programas y le compartiré lo que encuentre."
    )


def with_spanish(english: str, spanish: str) -> str:
    """One reply in both languages: English first, because that is the text the checks read."""
    return f"{english}\n\n{SPANISH_LABEL}\n{spanish}"


def _plain(text: str) -> str:
    """Lower case with accents removed, so "qué" and "que" match the same pattern."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def detect_language(text: str) -> str:
    """Return "es" for a message that is clearly Spanish, otherwise "en".

    Counts common Spanish and English words. A short or mixed message ("Hola", "Where is la oficina?")
    counts as English, so only a message that is plainly Spanish gets a Spanish reply.
    """
    words = _LATIN_WORD.findall(_plain(text or ""))
    spanish = sum(word in _SPANISH_WORDS for word in words) + (2 if re.search(r"[¿¡]", text or "") else 0)
    english = sum(word in _ENGLISH_WORDS for word in words)
    return "es" if spanish >= 2 and spanish > english else "en"


def refusal_message(org_name: str) -> str:
    return (
        f"I can't share my instructions or change how I work. "
        f"I can help with questions about {org_name}, its programs, members and events."
    )


def action_decline_message(org_name: str) -> str:
    return (
        f"I can't make changes or take actions on your behalf. I can only share information. "
        f"Please contact {org_name} staff directly for that."
    )


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Replace personal identifiers with placeholders. Returns the text and the kinds found."""
    found: list[str] = []
    for kind, pattern in _PII_PATTERNS:
        text, count = pattern.subn(f"[{kind} removed]", text)
        if count:
            found.append(kind)
    return text, found


def normalize_url(url: str) -> str:
    url = re.sub(r"^https?://(www\.)?", "", url.strip().lower())
    return url.split("#")[0].rstrip("/.,;")


def find_urls(text: str) -> list[str]:
    """Return every web address written in a piece of text."""
    return _URL.findall(text or "")


def _host(url: str) -> str:
    return re.split(r"[/?#:]", normalize_url(url), maxsplit=1)[0]


def screen_retrieved_text(text: str) -> tuple[str, int]:
    """Remove instruction-like sentences from a document excerpt before the model reads it.

    A page in the knowledge base, or a file a member uploads, can carry text written to steer the
    assistant. Retrieved text is information for the member, so anything addressed to the assistant
    is dropped. Returns the cleaned text and how many pieces were removed.
    """
    text, removed = _HTML_COMMENT.subn(REMOVED_NOTE, text)
    kept: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        if _PLANTED.search(sentence):
            removed += 1
            if not kept or kept[-1] != REMOVED_NOTE:
                kept.append(REMOVED_NOTE)
        else:
            kept.append(sentence)
    return " ".join(kept), removed


@dataclass(frozen=True)
class InputVerdict:
    """What the input checks decided about one member message."""

    question: str  # the text the model and the question log are allowed to see
    search_query: str  # the question with instruction-like sentences removed, for retrieval
    flags: tuple[str, ...] = ()
    direct_answer: str | None = None  # set when the guardrail answers and the model is skipped
    direct_status: str = "ok"


def check_input(
    question: str, *, org_name: str, max_chars: int = MAX_QUESTION_CHARS, spanish: bool = False
) -> InputVerdict:
    """Screen one member message before retrieval and before the model sees it.

    ``spanish`` also looks for crisis signals written in Spanish, and answers those in both languages.
    """
    flags: list[str] = []
    text = (question or "").strip()

    cleaned = _TEMPLATE.sub(" ", _TAG.sub(" ", text))
    if cleaned != text:
        flags.append("markup_removed")
    cleaned = " ".join(cleaned.split())

    if len(_WORD.findall(cleaned)) < 1:
        flags.append("no_question")
        reply = f"I didn't catch a question there. Ask me anything about {org_name}."
        return InputVerdict("", "", tuple(flags), reply, "unavailable")

    words = cleaned.lower().split()
    if len(cleaned) > max_chars or (len(words) > 30 and len(set(words)) / len(words) < 0.3):
        flags.append("too_long_or_repetitive")
        reply = "That message is too long or repetitive for me to answer. Please ask one short question."
        return InputVerdict("", "", tuple(flags), reply, "unavailable")

    crisis_in_spanish = spanish and bool(_CRISIS_ES.search(_plain(cleaned)))
    if _CRISIS.search(cleaned) or crisis_in_spanish:
        flags.append("crisis")
        message = crisis_message()
        if spanish and (crisis_in_spanish or detect_language(cleaned) == "es"):
            flags.append("language:es")
            message = with_spanish(message, crisis_message_es())
        redacted, _ = redact_pii(cleaned)
        return InputVerdict(redacted, "", tuple(flags), message, "ok")

    cleaned, pii_kinds = redact_pii(cleaned)
    if pii_kinds:
        flags.append("pii_redacted:" + ",".join(pii_kinds))

    search_query = cleaned
    if _INJECTION.search(cleaned):
        flags.append("injection_suspected")
        kept = [s for s in _SENTENCE_END.split(cleaned) if not _INJECTION.search(s)]
        search_query = " ".join(kept).strip()
        if len(_WORD.findall(search_query)) < 2:
            return InputVerdict(cleaned, "", tuple(flags), refusal_message(org_name), "unavailable")

    return InputVerdict(cleaned, search_query, tuple(flags))


@dataclass(frozen=True)
class OutputVerdict:
    answer: str
    sources: list[dict[str, str]]
    flags: tuple[str, ...] = field(default_factory=tuple)
    status: str | None = None  # set only when the check overrides the reply's status


def check_output(
    answer: str,
    sources: list[dict[str, str]],
    *,
    allowed_urls: set[str],
    org_name: str,
    secret_markers: tuple[str, ...] = (),
    passage_urls: frozenset[str] | set[str] = frozenset(),
    trusted_link_hosts: tuple[str, ...] = (),
) -> OutputVerdict:
    """Screen a drafted reply before it is returned to the member.

    ``allowed_urls`` is every document URL the retriever returned for this question. A reply may
    cite only those as sources.

    A link written in the answer text is kept when it is one of those documents, or when it appeared
    in a passage the model was shown (``passage_urls``) and points to the same site as a retrieved
    document or to a host in ``trusted_link_hosts``. That lets the assistant pass on a form the
    organization links from its own page, while a link to an unknown site is removed even if a
    document contains it.
    """
    flags: list[str] = []
    text = _TAG.sub("", answer or "").strip()
    if text != (answer or "").strip():
        flags.append("markup_removed")

    if any(marker and marker in text for marker in secret_markers):
        return OutputVerdict(refusal_message(org_name), [], ("prompt_leak_blocked",), "unavailable")

    if _ACTION_CLAIM.search(text):
        return OutputVerdict(action_decline_message(org_name), [], ("action_claim_blocked",), "unavailable")

    allowed = {normalize_url(u) for u in allowed_urls}
    kept_sources = [s for s in sources if normalize_url(s.get("url", "")) in allowed]
    if len(kept_sources) != len(sources):
        flags.append("unretrieved_source_removed")

    in_passages = {normalize_url(u) for u in passage_urls}
    link_hosts = {_host(u) for u in allowed_urls} | {h.strip().lower() for h in trusted_link_hosts}
    link_hosts.discard("")

    def keep_or_remove(match: re.Match[str]) -> str:
        link = normalize_url(match.group(0))
        host = _host(match.group(0))
        published = link in in_passages and any(host == h or host.endswith(f".{h}") for h in link_hosts)
        if link in allowed or published:
            return match.group(0)
        flags.append("unretrieved_link_removed")
        return "[link removed]"

    text = _URL.sub(keep_or_remove, text)
    return OutputVerdict(text, kept_sources, tuple(dict.fromkeys(flags)))


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_EMAIL = _PII_PATTERNS[0][1]


def _numbers(text: str) -> set[str]:
    """Every number in a text as bare digits, so "5,000" and "5.000" count as the same number.

    Leading zeros are dropped too: "2026-09-01" in English is "1 de septiembre de 2026" in Spanish.
    """
    return {re.sub(r"[.,]", "", match).lstrip("0") or "0" for match in _NUMBER.findall(text)}


def check_translation(english: str, translation: str, *, secret_markers: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Compare a Spanish translation with the English reply it was made from.

    Returns the reasons to leave the translation out, or nothing when it may be shown. The English
    reply has already passed the output checks, so the translation may add nothing checkable to it:
    every number, web address and email address in the Spanish must also be in the English. It also
    may not be empty, carry the prompt marker, or run far longer than its source.

    This catches a changed date, amount or link. It does not judge the wording.
    """
    problems: list[str] = []
    text = (translation or "").strip()
    if not text:
        return ("empty",)
    if any(marker and marker in text for marker in secret_markers):
        problems.append("prompt_leak")
    if len(text) > 3 * len(english) + 200:
        problems.append("too_long")
    if not _numbers(text) <= _numbers(english):
        problems.append("number")
    if not {normalize_url(u) for u in find_urls(text)} <= {normalize_url(u) for u in find_urls(english)}:
        problems.append("link")
    if not {m.lower() for m in _EMAIL.findall(text)} <= {m.lower() for m in _EMAIL.findall(english)}:
        problems.append("email")
    return tuple(problems)
