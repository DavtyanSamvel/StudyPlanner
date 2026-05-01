# StudyFlow — Smart Study Planner

A full-stack web app that helps students manage and prioritize study tasks.

## Structure

```
studyplanner/
├── backend/
│   └── app.py          # Flask REST API + SQLite
├── frontend/
│   └── index.html      # Single-page UI
└── requirements.txt
```

## Setup & Run

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Start the backend

```bash
cd backend
python app.py
```

API runs at `http://localhost:5000`

### 3. Open the frontend

Open `frontend/index.html` in your browser.

---

## Features

- Add tasks with title, subject, deadline, priority (1–5), difficulty (1–5), estimated hours
- Priority score calculated automatically: `urgency×40% + priority×40% + difficulty×20%`
- Recommended study order based on score
- Progress tracking per task (0–100%)
- Mark tasks complete
- Dashboard with stats (total, completed, due soon, overdue)
- Filter & search across all tasks
- SQLite database — data persists between sessions

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/tasks` | All tasks |
| GET | `/api/tasks/recommended` | Sorted by priority score |
| POST | `/api/tasks` | Create task |
| PATCH | `/api/tasks/<id>` | Update task |
| DELETE | `/api/tasks/<id>` | Delete task |
| GET | `/api/stats` | Dashboard stats |
