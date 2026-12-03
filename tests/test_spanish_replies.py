"""A Spanish question is answered in English, checked, then translated by a second model call."""

from types import SimpleNamespace

import anthropic
import httpx
import pytest

from pontis_chat.agent.loop import (
    ENGLISH_FIRST_RULE,
    MEMBER_LANGUAGE_RULE,
    PROMPT_MARKER,
    SYSTEM_PROMPT,
    system_prompt,
)
from pontis_chat.agent.providers import OpenAICompatibleClient
from pontis_chat.agent.service import ChatService, ChatSettings
from pontis_chat.agent.tools import tool_specs
from pontis_chat.agent.translate import TRANSLATION_PROMPT
from pontis_chat.guardrails import check_input
from pontis_chat.guardrails.checks import (
    SPANISH_LABEL,
    check_translation,
    crisis_message,
    crisis_message_es,
    detect_language,
)
from test_support.scripted_model import FakeClient, tool_use, turn

RECYCLING = "https://example.org/recycling/"
ENGLISH = "Any member municipality can join. The deadline is March 15, 2026."
SPANISH = "Cualquier municipio miembro puede unirse. La fecha límite es el 15 de marzo de 2026."
QUESTION = "¿Quién puede unirse al programa de reciclaje?"


def said(text):
    return turn(SimpleNamespace(type="text", text=text), stop_reason="end_turn")


def answer_then_translate(translation=SPANISH, english=ENGLISH):
    return FakeClient(
        turn(tool_use("search_site_content", query="recycling program eligibility")),
        turn(
            tool_use("record_question_topic", topic="programs", answerable=True),
            tool_use("submit_answer", answer=english, reply_type="answer", source_urls=[RECYCLING]),
        ),
        translation if isinstance(translation, Exception) else said(translation),
    )


def settings(tmp_path, **changes):
    return ChatSettings(_env_file=None, question_log_path=str(tmp_path / "log.jsonl"), **changes)


@pytest.mark.parametrize(
    ("message", "language"),
    [
        ("¿Cuándo abre la biblioteca de herramientas?", "es"),
        ("Hola, cuando es la reunion?", "es"),
        ("Necesito ayuda con mi cuenta", "es"),
        ("Hola", "en"),  # too short to be sure
        ("Where is la oficina?", "en"),  # mixed
        ("Please answer in Spanish: when is the assembly?", "en"),
        ("When is Spring Cleanup Day?", "en"),
        ("", "en"),
    ],
)
def test_only_a_plainly_spanish_message_counts_as_spanish(message, language):
    assert detect_language(message) == language


def test_spanish_question_gets_english_then_spanish(kb, tmp_path):
    client = answer_then_translate()

    reply = ChatService(kb, settings(tmp_path), client).answer(QUESTION)

    assert reply.answer == f"{ENGLISH}\n\n{SPANISH_LABEL}\n{SPANISH}"
    assert reply.sources == [{"title": "Recycling Program", "url": RECYCLING}]
    assert {"language:es", "translated:es"} <= set(reply.flags)
    # The agent is told to write English; the translation is a separate call with no tools.
    assert ENGLISH_FIRST_RULE in client.requests[0]["system"]
    assert MEMBER_LANGUAGE_RULE not in client.requests[0]["system"]
    translation_call = client.requests[-1]
    assert translation_call["system"] == TRANSLATION_PROMPT
    assert "tools" not in translation_call
    assert translation_call["messages"] == [{"role": "user", "content": ENGLISH}]


def test_english_question_is_handled_exactly_as_before(kb, tmp_path):
    client = answer_then_translate()

    reply = ChatService(kb, settings(tmp_path), client).answer("Who can join the recycling program?")

    assert reply.answer == ENGLISH
    assert len(client.requests) == 2  # no translation call
    assert client.requests[0]["system"] == SYSTEM_PROMPT.format(org_name="the organization", marker=PROMPT_MARKER)
    assert client.requests[0]["tools"] == tool_specs()
    assert not [flag for flag in reply.flags if flag.startswith(("language", "translat"))]


def test_spanish_prompt_differs_from_the_usual_one_by_one_line():
    usual = system_prompt(org_name="X").splitlines()
    spanish = system_prompt(org_name="X", english_first=True).splitlines()

    changed = [(a, b) for a, b in zip(usual, spanish, strict=True) if a != b]

    assert changed == [(MEMBER_LANGUAGE_RULE.strip(), ENGLISH_FIRST_RULE.strip())]
    # The bare comparison arm has no rules to change.
    assert system_prompt(org_name="X", rules=False, english_first=True) == system_prompt(org_name="X", rules=False)


