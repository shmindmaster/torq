# Torq questions and answers

## The product

**What does Torq do?**
It finds spare parts that are short in one place and spare in another, asks a person to approve the move, and carries it out in SAP and Maximo.

**Why are two systems involved at all?**
Most large plants use Maximo to run maintenance and SAP to run stock and money. A part lives in both.

**What is the simplest example?**
A pump needs two seals in two days. The local storeroom has none. Another plant has nine. Torq proposes sending four: two for the job, two to refill the shelf.

**Why not just look at the stock report?**
Stock reports often show what is on the shelf. Some of it is already promised to other jobs. Torq subtracts those promises first.

**What if nobody has a spare?**
Then it proposes a purchase requisition, and warns you if the supplier cannot deliver before the job is due.

**Does it ever decide that nothing is needed?**
Yes. If a shipment already on its way covers the gap, it says so and proposes nothing.

**What happens to parts nobody uses?**
Torq flags stock that has not moved for 18 months or more. If another plant needs it, that stock goes first. If nobody does, it is listed for review.

**How does it deal with the same part under two names?**
It groups them with evidence, suggests which number to keep, and asks the data steward to approve the merge.

**Can it stop new duplicates?**
Yes. Describe a new part and it tells you whether you already own it, and under which number.

**Can I approve from my phone?**
Yes. There is a phone page for approvals.

**Does it email people?**
It writes the emails as drafts. A person sends them.

**Who gets asked to approve?**
It depends on the action. Critical parts go to the maintenance manager, purchases to the buyer, merges to the data steward and stock corrections to the controller.

## The technology

**Is Torq an AI product?**
It is an agent whose decisions are made by rules. A language model is optional, and only helps the assistant understand questions and word its answers.

**Why keep AI out of the stock decisions?**
Because the sum has one right answer. People need to check it by hand and get the same result tomorrow.

**What if the model makes something up?**
Its answer is compared with the real records. If it states a number, name or document that the records do not contain, the answer is dropped and the rule-based one is shown.

**What if SAP works and Maximo fails?**
Torq reverses the SAP steps, newest first, and records every reversal.

**And if the reversal fails too?**
The run is marked for manual cleanup, with the details. It is never shown as a success.

**Could a retry move the stock twice?**
Every request has its own key, written into both systems. Torq looks for that key before it posts, and refuses to repeat a finished job.

**What if stock changes between approval and posting?**
It reads the stock again just before posting. If there is no longer enough, nothing is posted.

**What if SAP and Maximo already disagree?**
Torq will not move that part. It proposes a single correction first.

**Why is there SAP code in the project?**
Some SAP functions need a separate commit, and over a stateless connection the commit can miss the posting. Small wrapper functions keep the two together.

**Can I try it without SAP or Maximo?**
Yes. It comes with its own versions of both services and a full set of made-up data.

**Has it run against a real customer's Maximo?**
No. The Maximo side is proven against the bundled service. The connection code is the same.

**Can other AI assistants use Torq?**
Yes, through a standard connector called MCP. They can read and request a scan. They cannot approve or post.

**How do I know a changed process is still safe?**
The workflow checker reports any write that can be reached without an approval or policy gate, and any action with no way back.

## The business

**Who would buy this?**
Manufacturers with several plants that run both SAP and Maximo.

**Who are the customers today?**
There are none to name. Torq is a working product shown with made-up data.

**What does it cost?**
There is no published price. The code is open source under Apache 2.0.

**How is it different from other spare parts software?**
Many products recommend what to stock or move. Torq concentrates on carrying out one approved move in two systems and proving they match.

**How does it measure savings?**
It counts a move only after it was carried out and both systems agreed. Recommendations are shown separately and never mixed in.

**Is it connected to SAP or IBM as companies?**
No. The names belong to their owners and only describe what Torq works with.

**What is the strongest reason to care?**
Finding a saving is easy to promise. Making the change safely, with a record and a way back, is what lets people say yes.

**Who built it?**
Sarosh Hussain.
