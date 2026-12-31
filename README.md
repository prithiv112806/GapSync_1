# GapSync: Syllabus-to-Job Pathfinder

**Live demo:** [https://gapsync-1.onrender.com/]
username:test_1
password:123456

## Problem
Freshers often don't know which job skills their college syllabus misses. Most course lists also ignore exam pressure and where a student gets stuck.

## Solution
GapSync compares a syllabus with entry-level job skills, then helps the student close the gap with small daily practice tasks.

## Features
- **Gap Finder:** Covered, Missing and Outdated skills with a readiness score, driven by `jobs.json` via `/jobs` (with `/roles` compatibility and MongoDB fallback)
- **Syllabus upload:** `.json` syllabus upload with validation and per-user persistence
- **Exam-aware plan:** Normal, Light and Exam Shield modes
- **Slide lessons:** voice narration, unlocked when you click "I'm stuck"
- **Doubt clearing:** short AI answers on the slide you paused at, with timeout protection and safe error fallbacks
- **Step-down:** an easier warm-up if you are still stuck
- **Portfolio:** passed tasks and saved doubt notes persisted per user in MongoDB Atlas
- **Safer UI & API handling:** null/empty-state guards, loading feedback on **Done**, and guarded `/ask-doubt` responses

## Tech stack
Python, Flask, MongoDB Atlas, Gemini API, HTML, CSS, JavaScript, Web Speech API, Render

## Project structure
```
Backend/
app.py              Flask server and API
auth.py             Authentication and user syllabus helpers
db.py               MongoDB Atlas connection helper
jobs.json           Role definitions and required skills
requirements.txt
data/               syllabus, jobs, topics and backup result
frontend/
index.html
login.html
app.html
style.css
app.js
```

## Run locally
```
python -m pip install -r Backend/requirements.txt
python Backend/app.py
```
Open http://localhost:5000. AI features need the `GEMINI_API_KEY` environment variable. `MODEL` is optional and picks the Gemini model.

## Deploy on Render
- Build command: `pip install -r Backend/requirements.txt`
- Start command: `gunicorn --chdir Backend app:app --timeout 90`
- Environment variables: `GEMINI_API_KEY`, `MODEL`, MongoDB Atlas connection settings

## Limitations
- Job and syllabus data are samples, not live job listings.
- Proofs and notes are stored in memory, are shared by all visitors and reset when the server restarts.
- The free server sleeps when idle, so the first visit can be slow.
- AI answers can be wrong or unavailable when the model is busy.

## Team [team name]
| Member | Work |
|
| S Prithiv | Frontend |
| S S Phavandhika | Backend |
| D Priya Dharshan | Data collection and ppt |