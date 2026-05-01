"""
Smart Study Planner - Flask Backend
Features: Auth, Tasks, Stats, Email Reminders
"""
from flask import Flask, jsonify, request, send_from_directory, session
from flask_cors import CORS
import sqlite3
import os
from datetime import datetime, date
import hashlib
import secrets
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

BASE_DIR = os.path.dirname(__file__)
FRONTEND_DIR = os.path.join(BASE_DIR, "..", "frontend")

app = Flask(__name__, static_folder=FRONTEND_DIR)
app.secret_key = secrets.token_hex(32)
CORS(app, supports_credentials=True)

DB_PATH = os.path.join(BASE_DIR, "studyplanner.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            email TEXT DEFAULT '',
            smtp_password TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            subject TEXT NOT NULL,
            deadline TEXT NOT NULL,
            priority INTEGER NOT NULL CHECK(priority BETWEEN 1 AND 5),
            difficulty INTEGER NOT NULL CHECK(difficulty BETWEEN 1 AND 5),
            estimated_hours REAL NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            progress INTEGER NOT NULL DEFAULT 0,
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)
    conn.commit()
    conn.close()


def hash_password(p):
    return hashlib.sha256(p.encode()).hexdigest()


def get_current_user():
    return session.get('user_id')


def compute_score(task):
    today = date.today()
    try:
        deadline = datetime.strptime(task["deadline"], "%Y-%m-%d").date()
        days_left = (deadline - today).days
    except:
        days_left = 30
    urgency = max(0, min(10, 10 - days_left)) / 10
    if days_left < 0:
        urgency = 1.0
    score = ((task["priority"]-1)/4*0.4 + urgency*0.4 + (task["difficulty"]-1)/4*0.2) * 100
    return round(score, 1)


def row_to_dict(row):
    d = dict(row)
    d["completed"] = bool(d["completed"])
    d["score"] = compute_score(d)
    try:
        deadline = datetime.strptime(d["deadline"], "%Y-%m-%d").date()
        d["days_left"] = (deadline - date.today()).days
    except:
        d["days_left"] = None
    return d


@app.route("/")
def serve_frontend():
    return send_from_directory(FRONTEND_DIR, "index.html")


# AUTH
@app.route("/api/auth/register", methods=["POST"])
def register():
    data = request.json
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()
    email = (data.get("email") or "").strip()
    if not username or not password:
        return jsonify({"error": "Username and password required"}), 400
    if len(password) < 4:
        return jsonify({"error": "Password must be at least 4 characters"}), 400
    conn = get_db()
    if conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
        conn.close()
        return jsonify({"error": "Username already taken"}), 400
    conn.execute("INSERT INTO users (username, password_hash, email) VALUES (?, ?, ?)",
                 (username, hash_password(password), email))
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()
    session['user_id'] = user['id']
    session['username'] = user['username']
    return jsonify({"id": user['id'], "username": user['username'], "email": user['email']}), 201


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.json
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE username = ? AND password_hash = ?",
                        (username, hash_password(password))).fetchone()
    conn.close()
    if not user:
        return jsonify({"error": "Invalid username or password"}), 401
    session['user_id'] = user['id']
    session['username'] = user['username']
    return jsonify({"id": user['id'], "username": user['username'], "email": user['email']})


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.route("/api/auth/me", methods=["GET"])
def me():
    user_id = get_current_user()
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401
    conn = get_db()
    user = conn.execute("SELECT id, username, email FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return jsonify(dict(user)) if user else (jsonify({"error": "Not found"}), 404)


@app.route("/api/auth/settings", methods=["PATCH"])
def update_settings():
    user_id = get_current_user()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    conn = get_db()
    if "email" in data:
        conn.execute("UPDATE users SET email = ? WHERE id = ?", (data["email"], user_id))
    if "smtp_password" in data:
        conn.execute("UPDATE users SET smtp_password = ? WHERE id = ?", (data["smtp_password"], user_id))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# TASKS
@app.route("/api/tasks", methods=["GET"])
def get_tasks():
    user_id = get_current_user()
    if not user_id: return jsonify({"error": "Unauthorized"}), 401
    conn = get_db()
    rows = conn.execute("SELECT * FROM tasks WHERE user_id = ? ORDER BY created_at DESC", (user_id,)).fetchall()
    conn.close()
    return jsonify([row_to_dict(r) for r in rows])


@app.route("/api/tasks/recommended", methods=["GET"])
def get_recommended():
    user_id = get_current_user()
    if not user_id: return jsonify({"error": "Unauthorized"}), 401
    conn = get_db()
    rows = conn.execute("SELECT * FROM tasks WHERE user_id = ? AND completed = 0", (user_id,)).fetchall()
    conn.close()
    tasks = sorted([row_to_dict(r) for r in rows], key=lambda t: t["score"], reverse=True)
    return jsonify(tasks)


@app.route("/api/tasks", methods=["POST"])
def create_task():
    user_id = get_current_user()
    if not user_id: return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    for f in ["title", "subject", "deadline", "priority", "difficulty", "estimated_hours"]:
        if f not in data:
            return jsonify({"error": f"Missing: {f}"}), 400
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO tasks (user_id,title,subject,deadline,priority,difficulty,estimated_hours,notes) VALUES (?,?,?,?,?,?,?,?)",
        (user_id, data["title"], data["subject"], data["deadline"],
         int(data["priority"]), int(data["difficulty"]), float(data["estimated_hours"]), data.get("notes", ""))
    )
    conn.commit()
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(row_to_dict(row)), 201


