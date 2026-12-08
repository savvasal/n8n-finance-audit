#!/usr/bin/env python3
"""Audit downloaded n8n finance workflows for error handling, approval gates, and external writes."""

import csv
import json
import os
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MANIFEST_PATH = os.path.join(BASE_DIR, "manifest.json")
RAW_DIR = os.path.join(BASE_DIR, "raw")
RESULTS_CSV = os.path.join(BASE_DIR, "results.csv")

AI_NODE_RE = re.compile(
    r"(langchain|openai|anthropic|gemini|mistral|groq|ollama|cohere|huggingface|lmchat|agent|documentunderstanding|analyzedoc|vlmrun|ldxhub)",
    re.I,
)
AI_HTTP_RE = re.compile(
    r"(openai|anthropic|generativelanguage|gemini|mistral|openrouter|analyzedoc|ldxhub|vlmrun|llamaparse|mindee|veryfi|ocr\.space|documentai|dumplingai)",
    re.I,
)
APPROVAL_NAME_RE = re.compile(r"\b(approv\w*|human|hitl|review manually|manual verification)\b", re.I)
VALIDATION_NAME_RE = re.compile(
    r"\b(validat\w*|verif\w*|schema|confidence|threshold|token limit|check for errors?|check ocr|check invalid)\b",
    re.I,
)
ERROR_DOC_RE = re.compile(r"\b(error\s*workflow|error\s*handler|error\s*trigger|on\s*error|error\s*handling|dead\s*letter)\b", re.I)

LEDGER_WRITE_NODES = {
    "n8n-nodes-base.googleSheets",
    "n8n-nodes-base.microsoftExcel",
    "n8n-nodes-base.airtable",
    "n8n-nodes-base.notion",
    "n8n-nodes-base.postgres",
    "n8n-nodes-base.mySql",
    "n8n-nodes-base.microsoftSql",
    "n8n-nodes-base.quickbooks",
    "n8n-nodes-base.xero",
    "n8n-nodes-base.zohoBooks",
    "n8n-nodes-base.sap",
    "n8n-nodes-base.stripe",
    "n8n-nodes-base.hubspot",
    "n8n-nodes-base.salesforce",
}

COMMS_WRITE_NODES = {
    "n8n-nodes-base.gmail",
    "n8n-nodes-base.microsoftOutlook",
    "n8n-nodes-base.emailSend",
    "n8n-nodes-base.slack",
    "n8n-nodes-base.telegram",
    "n8n-nodes-base.whatsApp",
}


def has_error_connection(connections: dict) -> bool:
    """Return True if any node explicitly routes a dedicated 'error' output branch."""
    for conn_map in connections.values():
        if not isinstance(conn_map, dict):
            continue
        if conn_map.get("error"):
            return True
    return False


