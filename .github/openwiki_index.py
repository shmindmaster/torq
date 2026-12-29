"""Rebuild OpenWiki source navigation from the tracked Git tree. Python 3.10+."""
from pathlib import Path
from collections import defaultdict
from urllib.parse import quote
import argparse, hashlib, re, subprocess

def inventory():
    raw = subprocess.check_output(["git", "ls-tree", "-rz", "HEAD"])
    result = {}
    for row in raw.split(b"\0"):
        if not row:
            continue
        meta, path = row.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if mode in (b"100644", b"100755"):
            result[path.decode()] = oid.decode()
    return result

def category(f):
    if re.search(r"(^|/)(?:node_modules|vendor|dist|build|coverage|fixtures?|artifacts?|evidence|data|generated|archive|assets|private|snapshots?|openwiki)(/|$)|secret|credential|\.env|\.min\.", f, re.I):
        return
    if not re.fullmatch(r"[a-zA-Z0-9_/@.\[\]+()-]+", f):
        return
    if f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml")):
        return "Delivery"
    if re.search(r"(?:^|/)(?:package.json|pyproject.toml|Cargo.toml|go.mod|Dockerfile|Makefile|wrangler.toml|wrangler.jsonc|requirements.txt|README.md|AGENTS.md|CLAUDE.md)$", f):
        return "Project files"
    if not re.search(r"\.(?:tsx?|jsx?|[cm]js|py|go|rs|java|kt|swift|cs|rb|php|vue|sh|ps1|sql|tf|dart|graphql|prisma|svelte|scala|cpp|c|h|html|css|mdx?)$", f, re.I):
        return
    for title, pattern in [
        ("Tests", r"(^|[./_-])(__tests__|tests?|specs?|e2e|evals?)([./_-]|$)"),
        ("Operations", r"deploy|release|runbook|rollback|restore|infra/|recovery"),
        ("Documentation", r"\.mdx?$"),
        ("Access", r"auth|permission|access|isolation|tenant|session"),
        ("Storage", r"migration|schema|database|storage|\.sql$|/db/"),
        ("Models", r"bedrock|anthropic|openai|gemini|prompt|llm|embedding|retriev"),
        ("Interfaces", r"route|endpoint|controller|handler|/api/")]:
        if re.search(pattern, f, re.I):
            return title
    return "Implementation"

def render(tree, wiki):
    rows = defaultdict(lambda: defaultdict(list))
    prefix = wiki.parent.as_posix()
    depth = len(wiki.parts)
    for f, sha in sorted(tree.items()):
        if prefix != "." and prefix != "agent-docs" and not f.startswith(prefix + "/"):
            continue
        kind = category(f)
        if not kind:
            continue
        parts = f.split("/")
        name = parts[0] if len(parts)>1 else "Root"
        for i, part in enumerate(parts[:-2]):
            if part in {"apps","packages","services","workers","clients","functions"}:
                name = "/".join(parts[:i+2])
                break
        rows[name][kind].append((f,sha))
    lines = ["---","type: guide","title: Source and test index","description: Tracked implementation, checks and operating documentation by area.","---","","# Source and test index","","[Wiki home](index.md)","","Use the area and test links together. Categories follow path names. Fingerprints cover all matched Git blobs in each row, including files beyond the examples. They identify changes, not passing tests or deployed state.",""]
    for name, kinds in sorted(rows.items()):
        lines += ["## "+name,"","| Area | Files | Entry points | Fingerprint |","|---|---:|---|---|"]
        for kind, files in sorted(kinds.items()):
            digest = hashlib.sha256(repr(files).encode()).hexdigest()[:16]
            first = sorted(files, key=lambda item:(not bool(re.search(r"(^|/)(main|app|index|server|README|package|pyproject)\.",item[0])),item[0].count("/"),len(item[0]),item[0]))[:5]
            links = ["[`"+f+"`]("+("../"*depth)+quote(f)+")" for f,_ in first]
            lines.append(f"| {kind} | {len(files)} | {' · '.join(links)} | `{digest}` |")
        lines.append("")
    lines += ["## Maintenance","","Run `python3 .github/openwiki_index.py` after committing source changes. Use `--check` to detect drift. Review the affected narrative pages against the implementation and tests when a fingerprint changes. This index covers tracked source, tests, docs and delivery files. It excludes datasets, generated assets and private evidence."]
    return "\n".join(lines)+"\n"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    check = ap.parse_args().check
    tree = inventory()
    roots = sorted(Path(f).parent for f in tree if f.endswith("openwiki/index.md") and Path(f).parent.name=="openwiki")
    if not roots:
        raise SystemExit("Missing OpenWiki root")
    stale = 0
    for root in roots:
        target = root/"source-index.md"
        home = root/"index.md"
        if target.is_symlink() or home.is_symlink() or root.resolve()!=root.absolute():
            raise SystemExit("Unexpected wiki path")
        nav = home.read_text(encoding="utf8")
        if "(source-index.md)" not in nav:
            nav = nav.rstrip()+"\n\n## Source verification\n\n- [Source and test index](source-index.md)\n"
        for file, text in [(target,render(tree,root)),(home,nav)]:
            if not file.exists() or file.read_text(encoding="utf8")!=text:
                stale += 1
                if not check:
                    file.write_bytes(text.encode())
    print(f"{len(roots)} wiki roots, {stale} files {'stale' if check else 'updated'}")
    if check and stale:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
