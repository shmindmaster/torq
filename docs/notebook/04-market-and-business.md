# Torq market and business

## The buyer

Torq fits manufacturers that run SAP for the business and IBM Maximo for maintenance, with several plants or storerooms. Specialty chemicals, energy, metals and food processing fit the pattern. They keep many spare parts, depend on a few critical machines, and often grew by buying other companies, each with its own part numbers.

| Person | What they want |
|---|---|
| Maintenance manager | Fewer jobs delayed by missing parts |
| Supply chain or MRO leader | Less duplicate and idle stock |
| Plant controller | Stock values that match in both systems |
| SAP and Maximo owner | Correct, traceable, reversible postings |

The economic buyer is most likely the MRO or supply chain leader. The SAP and Maximo owners can stop a purchase, so their questions deserve equal airtime.

## The problem in published numbers

These figures come from vendor-sponsored surveys. Quote them with the source and the date.

- More than half of organizations have no global view of spare parts across their sites. On average, 18% of MRO inventory is still unused after five years. *(SPARETECH 2026 benchmark report, 362 manufacturing executives, surveyed March to April 2026.)*
- 45% have no standard global process for enriching parts data. *(Same report.)*
- Over 80% report $5 million to $50 million in excess, obsolete or rarely used MRO inventory. *(Sphera 2026 MRO Survey, 201 supply chain and maintenance leaders, August 2026.)*
- About half are not getting the value they expected from AI, or stopped using it because they did not trust it. *(Same survey.)*

The last figure is the most useful for Torq's story. Finding savings is not the hard part. Trusting a system enough to act on them is.

## Where Torq sits

Three kinds of product surround this problem.

**Inventory optimizers** recommend stock levels and transfers. IBM's Maximo Inventory Optimization and Verusen are examples.

**Parts data platforms** clean the parts catalogue and stop new duplicates. SPARETECH is an example, and it also covers inventory and surplus resale.

**Integration projects** connect SAP and Maximo with custom interfaces that copy records from one to the other.

Torq's focus is the step after the recommendation: carrying out one approved decision in both systems, proving they agree, and undoing it if they do not. It overlaps with the others on finding shortages and duplicates. Its distinct claim is safe execution.

A fair way to put it: *others tell you which part to move. Torq moves it, in both systems, with your name on the decision.*

### Where others are stronger

Be straightforward about this.

- Established vendors have large parts catalogues, customer references and years of data. Torq has none of these.
- Dedicated optimizers forecast demand. Torq works from current stock, reservations and work orders.
- Torq covers SAP S/4HANA and Maximo. Others connect to more systems.

## Pricing in the market

IBM publishes a starting price for Maximo Inventory Optimization Essentials: USD $3,094 per month, for up to $50 million of inventory. *(IBM product page, read December 2026. IBM calls the price indicative.)* Verusen describes value-based annual subscriptions, sized by plants and systems. *(Verusen FAQ, read December 2026.)*

**Torq has no published price.** Pricing by plant is a natural fit, because value grows with the number of places stock can move between. That is an idea to explore, not an offer.

## Business model today

Torq's code is open source under the Apache 2.0 licence. It was built for the Kiroween 2026 hackathon, in the Frankenstein category, which celebrates joining parts that were never meant to fit.

Open source suits the subject. Teams that run SAP want to read what will post to it. Being able to run the whole product on a laptop, with its own SAP and Maximo services, lets them do that before any conversation about access.

Three commercial paths are plausible, and none has been chosen:

1. A hosted or supported edition for companies with several plants.
2. Paid setup: mapping, policy and a first read-only scan.
3. A reference design for safe agents that act on two business systems at once.

## Sizing the value for one site

The product includes a worked projection for an imagined site with 18,000 part numbers and $9 million of stock. It applies general benchmarks: 12% duplicate numbers, 8% obsolete stock, and a yearly carrying cost of 25% of stock value.

| Projection | Result | How it is reached |
|---|---|---|
| Duplicate part numbers | 2,160 | 18,000 × 12% |
| Obsolete stock | $720,000 | $9,000,000 × 8% |
| Yearly cost of holding that obsolete stock | $180,000 | $720,000 × 25% |

This is arithmetic on assumptions, not a result. Always call it a projection. The useful part is the method: a real site can put in its own four numbers.

The sample data offers a smaller, exact example. Its 44 parts are worth $163,009. Moving stock instead of buying would avoid $21,185 of purchases. Both figures belong to the made-up data set.

## Three messages by audience

- **For operations:** "The part you are about to buy may already be on your shelf in another town."
- **For finance:** "Count a saving only when it was executed and both systems agree."
- **For technology teams:** "An agent earns the right to write by being able to undo."

## What is not known yet

There are no paying customers, published prices or measured customer results. How quickly a company with a heavily customized SAP could adopt Torq is an open question. Leave these as open questions in any media.
