# Building Torq for Kiroween 2026: what Kiro's spec mode got right (and wrong)

<!-- Published 2026-12-04: https://dev.to/shmindmaster/building-torq-for-kiroween-2026-what-kiros-spec-mode-got-right-and-wrong-20g
     Title and tags (#agents, #architecture, #hackathon) live in the dev.to fields; below is the exact published body. -->

*Written as part of the [Kiroween 2026](https://kiroween.devpost.com/) hackathon.*

Torq is one agent loop stitched across two systems that were never meant to talk: SAP S/4HANA (OData plus stateless SOAP RFC) and IBM Maximo (REST). It scans both for MRO parts, proposes the cheapest fix, waits for a named human, executes in both systems, reconciles, and unwinds itself in reverse order if either leg fails half-way. Most of it was vibe-coded across Dec 1-2, at the speed vibe coding deserves.

But one part could not be vibe-coded: the reconciliation drift view - the page that tells an operator whether SAP and Maximo still agree after Torq moves stock. A wrong number there doesn't crash. It just sits there, quietly, until an auditor notices. So for Kiroween's Frankenstein category I specced exactly that feature in Kiro, end to end. This post is the honest ledger of what spec mode did with it: what it caught, what it broke open, what it got wrong first, and what actually landed in the repo.

## The build: two paragraphs of intent in, 34 acceptance criteria out

What I gave Kiro was two paragraphs of intent: compare SAP and Maximo balances per material and plant, flag mismatches past the policy tolerance, link every row to the audit entries that touched it. Intent is not a spec, and Kiro knows it. It generated 3 requirements with 34 EARS acceptance criteria - including the edges I hadn't mentioned at all: what happens when SAP has no stock row for a mapped material (absent quantity, no flag), that a failed read returns an error and *no partial rows*, and that a repeated request against unchanged systems must return identical output.

Kiro's own format check broke the first requirements draft open - it wanted a glossary and numbered `### Requirement N` headings - and restructured before design generation. Same with the design draft. Mildly annoying the first time, worth it by the second: every later step referenced numbered criteria instead of vibes.

## The design decided things, which is the point

`design.md` settled decisions the requirements had left open, and wrote down why:

- `GET /api/drift` as a one-word-noun route beside the existing read views (`/api/harmonize`, `/api/value`), not a new module.
- A pure builder (`agent/drift.py`) with no I/O, fed by one `Snapshot` per request - which is how "same instant across all rows" became true *structurally*, not by test.
- Evidence links capped at 20, newest first, with an `omitted` count. That number isn't in the requirements; Kiro chose it, matched it to the console's existing per-proposal trace granularity, and documented the reasoning as a named constant (`EVIDENCE_LIMIT = 20`).
- A typed web client that proves read-only by not containing a mutation hook anywhere - the page can't post because nothing in its component tree can.

It then wrote 8 correctness properties, each mapped to the requirement numbers it validates. The genuinely good part is the "Property Reflection" section: Kiro considered two more properties, merged one into Property 1, and dropped another because `Snapshot` already guarantees it upstream. A design that knows which claims are *its own* is worth more than one that makes ten.

**What it got wrong first:** the first design proposed the Hypothesis property-testing library. My steering file (`.kiro/steering/tech.md`: stdlib plus `requests`, offline stdlib `unittest`, no new dependencies) forbade it. Kiro caught the conflict itself and rewrote the properties with a seeded `random.Random` - fixed seed, 200 cases per property, quantities in multiples of 0.25 so binary floating point can't distort the tolerance-boundary cases. That was the session's most useful failure: not when it was right, but when my rules and a clever idea collided, and the rule won with the reasoning on the record.

## The tasks shipped, and the gate held

`tasks.md` - also Kiro-generated from the design - is 8 task groups with a dependency wave and checkpoints, ending in the repo's full suite (973 offline stdlib-`unittest` tests, minutes to run). Implemented task by task with Kiro CLI, plus one agent hook (`.kiro/hooks/run-e2e-on-agent-save.json`) that re-ran the end-to-end suite on every save under `agent/`, so no regression could hide until the end.

What landed, in today's commits: `agent/drift.py`, the console route with documented API entry, the typed client, the drift page, and `tests/test_drift.py` - 26 tests, including the planted-drift scenario (a valve ball stock at CENTRAL flagged with difference -2, clearing after reconcile runs), a byte-identical before/after check proving the view writes nothing, and the 8 properties x 200 seeded cases sweeping the input space example tests can't reach.

## What spec mode actually bought

**Not speed.** Vibe coding is faster, and it built the other 90% of Torq at full speed. Spec mode bought *falsifiability*. Every claim in the drift view now has a form that can be broken open: 34 numbered acceptance criteria, 8 named properties pinned to requirement numbers in the test files' own tag comments, an evidence cap with written-down rationale, and a contradiction kept in the document - the reflection that admits two properties were dropped. When the demo agrees with SAP, the audit page cites the evidence, and someone asks "why 20?" - there's an answer. That is the whole claim, and it's checkable.

The honest discrepancies: the frictions above cost cycles, the drift view is *one* feature of a bigger project built mostly with other AI assistants, and the "90% vibe-coded" line flatters both modes - the fast part shipped, the specced part is the part I can defend line by line. That's not a ranking, it's two tools doing two different jobs.

**How to check any of it:** `.kiro/steering/`, `.kiro/specs/reconciliation-drift-view/` (requirements, design, tasks), `tests/test_drift.py`, `.kiro/hooks/`.

---

Repo (Apache-2.0): [https://github.com/shmindmaster/torq](https://github.com/shmindmaster/torq) - live demo resets every 30 minutes: [https://d2ht99iv8tt4vo.cloudfront.net](https://d2ht99iv8tt4vo.cloudfront.net) - 2:30 video: [https://www.youtube.com/watch?v=x_E-9n8haB8](https://www.youtube.com/watch?v=x_E-9n8haB8)

SAP, S/4HANA, IBM and Maximo are trademarks of their respective owners, used nominatively; not affiliated with or endorsed by SAP or IBM.