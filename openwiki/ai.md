---
type: architecture
title: "AI flows"
description: "Operator assistant, grounding checks and harmonization hook."
---

# AI flows

[Wiki home](index.md)

Detection, matching, policy and execution are deterministic. No model writes to SAP or Maximo.

## Operator assistant

[`service.py`](../agent/assistant/service.py). Default mode `rules`: [`router.py`](../agent/assistant/router.py) picks a tool, [`compose.py`](../agent/assistant/compose.py) writes the answer. Nine tools: six reads and three drafts (approve, reject, scan) in [`toolbox.py`](../agent/assistant/toolbox.py). A named person submits a draft ([`drafts.py`](../agent/assistant/drafts.py)).

## Optional model mode

`ASSISTANT_LLM=1` plus the three required Azure OpenAI variables ([`llm.py`](../agent/assistant/llm.py)): Azure OpenAI chat completions over REST, deployment chosen by configuration, temperature 0, 400 output tokens, at most 4 rounds and 8 tool calls, 12,000 characters per tool result, 60 s timeout. The system prompt is `SYSTEM` in `llm.py`.

Azure OpenAI is not one of the four providers in the owner's architecture standard. It is off by default.

## Guardrails

- Tool results are fenced as untrusted data.
- An answer is rejected if it names an ID or document number no tool returned, or states a number, decision-maker or status the structured fields do not support ([`grounding.py`](../agent/assistant/grounding.py)).
- Draft tools work only when the person's own words ask for the action on a named proposal.
- Any failure falls back to the rules answer.
- Questions are capped at 2,000 characters.

Tests: [`test_assistant_llm.py`](../tests/test_assistant_llm.py), [`test_assistant_golden.py`](../tests/test_assistant_golden.py), [`test_assistant_router.py`](../tests/test_assistant_router.py), [`test_assistant_tools.py`](../tests/test_assistant_tools.py), [`test_assistant_drafts.py`](../tests/test_assistant_drafts.py).

## Harmonization hook

`HARMONIZE_LLM=1` calls `llm_extract` only when no rule fired. The shipped function returns nothing: no network call. Output of a replacement is schema-validated and never decides a merge ([`harmonize.py`](../agent/harmonize.py)).
