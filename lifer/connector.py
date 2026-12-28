"""Pinecone, reached through the Sprites connector gateway.

The key never touches this machine. The gateway holds the credential and
adds it to the outgoing request, so the agent only ever speaks to
`sprite.internal`. The documented path is

    http://sprite.internal/v1/gateway/<provider>/<connection_id>/<path>

and the connection id is not optional, so it is read from the environment
and the whole connector stays switched off until it is set. Everything here
degrades to a no-op without it, so the agent still runs on a laptop with no
Sprite anywhere.

Pinecone has two surfaces. Embeddings come from the control plane at
api.pinecone.io; vectors go to the index's own host. Which provider slugs
the gateway exposes for those is decided when the connector is created, so
both are configurable, and `python3 -m lifer.connector` prints what the
gateway actually offers before anything is made to depend on it.
"""
import json, os, sys, urllib.request

GATEWAY = os.environ.get("SPRITE_GATEWAY", "http://sprite.internal/v1/gateway")
CONNECTION = os.environ.get("PINECONE_CONNECTION", "")
CONTROL_PROVIDER = os.environ.get("PINECONE_PROVIDER", "pinecone")
DATA_PROVIDER = os.environ.get("PINECONE_DATA_PROVIDER", "pinecone-data")
NAMESPACE = os.environ.get("PINECONE_NAMESPACE", "lifer")
MODEL = os.environ.get("PINECONE_EMBED_MODEL", "multilingual-e5-large")
TIMEOUT = int(os.environ.get("PINECONE_TIMEOUT", "120"))


def available():
    """The connector is on only when it has been told which connection to use."""
    return bool(CONNECTION)


def _url(provider, path):
    return f"{GATEWAY}/{provider}/{CONNECTION}{path}"


def _call(provider, path, payload):
    req = urllib.request.Request(
        _url(provider, path), data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode())


def offered():
    """What the gateway will let this Sprite reach."""
    try:
        with urllib.request.urlopen(f"{GATEWAY}/list", timeout=15) as resp:
            return json.loads(resp.read().decode())
    except Exception as exc:                          # noqa: BLE001
        return {"error": str(exc)}


def embed(texts, input_type="passage"):
    if not texts:
        return []
    out = _call(CONTROL_PROVIDER, "/embed",
                {"model": MODEL,
                 "parameters": {"input_type": input_type, "truncate": "END"},
                 "inputs": [{"text": t[:8000]} for t in texts]})
    return [row["values"] for row in out.get("data", [])]


def remember(items):
    """items: [{id, text, metadata}]. The agent's memory of its own evidence.

    A failure here never ends the day's work: the SQLite file is the agent's
    real memory, and this is the copy it can search by meaning.
    """
    if not available() or not items:
        return 0
    try:
        vectors = embed([i["text"] for i in items])
        _call(DATA_PROVIDER, "/vectors/upsert",
              {"namespace": NAMESPACE,
               "vectors": [{"id": i["id"], "values": v, "metadata": i.get("metadata", {})}
                           for i, v in zip(items, vectors)]})
        return len(items)
    except Exception as exc:                          # noqa: BLE001
        print(f"connector: could not store evidence: {exc}", file=sys.stderr)
        return 0


def recall(question, top_k=8):
    """Has this agent seen anything like this before, in any year of its life?"""
    if not available():
        return []
    try:
        vector = embed([question], input_type="query")[0]
        out = _call(DATA_PROVIDER, "/query",
                    {"namespace": NAMESPACE, "vector": vector,
                     "topK": top_k, "includeMetadata": True})
        return [{"score": m["score"], "metadata": m.get("metadata", {})}
                for m in out.get("matches", [])]
    except Exception as exc:                          # noqa: BLE001
        print(f"connector: could not recall: {exc}", file=sys.stderr)
        return []


if __name__ == "__main__":
    print("gateway:        ", GATEWAY)
    print("connection id:  ", CONNECTION or "(unset, connector is off)")
    print("control / data: ", CONTROL_PROVIDER, "/", DATA_PROVIDER)
    print("gateway offers: ", json.dumps(offered(), indent=2)[:2000])
    if available():
        print("round trip:     ", remember([
            {"id": "selftest", "text": "connector self test",
             "metadata": {"kind": "selftest"}}]), "item(s) stored")
        print("recall:         ", json.dumps(recall("connector self test", 3))[:500])
