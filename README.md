# GapSync: Syllabus-to-Job Pathfinder

Compares a college syllabus with entry-level job skills, then gives a daily practice task.

## Features
- Skill gap (Covered, Missing, Outdated) with a readiness score
- Exam-aware daily plan: Normal, Light and Exam Shield modes
- Slide lessons with voice narration, unlocked when you are stuck
- Doubt answers, easier warm-up tasks and a proof portfolio

## Run locally
    python -m pip install -r Backend/requirements.txt
    python Backend/app.py

Open http://localhost:5000. Set the `GEMINI_API_KEY` environment variable for AI features.

## Deploy on Render
- Build: `pip install -r Backend/requirements.txt`
- Start: `gunicorn --chdir Backend app:app`

## Limitations
- Job and syllabus data are samples.
- Proofs and notes are kept in memory and reset on restart.