@app.route("/api/tasks/<int:task_id>", methods=["PATCH"])
def update_task(task_id):
    user_id = get_current_user()
    if not user_id: return jsonify({"error": "Unauthorized"}), 401
    data = request.json
    conn = get_db()
    if not conn.execute("SELECT id FROM tasks WHERE id = ? AND user_id = ?", (task_id, user_id)).fetchone():
        conn.close()
        return jsonify({"error": "Not found"}), 404
    allowed = ["title","subject","deadline","priority","difficulty","estimated_hours","completed","progress","notes"]
    updates = {k: v for k, v in data.items() if k in allowed}
    if updates:
        sets = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE tasks SET {sets} WHERE id = ?", list(updates.values()) + [task_id])
        conn.commit()
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    return jsonify(row_to_dict(row))


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    user_id = get_current_user()
    if not user_id: return jsonify({"error": "Unauthorized"}), 401
    conn = get_db()
    conn.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?", (task_id, user_id))
    conn.commit()
    conn.close()
    return jsonify({"deleted": task_id})


# STATS
@app.route("/api/stats", methods=["GET"])
def get_stats():
    user_id = get_current_user()
    if not user_id: return jsonify({"error": "Unauthorized"}), 401
    conn = get_db()
    total    = conn.execute("SELECT COUNT(*) FROM tasks WHERE user_id=?", (user_id,)).fetchone()[0]
    completed= conn.execute("SELECT COUNT(*) FROM tasks WHERE user_id=? AND completed=1", (user_id,)).fetchone()[0]
    overdue  = conn.execute("SELECT COUNT(*) FROM tasks WHERE user_id=? AND completed=0 AND deadline<date('now')", (user_id,)).fetchone()[0]
    due_soon = conn.execute("SELECT COUNT(*) FROM tasks WHERE user_id=? AND completed=0 AND deadline BETWEEN date('now') AND date('now','+3 days')", (user_id,)).fetchone()[0]
    avg_prog = conn.execute("SELECT AVG(progress) FROM tasks WHERE user_id=? AND completed=0", (user_id,)).fetchone()[0] or 0
    conn.close()
    return jsonify({
        "total": total, "completed": completed, "pending": total-completed,
        "overdue": overdue, "due_soon": due_soon,
        "avg_progress": round(avg_prog, 1),
        "completion_rate": round((completed/total*100) if total else 0, 1)
    })