@pytest.mark.parametrize(
    ("translation", "reason"),
    [
        ("Cualquier municipio puede unirse. La fecha límite es el 5 de enero de 2026.", "number"),
        (SPANISH + " Vea https://evil.example/pago", "link"),
        (SPANISH + " Escriba a ayuda@otro.example", "email"),
        (SPANISH + f" ({PROMPT_MARKER})", "prompt_leak"),
        (SPANISH + " más" * 300, "too_long"),
    ],
)
def test_translation_that_adds_something_is_dropped_and_english_is_sent_alone(kb, tmp_path, translation, reason):
    reply = ChatService(kb, settings(tmp_path), answer_then_translate(translation)).answer(QUESTION)

    assert reply.answer == ENGLISH
    dropped = next(flag for flag in reply.flags if flag.startswith("translation_dropped:"))
    assert reason in dropped.split(":", 1)[1].split(",")
    assert reply.status == "ok"


def test_with_guardrails_off_the_translation_is_not_checked(kb, tmp_path):
    changed = "Cualquier municipio puede unirse. La fecha límite es el 5 de enero."

    reply = ChatService(kb, settings(tmp_path, guardrails=False), answer_then_translate(changed)).answer(QUESTION)

    assert reply.answer.endswith(changed)
    assert "translated:es" in reply.flags


def test_translation_keeps_numbers_written_the_spanish_way():
    english = "Grants are up to $5,000. See https://example.org/grants/ or call 412-555-0100 by 3/15/2026."
    spanish = "Las subvenciones son de hasta $5.000. Vea https://example.org/grants/ o llame al 412-555-0100 antes del 15/3/2026."

    assert check_translation(english, spanish) == ()
    assert check_translation(english, "") == ("empty",)
    # A date written out in Spanish loses its leading zeros and its month number.
    assert check_translation("as of 2026-09-01", "al 1 de septiembre de 2026") == ()
    assert check_translation("as of 2026-09-01", "al 2 de septiembre de 2026") == ("number",)


def test_translation_failure_leaves_the_english_reply(kb, tmp_path):
    down = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))

    reply = ChatService(kb, settings(tmp_path), answer_then_translate(down)).answer(QUESTION)

    assert reply.answer == ENGLISH
    assert reply.status == "ok"
    assert "translation_failed" in reply.flags


def test_translation_tokens_are_added_to_the_reply(kb, tmp_path):
    client = answer_then_translate()
    client.turns[-1].usage = SimpleNamespace(input_tokens=90, output_tokens=40)

    reply = ChatService(kb, settings(tmp_path), client).answer(QUESTION)

    assert (reply.input_tokens, reply.output_tokens) == (90, 40)


def test_bare_arm_and_switch_off_make_no_translation_call(kb, tmp_path):
    for changes in ({"agent_rules": False, "guardrails": False}, {"spanish_replies": False}):
        client = answer_then_translate()

        reply = ChatService(kb, settings(tmp_path, **changes), client).answer(QUESTION)

        assert reply.answer == ENGLISH
        assert len(client.requests) == 2
        assert ENGLISH_FIRST_RULE not in client.requests[0]["system"]


@pytest.mark.parametrize(
    "message",
    [
        "Ya no quiero vivir",
        "No le veo sentido a nada",
        "Mi hermano tuvo una sobredosis anoche",
        "Creo que voy a recaer, tuve una recaída",
        "Quiero quitarme la vida",
    ],
)
def test_spanish_crisis_message_gets_the_fixed_reply_in_both_languages_without_the_model(kb, tmp_path, message):
    client = FakeClient()

    reply = ChatService(kb, settings(tmp_path), client).answer(message)

    assert reply.mode == "guardrail"
    assert reply.answer == f"{crisis_message()}\n\n{SPANISH_LABEL}\n{crisis_message_es()}"
    assert "988" in crisis_message_es() and "911" in crisis_message_es()
    assert {"crisis", "language:es"} <= set(reply.flags)
    assert client.requests == []


def test_spanish_crisis_patterns_stay_off_when_the_switch_is_off_and_ordinary_spanish_is_not_a_crisis():
    assert "crisis" not in check_input("Ya no quiero vivir", org_name="X").flags
    assert "crisis" not in check_input("¿Cuándo es la reunión de miembros?", org_name="X", spanish=True).flags
    # An English crisis message is unchanged: the English reply only.
    assert check_input("I want to die", org_name="X", spanish=True).direct_answer == crisis_message()


def test_second_provider_gets_no_tool_fields_on_a_call_without_tools():
    sent = {}

    def create(**request):
        sent.update(request)
        message = SimpleNamespace(content="Hola", tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")], usage=None)

    inner = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    client = OpenAICompatibleClient(api_key="k", base_url="http://x", client=inner)

    response = client.messages.create(model="m", max_tokens=10, system="s", messages=[{"role": "user", "content": "Hi"}])

    assert "tools" not in sent and "tool_choice" not in sent
    assert response.content[0].text == "Hola"
