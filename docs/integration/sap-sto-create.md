# Create a stock transport order (type UB)

## Purpose

Cross-plant replenishment starts here. Document type UB, supplying plant on the header and the item, receiving plant on the item, one schedule line. The purchase-order OData APIs are not used: they do not create stock transport orders (KBA 3719321). A test run (`TESTRUN = X`) is the dry-run proof. A real create must survive a read-back of EKKO.

Lab document: `4500002221`, SP005, supplying 1710/171B, receiving 1720/172A, quantity 4.

## Endpoint or BAPI

Real: `POST /sap/bc/soap/rfc` function `Z_ST_PO_CREATE` (`abap/z_st_po_create.abap`). Inside one LUW it calls `BAPI_PO_CREATE1`, then `BAPI_TRANSACTION_COMMIT` with `WAIT = X`, or `BAPI_TRANSACTION_ROLLBACK` when RETURN has type E/A/X, when `TESTRUN = X`, or when no PO number came back.

Mock, when `SAP_PO_WRAPPER_FM` is unset: `BAPI_PO_CREATE1`, then a separate `BAPI_TRANSACTION_COMMIT`, then `BAPI_PO_GETDETAIL`. If the PO is not persisted, the client raises and tells the operator to set `SAP_PO_WRAPPER_FM`. The mock's default session commits staged work; `--isolated-sessions` reproduces the real stateless behaviour.

Header reference: mock writes `REF_1` (12 characters) from the idempotency key. Real mode puts the key on the later material documents (`REF_DOC_NO`), not on `REF_1`.

## Request and response

Password `********`. Shape matches `api/05 SOAP-RFC BAPI_PO_CREATE1 (STO, type UB).bru`, sent to the wrapper on the real system.

```xml
<urn:Z_ST_PO_CREATE xmlns:urn="urn:sap-com:document:sap:rfc:functions">
  <POHEADER>
    <COMP_CODE>1710</COMP_CODE>
    <DOC_TYPE>UB</DOC_TYPE>
    <PURCH_ORG>1710</PURCH_ORG>
    <PUR_GROUP>001</PUR_GROUP>
    <DOC_DATE>2026-04-30</DOC_DATE>
    <SUPPL_PLNT>1710</SUPPL_PLNT>
  </POHEADER>
  <POHEADERX>
    <COMP_CODE>X</COMP_CODE>
    <DOC_TYPE>X</DOC_TYPE>
    <PURCH_ORG>X</PURCH_ORG>
    <PUR_GROUP>X</PUR_GROUP>
    <DOC_DATE>X</DOC_DATE>
    <SUPPL_PLNT>X</SUPPL_PLNT>
  </POHEADERX>
  <POITEM>
    <item>
      <PO_ITEM>00010</PO_ITEM>
      <MATERIAL>SP005</MATERIAL>
      <PLANT>1720</PLANT>
      <STGE_LOC>172A</STGE_LOC>
      <QUANTITY>4</QUANTITY>
      <SUPPL_PLNT>1710</SUPPL_PLNT>
      <SUPPL_STLOC>171B</SUPPL_STLOC>
    </item>
  </POITEM>
  <POITEMX>
    <item>
      <PO_ITEM>00010</PO_ITEM>
      <PO_ITEMX>X</PO_ITEMX>
      <MATERIAL>X</MATERIAL>
      <PLANT>X</PLANT>
      <STGE_LOC>X</STGE_LOC>
      <QUANTITY>X</QUANTITY>
      <SUPPL_PLNT>X</SUPPL_PLNT>
      <SUPPL_STLOC>X</SUPPL_STLOC>
    </item>
  </POITEMX>
  <POSCHEDULE>
    <item>
      <PO_ITEM>00010</PO_ITEM>
      <SCHED_LINE>0001</SCHED_LINE>
      <DELIVERY_DATE>2026-05-01</DELIVERY_DATE>
      <QUANTITY>4</QUANTITY>
    </item>
  </POSCHEDULE>
  <POSCHEDULEX>
    <item>
      <PO_ITEM>00010</PO_ITEM>
      <SCHED_LINE>0001</SCHED_LINE>
      <PO_ITEMX>X</PO_ITEMX>
      <SCHED_LINEX>X</SCHED_LINEX>
      <DELIVERY_DATE>X</DELIVERY_DATE>
      <QUANTITY>X</QUANTITY>
    </item>
  </POSCHEDULEX>
  <RETURN/>
</urn:Z_ST_PO_CREATE>
```

```xml
<EXPPURCHASEORDER>4500002221</EXPPURCHASEORDER>
<RETURN>
  <item>
    <TYPE>S</TYPE>
    <ID>06</ID>
    <NUMBER>017</NUMBER>
    <MESSAGE>Standard PO created under the number 4500002221</MESSAGE>
  </item>
</RETURN>
```

A test run returns no `EXPPURCHASEORDER`. The mock success text for that case is message class `BAPI` number `000`: "No instance of object type PurchaseOrder has been created."

## Messages

| Class / number | When | What the agent does |
|---|---|---|
| 06 121 | Document type is not UB | `SapError` from the mock. The agent only sends UB. |
| 06 092 | Company code, purchasing org, or group missing, or the X flag is off | `SapError`. Flags come from `config/mapping.json`. |
| 06 013 | No items, or the item number is unknown on a later change | `SapError`. |
| 06 083 | Supplying plant missing on the item, or `POITEMX-SUPPL_PLNT` is not X | `SapError`. Real mode also sends `SUPPL_PLNT` on the header. The lab message for a missing header plant was "PO header data still faulty: Please enter supplying plant". |
| 06 084 | Supplying plant equals receiving plant | `SapError`. Same-plant moves are 311, not UB. |
| 06 085 | Supplying plant does not exist | `SapError`. |
| 06 086 | A required `POITEMX` flag is not X | `SapError`. |
| 06 087 | Quantity not greater than zero | `SapError`. |
| 06 012 | Read-back: PO does not exist (not committed) | Real mode: `SapError` "PO not found in EKKO after create". Mock mode: the same idea, with the wrapper hint. |
| 06 999 | Injected failure on the mock | `SapError`. Used by tests. |
| ME / V2 459 and shipping-data messages | Incoterms or missing shipping tab (KBA 3110493, note 2848613) | RETURN type E. Wrapper rolls back. No delivery is attempted. |

## Reversal

The executor's compensation is a deletion indicator on item 00010 (`BAPI_PO_CHANGE`, `DELETE_IND = L`), not a new document number. On the stateless real endpoint that change itself needs a same-LUW commit, which `SapReal.po_delete` does not have: it raises and tells the operator to delete the PO in ME22N. The audit records that. Items that already have a goods issue cannot be deleted (mock message 06 136); the goods movement is reversed first.

Open deliveries are not deleted by the agent. Compensation says to delete the delivery in VL02N.

## Posting period and authorization

- `DOC_DATE` is the posting date (2026-04-30 in real mode), not the wall clock. The schedule-line delivery date follows `transfer_days` (1 day for cross-plant). SAP may recompute the schedule line from the planned delivery time; the delivery step reads `EKET-EINDT` and extends its due date so the work list is not empty.
- Creating the PO does not post FI and does not need an open MM period by itself. The later 641 and 101 do.
- Authority: `M_BEST_BSA` activity 01 for document type UB only, `M_BEST_WRK` for both plants, `M_BEST_EKO` for purchasing org 1710, `M_BEST_EKG` for group 001, `S_RFC` for `Z_ST_PO_CREATE`.
- `T161V` must map UB at supplying plant 1710 to delivery type NL. Without it the PO creates and the next step fails with `VR 420`.
