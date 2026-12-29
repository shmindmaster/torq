# How to use these sources

Torq finds a spare part that is short at one plant and sitting idle at another, then moves it in both SAP and IBM Maximo after a named person approves. If one system fails halfway, Torq undoes the work in the other.

Torq is a working product built by Sarosh Hussain. All examples use made-up data: a fictional company, Ostrander Specialty Chemicals, with two fictional plants, Pasadena Works and Geismar Works.

## Audiences

- **Maintenance and storeroom leaders.** They care about jobs that start on time and parts that turn up.
- **SAP and Maximo teams.** They care about correct postings, retries and clean reversals.
- **Engineers and hiring managers.** They care about how an agent can act safely across two systems that share no transaction.
- **General audience.** The story of one seal.

## Tone

Calm and practical, like a good maintenance planner. Explain a system term once, then use the plain word.

## Lead with

1. The seal: two needed in two days, none in the storeroom, nine at the other plant.
2. One approval, two systems, one matching result.
3. The undo: when Maximo fails after SAP has posted, Torq reverses SAP in the right order.
4. The reservation trap: eight on the shelf, seven already promised, so really one.

## Leave out

- Setup steps, hosting and project history.
- Claims about real customers or real savings. There are none to report.
- Any suggestion that SAP or IBM endorses Torq.
- Any claim that Torq has run against a real customer's Maximo. It has been proven against the bundled Maximo service.

## Names and how to say them

| Name | Say it | Meaning |
|---|---|---|
| Torq | "tork" | The product |
| MRO | "M-R-O" | Maintenance, repair and operations: the spare parts world |
| SAP S/4HANA | "S-A-P, S-four HANA" | Holds stock, purchasing and money |
| Maximo | "MAX-ih-moh" | Holds storerooms, reservations and work orders |
| STO | "S-T-O" | Stock transport order: moving stock between plants |

## Eight prompts to paste

1. **Short video, general audience.** "Tell the story of one pump seal: missing at Geismar, spare at Pasadena, moved after one approval. End on both systems agreeing."
2. **Explainer video, whiteboard style, maintenance leaders.** "Explain why on-hand stock is not available stock, using the belt with eight on the shelf and seven reserved. No app screens or charts."
3. **Immersive audio, SAP and Maximo teams.** "Discuss how Torq keeps two systems in step when they share no transaction. Spend most of the time on the undo."
4. **Brief audio, busy executives.** "In two minutes, explain move before you buy and why a person still approves."
5. **Slide deck, hiring managers.** "Present Torq as an engineering case study: the problem, the approval gate, idempotency, compensation, and where AI is and is not used."
6. **Infographic, storeroom teams.** "Show the path of one approved transfer from shortage to matching balances. Use words, not invented figures."
7. **Comic, general audience.** "Four people, one seal: planner Dana, manager Marcus, storeroom lead Luis and controller Elaine. Show each doing their part."
8. **Quiz, new SAP and Maximo analysts.** "Test the difference between on hand, reserved and available, and which kind of fix Torq proposes for each situation."

## The rule that matters most

Do not invent numbers, screens, quotes, customers, results or promises. If a figure is not in these sources, leave it out. Describe dollar amounts in the examples as made-up data. Items under "Coming next" are plans, not features.
