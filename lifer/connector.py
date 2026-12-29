"""Pinecone, reached through the Sprites connector gateway.

The key never touches this machine. The gateway holds the credential and
adds it to the outgoing request, so the agent only ever speaks to
`sprite.internal`:

    http://sprite.internal/v1/gateway/<provider>/<connection_id>/<path>

One provider slug covers everything. Pinecone has two surfaces of its own,
a control plane for managing indexes and a data plane on each index's host,
but the gateway hides that: data calls go under the same slug with the
index name in the path, as `/indexes/<name>/vectors/upsert`. Sending them
to a second slug earns a 403 "connection provider mismatch" from the
gateway before Pinecone ever sees them.

The agent makes its own index the first time it needs one. Everything here
degrades to a no-op when PINECONE_CONNECTION is unset, so the same code
runs on a laptop with no Sprite anywhere.

    python3 -m lifer.connector     # what the gateway offers, and a round trip
"""
import json, os, sys, time, urllib.request

GATEWAY = os.environ.get("SPRITE_GATEWAY", "http://sprite.internal/v1/gateway")
CONNECTION = os.environ.get("PINECONE_CONNECTION", "")
PROVIDER = os.environ.get("PINECONE_PROVIDER", "pinecone")
INDEX = os.environ.get("PINECONE_INDEX", "lifer")
NAMESPACE = os.environ.get("PINECONE_NAMESPACE", "lifer")
MODEL = os.environ.get("PINECONE_EMBED_MODEL", "multilingual-e5-large")
DIMENSION = int(os.environ.get("PINECONE_DIMENSION", "1024"))   # multilingual-e5-large
CLOUD = os.environ.get("PINECONE_CLOUD", "aws")
REGION = os.environ.get("PINECONE_REGION", "us-east-1")
TIMEOUT = int(os.environ.get("PINECONE_TIMEOUT", "60"))
# A 502 from the gateway once cost a whole day's evidence, silently.
TRIES = int(os.environ.get("PINECONE_TRIES", "3"))

_index_ready = False


def available():
    """The connector is on only when it has been told which connection to use."""
    return bool(CONNECTION)


def _call(path, payload=None, method=None):
    url = f"{GATEWAY}/{PROVIDER}/{CONNECTION}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method or ("POST" if data else "GET"),
        headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        body = resp.read().decode()
        return json.loads(body) if body.strip() else {}


def offered():
    """What the gateway will let this Sprite reach."""
    try:
        with urllib.request.urlopen(f"{GATEWAY}/list", timeout=15) as resp:
            return json.loads(resp.read().decode())
    except Exception as exc:                          # noqa: BLE001
        return {"error": str(exc)}


def ensure_index():
    """Make the agent's index if it is not there yet.

    A serverless index of the smallest kind, named once in PINECONE_INDEX.
    Doing this in code rather than by hand means a fresh Sprite needs no
    setting up, and means the index the agent writes to is always the one
    it reads from.
    """
    global _index_ready
    if _index_ready:
        return True
    existing = _call("/indexes")
    names = {i.get("name") for i in existing.get("indexes", [])}
    if INDEX not in names:
        _call("/indexes", {
            "name": INDEX,
            "dimension": DIMENSION,
            "metric": "cosine",
            "spec": {"serverless": {"cloud": CLOUD, "region": REGION}},
        })
        print(f"connector: created Pinecone index {INDEX!r} "
              f"({DIMENSION}d, {CLOUD}/{REGION})", file=sys.stderr)
    # A serverless index answers 412 Precondition Failed for its first few
    # seconds. Without this wait the agent's very first day of evidence is
    # the one day that never gets stored, which is the worst day to lose.
    for _ in range(int(os.environ.get("PINECONE_READY_TRIES", "20"))):
        try:
            state = _call(f"/indexes/{INDEX}")
        except Exception:                             # noqa: BLE001
            state = {}
        if (state.get("status") or {}).get("ready"):
            _index_ready = True
            return True
        time.sleep(3)
    print(f"connector: index {INDEX!r} is not ready yet; "
          f"today's evidence may not be stored", file=sys.stderr)
    return False


def embed(texts, input_type="passage"):
    if not texts:
        return []
    out = _call("/embed", {"model": MODEL,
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
    last = None
    for attempt in range(TRIES):
        try:
            ensure_index()
            vectors = embed([i["text"] for i in items])
            _call(f"/indexes/{INDEX}/vectors/upsert",
                  {"namespace": NAMESPACE,
                   "vectors": [{"id": i["id"], "values": v,
                                "metadata": i.get("metadata", {})}
                               for i, v in zip(items, vectors)]})
            return len(items)
        except Exception as exc:                      # noqa: BLE001
            last = exc
            if attempt + 1 < TRIES:
                time.sleep(3 * (attempt + 1))
    print(f"connector: could not store evidence after {TRIES} tries: {last}",
          file=sys.stderr)
    return 0


def recall(question, top_k=8):
    """Has this agent seen anything like this before, in any year of its life?"""
    if not available():
        return []
    try:
        ensure_index()
        vector = embed([question], input_type="query")[0]
        out = _call(f"/indexes/{INDEX}/query",
                    {"namespace": NAMESPACE, "vector": vector,
                     "topK": top_k, "includeMetadata": True})
        return [{"score": m["score"], "metadata": m.get("metadata", {})}
                for m in out.get("matches", [])]
    except Exception as exc:                          # noqa: BLE001
        print(f"connector: could not recall: {exc}", file=sys.stderr)
        return []


if __name__ == "__main__":
    print("gateway:       ", GATEWAY)
    print("connection id: ", CONNECTION or "(unset, connector is off)")
    print("provider:      ", PROVIDER)
    print("index:         ", INDEX, f"({DIMENSION}d, namespace {NAMESPACE})")
    # The full listing runs to six figures of characters, which is no use
    # to anybody reading a terminal. Only two parts of it matter here.
    listing = offered()
    if isinstance(listing, dict):
        available = listing.get("available")
        print("gateway connections:", json.dumps(listing.get("connections"))[:800])
        print("gateway restricted: ", json.dumps(listing.get("restricted"))[:400])
        print("gateway available:  ",
              len(available) if isinstance(available, list) else available,
              "(not listed in full; it is enormous)")
    else:
        print("gateway offers:     ", str(listing)[:400])
    if available():
        try:
            print("indexes:       ", json.dumps(_call("/indexes"))[:600])
        except Exception as exc:                      # noqa: BLE001
            print("indexes:        failed:", exc)
        print("stored:        ", remember([
            {"id": "selftest", "text": "connector self test",
             "metadata": {"kind": "selftest"}}]), "item(s)")
        print("recalled:      ", json.dumps(recall("connector self test", 3))[:600])
