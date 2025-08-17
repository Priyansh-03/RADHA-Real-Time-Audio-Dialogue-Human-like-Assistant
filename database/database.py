# database/database.py
import os, re, asyncio
import aiosqlite, bcrypt
from typing import Optional, List
from livekit.agents import function_tool

# DB lives inside this folder
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE  = os.path.join(BASE_DIR, "radha.db")

# In-process cache of active user (set by CLI)
ACTIVE_USER: Optional[str] = None

# ---------- helpers ----------
def _norm(name: str) -> str:
    name = (name or "").strip().lower()
    name = re.sub(r"[^a-z0-9_]", "", name)
    return name[:32]

async def _hash(password: str) -> str:
    return (await asyncio.to_thread(bcrypt.hashpw, password.encode(), bcrypt.gensalt())).decode()

async def _verify(password: str, hash_str: str) -> bool:
    return await asyncio.to_thread(bcrypt.checkpw, password.encode(), hash_str.encode())

# ================== SMART SEARCH HELPERS (NEW) ==================
# Keep Hindi letters (U+0900–U+097F) and word chars
_TOKEN_SPLIT_RE = re.compile(r"[^\w\u0900-\u097F]+", re.UNICODE)

# Practical synonym buckets for everyday recall questions
_SYNONYMS = {
    "color":     ["color", "colour", "rang", "रंग"],
    "favourite": ["favourite", "favorite", "fav", "pasand", "पसंद"],
    "like":      ["like", "pasand", "पसंद", "prefer", "preference"],
    "music":     ["music", "gaana", "gana", "गीत", "song", "songs"],
    "movie":     ["movie", "film", "फ़िल्म", "फिल्म", "cinema"],
    "food":      ["food", "khana", "खाना", "meal", "cuisine"],
    "drink":     ["drink", "peena", "पीना", "beverage", "chai", "tea", "coffee", "कॉफी", "चाय"],
    "sport":     ["sport", "khel", "खेल", "cricket", "football", "badminton"],
}

def _normalize_text(s: str) -> str:
    return (s or "").strip().lower()

def _tokens_for(text: str) -> list[str]:
    s = _normalize_text(text)
    toks = [t for t in _TOKEN_SPLIT_RE.split(s) if t]
    return toks[:8]  # cap tokens to keep SQL small

def _expand_terms(text: str) -> list[str]:
    """
    Expand the query into a small set of synonyms/variants.
    """
    toks = _tokens_for(text)
    out = set()
    for t in toks:
        out.add(t)
        # if token matches any synonym list, include the whole list
        for syn_list in _SYNONYMS.values():
            if t in syn_list:
                out.update(syn_list)
    # special-case US/UK spelling even if not in synonyms
    if "colour" in toks: out.add("color")
    if "color"  in toks: out.add("colour")
    return list(out)[:12]  # cap variants

