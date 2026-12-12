# Integration calls as a Bruno collection

These seven requests are the calls the agent makes, written out so you can send them one at a time and read the replies. The collection targets the **bundled loopback servers only**. It holds no credentials. Never point it at a real SAP or Maximo system.

| # | Request | Protocol | What it shows |
|---|---|---|---|
| 01 | OData CSRF fetch | OData v2 | Fetches a token with `X-CSRF-Token: Fetch` from `API_MATERIAL_DOCUMENT_SRV`. The token and session cookie are stored as runtime variables. |
| 02 | OData POST `A_MaterialDocumentHeader` | OData v2 | Posts a 311 transfer from 171A to 171B as a header with one item. `ReferenceDocument` (XBLNR) carries the correlation key. |
| 03 | `BAPI_GOODSMVT_CREATE` | SOAP-RFC | Posts the same 311 as a BAPI. Uses `GOODSMVT_HEADER` / `GOODSMVT_CODE` / `GOODSMVT_ITEM`, with `RETURN` as BAPIRET2. |
| 04 | `BAPI_TRANSACTION_COMMIT` | SOAP-RFC | A commit sent as its own request. On a real S/4 this commits nothing (see below). |
| 05 | `BAPI_PO_CREATE1` | SOAP-RFC | Creates a stock transport order (`DOC_TYPE` UB) where plant 1710 supplies 1720/172A. The `*X` structures carry the change flags. |
| 06 | Maximo POST `mxapiinvuse` | REST/OSLC | Creates a TRANSFER inventory usage from CENTRAL to SATELLITE, and stores `invuseid`. |
| 07 | Maximo status change | REST/OSLC | Sets the status to COMPLETE with a POST that sends `x-method-override: PATCH` and `patchtype: MERGE`. |

## Run it

Start a **separate** pair of bundled servers. Use their own ports and a throwaway state folder, so the default pair (8701 Maximo, 8702 SAP) and their `state.json` files are never touched:

```powershell
$tmp = New-Item -ItemType Directory -Force "$env:TEMP\lab-bruno"
python -I lab\sap_connector\server.py    --port 18702 --reset --state "$tmp\sap.json" --data-dir "$tmp\data"
python -I lab\maximo_connector\server.py --port 18701 --reset --state "$tmp\mx.json"  --data-dir "$tmp\data" --apikey <any-local-value>
```

`--reset` with `--data-dir` writes freshly generated data into the throwaway folder, so `lab\data` stays as it is.

Then set up Bruno:

1. Open the `api` folder in Bruno as a collection.
2. Select the `mock` environment.
3. Fill in the two secret variables. Bruno keeps these on your machine, not in these files:
   - `sapPassword`: any value. The bundled SAP server accepts any HTTP Basic password unless it was started with `--user` / `--password`.
   - `maximoApikey`: the value you passed to `--apikey`.
4. Run the requests in order. 01 must run before 02, and 06 must run before 07.

When you are done, stop the two bundled server processes and delete `$env:TEMP\lab-bruno`.

## What to look for

- **HTTP 200 is not success for a BAPI.** Check the `RETURN` rows. TYPE `S`, `W` or `I` is fine. TYPE `E` or `A` means nothing was posted.
- **`/sap/bc/soap/rfc` is stateless on a real S/4.** Each HTTP request is its own SAP session. A posting from 03 followed by a commit from 04 therefore commits nothing on a real system. The lab installs same-LUW wrappers (`Z_ST_*`, see `lab/abap`) that call the BAPI and `BAPI_TRANSACTION_COMMIT` inside one request.
  - The bundled SAP server commits staged work by default.
  - Start it with `--isolated-sessions` to reproduce the real behaviour.
- **Correlation:** the reference travels in three places, so a posting can be found in both systems:
  - `REF_DOC_NO` / `ReferenceDocument` (XBLNR) on the material document;
  - `REF_1` (IHREZ) on the STO;
  - the INVUSE description.
- **CSRF:** an OData POST without a valid token and session cookie gets a 403 with `CSRF token validation failed`.

The console's **Interfaces** page (`/interfaces`) shows the same calls as the agent made them, taken from the audit log.
