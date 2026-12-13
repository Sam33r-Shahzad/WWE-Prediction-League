#!/usr/bin/env python3
"""Static checks for workflows/*.json before importing them into n8n.

    python3 scripts/validate_workflows.py

Checks: valid JSON, required keys, unique UUID node ids and names, every
connection targets an existing node, node types on the allow-list, no
secret-looking strings, and (if Node.js is installed) that every Code node's
JavaScript parses. Exits non-zero on any failure.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_DIR = ROOT / "workflows"

ALLOWED_TYPES = {
    # core node types named in the intent
    "n8n-nodes-base.scheduleTrigger",
    "n8n-nodes-base.supabase",
    "n8n-nodes-base.discord",
    "n8n-nodes-base.formTrigger",
    "n8n-nodes-base.httpRequest",
    "n8n-nodes-base.code",
    # plumbing (spec §5)
    "n8n-nodes-base.if",
    "n8n-nodes-base.set",
    "n8n-nodes-base.splitInBatches",
    "n8n-nodes-base.splitOut",
    "n8n-nodes-base.noOp",
    "n8n-nodes-base.form",
    "n8n-nodes-base.webhook",
    "n8n-nodes-base.respondToWebhook",
    "n8n-nodes-base.stickyNote",
    # LLM step (spec §5.3)
    "@n8n/n8n-nodes-langchain.chainLlm",
    "@n8n/n8n-nodes-langchain.lmChatOpenAi",
    "@n8n/n8n-nodes-langchain.outputParserStructured",
}
REQUIRED_TOP = ("name", "nodes", "connections", "settings", "active", "pinData")
REQUIRED_NODE = ("id", "name", "type", "typeVersion", "position", "parameters")
CONNECTION_KINDS = {"main", "ai_languageModel", "ai_outputParser"}

SECRET_PATTERNS = [
    re.compile(r"sk-or-v1-[A-Za-z0-9]{20,}"),                       # OpenRouter key
    re.compile(r"sk-[A-Za-z0-9]{32,}"),                             # OpenAI-style key
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\."),      # JWT (Supabase keys)
    re.compile(r"discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]{20,}"),
]


def check_js(code_nodes: list[tuple[str, str]]) -> list[str]:
    node = shutil.which("node")
    if not node:
        print("  (node not found: skipping Code-node syntax check)")
        return []
    errors = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, js in code_nodes:
            # n8n runs Code-node bodies inside an async function.
            path = Path(tmp) / "node.js"
            path.write_text(f"(async function () {{\n{js}\n}});\n")
            res = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            if res.returncode != 0:
                lines = res.stderr.strip().splitlines()
                detail = next((ln for ln in lines if "Error" in ln), lines[-1] if lines else "syntax error")
                errors.append(f"Code node '{name}' has a JavaScript syntax error: {detail}")
    return errors


def validate(path: Path) -> list[str]:
    errors: list[str] = []
    raw = path.read_text()
    try:
        wf = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [f"invalid JSON: {exc}"]

    errors += [f"missing top-level key '{k}'" for k in REQUIRED_TOP if k not in wf]
    nodes = wf.get("nodes", [])
    names: set[str] = set()
    ids: set[str] = set()
    code_nodes = []

    for n in nodes:
        label = n.get("name", "<unnamed>")
        errors += [f"node '{label}' missing '{k}'" for k in REQUIRED_NODE if k not in n]
        try:
            uuid.UUID(str(n.get("id")))
        except ValueError:
            errors.append(f"node '{label}' id is not a UUID")
        if n.get("id") in ids:
            errors.append(f"duplicate node id {n.get('id')}")
        if label in names:
            errors.append(f"duplicate node name '{label}'")
        ids.add(n.get("id"))
        names.add(label)
        if n.get("type") not in ALLOWED_TYPES:
            errors.append(f"node '{label}' has non-allowed type {n.get('type')}")
        if n.get("type") in {"n8n-nodes-base.webhook", "n8n-nodes-base.formTrigger", "n8n-nodes-base.form"} \
                and not n.get("webhookId"):
            errors.append(f"node '{label}' needs a webhookId")
        if n.get("type") == "n8n-nodes-base.code":
            code_nodes.append((label, n["parameters"].get("jsCode", "")))

    for src, kinds in wf.get("connections", {}).items():
        if src not in names:
            errors.append(f"connection from unknown node '{src}'")
        for kind, outputs in kinds.items():
            if kind not in CONNECTION_KINDS:
                errors.append(f"unknown connection type '{kind}' from '{src}'")
            for targets in outputs:
                for t in targets:
                    if t.get("node") not in names:
                        errors.append(f"connection '{src}' -> unknown node '{t.get('node')}'")

    # every non-trigger, non-sticky node should have an incoming connection
    incoming = {t["node"] for kinds in wf.get("connections", {}).values()
                for outputs in kinds.values() for targets in outputs for t in targets}
    sources = set(wf.get("connections", {}))
    for n in nodes:
        t = n.get("type", "")
        if t.endswith(("Trigger", ".webhook", ".stickyNote")) or "scheduleTrigger" in t:
            continue
        if n["name"] not in incoming and n["name"] not in sources:
            errors.append(f"node '{n['name']}' is not connected")

    for pat in SECRET_PATTERNS:
        if pat.search(raw):
            errors.append(f"possible secret matching /{pat.pattern}/")

    errors += check_js(code_nodes)
    return errors


def main() -> int:
    files = sorted(WORKFLOW_DIR.glob("*.json"))
    if not files:
        print(f"No workflow files in {WORKFLOW_DIR}")
        return 1
    failed = False
    for f in files:
        print(f"{f.name}")
        errs = validate(f)
        if errs:
            failed = True
            for e in errs:
                print(f"  FAIL {e}")
        else:
            wf = json.loads(f.read_text())
            print(f"  ok   {len(wf['nodes'])} nodes")
    print("\nAll workflows valid." if not failed else "\nValidation failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
