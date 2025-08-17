# inspect_db.py
import sqlite3, os

DB_FILE = os.path.join(os.path.dirname(__file__), "radha.db")
conn = sqlite3.connect(DB_FILE)
cur = conn.cursor()
cur.execute("SELECT id, user, time, note FROM memories ORDER BY time DESC LIMIT 20;")
rows = cur.fetchall()
conn.close()

if not rows:
    print("No memories saved yet.")
else:
    for r in rows:
        print(f"{r[0]} | {r[1]} | {r[2]} | {r[3]}")
