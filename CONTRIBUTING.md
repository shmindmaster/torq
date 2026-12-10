# Contributing to Torq

Thanks for helping. Bug reports with the steps that reproduce them, and small focused fixes, are the most useful things you can send.

If Torq saves you time, a star helps other developers find it.

## Run it and test it

```bash
./run_lab.sh                                         # bundled SAP and Maximo services and the console on :8765
python3 -I tests/test_e2e.py                         # end-to-end, on its own bundled servers and free ports
python3 -I -m unittest discover -s tests -p "test_*.py"
```

Needs Python 3.13+ and `pip install requests`. The product UI in `web/` needs Node 24 (`npm ci`, then `npm run dev`).

## Ground rules

- Keep the agent core to the standard library plus `requests`.
- Writes stay behind the approval gate and dry run by default. Do not add a path that writes to a real system without a named approval.
- Credentials come from environment variables only. Never commit a secret, a real hostname or client data.
- Explain the change and the commands you ran in your pull request.

By contributing you agree your work is licensed under Apache-2.0 (see `LICENSE`).
