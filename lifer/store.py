"""Everything the agent remembers, in one SQLite file on the Sprite's disk."""
import json, os, sqlite3, datetime

DB_PATH = os.environ.get("LIFER_DB", "/data/lifer.sqlite")

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshot (
  day TEXT PRIMARY KEY, taken_at TEXT, facts TEXT);
CREATE TABLE IF NOT EXISTS member (
  accession TEXT PRIMARY KEY, organism TEXT, name TEXT,
  embl TEXT, protein_id TEXT, state TEXT DEFAULT 'queued', seen_at TEXT,
  lineage TEXT DEFAULT '', attempts INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS neighbourhood (
  accession TEXT PRIMARY KEY, genome TEXT, read_at TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS paper (
  id TEXT PRIMARY KEY, found_at TEXT, title TEXT, year TEXT,
  journal TEXT, doi TEXT, abstract TEXT);
CREATE TABLE IF NOT EXISTS evidence (
  day TEXT, kind TEXT, columns TEXT, rows TEXT, note TEXT,
  PRIMARY KEY (day, kind));
CREATE TABLE IF NOT EXISTS bookmark (
  key TEXT PRIMARY KEY, value TEXT, set_at TEXT);
CREATE TABLE IF NOT EXISTS journal (
  day TEXT PRIMARY KEY, written_at TEXT, entry TEXT, hypothesis TEXT,
  confidence REAL, falsifier TEXT, did TEXT);
"""


def connect(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    # The evidence table used to be keyed on the day alone, which let one
    # kind of evidence overwrite another on the same day.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(evidence)")}
    if cols and "kind" in cols:
        keys = [r[5] for r in conn.execute("PRAGMA table_info(evidence)")]
        if keys and sum(1 for k in keys if k) == 1:
            conn.execute("DROP TABLE evidence")
    conn.executescript(SCHEMA)
    # Older databases predate the lineage column; add it rather than rebuild.
    columns = {r[1] for r in conn.execute("PRAGMA table_info(member)")}
    if "lineage" not in columns:
        conn.execute("ALTER TABLE member ADD COLUMN lineage TEXT DEFAULT ''")
        conn.commit()
    if "attempts" not in columns:
        conn.execute("ALTER TABLE member ADD COLUMN attempts INTEGER DEFAULT 0")
        conn.commit()
    return conn


def today():
    return datetime.date.today().isoformat()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def save_snapshot(conn, facts):
    conn.execute("INSERT OR REPLACE INTO snapshot VALUES (?,?,?)",
                 (today(), now(), json.dumps(facts)))
    conn.commit()


def previous_snapshot(conn):
    row = conn.execute(
        "SELECT facts FROM snapshot WHERE day < ? ORDER BY day DESC LIMIT 1", (today(),)
    ).fetchone()
    return json.loads(row["facts"]) if row else None


def enqueue_members(conn, members):
    added = 0
    for m in members:
        embl, protein_id = "", ""
        for acc, props in m.get("embl", []):
            if props.get("ProteinId"):
                embl, protein_id = acc, props["ProteinId"]
                break
        if not embl:
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO member"
            " (accession,organism,name,embl,protein_id,seen_at,lineage)"
            " VALUES (?,?,?,?,?,?,?)",
            (m["accession"], m["organism"], m["name"], embl, protein_id, now(),
             json.dumps(m.get("lineage", []))))
        added += cur.rowcount
    conn.commit()
    return added


def bookmark(conn, key, value=None):
    """Where the agent had got to. Used for the UniProt paging cursor."""
    if value is None:
        row = conn.execute("SELECT value FROM bookmark WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None
    conn.execute("INSERT OR REPLACE INTO bookmark VALUES (?,?,?)", (key, value, now()))
    conn.commit()
    return value


def next_queued(conn, limit):
    """The least-tried members first, so one unreachable genome cannot block the queue."""
    return conn.execute(
        "SELECT * FROM member WHERE state='queued' ORDER BY attempts, seen_at LIMIT ?",
        (limit,)).fetchall()


def note_attempt(conn, accession, give_up_after=3):
    """A genome the network would not give up. Try again another day, within reason."""
    conn.execute("UPDATE member SET attempts = attempts + 1 WHERE accession=?", (accession,))
    row = conn.execute("SELECT attempts FROM member WHERE accession=?", (accession,)).fetchone()
    if row and row["attempts"] >= give_up_after:
        conn.execute("UPDATE member SET state='unreachable' WHERE accession=?", (accession,))
    conn.commit()
    return row["attempts"] if row else 0


def requeue_absent(conn):
    """Once: re-examine the members retired while the code could not tell
    a missing record from a failed download.

    `absent` used to mean both "this genome does not contain the protein"
    and "the download failed", and only the first is a fact. Which of the
    two each one was is not recoverable, so they all go back and are
    judged again. When this was run on the 44 retired by the old code, 21
    were readable after all and 23 were genuinely absent, so the guess that
    most would prove absent was wrong by about half.

    They go back with one attempt already against them, so they sort
    behind genomes never tried. Otherwise a pile of them sits at the head
    of the queue and the agent spends days re-deciding old questions
    instead of reading anything new.
    """
    if bookmark(conn, "requeued_absent"):
        return 0
    changed = conn.execute(
        "UPDATE member SET state='queued', attempts=1 WHERE state='absent'").rowcount
    bookmark(conn, "requeued_absent", today())
    conn.commit()
    return changed


def mark(conn, accession, state):
    conn.execute("UPDATE member SET state=? WHERE accession=?", (state, accession))
    conn.commit()


def save_neighbourhood(conn, accession, record):
    conn.execute("INSERT OR REPLACE INTO neighbourhood VALUES (?,?,?,?)",
                 (accession, record["genome"], now(), json.dumps(record)))
    conn.commit()


def all_neighbourhoods(conn):
    return [json.loads(r["payload"])
            for r in conn.execute("SELECT payload FROM neighbourhood")]


def save_papers(conn, papers):
    fresh = []
    for p in papers:
        cur = conn.execute(
            "INSERT OR IGNORE INTO paper VALUES (?,?,?,?,?,?,?)",
            (p["id"], now(), p["title"], p["year"], p["journal"], p["doi"], p["abstract"]))
        if cur.rowcount:
            fresh.append(p)
    conn.commit()
    return fresh


def write_journal(conn, entry, hypothesis, confidence, falsifier, did):
    conn.execute("INSERT OR REPLACE INTO journal VALUES (?,?,?,?,?,?,?)",
                 (today(), now(), entry, hypothesis, confidence, falsifier, json.dumps(did)))
    conn.commit()


def remember_pathways(conn, checked):
    conn.execute("CREATE TABLE IF NOT EXISTS pathway (pathway TEXT PRIMARY KEY,"
                 " checked_at TEXT, payload TEXT)")
    for row in checked:
        conn.execute("INSERT OR REPLACE INTO pathway VALUES (?,?,?)",
                     (row["pathway"], now(), json.dumps(row)))
    conn.commit()


def known_pathways(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS pathway (pathway TEXT PRIMARY KEY,"
                 " checked_at TEXT, payload TEXT)")
    return [json.loads(r["payload"]) for r in conn.execute("SELECT payload FROM pathway")]


def save_evidence(conn, kind, columns, rows, note=""):
    conn.execute("INSERT OR REPLACE INTO evidence VALUES (?,?,?,?,?)",
                 (today(), kind, json.dumps(columns), json.dumps(rows), note))
    conn.commit()


def latest_evidence(conn, kind=None):
    if kind:
        row = conn.execute("SELECT * FROM evidence WHERE kind=? ORDER BY day DESC LIMIT 1",
                           (kind,)).fetchone()
    else:
        row = conn.execute("SELECT * FROM evidence ORDER BY day DESC LIMIT 1").fetchone()
    if not row:
        return None
    out = {"kind": row["kind"], "columns": json.loads(row["columns"]),
           "rows": json.loads(row["rows"]), "note": row["note"], "day": row["day"]}
    out["dicts"] = [dict(zip(out["columns"], r)) for r in out["rows"]]
    return out


PFAM_CACHE = """
CREATE TABLE IF NOT EXISTS pfam_cache (
  accession TEXT PRIMARY KEY, looked_up_at TEXT, domains TEXT);
"""


def cached_pfam(conn, accessions):
    """What the agent already knows about these proteins' domains.

    Cached because a lookup that fails is not the same as a protein with no
    domains, and because without a cache a transient API failure silently
    moves a published number. Pfam membership of a known protein does not
    change from one day to the next, so this is also simply cheaper.
    """
    conn.executescript(PFAM_CACHE)
    out = {}
    accessions = list(accessions)
    for i in range(0, len(accessions), 400):
        chunk = accessions[i:i + 400]
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(
                f"SELECT accession, domains FROM pfam_cache WHERE accession IN ({marks})",
                chunk):
            out[row["accession"]] = json.loads(row["domains"])
    return out


def save_pfam(conn, found):
    """found: {accession: {pfam: name}}. Only successful lookups belong here."""
    conn.executescript(PFAM_CACHE)
    conn.executemany("INSERT OR REPLACE INTO pfam_cache VALUES (?,?,?)",
                     [(acc, now(), json.dumps(doms)) for acc, doms in found.items()])
    conn.commit()
    return len(found)


def save_control(conn, result):
    """The last time the method was checked on a family whose answer is known."""
    conn.execute("CREATE TABLE IF NOT EXISTS control (pfam TEXT PRIMARY KEY,"
                 " checked_at TEXT, payload TEXT)")
    conn.execute("INSERT OR REPLACE INTO control VALUES (?,?,?)",
                 (result["pfam"], now(), json.dumps(result)))
    conn.commit()


def controls(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS control (pfam TEXT PRIMARY KEY,"
                 " checked_at TEXT, payload TEXT)")
    return [dict(json.loads(r["payload"]), checked_at=r["checked_at"])
            for r in conn.execute("SELECT * FROM control ORDER BY pfam")]


def journal_entries(conn, limit=400):
    return conn.execute(
        "SELECT * FROM journal ORDER BY day DESC LIMIT ?", (limit,)).fetchall()


def counts(conn):
    get = lambda q: conn.execute(q).fetchone()[0]
    return {
        "genomes_read": get("SELECT COUNT(*) FROM neighbourhood"),
        "members_known": get("SELECT COUNT(*) FROM member"),
        "queued": get("SELECT COUNT(*) FROM member WHERE state='queued'"),
        "papers": get("SELECT COUNT(*) FROM paper"),
        "days": get("SELECT COUNT(*) FROM journal"),
    }