def audit_workflow(item: dict) -> dict | None:
    """Inspect a single downloaded workflow JSON and return audit metrics."""
    wid = item["id"]
    raw_path = os.path.join(RAW_DIR, f"{wid}.json")
    if not os.path.exists(raw_path):
        return None

    with open(raw_path, encoding="utf-8") as f:
        payload = json.load(f)

    meta = payload.get("workflow", payload)
    wf = meta.get("workflow", {})
    nodes = wf.get("nodes", [])
    connections = wf.get("connections", {})
    settings = wf.get("settings", {}) or {}

    has_error_workflow = bool(settings.get("errorWorkflow"))
    has_error_trigger = any(n.get("type") == "n8n-nodes-base.errorTrigger" for n in nodes)

    node_on_error = []
    node_continue_error_output = []
    node_continue_regular_output = []
    node_continue_on_fail = []
    node_retry = []
    ai_nodes = []
    ledger_nodes = []
    comms_nodes = []
    approval_signals = []
    validation_nodes = []

    for n in nodes:
        ntype = n.get("type", "")
        nname = n.get("name", "")
        params = n.get("parameters", {}) or {}

        if n.get("onError") in ("continueErrorOutput", "continueRegularOutput"):
            node_on_error.append(nname)
        if n.get("onError") == "continueErrorOutput":
            node_continue_error_output.append(nname)
        elif n.get("onError") == "continueRegularOutput":
            node_continue_regular_output.append(nname)
        if n.get("continueOnFail") is True:
            node_continue_on_fail.append(nname)
        if n.get("retryOnFail") is True:
            node_retry.append(nname)

        if AI_NODE_RE.search(ntype):
            ai_nodes.append(ntype)
        elif ntype == "n8n-nodes-base.httpRequest":
            url_and_name = f"{nname} {params.get('url', '')}"
            if AI_HTTP_RE.search(url_and_name):
                ai_nodes.append(f"http:{nname}")

        if ntype in ("n8n-nodes-base.code", "n8n-nodes-base.if", "n8n-nodes-base.switch") and VALIDATION_NAME_RE.search(nname):
            validation_nodes.append(nname)

        op = str(params.get("operation", "")).lower()
        res = str(params.get("resource", "")).lower()

        if ntype in LEDGER_WRITE_NODES and op not in ("get", "getall", "search", "read", "list", ""):
            ledger_nodes.append(f"{ntype.split('.')[-1]}:{op}")
        elif ntype in LEDGER_WRITE_NODES and op == "":
            ledger_nodes.append(f"{ntype.split('.')[-1]}:default")

        if ntype in COMMS_WRITE_NODES and op in ("send", "sendandwait", "create", "post", "reply", ""):
            comms_nodes.append(f"{ntype.split('.')[-1]}:{op or 'default'}")

        if op == "sendandwait":
            approval_signals.append(f"sendAndWait:{nname}")
        elif ntype == "n8n-nodes-base.wait" and str(params.get("resume", "")).lower() in ("webhook", "form"):
            approval_signals.append(f"wait:{nname}")
        elif APPROVAL_NAME_RE.search(nname) and ntype not in ("n8n-nodes-base.stickyNote",):
            approval_signals.append(f"name:{nname}")

    any_error_handling = (
        has_error_workflow
        or has_error_trigger
        or bool(node_on_error)
        or bool(node_continue_on_fail)
        or has_error_connection(connections)
    )

    desc = meta.get("description") or ""
    mentions_error_in_docs = bool(ERROR_DOC_RE.search(desc))
    raw_nodes_str = json.dumps(nodes)

    has_parser = any("outputParser" in (n.get("type") or "") for n in nodes) or "json_schema" in raw_nodes_str.lower()
    has_if = any(n.get("type") in ("n8n-nodes-base.if", "n8n-nodes-base.switch", "n8n-nodes-base.filter") for n in nodes)
    has_dedup = any((n.get("parameters") or {}).get("operation") == "appendOrUpdate" for n in nodes) or bool(
        re.search(r"(duplicate|dedup|already exists|unique key|invoice_number|invoice number)", raw_nodes_str, re.I)
    )
    has_draft = any(n.get("type") == "n8n-nodes-base.gmail" and (n.get("parameters") or {}).get("resource") == "draft" for n in nodes)
    has_thresh = bool(re.search(r"(confidence|threshold|amount\s*[<>]=?|total\s*[<>]=?)", raw_nodes_str, re.I))
    has_notify = any(
        n.get("type") in ("n8n-nodes-base.slack", "n8n-nodes-base.telegram")
        and (n.get("parameters") or {}).get("operation") in (None, "send", "post", "sendMessage")
        for n in nodes
    )
    created_at = (meta.get("createdAt") or item.get("createdAt") or "")[:10]

    return {
        "id": wid,
        "name": item["name"],
        "created_at": created_at,
        "totalViews": meta.get("totalViews", item.get("totalViews_search", 0)),
        "recentViews": meta.get("recentViews", 0),
        "node_count": len([n for n in nodes if n.get("type") != "n8n-nodes-base.stickyNote"]),
        "uses_ai": bool(ai_nodes),
        "has_error_workflow": has_error_workflow,
        "has_error_trigger": has_error_trigger,
        "has_node_on_error": bool(node_on_error),
        "has_continue_error_output": bool(node_continue_error_output),
        "has_continue_regular_output": bool(node_continue_regular_output),
        "has_continue_on_fail": bool(node_continue_on_fail),
        "has_retry_on_fail": bool(node_retry),
        "any_error_handling": any_error_handling,
        "mentions_error_in_docs": mentions_error_in_docs,
        "has_validation_node": bool(validation_nodes),
        "structured_output_parser": has_parser,
        "dedup_or_append_or_update": has_dedup,
        "amount_or_confidence_check": has_thresh,
        "if_or_switch_branch": has_if,
        "gmail_draft": has_draft,
        "slack_or_telegram_notify": has_notify,
        "has_approval_signal": bool(approval_signals),
        "approval_signals": "; ".join(approval_signals),
        "ledger_writes": "; ".join(sorted(set(ledger_nodes))),
        "comms_writes": "; ".join(sorted(set(comms_nodes))),
        "url": item["url"],
    }