# ---------- schema/setup ----------
async def setup_database():
    print(f"[DB] Using database at: {DB_FILE}")
    os.makedirs(BASE_DIR, exist_ok=True)

    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute("PRAGMA synchronous=NORMAL;")
        await db.execute("PRAGMA foreign_keys=ON;")
        await db.execute("PRAGMA busy_timeout=5000;")

        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username       TEXT PRIMARY KEY,
                password_hash  TEXT NOT NULL,
                created        REAL DEFAULT (strftime('%s','now'))
            );
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            );
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id    INTEGER PRIMARY KEY,
                user  TEXT NOT NULL,
                time  REAL DEFAULT (strftime('%s','now')),
                note  TEXT NOT NULL,
                FOREIGN KEY(user) REFERENCES users(username) ON DELETE CASCADE
            );
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_mem_user_time
            ON memories(user, time DESC);
        """)

        await db.commit()

# ---------- internal ops (used by CLI) ----------
async def _user_exists(username: str) -> bool:
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        cur = await db.execute("SELECT 1 FROM users WHERE username=?", (username,))
        return (await cur.fetchone()) is not None

async def create_user(username: str, password: str) -> bool:
    uname = _norm(username)
    if not uname:
        raise ValueError("Username is required.")
    if len(password or "") < 6:
        raise ValueError("Password must be at least 6 characters.")
    if await _user_exists(uname):
        return False
    ph = await _hash(password)
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        await db.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (uname, ph))
        await db.commit()
    return True

async def change_password(username: str, old_password: str, new_password: str) -> bool:
    uname = _norm(username)
    if len(new_password or "") < 6:
        raise ValueError("New password must be at least 6 characters.")
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        cur = await db.execute("SELECT password_hash FROM users WHERE username=?", (uname,))
        row = await cur.fetchone()
        if not row:
            raise ValueError("User not found.")
        if not await _verify(old_password, row[0]):
            raise ValueError("Incorrect old password.")
        new_ph = await _hash(new_password)
        await db.execute("UPDATE users SET password_hash=? WHERE username=?", (new_ph, uname))
        await db.commit()
    return True

async def list_users() -> List[str]:
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT username FROM users ORDER BY username;")
        rows = await cur.fetchall()
        return [r["username"] for r in rows]

async def login(username: str, password: str) -> bool:
    uname = _norm(username)
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        cur = await db.execute("SELECT password_hash FROM users WHERE username=?", (uname,))
        row = await cur.fetchone()
        if not row:
            raise ValueError("User not found.")
        if not await _verify(password, row[0]):
            raise ValueError("Incorrect password.")
        await db.execute(
            "INSERT INTO settings(key, value) VALUES('active_user', ?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (uname,),
        )
        await db.commit()
    return True

async def logout() -> None:
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        await db.execute("DELETE FROM settings WHERE key='active_user'")
        await db.commit()

async def get_active_user_from_db() -> Optional[str]:
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        cur = await db.execute("SELECT value FROM settings WHERE key='active_user'")
        row = await cur.fetchone()
        return row[0] if row else None

async def load_active_user() -> None:
    global ACTIVE_USER
    ACTIVE_USER = await get_active_user_from_db()

# ---------- memory ops ----------
async def add_memory(user: str, note: str) -> int:
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        cur = await db.execute("INSERT INTO memories (user, note) VALUES (?, ?)", (user, note.strip()))
        await db.commit()
        return cur.lastrowid

async def recent_memories(user: str, limit: int = 5):
    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("""
            SELECT note FROM memories
            WHERE user = ?
            ORDER BY time DESC
            LIMIT ?""", (user, max(1, min(limit, 20))))
        rows = await cur.fetchall()
        return [r["note"] for r in rows]

# ===== SMART SEARCH (replaces older simple search_memories) =====
async def search_memories(user: str, text: str, limit: int = 5):
    """
    Smarter search:
    - expands synonyms (colour/color, pasand/favourite, etc.)
    - case-insensitive LIKE across variants
    - falls back to recent memories if nothing found 
    """
    q = _normalize_text(text)
    # If no query -> just recent
    if not q:
        return await recent_memories(user, limit)

    terms = _expand_terms(q)
    if not terms:
        return await recent_memories(user, limit)

    # Build dynamic WHERE (LOWER(note) LIKE ? OR ...)
    where_clauses = []
    params = [user]
    for t in terms:
        where_clauses.append("LOWER(note) LIKE ?")
        params.append(f"%{t}%")

    where_sql = " OR ".join(where_clauses)
    sql = f"""
        SELECT note
        FROM memories
        WHERE user = ? AND ({where_sql})
        ORDER BY time DESC
        LIMIT ?
    """

    async with aiosqlite.connect(DB_FILE, timeout=30.0) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(sql, (*params, max(1, min(limit, 20))))
        rows = await cur.fetchall()
        notes = [r["note"] for r in rows]

    # Fallback if no match
    if not notes:
        return await recent_memories(user, limit)
    return notes

# ---------- voice-callable tools (no create/login here) ----------
@function_tool
async def whoami() -> str:
    return f"Active user: '{ACTIVE_USER}'." if ACTIVE_USER else "No active user. Please login from terminal."

@function_tool
async def remember(note: str) -> str:
    if not ACTIVE_USER:
        return "No active user. Please login from terminal."
    note = (note or "").strip()
    if not note:
        return "Nothing to save."
    mid = await add_memory(ACTIVE_USER, note)
    return f"Saved memory #{mid} for '{ACTIVE_USER}'."

@function_tool
async def recall(text: str, limit: int = 5) -> str:
    """
    Recall saved notes.
    - If `text` is empty: returns recent notes.
    - If `text` has a topic (e.g., 'colour', 'rang', 'pasand'), searches with synonyms.
    - If nothing matches, falls back to recent notes.
    """
    if not ACTIVE_USER:
        return "No active user. Please login from terminal."

    q = (text or "").strip()
    notes = await search_memories(ACTIVE_USER, q, limit)

    if not notes:
        return f"No memories yet for '{ACTIVE_USER}'."

    lines = [f"- {n}" for n in notes]
    return "Yeh mujhe yaad hai:\n" + "\n".join(lines)