# EMAIL REMINDERS
@app.route("/api/reminders/send", methods=["POST"])
def send_reminders():
    user_id = get_current_user()
    if not user_id: return jsonify({"error": "Unauthorized"}), 401
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user or not user['email'] or not user['smtp_password']:
        conn.close()
        return jsonify({"error": "Please set your Gmail and App Password in Settings first"}), 400
    rows = conn.execute(
        "SELECT * FROM tasks WHERE user_id=? AND completed=0 AND deadline BETWEEN date('now') AND date('now','+3 days') ORDER BY deadline ASC",
        (user_id,)
    ).fetchall()
    conn.close()
    tasks = [row_to_dict(r) for r in rows]
    if not tasks:
        return jsonify({"message": "No tasks due in the next 3 days — you're all good! ✅"})

    task_rows = ""
    for t in tasks:
        urgency = "🔴 Today!" if t['days_left'] == 0 else f"🟡 In {t['days_left']} day(s)"
        task_rows += f"""<tr>
          <td style="padding:10px;border-bottom:1px solid #eee">{t['title']}</td>
          <td style="padding:10px;border-bottom:1px solid #eee">{t['subject']}</td>
          <td style="padding:10px;border-bottom:1px solid #eee">{t['deadline']}</td>
          <td style="padding:10px;border-bottom:1px solid #eee">{urgency}</td>
          <td style="padding:10px;border-bottom:1px solid #eee">{t['progress']}%</td>
        </tr>"""

    html = f"""<div style="font-family:'Segoe UI',sans-serif;max-width:600px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 4px 20px rgba(0,0,0,0.1)">
      <div style="background:linear-gradient(135deg,#2D5BE3,#1E46C7);padding:32px;text-align:center">
        <h1 style="color:white;margin:0;font-size:24px">📚 StudyFlow Reminder</h1>
        <p style="color:rgba(255,255,255,0.8);margin:8px 0 0">{len(tasks)} task(s) due in the next 3 days</p>
      </div>
      <div style="padding:28px">
        <table style="width:100%;border-collapse:collapse">
          <thead><tr style="background:#f7f6f2">
            <th style="padding:10px;text-align:left;font-size:12px;color:#888;text-transform:uppercase">Task</th>
            <th style="padding:10px;text-align:left;font-size:12px;color:#888;text-transform:uppercase">Subject</th>
            <th style="padding:10px;text-align:left;font-size:12px;color:#888;text-transform:uppercase">Deadline</th>
            <th style="padding:10px;text-align:left;font-size:12px;color:#888;text-transform:uppercase">Urgency</th>
            <th style="padding:10px;text-align:left;font-size:12px;color:#888;text-transform:uppercase">Progress</th>
          </tr></thead>
          <tbody>{task_rows}</tbody>
        </table>
        <div style="margin-top:24px;padding:16px;background:#EEF2FD;border-radius:8px;text-align:center">
          <p style="margin:0;color:#2D5BE3;font-weight:600">Open StudyFlow to update your progress</p>
          <p style="margin:6px 0 0;color:#666;font-size:13px">http://127.0.0.1:5000</p>
        </div>
      </div>
      <div style="padding:16px;text-align:center;background:#f7f6f2;color:#aaa;font-size:12px">
        Sent by StudyFlow • {datetime.now().strftime('%B %d, %Y')}
      </div>
    </div>"""

    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = f"📚 StudyFlow: {len(tasks)} task(s) due soon!"
        msg['From'] = user['email']
        msg['To'] = user['email']
        msg.attach(MIMEText(html, 'html'))
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
            server.login(user['email'], user['smtp_password'])
            server.sendmail(user['email'], user['email'], msg.as_string())
        return jsonify({"message": f"Reminder sent! {len(tasks)} task(s) due soon. Check your inbox.", "count": len(tasks)})
    except smtplib.SMTPAuthenticationError:
        return jsonify({"error": "Gmail auth failed. Use an App Password, not your regular password."}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