def main() -> None:
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)

    rows = [r for item in manifest if (r := audit_workflow(item)) is not None]
    if not rows:
        print("No downloaded workflows found in raw/. Run fetch_templates.py first.")
        return

    fieldnames = list(rows[0].keys())
    with open(RESULTS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    total = len(rows)
    ai_count = sum(1 for r in rows if r["uses_ai"])
    err_any = sum(1 for r in rows if r["any_error_handling"])
    err_wf = sum(1 for r in rows if r["has_error_workflow"])
    err_trig = sum(1 for r in rows if r["has_error_trigger"])
    err_node = sum(1 for r in rows if r["has_node_on_error"] or r["has_continue_on_fail"])
    err_branch_only = sum(1 for r in rows if r["has_continue_error_output"])
    err_regular_only = sum(
        1 for r in rows if r["has_continue_regular_output"] and not r["has_continue_error_output"]
    )
    err_legacy_continue = sum(1 for r in rows if r["has_continue_on_fail"])
    retry_cnt = sum(1 for r in rows if r["has_retry_on_fail"])
    retry_ledger_no_dedup = sum(
        1 for r in rows if r["has_retry_on_fail"] and r["ledger_writes"] and not r["dedup_or_append_or_update"]
    )
    err_docs_cnt = sum(1 for r in rows if r["mentions_error_in_docs"])
    val_cnt = sum(1 for r in rows if r["has_validation_node"])
    approval_cnt = sum(1 for r in rows if r["has_approval_signal"])
    send_and_wait = sum(1 for r in rows if "sendAndWait:" in r["approval_signals"])
    parser_cnt = sum(1 for r in rows if r["structured_output_parser"])
    dedup_cnt = sum(1 for r in rows if r["dedup_or_append_or_update"])
    thresh_cnt = sum(1 for r in rows if r["amount_or_confidence_check"])
    if_cnt = sum(1 for r in rows if r["if_or_switch_branch"])
    draft_cnt = sum(1 for r in rows if r["gmail_draft"])
    notify_cnt = sum(1 for r in rows if r["slack_or_telegram_notify"])

    print(f"Audited {total} workflows -> {RESULTS_CSV}")
    print(f"  Uses AI/OCR nodes:          {ai_count}/{total} ({ai_count/total:.1%})")
    print(f"  ANY error handling:         {err_any}/{total} ({err_any/total:.1%})")
    print(f"    - settings.errorWorkflow: {err_wf}/{total} ({err_wf/total:.1%})")
    print(f"    - Error Trigger node:     {err_trig}/{total} ({err_trig/total:.1%})")
    print(f"    - Node onError/continue:  {err_node}/{total} ({err_node/total:.1%})")
    print(f"      * continueErrorOutput:  {err_branch_only}/{total} ({err_branch_only/total:.1%})")
    print(f"      * continueRegular only: {err_regular_only}/{total} ({err_regular_only/total:.1%})")
    print(f"      * continueOnFail:       {err_legacy_continue}/{total} ({err_legacy_continue/total:.1%})")
    print(f"  Retry on fail configured:   {retry_cnt}/{total} ({retry_cnt/total:.1%})")
    print(f"    - Retry + write, no dedup:{retry_ledger_no_dedup}/{total} ({retry_ledger_no_dedup}/{retry_cnt} of retried)")
    print(f"  Mentions error in docs:     {err_docs_cnt}/{total} ({err_docs_cnt/total:.1%})")
    print(f"  Domain validation node:     {val_cnt}/{total} ({val_cnt/total:.1%})")
    print(f"  Structured output parser:   {parser_cnt}/{total} ({parser_cnt/total:.1%})")
    print(f"  Dedup / appendOrUpdate:     {dedup_cnt}/{total} ({dedup_cnt/total:.1%})")
    print(f"  Amount / confidence check:  {thresh_cnt}/{total} ({thresh_cnt/total:.1%})")
    print(f"  IF / Switch / Filter node:  {if_cnt}/{total} ({if_cnt/total:.1%})")
    print(f"  Gmail draft (soft HITL):    {draft_cnt}/{total} ({draft_cnt/total:.1%})")
    print(f"  Slack / Telegram notify:    {notify_cnt}/{total} ({notify_cnt/total:.1%})")
    print(f"  Approval / HITL signal:     {approval_cnt}/{total} ({approval_cnt/total:.1%})")
    print(f"    - Explicit sendAndWait:   {send_and_wait}/{total} ({send_and_wait/total:.1%})")


    def print_segment(label: str, subset: list[dict]) -> None:
        n = len(subset)
        if not n:
            return
        e_any = sum(1 for r in subset if r["any_error_handling"])
        r_cnt = sum(1 for r in subset if r["has_retry_on_fail"])
        d_cnt = sum(1 for r in subset if r["mentions_error_in_docs"])
        v_cnt = sum(1 for r in subset if r["has_validation_node"])
        p_cnt = sum(1 for r in subset if r["structured_output_parser"])
        dd_cnt = sum(1 for r in subset if r["dedup_or_append_or_update"])
        h_cnt = sum(1 for r in subset if r["has_approval_signal"] or r["gmail_draft"])
        print(
            f"  [{label:<13} n={n:>2}] err={e_any}/{n} ({e_any/n:.1%}) | retry={r_cnt}/{n} ({r_cnt/n:.1%}) | "
            f"docs={d_cnt}/{n} ({d_cnt/n:.1%}) | val={v_cnt}/{n} ({v_cnt/n:.1%}) | "
            f"parser={p_cnt}/{n} ({p_cnt/n:.1%}) | dedup={dd_cnt}/{n} ({dd_cnt/n:.1%}) | HITL+draft={h_cnt}/{n} ({h_cnt/n:.1%})"
        )

    print("\nBreakdown by AI/OCR vs. Deterministic:")
    print_segment("AI / OCR", [r for r in rows if r["uses_ai"]])
    print_segment("Deterministic", [r for r in rows if not r["uses_ai"]])


if __name__ == "__main__":
    main()
