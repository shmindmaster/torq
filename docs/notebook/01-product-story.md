# The Torq story

*The people, plants and parts below are made up.*

## Two seals in two days

Dana Whitfield plans maintenance at Geismar Works. On Wednesday morning Dana opens the week's work orders and stops at one of them. The reactor feed pump, tagged P-207A, needs two mechanical seals. The job is due in two days. The Geismar storeroom has none.

Across the state line, Pasadena Works has nine of the same seal on a shelf. One is reserved. Eight are not.

Nobody has hidden this. Maximo, the maintenance system, knows about the work order and the reservation. SAP, the business system, knows about the stock and what it is worth. Each system tells the truth about its own half. No screen puts the halves together, so Dana usually finds out by standing at the storeroom window.

The old way to fix it takes about ten steps. Ask around. Search both systems. Find the spare. Email the other plant's manager. Wait. Have one clerk create an order, a delivery and a goods issue in SAP. Have another clerk key the same move into Maximo. Receive the box and key it again. Then sort out whatever does not match.

Every step is small. Together they take longer than the pump can wait. So plants do the simple thing and buy another seal.

## The same morning with Torq

Torq has already read both systems. It did the sum the storeroom window does for you too late: what is on the shelf, minus what is already promised. It saw that Geismar is short, that a job needs the part in two days, and that Pasadena can give up stock without going below its own minimum.

So a proposal is waiting: move four seals from Pasadena to Geismar. Four covers the job and brings the storeroom back to its target. The proposal shows the count at both plants, the work order, the cost, the documents it will create and the rule that sends it to a person.

That person is Marcus Bell, the maintenance manager. The seal is a critical part, so policy says a human must decide, whatever the price. Marcus reads one page and approves.

Luis Ortega in the Pasadena storeroom sees the line on the pick list and confirms the shipment. Torq checks the stock again, because an hour is long enough for things to change. Then it creates the transport order, the delivery, the goods issue and the goods receipt in SAP. It records the matching transfer in Maximo. It reads both systems once more and compares. Both moved by four.

Dana's work order turns green.

## The part nobody sees in a demo

Now suppose Maximo refuses the last step. SAP has already posted. Without care, the stock has moved in one system and not in the other, and the next person to trust either number will be wrong.

Torq treats this as normal. It walks backwards through what it did. It cancels the receipt first, then reverses the goods issue, then removes the order. The record shows each reversal beside the step it undid. If a reversal cannot be completed, Torq says so plainly and flags it for a person rather than reporting success.

This is the heart of the product. Finding a spare part is useful. Moving it in two systems that share no common "undo" button, and being able to prove what happened, is what makes the finding worth acting on.

## Who it is for

Torq is for manufacturers that run SAP for business and Maximo for maintenance, with more than one plant or storeroom. Each person gets the view that fits their job:

- **The planner** sees this week's work orders marked green, amber or red by whether the parts will be there.
- **The approver** gets a short queue, on a phone if that is what is in hand.
- **The storeroom lead** gets a pick list and the shipping papers.
- **The master data steward** gets a workbench for parts that exist twice under different numbers.
- **The controller** sees what each move did to stock value, linked to the documents behind it.

## What changes for them

**The question moves earlier.** A shortage appears while there is still time to act.

**Moving comes before buying.** Torq looks across every storeroom before it suggests a purchase. It suggests buying only when no plant can spare the part.

**The shelf stops lying.** A belt with eight in stock looks healthy. If seven are reserved, one is left, and that is below the safety level. Torq counts the one.

**Idle stock gets a job.** An impeller that has sat still for more than two years can be sent to the plant that needs one.

**The two systems stay in step.** When SAP and Maximo already disagree about a part, Torq refuses to move it. It first proposes the single adjustment that brings them back together, and the controller decides.

**People keep the decisions.** Torq reads, does the arithmetic, drafts and keys. A named person says yes or no and gives a reason. The record keeps both.

## The one-line version

Your plants probably already own the part. Torq finds it, asks, moves it in both systems, and puts everything back if something goes wrong.
