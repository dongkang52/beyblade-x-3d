import hashlib
import json
import os
import random
import sqlite3
import time
from flask import Flask, jsonify, request, send_from_directory

app = Flask(__name__, static_folder="static", static_url_path="/static")
DATA_DIR = os.environ.get("DATA_DIR", ".")
DB_PATH = os.path.join(DATA_DIR, "beyblade.db")


def get_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=8)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    with get_db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS players (
                acc_id TEXT PRIMARY KEY,
                owner_xuser TEXT,
                nick TEXT NOT NULL,
                pw_hash TEXT NOT NULL,
                coins INTEGER NOT NULL DEFAULT 500,
                wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0,
                owned_json TEXT NOT NULL,
                combo_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS rooms (
                code TEXT PRIMARY KEY,
                host_id TEXT NOT NULL,
                host_nick TEXT NOT NULL,
                host_combo TEXT NOT NULL,
                guest_id TEXT,
                guest_nick TEXT,
                guest_combo TEXT,
                status TEXT NOT NULL DEFAULT 'waiting',
                winner_nick TEXT,
                updated_at INTEGER NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                msg TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS presence (
                nick TEXT PRIMARY KEY,
                x REAL NOT NULL DEFAULT 0,
                z REAL NOT NULL DEFAULT 0,
                yaw REAL NOT NULL DEFAULT 0,
                combo_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS spectate (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                state_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS chat (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nick TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """
        )


init_db()


def hash_pw(acc_id: str, pw: str) -> str:
    salt = "pickle-beyx-2026|" + acc_id.lower() + "|" + pw
    return hashlib.sha256(salt.encode("utf-8")).hexdigest()


def public_player(row):
    return {
        "id": row["acc_id"],
        "nick": row["nick"],
        "coins": row["coins"],
        "wins": row["wins"],
        "losses": row["losses"],
        "owned": json.loads(row["owned_json"]),
        "combo": json.loads(row["combo_json"]),
    }


def snapshot_data():
    with get_db() as db:
        rows = db.execute(
            "SELECT acc_id, nick, coins, wins, losses, owned_json, combo_json FROM players "
            "ORDER BY (wins * 3 - losses) DESC, wins DESC, acc_id ASC LIMIT 30"
        ).fetchall()
        ranking = [public_player(r) for r in rows]

        rrows = db.execute(
            "SELECT code, host_id, host_nick, host_combo, guest_id, guest_nick, guest_combo, status, winner_nick "
            "FROM rooms ORDER BY updated_at DESC LIMIT 12"
        ).fetchall()
        rooms = [
            {
                "code": r["code"],
                "host_id": r["host_id"],
                "host_nick": r["host_nick"],
                "host_combo": json.loads(r["host_combo"]),
                "guest_id": r["guest_id"],
                "guest_nick": r["guest_nick"],
                "guest_combo": json.loads(r["guest_combo"]) if r["guest_combo"] else None,
                "status": r["status"],
                "winner_nick": r["winner_nick"],
            }
            for r in rrows
        ]

        lrows = db.execute("SELECT msg, created_at FROM logs ORDER BY id DESC LIMIT 20").fetchall()
        logs = [{"text": r["msg"], "ts": r["created_at"]} for r in lrows]

        cutoff = int(time.time()) - 45
        prows = db.execute(
            "SELECT nick, x, z, yaw, combo_json FROM presence WHERE updated_at >= ?",
            (cutoff,),
        ).fetchall()
        online = [
            {"nick": p["nick"], "x": p["x"], "z": p["z"], "yaw": p["yaw"], "combo": json.loads(p["combo_json"])}
            for p in prows
        ]
        srow = db.execute("SELECT state_json, updated_at FROM spectate WHERE id = 1").fetchone()
        spectate = json.loads(srow["state_json"]) if (srow and srow["updated_at"] >= int(time.time()) - 5) else None

        crows = db.execute("SELECT nick, text, created_at FROM chat ORDER BY id DESC LIMIT 15").fetchall()
        chat = [{"nick": c["nick"], "text": c["text"], "ts": c["created_at"]} for c in reversed(crows)]

    return {"ranking": ranking, "rooms": rooms, "logs": logs, "online": online, "spectate": spectate, "chat": chat}


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/api/load")
def load():
    return jsonify(snapshot_data())


@app.get("/api/sync")
def sync():
    return jsonify(snapshot_data())


STARTER_BLADES = {"b_wiz", "b_kni", "b_leo"}
STARTER_RATCHETS = {"r_360", "r_460", "r_380"}
STARTER_BITS = {"t_f", "t_n", "t_t"}


@app.post("/api/auth/signup")
def signup():
    data = request.get_json(silent=True) or {}
    acc_id = str(data.get("id", "")).strip()[:16]
    nick = str(data.get("nick", acc_id)).strip()[:12] or acc_id
    pw = str(data.get("pw", ""))
    sb = str(data.get("starter_blade", "b_wiz"))
    sr = str(data.get("starter_ratchet", "r_360"))
    st = str(data.get("starter_bit", "t_f"))
    if sb not in STARTER_BLADES:
        sb = "b_wiz"
    if sr not in STARTER_RATCHETS:
        sr = "r_360"
    if st not in STARTER_BITS:
        st = "t_f"
    if len(acc_id) < 2 or len(pw) < 4:
        return jsonify(ok=False, error="아이디 2자 이상, 비밀번호 4자 이상 입력해 주세요."), 400
    default_owned = {sb: 1, sr: 1, st: 1}
    default_combo = {"blade": sb, "ratchet": sr, "bit": st}
    now = int(time.time())
    try:
        with get_db() as db:
            db.execute(
                "INSERT INTO players (acc_id, owner_xuser, nick, pw_hash, coins, wins, losses, owned_json, combo_json, updated_at) "
                "VALUES (?, 'web', ?, ?, 500, 0, 0, ?, ?, ?)",
                (acc_id, nick, hash_pw(acc_id, pw), json.dumps(default_owned), json.dumps(default_combo), now),
            )
            row = db.execute(
                "SELECT acc_id, nick, coins, wins, losses, owned_json, combo_json FROM players WHERE acc_id = ?",
                (acc_id,),
            ).fetchone()
    except sqlite3.IntegrityError:
        return jsonify(ok=False, error="이미 사용 중인 아이디예요!"), 409
    return jsonify(ok=True, player=public_player(row))


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    acc_id = str(data.get("id", "")).strip()[:16]
    pw = str(data.get("pw", ""))
    with get_db() as db:
        row = db.execute(
            "SELECT acc_id, nick, pw_hash, coins, wins, losses, owned_json, combo_json FROM players WHERE acc_id = ?",
            (acc_id,),
        ).fetchone()
    if not row:
        return jsonify(ok=False, error="존재하지 않는 아이디예요."), 404
    if row["pw_hash"] != hash_pw(acc_id, pw):
        return jsonify(ok=False, error="비밀번호가 맞지 않아요!"), 401
    return jsonify(ok=True, player=public_player(row))


@app.post("/api/player/save")
def save_player():
    data = request.get_json(silent=True) or {}
    acc_id = str(data.get("id", "")).strip()[:16]
    if not acc_id:
        return jsonify(ok=False), 400
    with get_db() as db:
        db.execute(
            "UPDATE players SET coins=?, wins=?, losses=?, owned_json=?, combo_json=?, updated_at=? WHERE acc_id=?",
            (
                max(0, min(999999, int(data.get("coins", 500)))),
                max(0, min(99999, int(data.get("wins", 0)))),
                max(0, min(99999, int(data.get("losses", 0)))),
                json.dumps(data.get("owned") or {}),
                json.dumps(data.get("combo") or {}),
                int(time.time()),
                acc_id,
            ),
        )
    return jsonify(ok=True)


@app.post("/api/room/create")
def room_create():
    data = request.get_json(silent=True) or {}
    host_id = str(data.get("id", "")).strip()[:16]
    host_nick = str(data.get("nick", "블레이더")).strip()[:12]
    combo = data.get("combo") or {"blade": "b_wiz", "ratchet": "r_360", "bit": "t_f"}
    code = "X" + str(random.randint(100, 999))
    now = int(time.time())
    with get_db() as db:
        db.execute(
            "INSERT OR REPLACE INTO rooms (code, host_id, host_nick, host_combo, guest_id, guest_nick, guest_combo, status, winner_nick, updated_at) "
            "VALUES (?, ?, ?, ?, NULL, NULL, NULL, 'waiting', NULL, ?)",
            (code, host_id, host_nick, json.dumps(combo), now),
        )
        db.execute("INSERT INTO logs (msg, created_at) VALUES (?, ?)", (f"[방 생성] {host_nick}님이 방 {code}을 열었어요!", now))
    return jsonify(ok=True, code=code, data=snapshot_data())


@app.post("/api/room/join")
def room_join():
    data = request.get_json(silent=True) or {}
    code = str(data.get("code", "")).strip().upper()[:6]
    guest_id = str(data.get("id", "")).strip()[:16]
    guest_nick = str(data.get("nick", "도전자")).strip()[:12]
    combo = data.get("combo") or {"blade": "b_wiz", "ratchet": "r_360", "bit": "t_f"}
    now = int(time.time())
    with get_db() as db:
        if not db.execute("SELECT 1 FROM rooms WHERE code = ?", (code,)).fetchone():
            return jsonify(ok=False, error="존재하지 않는 방 코드예요."), 404
        db.execute(
            "UPDATE rooms SET guest_id=?, guest_nick=?, guest_combo=?, status='ready', updated_at=? WHERE code=?",
            (guest_id, guest_nick, json.dumps(combo), now, code),
        )
        db.execute("INSERT INTO logs (msg, created_at) VALUES (?, ?)", (f"[방 입장] {guest_nick}님이 방 {code}에 참가했어요!", now))
    return jsonify(ok=True, data=snapshot_data())


@app.post("/api/match/report")
def match_report():
    data = request.get_json(silent=True) or {}
    msg = str(data.get("msg", "")).strip()[:140]
    code = str(data.get("code", "")).strip().upper()[:6]
    winner = str(data.get("winner", "")).strip()[:12]
    now = int(time.time())
    with get_db() as db:
        if msg:
            db.execute("INSERT INTO logs (msg, created_at) VALUES (?, ?)", (msg, now))
        if code:
            db.execute("UPDATE rooms SET status='finished', winner_nick=?, updated_at=? WHERE code=?", (winner, now, code))
    return jsonify(ok=True, data=snapshot_data())


@app.post("/api/presence")
def post_presence():
    data = request.get_json(silent=True) or {}
    nick = str(data.get("nick", "")).strip()[:12]
    if not nick:
        return jsonify(ok=False), 400
    with get_db() as db:
        db.execute(
            "INSERT OR REPLACE INTO presence (nick, x, z, yaw, combo_json, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                nick,
                max(-14.0, min(14.0, float(data.get("x", 0)))),
                max(-14.0, min(14.0, float(data.get("z", 0)))),
                float(data.get("yaw", 0)),
                json.dumps(data.get("combo") or {"blade": "b_wiz", "ratchet": "r_360", "bit": "t_f"}),
                int(time.time()),
            ),
        )
    return jsonify(ok=True, data=snapshot_data())


@app.post("/api/spectate")
def post_spectate():
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        db.execute(
            "INSERT OR REPLACE INTO spectate (id, state_json, updated_at) VALUES (1, ?, ?)",
            (json.dumps(data), int(time.time())),
        )
    return jsonify(ok=True)


@app.post("/api/spectate/clear")
def clear_spectate():
    with get_db() as db:
        db.execute("DELETE FROM spectate WHERE id = 1")
    return jsonify(ok=True)


@app.post("/api/chat")
def post_chat():
    data = request.get_json(silent=True) or {}
    nick = str(data.get("nick", "")).strip()[:12]
    text = str(data.get("text", "")).strip()[:80]
    if not nick or not text:
        return jsonify(ok=False), 400
    with get_db() as db:
        db.execute("INSERT INTO chat (nick, text, created_at) VALUES (?, ?, ?)", (nick, text, int(time.time())))
    return jsonify(ok=True, data=snapshot_data())


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
