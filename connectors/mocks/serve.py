#!/usr/bin/env python3
"""Start the connector mocks in one process: supplier catalog on :8703 and the draft-only Graph mailbox on :8704. Ctrl+C stops both.

  python -I connectors/mocks/serve.py [--catalog-port 8703] [--graph-port 8704]
The Maximo event publisher is a client, not a server: python -I connectors/mocks/maximo_events.py --wonum WO-10231"""
import argparse
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from connectors.mocks import graph_drafts, supplier_catalog  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--catalog-port", type=int, default=8703)
    ap.add_argument("--graph-port", type=int, default=8704)
    a = ap.parse_args()
    servers = [supplier_catalog.make_server(a.catalog_port), graph_drafts.make_server(a.graph_port)]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    print(f"supplier catalog http://127.0.0.1:{a.catalog_port}  graph drafts http://127.0.0.1:{a.graph_port}", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
