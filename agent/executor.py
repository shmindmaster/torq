"""Execute an approved proposal: SAP leg first, then Maximo, then reconcile both systems.
Safety: idempotency key per proposal (ledger + server-side lookups), compensation in reverse order when a later leg fails
(for an STO: cancel the 101 receipt, then reverse the 641 issue, then delete the PO; the receipt must be undone before the issue),
and a JSONL audit of every step with who, when, before/after quantities and document numbers."""
import datetime as dt

from . import clock, fulfilment, runbooks
from .analysis import STOCK_SELECT


class ExecError(RuntimeError):
    pass


def _now():
    return clock.iso()


def _q(x):
    return int(x) if float(x) == int(float(x)) else float(x)


class Executor:
    def __init__(self, cfg, maximo, sap, audit, ledger, on_update=None):
        self.cfg, self.maximo, self.sap, self.audit, self.ledger = cfg, maximo, sap, audit, ledger
        self.on_update = on_update or (lambda p: None)

    # ------------------------------------------------------------------ helpers
    def _step(self, p, system, code, text, status, doc=None, before=None, after=None, detail=""):
        rb = runbooks.select(p)
        s = {"n": len(p["execution"]["steps"]) + 1, "step": code, "system": system, "action": text, "status": status, "doc": doc,
             "ts": _now(), "before": before, "after": after, "detail": detail, "runbook_step": runbooks.label(rb, code) if rb else None}
        p["execution"]["steps"].append(s)
        self.audit.log("step", actor=self.actor, proposal=p["id"], key=p["key"], dry_run=p["execution"]["dry_run"], **s)
        self.on_update(p)
        return s

    def _mx_q(self, p):
        out = {}
        for side in ("from", "to"):
            loc = p[side]
            r = self.maximo.inventory_row(loc["site"], loc["storeroom"], p["item"])
            out[f"maximo_{side}"] = _q(r["curbaltotal"]) if r else None
            if side == "from" and r:
                bins = sorted(r.get("invbalances") or [], key=lambda b: -b["curbal"])
                self._frombin = bins[0]["binnum"] if bins else None
                self._avail = r["avblbalance"]
        return out

    def _sap_q(self, p):
        mat = self.cfg.material(p["item"])
        return {f"sap_{side}": _q(self.sap.qty(mat, p[side]["plant"], p[side]["sloc"])) for side in ("from", "to")}

    # ------------------------------------------------------------------ entry point
    def execute(self, p, actor, dry_run=True):
        if not p.get("actionable"):
            raise ExecError(f"{p['type']} proposals are informational and cannot be executed")
        key = p["key"]
        if not dry_run and self.ledger.status(key) in ("done", "started"):
            raise ExecError(f"Refused: request key {key} was already {self.ledger.status(key)}. Nothing sent.")
        self.actor = actor
        self.sap.ctx = self.maximo.ctx = {"proposal": p["id"], "actor": actor}
        attempt = self.ledger.attempts(key) + (0 if dry_run else 1)
        p["execution"] = {"status": "running", "dry_run": dry_run, "started_at": _now(), "finished_at": None, "attempt": attempt, "steps": [], "reconcile": None}
        self.audit.log("execution_started", actor=actor, proposal=p["id"], key=key, dry_run=dry_run, attempt=attempt, type=p["type"], item=p["item"], qty=p["qty"])
        rb = runbooks.select(p)
        p["execution"]["runbook"] = {"id": rb["id"], "title": rb["title"]} if rb else None
        comps = []  # (system, code, text, callable) in order of success
        try:
            if not dry_run:
                self.ledger.add(key, "started", proposal=p["id"], attempt=attempt, actor=actor)
            ref = f"{key}{attempt:02d}"
            {"requisition": self._requisition, "rebook": self._rebook, "duplicate_item": self._merge, "reconciliation_drift": self._drift}.get(p["type"], self._transfer)(p, dry_run, ref, comps)
            if not dry_run and p["type"] == "transfer":
                self._fulfil(p, actor)  # chain steps 4-9 while the run is still "running", so the console strip lights up
            ex = p["execution"]
            ex["status"] = "dry_run" if dry_run else "completed"
            p["status"] = "dry_run_done" if dry_run else "executed"
            if not dry_run:
                self.ledger.add(key, "done", proposal=p["id"], actor=actor)
        except Exception as e:  # noqa: BLE001
            self._step(p, "AGENT", "FAILED", f"Leg failed: {type(e).__name__}", "failed", detail=str(e)[:400])
            clean = self._compensate(p, comps)
            if dry_run:
                p["execution"]["status"], p["status"] = "failed", "approved"
            else:
                p["execution"]["status"] = "compensated" if clean and comps else ("failed" if not clean else "failed")
                p["status"] = "compensated" if (clean and comps) else "failed"
                self.ledger.add(key, "compensated" if clean else "failed", proposal=p["id"], actor=actor, error=str(e)[:300], manual_cleanup=not clean)
        p["execution"]["finished_at"] = _now()
        self.audit.log("execution_finished", actor=actor, proposal=p["id"], key=key, status=p["execution"]["status"], dry_run=dry_run)
        self.on_update(p)
        self.sap.ctx = self.maximo.ctx = {}
        return p

    def _fulfil(self, p, actor):
        """Steps 4-9 of the chain, after the postings and the reconcile. Drafts and files only; a failure here is audited, never undoes a posting."""
        try:
            p["fulfilment"] = {"drafts_only": True}

            def stage(k, v):
                p["fulfilment"][k] = v
                self.on_update(p)
            pack, rb = fulfilment.build_pack(p, self.cfg, self.sap, self.audit, actor, stage)
            p["fulfilment"]["generated_at"] = pack["generated_at"]
            self.on_update(rb)
            self.audit.log("proposal_created", actor=actor, proposal=rb["id"], key=rb["key"], type="rebook", item=rb["item"], qty=rb["qty"], scope=rb["scope"], value=rb["value"],
                           risk=rb["risk"], approval=rb["approval"], flags=rb["flags"], parent=p["id"])
        except Exception as e:  # noqa: BLE001
            p["fulfilment"] = {"error": f"{type(e).__name__}: {e}"[:300]}
            self.audit.log("fulfilment_failed", actor=actor, proposal=p["id"], error=str(e)[:300])

    def _compensate(self, p, comps):
        if not comps:
            return True
        clean = True
        for system, code, text, fn in reversed(comps):
            try:
                doc = fn()
                self._step(p, system, code, text, "compensated", doc=doc)
            except Exception as e:  # noqa: BLE001
                clean = False
                self._step(p, system, code, text, "failed", detail=f"Compensation failed, manual cleanup needed: {e}"[:400])
                self.audit.log("compensation_failed", actor=self.actor, proposal=p["id"], step=code, error=str(e)[:300])
        return clean

    # ------------------------------------------------------------------ transfer saga
    def _transfer(self, p, dry, ref, comps):
        cfg, f, t, item = self.cfg, p["from"], p["to"], p["item"]
        q, mat, uom = float(p["qty"]), cfg.material(p["item"]), cfg.uom(p["item"])
        cross = p["scope"] == "cross_plant"
        due = cfg.today + dt.timedelta(days=cfg.policy["transfer_days"][p["scope"]] or 1)
        before = {**self._mx_q(p), **self._sap_q(p)}
        bin_ = getattr(self, "_frombin", None)
        ok = self._avail >= q and before["sap_from"] >= q
        self._step(p, "AGENT", "PRECHECK", "Re-read live balances in both systems", "ok" if ok else "failed", before=before,
                   detail=f"Maximo available at source {self._avail:g}, SAP unrestricted at source {before['sap_from']:g}, need {q:g}.")
        if not ok:
            raise ExecError("Source stock changed since the proposal: not enough available in Maximo or SAP")
        text = f"Transfer {p['id']} {item} x{_q(q)}"[:25]
        desc = f"STO-AGENT {ref}"
        if dry:
            self._dry_run(p, mat, uom, q, f, t, ref, due, cross, desc)
            return
        # ---- SAP leg
        if not cross:
            dup = self.sap.matdoc_by_ref(ref, cfg.posting_date.year)
            if dup:
                raise ExecError(f"SAP already has material document {dup['MaterialDocument']} with reference {ref}")
            num, year = self.sap.post_matdoc("04", "311", mat, f["plant"], f["sloc"], q, uom, ref, text, to_sloc=t["sloc"])
            comps.append(("SAP", "SAP_REVERSE_311", f"Reverse 311 document {num} (312)", lambda n=num, y=year: self._cancel(n, y)))
            self._step(p, "SAP", "SAP_311", f"Post 311 {f['sloc']} -> {t['sloc']} in plant {f['plant']}", "ok", doc={"type": "MaterialDocument 311", "number": num, "year": year},
                       before={k: v for k, v in before.items() if k.startswith("sap")}, after=self._sap_q(p))
        else:
            self._sto_legs(p, mat, uom, q, f, t, ref, due, before, comps)
        # ---- Maximo leg
        payload = {"description": desc, "siteid": f["site"], "usetype": "TRANSFER", "fromstoreloc": f["storeroom"],
                   "invuseline": [{"itemnum": item, "quantity": _q(q), "fromstoreloc": f["storeroom"], "tostoreloc": t["storeroom"], "tositeid": t["site"],
                                   **({"frombin": bin_} if bin_ else {})}]}
        rec = self.maximo.find_invuse(desc)
        mx_before = {k: v for k, v in before.items() if k.startswith("maximo")}
        if rec:
            self._step(p, "MAXIMO", "MX_REUSE", f"INVUSE {rec.get('invusenum')} with this key already exists, reusing it", "ok")
        else:
            rec = self.maximo.create_invuse(payload)
            self._step(p, "MAXIMO", "MX_INVUSE_CREATE", f"Create INVUSE TRANSFER {f['storeroom']} -> {t['storeroom']} (ENTERED)", "ok",
                       doc={"type": "INVUSE", "number": rec.get("invusenum"), "year": None}, before=mx_before)
        loc = rec.get("_location") or None
        comps.append(("MAXIMO", "MX_INVUSE_CANCEL", f"Cancel INVUSE {rec.get('invusenum')}", lambda: self._mx_cancel(rec, loc)))
        self.maximo.set_status(rec["invuseid"], "COMPLETE", loc)
        comps.pop()  # completed: undo by a reverse transfer instead of a cancel
        comps.append(("MAXIMO", "MX_REVERSE_TRANSFER", f"Reverse transfer {t['storeroom']} -> {f['storeroom']} for INVUSE {rec.get('invusenum')}",
                      lambda: self._mx_reverse(payload, ref)))
        self._step(p, "MAXIMO", "MX_INVUSE_COMPLETE", f"Set INVUSE {rec.get('invusenum')} status COMPLETE (balances move)", "ok",
                   doc={"type": "INVUSE", "number": rec.get("invusenum"), "year": None}, before=mx_before, after=self._mx_q(p))
        # ---- reconcile
        after = {**self._mx_q(p), **self._sap_q(p)}
        checks = []
        for k in ("maximo_from", "sap_from"):
            checks.append({"name": f"{k} decreased by {_q(q)}", "expected": _q(before[k] - q), "actual": after[k], "ok": abs(after[k] - (before[k] - q)) < 1e-6})
        for k in ("maximo_to", "sap_to"):
            checks.append({"name": f"{k} increased by {_q(q)}", "expected": _q(before[k] + q), "actual": after[k], "ok": abs(after[k] - (before[k] + q)) < 1e-6})
        good = all(c["ok"] for c in checks)
        p["execution"]["reconcile"] = {"ok": good, "checks": checks, "before": before, "after": after}
        self._step(p, "AGENT", "RECONCILE", "Reconcile Maximo and SAP balances", "ok" if good else "failed", before=before, after=after,
                   detail="Both systems moved by the same quantity." if good else "Balances disagree after posting.")
        if not good:
            raise ExecError("Reconciliation failed: the two systems do not agree after posting")

    def _dry_run(self, p, mat, uom, q, f, t, ref, due, cross, desc):
        if cross:
            r = self.sap.sto_test(mat, q, t["plant"], t["sloc"], f["plant"], ref, due, supp_sloc=f["sloc"])
            self._step(p, "SAP", "SAP_PO_TESTRUN", "BAPI_PO_CREATE1 with TESTRUN = X (SAP validates, writes nothing)", "failed" if r["errors"] else "dry_run",
                       detail=r["message"] or "Validated by SAP.")
            if r["errors"]:
                raise ExecError("SAP rejected the STO test run: " + r["message"])
            self._step(p, "SAP", "SAP_PLAN", "Would then create delivery, post goods issue 641 and goods receipt 101"
                       if self.cfg.policy["sto_mode"] != "one_step" else "Would then post one-step transfer 647", "dry_run", detail="Not executed in dry-run.")
        else:
            self.sap.fetch_csrf("/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV")
            self._step(p, "SAP", "SAP_311_PLAN", f"Would post 311 {mat} x{_q(q)} {f['plant']}/{f['sloc']} -> {t['sloc']}", "dry_run",
                       detail="CSRF token fetched (write path proven), reference not used yet. No document posted.")
        r = self.maximo.inventory_row(t["site"], t["storeroom"], p["item"])
        self._step(p, "MAXIMO", "MX_PLAN", f"Would create INVUSE TRANSFER {f['storeroom']} -> {t['storeroom']} and set COMPLETE", "dry_run" if r else "failed",
                   detail="Destination inventory record exists." if r else "Destination storeroom has no inventory record for the item.")
        if not r:
            raise ExecError("Item is not an inventory item at the destination storeroom")

    def _sto_legs(self, p, mat, uom, q, f, t, ref, due, before, comps):
        cfg, sap = self.cfg, self.sap
        sapb = {k: v for k, v in before.items() if k.startswith("sap")}
        po = sap.sto_create(mat, q, t["plant"], t["sloc"], f["plant"], ref, due, supp_sloc=f["sloc"])
        comps.append(("SAP", "SAP_PO_DELETE", f"Set deletion indicator on STO {po}", lambda: self._po_delete(po)))
        self._step(p, "SAP", "SAP_PO_CREATE", f"Create STO (PO type UB) {f['plant']} -> {t['plant']}", "ok", doc={"type": "PurchaseOrder UB", "number": po, "year": None}, before=sapb)
        if cfg.policy["sto_mode"] == "one_step":
            num, year = sap.goods_movement("04", "647", mat, f["plant"], f["sloc"], q, uom, po, "00010", ref, t["plant"], t["sloc"])
            comps.append(("SAP", "SAP_REVERSE_647", f"Reverse 647 document {num} (648)", lambda: self._cancel_gm(num, year)))
            self._step(p, "SAP", "SAP_647", "Post one-step transfer 647 against the STO", "ok", doc={"type": "MaterialDocument 647", "number": num, "year": year}, before=sapb, after=self._sap_q(p))
            return
        dl = sap.delivery_create(po, "00010", q, cfg.mapping.get("shipping_point", f["plant"]), due, f["sloc"])
        comps.append(("SAP", "SAP_DELIVERY_NOTE", f"Delivery {dl} left open: delete it in VL02N if the STO is abandoned", lambda: {"type": "OutboundDelivery left open", "number": dl, "year": None}))
        self._step(p, "SAP", "SAP_DELIVERY", "Create outbound delivery for the STO", "ok", doc={"type": "OutboundDelivery", "number": dl, "year": None})
        gnum, gyear = sap.post_goods_issue(dl)
        comps.append(("SAP", "SAP_REVERSE_641", f"Reverse goods issue 641 {gnum} (642)", lambda: self._gi_reverse(dl, gnum, gyear)))
        self._step(p, "SAP", "SAP_GI_641", "Post goods issue 641 (stock in transit)", "ok", doc={"type": "MaterialDocument 641", "number": gnum, "year": gyear}, before=sapb, after=self._sap_q(p))
        rnum, ryear = sap.goods_movement("01", "101", mat, t["plant"], t["sloc"], q, uom, po, "00010", ref)
        comps.append(("SAP", "SAP_REVERSE_101", f"Reverse goods receipt 101 {rnum} (102)", lambda: self._cancel_gm(rnum, ryear)))
        self._step(p, "SAP", "SAP_GR_101", "Post goods receipt 101 into the receiving storage location", "ok", doc={"type": "MaterialDocument 101", "number": rnum, "year": ryear},
                   before=sapb, after=self._sap_q(p))

    # compensation primitives
    def _cancel(self, num, year):
        n, y = self.sap.cancel_matdoc(num, year)
        return {"type": "MaterialDocument reversal", "number": n, "year": y}

    def _cancel_gm(self, num, year):
        n, y = self.sap.cancel_goods_movement(num, year)
        return {"type": "MaterialDocument reversal", "number": n, "year": y}

    def _gi_reverse(self, dl, num, year):
        n, y = self.sap.reverse_goods_issue(dl, num, year)
        return {"type": "MaterialDocument 642", "number": n, "year": y}

    def _po_delete(self, po):
        self.sap.po_delete(po)
        return {"type": "PurchaseOrder deleted", "number": po, "year": None}

    def _mx_cancel(self, rec, loc):
        self.maximo.set_status(rec["invuseid"], "CANCELLED", loc)
        return {"type": "INVUSE cancelled", "number": rec.get("invusenum"), "year": None}

    def _mx_reverse(self, payload, ref):
        line = payload["invuseline"][0]
        rev = {"description": f"STO-AGENT-REV {ref}", "siteid": line["tositeid"], "usetype": "TRANSFER", "fromstoreloc": line["tostoreloc"],
               "invuseline": [{"itemnum": line["itemnum"], "quantity": line["quantity"], "fromstoreloc": line["tostoreloc"], "tostoreloc": line["fromstoreloc"], "tositeid": payload["siteid"]}]}
        r = self.maximo.create_invuse(rev)
        self.maximo.set_status(r["invuseid"], "COMPLETE", r.get("_location") or None)
        return {"type": "INVUSE reverse transfer", "number": r.get("invusenum"), "year": None}

    # ------------------------------------------------------------------ rebook (311 on the receiving side, SAP only)
    def _rebook(self, p, dry, ref, comps):
        cfg, f, t = self.cfg, p["from"], p["to"]
        q, mat, uom = float(p["qty"]), cfg.material(p["item"]), cfg.uom(p["item"])
        before = self._sap_q(p)
        ok = before["sap_from"] >= q
        self._step(p, "AGENT", "PRECHECK", "Re-read the SAP balance in the receiving storage location", "ok" if ok else "failed", before=before,
                   detail=f"SAP unrestricted in {f['plant']}/{f['sloc']} is {before['sap_from']:g}, need {q:g}.")
        if not ok:
            raise ExecError("Stock in the receiving storage location changed since the proposal: not enough to rebook")
        text = f"Rebook {p['id']} {p['item']} x{_q(q)}"[:25]
        if dry:
            if hasattr(self.sap, "_rows"):  # real adapter: SAP validates the 311 and rolls back (TESTRUN)
                self.sap.post_matdoc("04", "311", mat, f["plant"], f["sloc"], q, uom, ref, text, to_sloc=t["sloc"], testrun=True)
                self._step(p, "SAP", "SAP_311_TESTRUN", f"311 test run {f['plant']}/{f['sloc']} -> {t['sloc']}: SAP validated, nothing posted", "dry_run")
            else:
                self.sap.fetch_csrf("/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV")
                self._step(p, "SAP", "SAP_311_PLAN", f"Would post 311 {mat} x{_q(q)} {f['plant']}/{f['sloc']} -> {t['sloc']}", "dry_run", detail="CSRF token fetched. No document posted.")
            return
        dup = self.sap.matdoc_by_ref(ref, cfg.posting_date.year)
        if dup:
            raise ExecError(f"SAP already has material document {dup['MaterialDocument']} with reference {ref}")
        num, year = self.sap.post_matdoc("04", "311", mat, f["plant"], f["sloc"], q, uom, ref, text, to_sloc=t["sloc"])
        comps.append(("SAP", "SAP_REVERSE_311", f"Reverse 311 document {num} (312)", lambda n=num, y=year: self._cancel(n, y)))
        self._step(p, "SAP", "SAP_311", f"Post 311 {f['sloc']} -> {t['sloc']} in plant {f['plant']}", "ok", doc={"type": "MaterialDocument 311", "number": num, "year": year},
                   before=before, after=self._sap_q(p))
        after = self._sap_q(p)
        checks = [{"name": f"sap_from decreased by {_q(q)}", "expected": _q(before["sap_from"] - q), "actual": after["sap_from"], "ok": abs(after["sap_from"] - (before["sap_from"] - q)) < 1e-6},
                  {"name": f"sap_to increased by {_q(q)}", "expected": _q(before["sap_to"] + q), "actual": after["sap_to"], "ok": abs(after["sap_to"] - (before["sap_to"] + q)) < 1e-6}]
        good = all(c["ok"] for c in checks)
        p["execution"]["reconcile"] = {"ok": good, "checks": checks, "before": before, "after": after}
        self._step(p, "AGENT", "RECONCILE", "Reconcile SAP balances (Maximo already moved with the transfer)", "ok" if good else "failed", before=before, after=after)
        if not good:
            raise ExecError("Reconciliation failed: SAP balances do not match after the 311")

    # ------------------------------------------------------------------ drift reconcile (561 / 562)
    def _drift(self, p, dry, ref, comps):
        """Close a Maximo/SAP quantity gap with one initial-entry posting that moves SAP to the Maximo count (Maximo is the physical count of record)."""
        cfg, t, item = self.cfg, p["to"], p["item"]
        mat, uom, ev = cfg.material(item), cfg.uom(item), p["evidence"]["drift"]
        mx = self.maximo.inventory_row(t["site"], t["storeroom"], item)
        sap_now = _q(self.sap.qty(mat, t["plant"], t["sloc"]))
        want = _q(float(mx["curbaltotal"]) + float(ev.get("in_transit") or 0)) if mx else None
        delta = None if want is None else _q(sap_now - want)
        ok = mx is not None and delta == _q(ev["delta"]) and delta != 0
        self._step(p, "AGENT", "PRECHECK", "Re-read Maximo and SAP quantities of the drifting record", "ok" if ok else "failed", before={"maximo": want, "sap": sap_now},
                   detail=f"SAP {sap_now:g} vs Maximo {want if want is not None else 'no record'}; the gap must still be {_q(ev['delta']):+g}.")
        if not ok:
            raise ExecError("The gap changed or closed since the proposal: not adjusting SAP")
        mvt, qty = ("561" if delta < 0 else "562"), abs(delta)
        text = f"Reconcile {p['id']} {item}"[:25]
        if dry:
            if hasattr(self.sap, "_rows"):
                self.sap.post_matdoc("05", mvt, mat, t["plant"], t["sloc"], qty, uom, ref, text, testrun=True)
                self._step(p, "SAP", f"SAP_{mvt}_TESTRUN", f"{mvt} test run for {mat}: SAP validated, nothing posted", "dry_run")
            else:
                self.sap.fetch_csrf("/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV")
                self._step(p, "SAP", f"SAP_{mvt}_PLAN", f"Would post {mvt} {qty:g} {uom} {mat} in {t['plant']}/{t['sloc']}", "dry_run", detail="CSRF token fetched. No document posted.")
            return
        dup = self.sap.matdoc_by_ref(ref, cfg.posting_date.year)
        if dup:
            raise ExecError(f"SAP already has material document {dup['MaterialDocument']} with reference {ref}")
        num, year = self.sap.post_matdoc("05", mvt, mat, t["plant"], t["sloc"], qty, uom, ref, text)
        comps.append(("SAP", f"SAP_REVERSE_{mvt}", f"Reverse {mvt} document {num}", lambda n=num, y=year: self._cancel(n, y)))
        after = _q(self.sap.qty(mat, t["plant"], t["sloc"]))
        self._step(p, "SAP", f"SAP_{mvt}", f"Post {mvt} so SAP unrestricted stock equals the Maximo count", "ok", doc={"type": f"MaterialDocument {mvt}", "number": num, "year": year},
                   before={"sap": sap_now, "maximo": want}, after={"sap": after, "maximo": want})
        good = after == want
        p["execution"]["reconcile"] = {"ok": good, "checks": [{"name": "SAP equals Maximo", "expected": want, "actual": after, "ok": good}], "before": {"sap": sap_now}, "after": {"sap": after}}
        self._step(p, "AGENT", "RECONCILE", "SAP and Maximo quantities agree", "ok" if good else "failed")
        if not good:
            raise ExecError("Reconciliation failed after the adjustment")

    # ------------------------------------------------------------------ master-data merge (309 / 310)
    _LN = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

    def _merge(self, p, dry, ref, comps):
        """Move every stock line of each duplicate item onto the survivor, then retire the duplicates.
        SAP first (one 309 per plant/storage location, own XBLNR per line), then Maximo balances, then item status; reconcile; any failure unwinds in reverse."""
        cfg, m, surv = self.cfg, p["merge"], p["merge"]["survivor"]
        smat = cfg.material(surv)
        rows, before, notes = [], {}, []
        for l in m["lines"]:
            dmat, q = cfg.material(l["from_item"]), float(l["qty"])
            sap_d, sap_s = _q(self.sap.qty(dmat, l["plant"], l["sloc"])), _q(self.sap.qty(smat, l["plant"], l["sloc"]))
            mx_d = self.maximo.inventory_row(l["site"], l["storeroom"], l["from_item"])
            mx_s = self.maximo.inventory_row(l["site"], l["storeroom"], surv)
            mx_from = _q(mx_d["curbaltotal"]) if mx_d else None
            mx_to = _q(mx_s["curbaltotal"]) if mx_s else None
            duplicate_matches = bool(mx_d) and sap_d == q and mx_from == q and mx_d["avblbalance"] >= q
            if not duplicate_matches:
                notes.append(f"{l['from_item']}@{l['storeroom']}: planned {_q(q)}, SAP {sap_d}, Maximo {mx_from if mx_d else 'no record'}")
            if mx_to is None or abs(sap_s - mx_to) >= 1e-6:
                note = f"Survivor {surv}@{l['storeroom']}: SAP {sap_s}, Maximo {mx_to if mx_s else 'no record'}"
                if note not in notes:
                    notes.append(note)
            before[f"{l['from_item']}@{l['storeroom']}"] = {"sap_from": sap_d, "sap_to": sap_s, "maximo_from": mx_from, "maximo_to": mx_to}
            rows.append((l, dmat, q, mx_d, mx_s))
        self._step(p, "AGENT", "PRECHECK", "Re-read live balances of every duplicate and the survivor in both systems", "failed" if notes else "ok",
                   before=before, detail="; ".join(notes) if notes else f"{len(rows)} merge line(s) validated against both systems.")
        if notes:
            raise ExecError("Duplicate or survivor stock failed the merge pre-check")
        if dry:
            for l, dmat, q, _a, _b in rows:
                if hasattr(self.sap, "_rows"):
                    self.sap.post_matdoc("04", "309", dmat, l["plant"], l["sloc"], q, cfg.uom(l["from_item"]), ref, "merge", to_plant=l["plant"], to_sloc=l["sloc"], move_mat=smat, testrun=True)
                    self._step(p, "SAP", "SAP_309_TESTRUN", f"309 test run {dmat} -> {smat} in {l['plant']}/{l['sloc']}: SAP validated, nothing posted", "dry_run")
                else:
                    self.sap.fetch_csrf("/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV")
                    self._step(p, "SAP", "SAP_309_PLAN", f"Would post 309 {dmat} x{_q(q)} -> {smat} in {l['plant']}/{l['sloc']}", "dry_run", detail="CSRF token fetched. No document posted.")
            self._step(p, "MAXIMO", "MX_MERGE_PLAN", f"Would move {len(rows)} balance(s) onto {surv} and set {', '.join(m['retire']) or 'no item'} to PENDOBS", "dry_run",
                       detail="Duplicate and survivor inventory records exist in every storeroom.")
            return
        for n, (l, dmat, q, _mx_d, _mx_s) in enumerate(rows):
            lref = f"{ref}{self._LN[n]}"
            dup = self.sap.matdoc_by_ref(lref, cfg.posting_date.year)
            if dup:
                raise ExecError(f"SAP already has material document {dup['MaterialDocument']} with reference {lref}")
            uom = cfg.uom(l["from_item"])
            num, year = self.sap.post_matdoc("04", "309", dmat, l["plant"], l["sloc"], q, uom, lref, f"Merge {p['id']} {l['from_item']}"[:25], to_plant=l["plant"], to_sloc=l["sloc"], move_mat=smat)
            comps.append(("SAP", "SAP_REVERSE_309", f"Reverse 309 document {num} (310)", lambda a=num, y=year: self._cancel(a, y)))
            k = f"{l['from_item']}@{l['storeroom']}"
            after = {"sap_from": _q(self.sap.qty(dmat, l["plant"], l["sloc"])), "sap_to": _q(self.sap.qty(smat, l["plant"], l["sloc"]))}
            self._step(p, "SAP", "SAP_309", f"Post 309 {dmat} -> {smat} in plant {l['plant']} / {l['sloc']}", "ok", doc={"type": "MaterialDocument 309", "number": num, "year": year},
                       before={"sap_from": before[k]["sap_from"], "sap_to": before[k]["sap_to"]}, after=after, detail=f"reference {lref}")
        base_s = {}
        for l, dmat, q, _a, _b in rows:  # survivor balance before the first line landed in that storeroom
            base_s.setdefault(l["storeroom"], (before[f"{l['from_item']}@{l['storeroom']}"]["sap_to"], before[f"{l['from_item']}@{l['storeroom']}"]["maximo_to"]))
        memo = f"MERGE {ref}"
        for n, (l, dmat, q, mx_d, mx_s) in enumerate(rows):
            k = f"{l['from_item']}@{l['storeroom']}"
            self.maximo.adjust_balance(mx_d["inventoryid"], -q, memo)
            comps.append(("MAXIMO", "MX_ADJUST_BACK", f"Restore {_q(q)} on {l['from_item']} in {l['storeroom']}", lambda i=mx_d["inventoryid"], x=q: self._mx_adjust(i, x, "undo " + memo)))
            self.maximo.adjust_balance(mx_s["inventoryid"], q, memo)
            comps.append(("MAXIMO", "MX_ADJUST_BACK", f"Take {_q(q)} back off {surv} in {l['storeroom']}", lambda i=mx_s["inventoryid"], x=q: self._mx_adjust(i, -x, "undo " + memo)))
            self._step(p, "MAXIMO", "MX_ADJUST", f"Adjust balances in {l['storeroom']}: -{_q(q)} {l['from_item']}, +{_q(q)} {surv}", "ok",
                       doc={"type": "INVENTORY adjustment", "number": k, "year": None}, before={"maximo_from": before[k]["maximo_from"], "maximo_to": before[k]["maximo_to"]})
        for item in m["retire"]:
            self.maximo.set_item_status(item, "PENDOBS")
            comps.append(("MAXIMO", "MX_ITEM_ACTIVE", f"Set item {item} back to ACTIVE", lambda i=item: self._mx_item(i, "ACTIVE")))
            self._step(p, "MAXIMO", "MX_ITEM_PENDOBS", f"Set item {item} status PENDOBS (pending obsolete, kept for history)", "ok", doc={"type": "ITEM status PENDOBS", "number": item, "year": None})
        checks, after = [], {}
        gain = {}
        for l, dmat, q, _a, _b in rows:
            gain[l["storeroom"]] = gain.get(l["storeroom"], 0) + q
        for l, dmat, q, _a, _b in rows:
            k = f"{l['from_item']}@{l['storeroom']}"
            aft = {"sap_from": _q(self.sap.qty(dmat, l["plant"], l["sloc"])), "sap_to": _q(self.sap.qty(smat, l["plant"], l["sloc"])),
                   "maximo_from": _q(self.maximo.inventory_row(l["site"], l["storeroom"], l["from_item"])["curbaltotal"]),
                   "maximo_to": _q(self.maximo.inventory_row(l["site"], l["storeroom"], surv)["curbaltotal"])}
            after[k] = aft
            want = {"sap_from": 0, "sap_to": _q(base_s[l["storeroom"]][0] + gain[l["storeroom"]]), "maximo_from": 0, "maximo_to": _q(base_s[l["storeroom"]][1] + gain[l["storeroom"]])}
            for f in want:
                checks.append({"name": f"{k} {f} = {want[f]}", "expected": want[f], "actual": aft[f], "ok": abs(aft[f] - want[f]) < 1e-6})
        for item in m["retire"]:
            st = (self.maximo.query("mxapiitem", where=f'itemnum="{item}"', select="itemnum,status") or [{}])[0].get("status")
            checks.append({"name": f"item {item} status", "expected": "PENDOBS", "actual": st, "ok": st == "PENDOBS"})
        good = all(c["ok"] for c in checks)
        p["execution"]["reconcile"] = {"ok": good, "checks": checks, "before": before, "after": after}
        by_line = []
        for l in m["lines"]:
            sc = l.get("to_unit_cost", l["unit_cost"])
            by_line.append({"from_item": l["from_item"], "to_item": surv, "storeroom": l["storeroom"], "qty": l["qty"], "from_price": l["unit_cost"], "to_price": sc,
                            "value_moved": round(l["qty"] * l["unit_cost"], 2), "price_difference": round(l["qty"] * (l["unit_cost"] - sc), 2)})
        p["merge_valuation"] = {"value_consolidated": round(sum(x["value_moved"] for x in by_line), 2), "price_difference": round(sum(x["price_difference"] for x in by_line), 2), "lines": by_line,
                                "note": "Quantity x price of each duplicate; the price difference is what SAP books to the price-difference account when the survivor is on standard price."}
        self._step(p, "AGENT", "RECONCILE", "Reconcile SAP and Maximo balances and item status", "ok" if good else "failed",
                   before=before, after=after, detail="Every duplicate is empty in both systems and the survivor gained the same quantity." if good else "Mismatch after posting.")
        if not good:
            raise ExecError("Reconciliation failed: balances or item status do not match after the merge")

    def _mx_adjust(self, inv_id, delta, memo):
        self.maximo.adjust_balance(inv_id, delta, memo, reversal=True)
        return {"type": "INVENTORY adjustment reverted", "number": str(inv_id), "year": None}

    def _mx_item(self, item, status):
        self.maximo.set_item_status(item, status)
        return {"type": f"ITEM status {status}", "number": item, "year": None}

    # ------------------------------------------------------------------ requisition
    def _requisition(self, p, dry, ref, comps):
        cfg, t, q = self.cfg, p["to"], float(p["qty"])
        mat, uom = cfg.material(p["item"]), cfg.uom(p["item"])
        due = cfg.today + dt.timedelta(days=int(p["risk"].get("lead_time_days") or 0))
        if dry:
            self._step(p, "SAP", "SAP_PR_PLAN", f"Would create purchase requisition {mat} x{_q(q)} for {t['plant']}/{t['sloc']}, delivery {due}", "dry_run")
            return
        num = self.sap.requisition_create(mat, t["plant"], t["sloc"], q, uom, due)
        self._step(p, "SAP", "SAP_PR_CREATE", "Create purchase requisition (BAPI_REQUISITION_CREATE + commit)", "ok", doc={"type": "PurchaseRequisition", "number": num, "year": None})
        p["execution"]["reconcile"] = {"ok": bool(num), "checks": [{"name": "requisition number returned", "expected": "number", "actual": num, "ok": bool(num)}]}
        self._step(p, "AGENT", "RECONCILE", "Requisition created in the procurement system of record (no stock change yet)", "ok" if num else "failed")
