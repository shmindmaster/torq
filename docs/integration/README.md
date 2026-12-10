# Integration deep-dive

One page per SAP and Maximo operation the agent actually calls. Samples use the example company Ostrander Specialty Chemicals (Pasadena Works 1710, Geismar Works 1720) and the lab document numbers from the 2 Dec 2026 run. Credentials are masked. The path for the bundled servers is `agent/clients.py`. The real SAP path is `agent/sap_real.py` through the wrappers in `abap/*.abap`, installed by `agent/sap_wrappers.py`. Bruno requests live in `api/*.bru`.

| Operation | Page |
|---|---|
| Read unrestricted stock | [sap-stock-read.md](sap-stock-read.md) |
| Post material document 311 | [sap-material-document-311.md](sap-material-document-311.md) |
| Post material document 309 (merge) | [sap-material-document-309.md](sap-material-document-309.md) |
| Cancel a material document (312, 310, 102) | [sap-cancel-material-document.md](sap-cancel-material-document.md) |
| Create stock transport order, type UB | [sap-sto-create.md](sap-sto-create.md) |
| Create outbound delivery from the STO | [sap-outbound-delivery.md](sap-outbound-delivery.md) |
| Post goods issue 641 | [sap-goods-issue-641.md](sap-goods-issue-641.md) |
| Reverse a delivery goods issue (642) | [sap-reverse-goods-issue.md](sap-reverse-goods-issue.md) |
| Post goods receipt 101 | [sap-goods-receipt-101.md](sap-goods-receipt-101.md) |
| One-step STO movement 647 | [sap-one-step-647.md](sap-one-step-647.md) |
| Create a purchase requisition | [sap-purchase-requisition.md](sap-purchase-requisition.md) |
| Read documents back (MKPF, EKKO, LIKP, health) | [sap-document-reads.md](sap-document-reads.md) |
| Maximo reads (inventory, item, INVUSE lookup) | [maximo-reads.md](maximo-reads.md) |
| Create INVUSE TRANSFER | [maximo-invuse-create.md](maximo-invuse-create.md) |
| Change INVUSE status | [maximo-invuse-status.md](maximo-invuse-status.md) |
| Adjust a current balance (merge) | [maximo-balance-adjust.md](maximo-balance-adjust.md) |
| Change item status (PENDOBS) | [maximo-item-status.md](maximo-item-status.md) |

Real mode (`SAP_MODE=real`) does not call the OData `API_*` services. They are not registered on the lab appliance, so every SAP call goes to `POST /sap/bc/soap/rfc`. That endpoint is stateless: a BAPI and `BAPI_TRANSACTION_COMMIT` in two HTTP calls commit nothing. Each write below names the same-LUW wrapper that calls both inside one function module.
