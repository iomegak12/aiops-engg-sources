"""Semantic incident/ticket dedup (Block C · Lab 8b).

Embeds incident texts, stores them in an in-memory vector store, and detects when
a NEW incident describes the SAME underlying problem as an existing ticket using
nearest-neighbour cosine similarity. Wires the result into the L8 MCP ticket flow
as create_ticket_with_dedup: a duplicate is LINKED instead of opening a new ticket.

Run:  python dedup.py
Env:  EMBED_ENDPOINT, EMBED_KEY, EMBED_DEPLOY  (Azure AI Foundry / Azure OpenAI embedding deployment)
"""

import os
import json
import numpy as np

# In-memory vector store: list of (ticket_id, text, vector).
# Production-scale alternative: back this with the L6 Azure AI Search index.
_STORE: list[tuple[str, str, np.ndarray]] = []

# Reuse ticket_server.create_ticket semantics (INC-id, in-memory _TICKETS).
_TICKETS: dict[str, dict] = {}
_SEQ = {"n": 3000}


def _embed(texts: list[str]) -> np.ndarray:
    """Embed a list of texts with the Azure AI Foundry embedding deployment.

    The azure-ai-inference import is function-local so this file py_compiles and
    imports without the package installed (same EmbeddingsClient pattern as L4/L6).
    """
    from azure.ai.inference import EmbeddingsClient
    from azure.core.credentials import AzureKeyCredential

    client = EmbeddingsClient(
        endpoint=os.environ["EMBED_ENDPOINT"],
        credential=AzureKeyCredential(os.environ["EMBED_KEY"]),
    )
    resp = client.embed(input=texts, model=os.environ["EMBED_DEPLOY"])
    return np.array([d.embedding for d in resp.data])


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two 1-D vectors."""
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
    return float(np.dot(a, b) / denom)


def load_sample_incidents(path: str = "data/sample_incidents.json") -> list[dict]:
    """Load the self-contained sample incident set."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_store(incidents: list[dict]) -> None:
    """Embed each incident text and populate the in-memory vector store."""
    texts = [inc["text"] for inc in incidents]
    vecs = _embed(texts)
    for inc, vec in zip(incidents, vecs):
        _STORE.append((inc["id"], inc["text"], vec))


def find_duplicate(text: str, threshold: float = 0.85) -> dict | None:
    """Return the best matching stored incident if cosine similarity >= threshold, else None.

    threshold is the precision/recall dial: too low merges distinct incidents
    (dangerous — masks a real second incident); too high misses real duplicates
    (ticket spam). Same tradeoff as L4's min_cluster_size.
    """
    if not _STORE:
        return None
    qvec = _embed([text])[0]
    best_id, best_text, best_score = None, None, -1.0
    for tid, ttext, vec in _STORE:
        score = _cosine(qvec, vec)
        if score > best_score:
            best_id, best_text, best_score = tid, ttext, score
    if best_score >= threshold:
        return {"ticket": best_id, "text": best_text, "score": round(best_score, 4)}
    return None


def _create_ticket(title: str, severity: str = "Sev2") -> dict:
    """Open an incident ticket (SIMULATED) — reuses ticket_server.create_ticket semantics."""
    _SEQ["n"] += 1
    tid = f"INC-{_SEQ['n']}"
    _TICKETS[tid] = {"id": tid, "title": title, "severity": severity, "status": "open"}
    return _TICKETS[tid]


def create_ticket_with_dedup(title: str, severity: str = "Sev2", threshold: float = 0.85) -> dict:
    """Dedup-before-create wrapper around the L8 MCP create_ticket.

    Calls find_duplicate first. If an existing ticket describes the same problem,
    LINK to it ({"status":"linked", ...}) instead of opening a duplicate. Otherwise
    create a new ticket, add it to the vector store, and return it.
    """
    match = find_duplicate(title, threshold=threshold)
    if match is not None:
        return {"status": "linked", "ticket": match["ticket"], "score": match["score"]}
    ticket = _create_ticket(title, severity)
    # Add the brand-new ticket to the store so later incidents can dedup against it.
    vec = _embed([title])[0]
    _STORE.append((ticket["id"], title, vec))
    return {"status": "created", "ticket": ticket["id"]}


def _demo() -> None:
    """Feed the 3 db-failover phrasings + 2 distinct incidents; expect 1 new db ticket,
    2 links, then 2 more new tickets (3 created, 2 linked)."""
    incidents = load_sample_incidents()
    print(f"Loaded {len(incidents)} sample incidents.")
    for inc in incidents:
        result = create_ticket_with_dedup(inc["text"])
        print(f"{inc['id']:<10} {result['status']:<8} -> {result.get('ticket')}  ({inc['text']})")
    created = sum(1 for _ in _TICKETS)
    print(f"\nTickets created: {created}")


if __name__ == "__main__":
    _demo()
