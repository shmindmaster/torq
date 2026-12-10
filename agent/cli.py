#!/usr/bin/env python3
"""Agent CLI. Run as:  python -I lab/agent/cli.py <command>

  scan                     read Maximo + SAP, print proposals ranked by risk
  show ID                  full detail of one proposal
  review [--execute]       walk the proposals, typed approve/reject/skip; dry run unless --execute
  approve ID [--execute]   approve one proposal (dry run unless --execute)
  reject ID --reason TEXT
  auto [--execute]         approve what policy allows (low-value C items inside a plant); dry run unless --execute
  audit [--tail N] [--proposal ID]
  suite [--precheck] [--ids E1,E4]  Batch Test: run the 11 episodes on the mocks with a pass/fail grid (--precheck: dry runs only, for real mode)
  demo-week                seed a believable working week of decisions (mock systems only; run after reset)
Dry run is the default everywhere. Credentials come from env vars; defaults point at the local mocks."""
import argparse
import getpass
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.orchestrator import AgentError, Orchestrator  # noqa: E402


def line(p):
    ap = "AUTO" if p["approval"]["auto_approvable"] else ("APPROVAL" if p["approval"]["required"] else "info")
    return f"{p['id']}  {p['risk']['level']:<6} {p['risk']['score']:>5}  {p['type']:<21} {p['status']:<14} {ap:<8} {p['summary']}"


def show_steps(r):
    print(f"  -> {r['status']} ({r['execution']['status']})")
    for st in r["execution"]["steps"]:
        doc = f"  [{st['doc']['type']} {st['doc']['number']}]" if st.get("doc") else ""
        print(f"     {st['n']:>2} {st['system']:<6} {st['status']:<11} {st['action']}{doc}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan")
    s = sub.add_parser("show")
    s.add_argument("id")
    for n in ("review", "auto"):
        s = sub.add_parser(n)
        s.add_argument("--execute", action="store_true", help="really post (default: dry run)")
    s = sub.add_parser("approve")
    s.add_argument("id")
    s.add_argument("--execute", action="store_true")
    s.add_argument("--reason", default="")
    s = sub.add_parser("reject")
    s.add_argument("id")
    s.add_argument("--reason", required=True)
    sub.add_parser("demo-week")
    s = sub.add_parser("suite")
    s.add_argument("--precheck", action="store_true")
    s.add_argument("--ids", default="")
    s = sub.add_parser("audit")
    s.add_argument("--tail", type=int, default=30)
    s.add_argument("--proposal")
    a = ap.parse_args()
    o, who = Orchestrator(), getpass.getuser()
    try:
        if a.cmd == "scan":
            r = o.scan(who)
            print(f"SAP: {o.cfg.mode('sap')} {o.cfg.sap_base} | Maximo: {o.cfg.mode('maximo')} {o.cfg.maximo_base}\n")
            for p in r["proposals"]:
                print(line(p))
            print("\n" + json.dumps(r["counts"]))
        elif a.cmd == "show":
            print(json.dumps(o.get(a.id), indent=2))
        elif a.cmd == "review":
            for p in o.scan(who)["proposals"]:
                if not p["actionable"] or p["status"] in ("executed", "rejected"):
                    continue
                print("\n" + line(p) + "\n  " + "\n  ".join(p["reasons"]) + "\n  Approval: " + " ".join(p["approval"]["reasons"]))
                print("  SAP: " + " | ".join(p["planned_documents"]["sap"]) + "\n  Maximo: " + " | ".join(p["planned_documents"]["maximo"]))
                try:
                    ans = input('Type "approve", "reject" or press Enter to skip: ').strip().lower()
                except EOFError:
                    ans = ""
                if ans == "approve":
                    show_steps(o.approve(p["id"], who, "approved in CLI review", execute=True, dry_run=not a.execute))
                elif ans == "reject":
                    o.reject(p["id"], who, input("Reason: ").strip() or "rejected")
        elif a.cmd == "approve":
            show_steps(o.approve(a.id, who, a.reason, execute=True, dry_run=not a.execute))
        elif a.cmd == "reject":
            print(o.reject(a.id, who, a.reason)["status"])
        elif a.cmd == "auto":
            o.scan(who)
            res = o.auto_run(a.execute)
            print(f"{len(res)} auto-approved ({'executed' if a.execute else 'dry run'})")
            for p in res:
                print(" ", line(p))
        elif a.cmd == "suite":
            from agent import suite
            ids = [i for i in a.ids.split(",") if i] or None
            g = suite.precheck(o, ids) if a.precheck else suite.run_all(o, ids=ids)
            print(f"{'ID':<4} {'Episode':<42} {'Result':<6} {'Steps':<7} {'Reconcile':<10} {'Seconds':>7}")
            for r in g["episodes"]:
                print(f"{r['id']:<4} {r['name']:<42} {'PASS' if r['passed'] else 'FAIL':<6} {sum(1 for s in r['steps'] if s['ok'])}/{len(r['steps']):<5} "
                      f"{('ok' if r.get('reconcile_ok', True) else 'MISMATCH'):<10} {r['seconds']:>7}")
                for s in r["steps"]:
                    if not s["ok"]:
                        print(f"     FAIL {s['name']}: expected {s['expected']} actual {s['actual']}")
            print(f"{g['passed']} passed, {g['failed']} failed ({'local' if g['mode'] == 'mock' else g['mode']})")
            if g["failed"]:
                sys.exit(1)
        elif a.cmd == "demo-week":
            from agent import demo_week
            print(demo_week.seed(o))
        elif a.cmd == "audit":
            for r in o.audit.read(a.tail, a.proposal):
                print(json.dumps({k: v for k, v in r.items() if k not in ("request", "response")}, default=str)[:300])
    except AgentError as e:
        sys.exit(f"Refused: {e}")


if __name__ == "__main__":
    main()
