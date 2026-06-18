#!/usr/bin/env python
"""
postmortem.py - auto-generate a structured postmortem from a resolved incident and
index it back into the L6 knowledge base (closing the read/write knowledge loop).

Self-contained: it reads the alert storm Lab 3 emits (via storm.py) from the Log
Analytics workspace, builds a time-ordered TIMELINE for one incident_id, asks a
Foundry ChatAgent to turn that timeline + a root-cause line into a structured
postmortem (title, summary, root_cause, timeline[], impact, action_items[]), then
embeds and uploads it as a new document into the L6 "aiops-knowledge" Search index.
The next grounded RCA (L6) can then retrieve this auto-postmortem.

Environment (set by the lab Step 0 bootstrap; run `az login` first):
    LAW_ID            Log Analytics workspace customer id (GUID)
    FOUNDRY_ENDPOINT  Azure OpenAI / Foundry endpoint
    CHAT_DEPLOY       chat deployment name (must support function calling)
    FOUNDRY_KEY       api key for the chat deployment
    SEARCH_ENDPOINT   Azure AI Search endpoint (the L6 service)
    SEARCH_KEY        Azure AI Search admin key
    EMBED_ENDPOINT    embeddings endpoint (Foundry)
    EMBED_KEY         embeddings api key
    EMBED_DEPLOY      embeddings deployment name (e.g. text-embedding-3-small)

All agent-framework / azure-search / azure-ai-inference imports are kept INSIDE the
functions that use them, so this module imports (and py_compiles) even where those
packages are not installed. The telemetry timeline reuses rca_agent._run_kql.
"""
import json
import os

INDEX_NAME = "aiops-knowledge"


def gather_timeline(incident_id: str = "db-failover") -> list[dict]:
    """Build the time-ordered alert timeline for one incident from the storm telemetry.

    KQL over the App Insights `traces` (AppTraces in-workspace), filtered to this
    incident's alert_storm signal, projected as ordered (time, service, severity,
    alert_name) rows. Reuses rca_agent._run_kql so there is one KQL code path."""
    from rca_agent import _run_kql

    kql = f"""
    let Alerts = AppTraces
        | where TimeGenerated > ago(60m)
            and tostring(Properties.signal_type) == "alert_storm"
            and tostring(Properties.incident_id) == "{incident_id}";
    Alerts
    | project TimeGenerated,
              service  = tostring(Properties.alert_service),
              severity = tostring(Properties.alert_severity),
              alert    = tostring(Properties.alert_name)
    | order by TimeGenerated asc
    | take 50
    """
    return _run_kql(kql)


def _root_cause_line(incident_id: str) -> str:
    """A one-line root cause for the incident, derived from the L5 RCA tools.

    We don't re-run the full agent here (that costs tokens and is nondeterministic);
    the earliest db alert plus its recent errors is the grounded root-cause signal
    the postmortem agent is asked to expand on."""
    from rca_agent import get_recent_errors

    errors = get_recent_errors("db")
    first = errors[0]["alert"] if errors else "DB failover initiated"
    return f"Primary database failover ({first}) cascaded to downstream services."


def build_postmortem(timeline: list[dict], root_cause: str) -> dict:
    """Ask a Foundry ChatAgent to turn the timeline + root cause into a structured
    postmortem. Returns a dict with title, summary, root_cause, timeline,
    impact, action_items. Factual, grounded in the timeline, no invention."""
    import asyncio
    from agent_framework import ChatAgent
    from agent_framework.azure import AzureOpenAIChatClient

    agent = ChatAgent(
        chat_client=AzureOpenAIChatClient(
            endpoint=os.environ["FOUNDRY_ENDPOINT"],
            deployment_name=os.environ["CHAT_DEPLOY"],
            api_key=os.environ["FOUNDRY_KEY"]),
        name="postmortem-writer",
        instructions=(
            "You are an SRE writing an incident postmortem. Given an incident TIMELINE "
            "(time-ordered alerts) and a ROOT-CAUSE line, produce a postmortem as STRICT "
            "JSON with exactly these fields: "
            '{"title": str, "summary": str, "root_cause": str, '
            '"timeline": [str], "impact": str, "action_items": [str]}. '
            "Be factual and concise. Every timeline entry and impact claim MUST be "
            "grounded in the provided timeline — cite the services and alerts that "
            "actually appear. Do NOT invent events, services, metrics, or owners that "
            "are not in the input. Respond ONLY with the JSON object, no prose."),
    )

    prompt = (
        "ROOT-CAUSE:\n" + root_cause + "\n\n"
        "TIMELINE (oldest first):\n" + json.dumps(timeline, default=str, indent=2)
    )

    async def _run() -> str:
        result = await agent.run(prompt)
        return result.text

    raw = asyncio.run(_run())
    return json.loads(raw)


def write_to_index(postmortem: dict, doc_id: str = "PM-AUTO-001") -> dict:
    """Embed the postmortem text and upload it as a new document into the L6
    'aiops-knowledge' Search index, so future grounded RCAs can retrieve it.

    Reuses the L6 SearchClient + embeddings pattern. The new doc is tagged
    category 'postmortem' and source 'auto/<doc_id>' (provenance: auto-generated)."""
    from azure.core.credentials import AzureKeyCredential
    from azure.ai.inference import EmbeddingsClient
    from azure.search.documents import SearchClient

    title = postmortem.get("title", "Auto-generated postmortem")
    body_parts = [
        postmortem.get("summary", ""),
        "Root cause: " + postmortem.get("root_cause", ""),
        "Timeline: " + "; ".join(postmortem.get("timeline", [])),
        "Impact: " + postmortem.get("impact", ""),
        "Action items: " + "; ".join(postmortem.get("action_items", [])),
    ]
    content = "\n".join(p for p in body_parts if p)

    emb = EmbeddingsClient(
        endpoint=os.environ["EMBED_ENDPOINT"],
        credential=AzureKeyCredential(os.environ["EMBED_KEY"]))
    vec = emb.embed(input=[title + "\n" + content],
                    model=os.environ["EMBED_DEPLOY"]).data[0].embedding

    doc = {
        "id": doc_id,
        "title": title,
        "content": content,
        "source": f"auto/{doc_id}",       # provenance: auto-generated, not human-authored
        "category": "postmortem",
        "contentVector": vec,
    }

    sc = SearchClient(os.environ["SEARCH_ENDPOINT"], INDEX_NAME,
                      AzureKeyCredential(os.environ["SEARCH_KEY"]))
    sc.upload_documents([doc])
    return doc


def main():
    import argparse

    ap = argparse.ArgumentParser(description="Auto-generate and index an incident postmortem.")
    ap.add_argument("--incident", default="db-failover", help="incident_id to summarize")
    ap.add_argument("--doc-id", default="PM-AUTO-001", help="id for the new index document")
    ap.add_argument("--no-index", action="store_true",
                    help="generate and print only; do not write back to the search index")
    args = ap.parse_args()

    timeline = gather_timeline(args.incident)
    if not timeline:
        print(f"No timeline rows for incident '{args.incident}'. "
              "Run storm.py and allow 2-5 min for ingestion, then retry.")
        return

    root_cause = _root_cause_line(args.incident)
    postmortem = build_postmortem(timeline, root_cause)
    print(json.dumps(postmortem, indent=2))

    if not args.no_index:
        doc = write_to_index(postmortem, args.doc_id)
        print(f"\nIndexed postmortem '{doc['id']}' (category={doc['category']}, "
              f"source={doc['source']}) into '{INDEX_NAME}'.")


if __name__ == "__main__":
    main()
