#!/usr/bin/env python3
"""Cross-platform launcher for Torq (Linux, macOS, Windows). Same behaviour as run_lab.ps1.

  python3 run_lab.py            regenerate the bundled data, start local Maximo (8701), local SAP (8702) and the console (8765)
  python3 run_lab.py --no-reset keep the current local state
  python3 run_lab.py --stop     stop the three processes started by this launcher
  python3 run_lab.py --foreground   run in the foreground (Ctrl+C stops everything); used by the container image

The bundled local servers are the only default. A real system is used only if you export SAP_BASE_URL / SAP_USER / SAP_PASSWORD (SAP_MODE=real) or
MAXIMO_BASE_URL / MAXIMO_APIKEY yourself, and the console still runs every execution as a dry run unless --allow-real-execute is given.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

LAB = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.environ.get("LAB_RUNTIME") or os.path.join(LAB, "runtime")
PIDS = os.path.join(RUNTIME, "launcher.pids.json")


def wait(url, name, tries=60):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=2).read()
            return True
        except Exception:  # noqa: BLE001
            time.sleep(0.4)
    print(f"WARNING: {name} did not answer at {url} (see {os.path.join(RUNTIME, name + '.err.log')})")
    return False


def stop():
    try:
        pids = json.load(open(PIDS))
    except (OSError, ValueError):
        pids = {}
    for name, pid in pids.items():
        try:
            os.kill(pid, signal.SIGTERM)
            print(f"stopped {name} (pid {pid})")
        except OSError:
            pass
    if os.path.exists(PIDS):
        os.remove(PIDS)


def start(name, args, foreground):
    out = open(os.path.join(RUNTIME, name + ".out.log"), "ab")
    err = None if foreground else open(os.path.join(RUNTIME, name + ".err.log"), "ab")
    kw = {"stdin": subprocess.DEVNULL, "stdout": None if foreground else out, "stderr": err, "cwd": LAB}
    if os.name == "nt" and not foreground:
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return subprocess.Popen([sys.executable, "-I"] + args, **kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stop", action="store_true")
    ap.add_argument("--no-reset", action="store_true")
    ap.add_argument("--bare-sap", action="store_true", help="local SAP with zero stock (then: python -I sap_loader.py seed --execute)")
    ap.add_argument("--host", default="127.0.0.1", help="console bind address (the local SAP and Maximo servers always stay on 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--allow-real-execute", action="store_true", help="let the console post to a real system (default: dry run only)")
    ap.add_argument("--foreground", action="store_true")
    a = ap.parse_args()
    os.makedirs(RUNTIME, exist_ok=True)
    stop()
    if a.stop:
        return
    if not a.no_reset:
        for f in ("proposals.json", "ledger.jsonl", "audit.jsonl"):
            try:
                os.remove(os.path.join(RUNTIME, f))
            except OSError:
                pass
    # Generate the data files once, before either server starts. When both servers regenerated
    # them on --reset at the same moment, one could read a file the other was still writing and
    # exit with a JSONDecodeError (about 1 cold start in 10).
    if not a.no_reset:
        subprocess.run([sys.executable, "-I", os.path.join("data", "generate.py")], cwd=LAB, check=True, stdout=subprocess.DEVNULL)
    reset = [] if a.no_reset else ["--reset", "--keep-data"]
    procs = {"maximo_connector": start("maximo_connector", [os.path.join("maximo_connector", "server.py"), "--port", "8701"] + reset, a.foreground)}
    sap = [os.path.join("sap_connector", "server.py"), "--port", "8702"] + reset
    if a.bare_sap:
        sap += ["--bare"] + (["--reset"] if a.no_reset else [])
    procs["sap_connector"] = start("sap_connector", sap, a.foreground)
    okm = wait("http://127.0.0.1:8701/_admin/health", "maximo_connector")
    oks = wait("http://127.0.0.1:8702/_admin/health", "sap_connector")
    console = [os.path.join("console", "server.py"), "--port", str(a.port), "--host", a.host]
    if a.allow_real_execute:
        console.append("--allow-real-execute")
    log = os.path.join(RUNTIME, "console.out.log")
    before = os.path.getsize(log) if os.path.exists(log) else 0
    procs["console"] = start("console", console, a.foreground)
    okc = wait(f"http://127.0.0.1:{a.port}/", "console")
    json.dump({k: p.pid for k, p in procs.items()}, open(PIDS, "w"))
    print()
    print("local Maximo: http://127.0.0.1:8701/_admin/health  " + ("up" if okm else "DOWN"))
    print("local SAP   : http://127.0.0.1:8702/_admin/health  " + ("up" if oks else "DOWN"))
    print(f"console     : http://127.0.0.1:{a.port}/  " + ("up" if okc else "DOWN"))
    if not a.foreground:  # in the foreground the console prints its own sign-in link
        with open(log, encoding="utf-8", errors="replace") as f:
            f.seek(before)
            print("".join(line for line in f if "token=" in line), end="")
    print("CLI         : python3 -I agent/cli.py scan | review | auto      Stop: python3 run_lab.py --stop")
    if a.foreground:
        try:
            while all(p.poll() is None for p in procs.values()):
                time.sleep(2)
        except KeyboardInterrupt:
            pass
        finally:
            stop()
        sys.exit(1)


if __name__ == "__main__":
    main()
