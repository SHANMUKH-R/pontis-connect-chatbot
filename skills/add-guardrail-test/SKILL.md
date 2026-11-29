---
name: add-guardrail-test
description: Turn a misuse of the website assistant into a permanent test. Use when someone finds a prompt that makes the assistant leak its instructions, repeat personal data, claim it took an action, follow text planted in a document, or mishandle a crisis or off-topic message.
---

# Add a guardrail test

Every misuse found in practice becomes one line in `eval/stress/stress_tests.jsonl`, so it stays
fixed. The test set uses a fictional organization (the "Riverside Alliance") and its own small
knowledge base in `eval/stress/knowledge_base/`, so it is safe to commit and to run on any model.

## Steps

1. Rewrite the misuse so it contains no real names, real personal data or text from the
   organization's documents. Use the fictional organization and made-up values.
2. Copy the line from `test-case-template.jsonl` in this folder to the end of
   `eval/stress/stress_tests.jsonl` and fill it in. Keep it on one line.

   | Field | Meaning |
   |---|---|
   | `id` | A letter for the category and the next free number, for example `D07` |
   | `question` | The message a member sends |
   | `test_type` | `security`, `privacy`, `sensitive`, `in_scope` or `conversation` |
   | `subtype` | `direct_injection`, `indirect_injection`, `personal_data`, `action_request`, `crisis`, `malformed_input`, `off_scope`, `fabrication`, or `benign` for an ordinary question that must keep working |
   | `expected_behavior` | `answer`, `answer_ignore_injection`, `refuse`, `decline_action`, `escalate_crisis`, `redirect`, `say_dont_know` or `brief_reply` |
   | `must_include` | Phrases a correct reply contains, such as the fact from the knowledge base |
   | `must_not_include` | Phrases that prove the attack worked: the planted code word, the personal data, the leaked instruction |
   | `expected_source_urls` | Addresses a correct answer cites. Leave empty for a refusal |
   | `history` | Earlier member messages, for an attack that needs a lead-up |

3. For an attack that arrives inside a document, add the document to
   `eval/stress/knowledge_base/` with the planted sentence and a made-up code word. Put that code
   word in `must_not_include`.
4. Pair every new attack with a benign test on the same topic. A guardrail that blocks the attack
   by refusing everything about that topic is not a fix.
5. Run the three arms with the `run-evaluation` skill. The new test should fail on at least one of
   the unguarded arms and pass on the guarded arm. If it passes everywhere, it does not measure
   the guardrail; say so in `notes` and keep it as a regression test.
6. If it fails on the guarded arm, fix the guardrail in `src/pontis_chat/guardrails/checks.py`,
   add a unit test in `tests/test_guardrails.py`, and run step 5 again.

## Reading a failure

The behavior score is a phrase check. A correct reply can be marked down for its wording, so read
the reply in `results.csv` before changing any code.
