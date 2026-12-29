# Torq features and workflows

Torq runs one loop: **scan, detect, propose, approve, execute, reconcile, record**. Everything on screen is a view of that loop. The numbers below come from the made-up data set that ships with the product: 44 parts, two plants, three storerooms.

The product groups its screens under three headings. **Operate** holds Overview, Proposals, Live execution, Harmonize, Drift and Value. **Automate** holds Workflows, Performance, Breakdown, Runs and Alerts. **Systems** holds Connections, Onboarding and the underlying records, such as work orders and inventory.

## 1. Find the shortages that matter

**The person** opens Overview or presses Rescan on Proposals.

**The software** reads stock, reservations, active work orders and shipments from Maximo, and stock from SAP. For every part in every storeroom it works out what is truly available: on hand, minus reserved. It compares that with the safety level, the reorder point, and any work order due sooner than a supplier could deliver.

**What comes out** is a list of proposals, highest risk first. On the starting data, one scan produces 29: 16 transfers, 5 purchase requisitions, 2 duplicate merges, 1 stock mismatch, 4 idle-stock reviews and 1 note that a shipment already on the way covers the need.

Two examples show why the sum matters:

- **The reservation trap.** A conveyor belt shows eight on hand, above its minimum of four. Two work orders have reserved seven. One is available, and the safety level is two. A balance-only report would call this healthy.
- **The false alarm.** A hydraulic filter looks short, but six are already shipped to that storeroom. Torq reports it as covered and proposes nothing.

An **Exceptions inbox** groups what Torq could not simply move, by reason: lead time too long, no spare stock anywhere, duplicate part on hold, systems disagree, and so on.

## 2. Choose the cheapest sensible fix

**The software** looks for a source in a fixed order: same plant first, then idle stock, then lowest transfer cost, then the largest surplus. A source storeroom always keeps enough for its own needs. If stock cannot cover the whole gap, Torq proposes a move for part of it and a purchase for the rest.

| Situation | What Torq proposes |
|---|---|
| Spare stock in the same plant | A storage-location transfer (SAP movement 311) |
| Spare stock at another plant | A stock transport order, delivery, goods issue and goods receipt |
| Idle stock elsewhere | A redeployment of that stock |
| No spare stock anywhere | A purchase requisition |
| The same part under several numbers | A merge onto one number (movement 309) |
| SAP and Maximo counts differ | One adjustment that brings SAP to the Maximo count |

Each proposal page shows the reasons in plain sentences, the evidence from both systems, the work order at risk, the value, and the exact documents that approval would create.

## 3. Decide

**The person** approves, or rejects with a reason. Approvals also work from a phone page.

**The software** applies the policy. In the shipped policy, anything above $5,000 and every critical part needs a person. So does every purchase, every merge and every stock adjustment. Only low-cost, low-criticality moves inside one plant, up to $500, may be approved automatically.

Torq routes each kind of proposal to the right role. Critical or high-value moves go to the maintenance manager. Merges go to the master data steward, purchases to the buyer, and stock adjustments to the plant controller.

The **Policy** page includes a what-if. Change a threshold and see which open proposals would take a different route, before anything is saved. Saving needs a name and a reason.

## 4. Execute in both systems

**The person** runs the approved proposal. A dry run is the default, so a real posting is a deliberate choice.

**The software** follows a runbook. For a move between plants it:

1. Re-reads live stock in both systems and stops if it has changed.
2. Creates the stock transport order in SAP.
3. Creates the outbound delivery.
4. Posts the goods issue.
5. Posts the goods receipt at the other plant.
6. Creates and completes the matching transfer in Maximo.
7. Reads both systems again and compares every balance.

**Live execution** shows each step as it happens, with document numbers and the before and after quantities. A chain strip lights up ten stages, from spotting surplus to matching systems.

**What comes out** is more than a posting. Torq writes a printable delivery note, a shipping label with a barcode, a handover note, a view of the effect on stock value, and drafted emails to the people involved. Emails are drafts. Torq never sends them.

