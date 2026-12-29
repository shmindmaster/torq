# Torq technical deep dive

## The shape of the system

Torq has three layers.

**The agent core** is Python 3.13 using the standard library plus one HTTP package. It reads both systems, finds problems, writes proposals, applies policy, executes and reconciles.

**The console** is a small Python web server with a JSON interface. Everything a screen can do goes through it. The command line and the MCP server call the same core.

**The product interface** is a Next.js 16 and React 19 application. It shows only what the console returned. It holds no business rules of its own.

Torq also ships with its own SAP and Maximo services. They are not thin stubs. They check session tokens, refuse negative stock, keep sessions separate and return errors in each system's own style. The full product runs on one laptop with no accounts or keys.

## Two systems that do not fit together

SAP and Maximo differ in almost every way that matters here.

| | SAP S/4HANA | IBM Maximo |
|---|---|---|
| Interface | OData with a security token, plus older SOAP function calls | JSON over REST |
| Main job | Stock, purchasing, value | Storerooms, reservations, work orders |
| Part identity | Material number | Item number |
| Shared transaction | None | None |

The last row drives most of the design. No single commit covers both systems, so Torq has to make a pair of separate writes behave as one.

## The data model

- **Snapshot.** Everything read from both systems at one moment: stock, reservations, demand from work orders, and shipments under way. Detection is a pure function of a snapshot, which makes it repeatable and easy to test.
- **Proposal.** One suggested action with its reasons, evidence, value, risk score, planned documents, approval rule, decisions and execution history.
- **Request key.** A fingerprint of the action, part, places, quantity and date. It gives the proposal its identity.
- **Ledger.** Which keys have started, finished or been reversed.
- **Audit log.** An append-only list of scans, decisions, steps and system calls, with credentials masked.
- **Runbook.** The ordered steps, reversals and approval rule for each kind of action, stored as configuration.

## Making two writes behave like one

Torq uses a saga. Each step commits on its own and registers its own reversal. If a later step fails, the reversals run last to first.

For a move between plants, that means cancelling the goods receipt, reversing the goods issue, then marking the order for deletion. The order is not a matter of taste. SAP will not reverse an issue while its receipt still stands.

**The alternative** was to write to both systems and repair differences later with a nightly job. That is simpler, but it leaves a window in which two systems disagree and people act on the wrong one.

Four habits support the saga:

- **Check just before writing.** Stock is read again after approval. If it changed, nothing is posted.
- **Never post twice.** The request key and attempt number travel into the SAP reference field and the Maximo description. Before posting, Torq looks for a document that already carries them.
- **Compare afterwards.** Four balances, two in each system, must move by exactly the approved quantity.
- **Tell the truth about failure.** A reversal that does not complete marks the run for manual cleanup.

## The SAP commit puzzle

Many SAP functions need a second call that commits the first. Over stateless SOAP, each call can land in a different session, so the commit has nothing to commit. The posting appears to work and then vanishes.

Torq solves this with small ABAP wrapper functions, written in SAP's own language. Each runs the posting and the commit together, in one unit of work. **The alternative** was to hold a stateful session open across calls, which is fragile through gateways and load balancers.

## Where AI is used, and where it is not

Torq is an agent, but its core decisions are ordinary code. That is a deliberate choice.

| Work | How it is done |
|---|---|
| Finding shortages, idle stock and mismatches | Arithmetic and rules |
| Matching duplicate parts | Rules, an interchange table and bearing size tables |
| Deciding who must approve | A policy file |
| Posting, reversing and comparing | Code following a runbook |
| Understanding a typed question | Rules by default, a language model if switched on |
| Phrasing the assistant's answer | Templates by default, a language model if switched on |

**Why not let a model decide?** Stock arithmetic has a right answer, and the same input must give the same output every time. A planner has to be able to check the sum by hand. A model adds nothing there except doubt.

Language is different. People ask the same question fifty ways, and a model handles that well. So the optional model sits at the edge, choosing among nine tools and wording the reply.

### How the assistant's answers are checked

1. The model must call at least one tool. It cannot answer from memory.
2. Tool results reach it inside marked fences, labelled as untrusted data. Part descriptions and comments are written by people and may contain anything.
3. Its reply is compared with the structured results. A number, amount, name, status or document number that the tools did not return causes the whole reply to be thrown away.
4. On any failure, the user gets the rule-based answer instead.

The model has no tool that writes. Three tools prepare drafts, and only when the person's own words asked for an action.

**The alternative** was to trust a well-written prompt. Prompts reduce mistakes. They do not catch the ones that get through. A check after the fact does.

## Matching parts without guessing

The harmonizer cleans maker names and part numbers, reads size and sealing from messy descriptions, and scores each pair. Bearings get special care because their sizes are standard: "25X52X15" and "6205" describe the same bearing, and the code knows both directions.

Only strong evidence can merge. Size and type alone can block a new duplicate or raise a review, but cannot merge. Similar wording can do neither. A wrong merge mixes two different parts on one shelf, which is far worse than a missed one.

## Workflows that can be proven safe

Each process is also stored as a graph. A validator walks it and reports an error when a write can be reached without passing an approval or policy gate, when an action has no reversal, or when a loop has no exit. The simulator calls the same policy function the live agent uses, so the simulated route and the real one cannot drift apart.

## Testing

Tests run offline using the standard test library. They include end-to-end runs that start their own SAP and Maximo services on free ports. The drift view adds property tests: general statements, such as "an unchanged system gives an identical answer", checked against hundreds of generated cases.

A **Batch Test** runs eleven named situations from start to finish, including a rejection, a forced failure with reversal, and a repeat of a finished job that must post nothing.

## Choices worth talking about

| Choice | Alternative | Reason |
|---|---|---|
| One code path for bundled and real systems | Separate demo code | What you see tested is what would run |
| Almost no dependencies in the core | An agent framework | Every step can be read and explained |
| Dry run as the default | Live by default | A real posting should be a decision |
| Policy and mapping in files | Rules in code | A business owner can review them |
| SAP first, then Maximo | The reverse | SAP carries the financial posting and the strictest checks |
| Refuse to move mismatched parts | Move and fix later | Moving on a wrong count makes two wrong counts |
| Read-only access for outside AI tools | Full control | Approval must stay with a named person |

## How far it has been proven

The same code can talk to a real SAP S/4HANA over SOAP and to a real Maximo over REST, chosen by environment settings. The Maximo side has been verified against the bundled service only. Real systems are never contacted by default, and a real posting needs both a startup switch and a named approval.