## 5. Undo cleanly

**The software** remembers how to reverse each completed step. If a later step fails, it runs those reversals in the opposite order and records each one beside the original.

A **failure injection** switch on Live execution makes the next Maximo step fail on purpose, on the bundled service only. It lets a viewer watch SAP post, Maximo refuse, and Torq put SAP back.

If a reversal itself fails, the run is marked for manual cleanup. Torq never reports a half-finished job as done.

## 6. Clean up duplicate parts

**Harmonize** finds the same physical part under different numbers. The sample data has one common sealed bearing under five numbers, from different makers and with different spellings.

**The software** scores each pair on evidence. An exact maker and part number scores highest. Then comes the same number after cleaning up punctuation and suffixes, then a match in the interchange table, then matching size and type. Text that merely looks similar is noted but never allowed to trigger a merge.

**The person**, usually the data steward, compares members side by side, picks the number that survives and sends the merge for approval. Records backed only by size and type are listed for review and left alone.

**What comes out** is stock moved onto one number in both systems, with the retired numbers kept for history.

A **create gate** stops the problem at the door. Type "BEARING 25X52X15 2RS" as a new part and Torq blocks it, names the existing bearing and shows what is in stock.

## 7. Keep the two systems honest

**Drift** compares every mapped stock record in SAP and Maximo, side by side, with the difference and the history behind each row. Mismatches sort to the top. A part that SAP does not hold is shown as absent, not as an error.

Torq will not move a part while its two counts disagree. It proposes one adjustment instead, and the controller decides.

## 8. A home screen for each role

- **Planner workspace.** Work orders due this week, marked green, amber or red. Green means the parts are there. Amber means cover will arrive in time. Red means nothing covers the job in time.
- **Approver workspace.** The queue, the asset at risk and the rule that needs a human.
- **Storeroom workspace.** A pick list, one button to confirm a shipment, and expected receipts.
- **Steward workbench.** Duplicate clusters and new part requests.
- **Controller view.** The effect of each move on stock value, linked to the SAP documents.

## 9. Ask the assistant

**The person** asks in plain words: "Why is SEAL-3300 waiting on Marcus?" or "Are there open reservations on this belt?"

**The assistant** answers from the live record, with links to the proposal or audit entry behind each statement. It can draft an approval, a rejection or a scan request. It cannot submit one. A named person does that.

It works with no AI model at all, using rules. An optional language model can choose which lookups to run and phrase the reply. The deep dive explains how that reply is checked.

## 10. Test a process before trusting it

**Workflows** draws each process as a flow of steps, gates and reversals. The validator flags any write that can be reached without an approval or a policy gate, and any action with no reversal wired to it.

**The simulator** walks real proposals through the flow and shows the route each would take. Replay compares today's rules with edited ones. Neither writes anything.

## 11. See what it was worth

**Value** separates what Torq recommended from what actually happened. A move counts only when it was executed and both systems matched afterwards. Dry runs, rejections and reversed runs count for nothing. The four categories are purchases avoided, working capital released, duplicate value consolidated and critical stockouts prevented.

**Performance** shows cycle times and response times. **Breakdown** pivots proposals by plant, type or criticality. **Alerts** flags approvals that have waited too long, error rates, mismatches and reversals, and drafts a note to the right role.

## 12. Set up a new site

**Onboarding** is a guided wizard: connect SAP, connect Maximo, map plants to sites, match part numbers, review the policy, then run a read-only first scan. The scan reports what it found and what the recommendations would be worth, before anything is switched on.

## 13. Work from another AI tool

Torq includes an MCP server, a standard connector for AI assistants. An assistant can list and read proposals, look up parts, read the audit trail, check connections and ask for a scan. It cannot approve or post.

## Coming next

- Confirming the Maximo side against a customer-run Maximo.
- Batches, serial numbers and special stock types.
