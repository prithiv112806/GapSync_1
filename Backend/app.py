import hashlib
import json
import os
from datetime import date
from pathlib import Path
from flask import Flask, jsonify, redirect, request
import auth
from db import get_db

app = Flask(__name__, static_folder="../frontend", static_url_path="")
auth.setup(app)
MODEL = os.getenv("MODEL", "gemini-flash-latest")
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024  # 100 KB

BASE_DIR = Path(__file__).resolve().parent
JOBS_CANDIDATES = [
    BASE_DIR / "jobs.json",
    BASE_DIR.parent / "jobs.json",
    BASE_DIR / "data" / "jobs.json",
]


def load_jobs():
    jobs_path = next((p for p in JOBS_CANDIDATES if p.exists()), None)
    if not jobs_path:
        return []
    try:
        with jobs_path.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        print("Failed to load jobs.json:", e)
        return []

    if isinstance(data, dict):
        if isinstance(data.get("jobs"), list):
            return data["jobs"]
        return [{"role": k, "skills": v} for k, v in data.items()]
    return data if isinstance(data, list) else []


def extract_job_skills(job):
    if not isinstance(job, dict):
        return []
    for key in ("skills", "required_skills", "syllabus", "topics"):
        val = job.get(key)
        if isinstance(val, list):
            return [str(s).strip() for s in val if str(s).strip()]
    return []


def normalize_jobs(raw_jobs):
    normalized = []
    for i, job in enumerate(raw_jobs):
        if not isinstance(job, dict):
            continue
        title = (
            job.get("title")
            or job.get("role")
            or job.get("name")
            or f"Role {i + 1}"
        )
        job_id = job.get("id") or job.get("slug") or title
        normalized.append({
            "id": str(job_id),
            "title": str(title),
            "skills": extract_job_skills(job),
        })
    return normalized


def find_job_by_role(role_value, raw_jobs=None):
    target = (role_value or "").strip().lower()
    if not target:
        return None
    jobs = raw_jobs if raw_jobs is not None else load_jobs()
    for job in jobs:
        if not isinstance(job, dict):
            continue
        candidates = [
            job.get("id"),
            job.get("slug"),
            job.get("title"),
            job.get("role"),
            job.get("name"),
        ]
        if any(c is not None and str(c).strip().lower() == target for c in candidates):
            return job
    return None


def make_gap_key(role_label, syllabus_topics):
    norm_role = (role_label or "").strip().lower()
    norm_topics = sorted({str(t).strip().lower() for t in syllabus_topics if str(t).strip()})
    raw = json.dumps({"role": norm_role, "topics": norm_topics}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def ask_ai(prompt, as_json=False):
    from google import genai

    client = genai.Client(http_options={"timeout": 10000})
    config = {"response_mime_type": "application/json"} if as_json else None
    models = [MODEL, "gemini-3.1-flash-lite"]
    error = None
    seen = set()
    for model in models:
        if not model or model in seen:
            continue
        seen.add(model)
        try:
            r = client.models.generate_content(model=model, contents=prompt, config=config)
            return json.loads(r.text) if as_json else r.text.strip()
        except Exception as e:
            print(model, "failed:", e)
            error = e
    raise error


def find_topic(topic_id):
    doc = get_db().topics.find_one({"id": topic_id}, {"_id": 0})
    if not doc:
        raise KeyError(f"Unknown topic: {topic_id}")
    return doc


def user_progress_doc(username):
    db = get_db()
    doc = db.user_progress.find_one({"username": username})
    if not doc:
        doc = {
            "username": username,
            "proofs": [],
            "notes": [],
            "passed": [],
            "readiness_score": 0,
            "target_role": "",
            "gap_key": "",
            "gap_result": None,
        }
        db.user_progress.insert_one(doc)
    return doc


@app.get("/")
def home():
    return redirect("/app.html" if auth.current_user() else "/login.html")


@app.get("/login.html")
def login_page():
    return app.send_static_file("login.html")


@app.get("/app.html")
def app_page():
    if not auth.current_user():
        return redirect("/login.html")
    return app.send_static_file("app.html")


@app.get("/jobs")
def get_jobs():
    raw_jobs = load_jobs()
    normalized = normalize_jobs(raw_jobs)
    if normalized:
        return jsonify({"jobs": normalized})

    rows = list(get_db().jobs.find({}, {"_id": 0}))
    return jsonify({"jobs": normalize_jobs(rows)})


@app.get("/roles")
def roles():
    normalized = normalize_jobs(load_jobs())
    if normalized:
        return jsonify(sorted({j["title"] for j in normalized}))
    rows = list(get_db().jobs.find({}, {"_id": 0, "role": 1}))
    return jsonify(sorted({r["role"] for r in rows if r.get("role")}))


@app.get("/my-syllabus")
def my_syllabus():
    user = auth.current_user()
    if not user:
        return jsonify({"error": "Please log in first."}), 401
    doc = get_db().syllabi.find_one({"username": user}, {"_id": 0, "topics": 1})
    has_custom = bool(doc and isinstance(doc.get("topics"), list))
    topics = doc["topics"] if has_custom else auth.get_user_syllabus_topics()
    prog = user_progress_doc(user)
    return jsonify({
        "topics": topics,
        "has_custom": has_custom,
        "target_role": prog.get("target_role", ""),
        "readiness_score": prog.get("readiness_score", 0),
        "gap_result": prog.get("gap_result"),
    })


@app.post("/upload-syllabus")
def upload_syllabus():
    file = request.files.get("file")
    if not file or not file.filename.lower().endswith(".json"):
        return jsonify({"error": "Choose a .json file."}), 400
    try:
        data = json.loads(file.read().decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return jsonify({"error": "This file is not valid JSON."}), 400
    topics = data.get("topics") if isinstance(data, dict) else None
    if (not isinstance(topics, list) or not 1 <= len(topics) <= 200
            or not all(isinstance(t, str) and 0 < len(t.strip()) <= 500 for t in topics)):
        return jsonify({"error": 'Use this shape: {"topics": ["Python", "SQL"]}'}), 400
    topics = [t.strip() for t in topics]
    auth.save_user_syllabus_topics(topics)

    # Clear cached gap result because the syllabus changed
    user = auth.current_user()
    if user:
        user_progress_doc(user)
        get_db().user_progress.update_one(
            {"username": user},
            {"$set": {"gap_key": "", "gap_result": None}},
        )

    return jsonify({"topics": topics, "has_custom": True})


@app.post("/analyze-gap")
def analyze_gap():
    body = request.get_json(silent=True) or {}
    role = body.get("role", "")
    force = bool(body.get("force", False))

    saved_topics = auth.get_user_syllabus_topics()
    raw_syllabus = body.get("syllabus")
    if isinstance(raw_syllabus, list):
        syllabus_topics = [str(t).strip() for t in raw_syllabus if str(t).strip()]
    elif isinstance(raw_syllabus, str) and raw_syllabus.strip():
        syllabus_topics = [t.strip() for t in raw_syllabus.split(",") if t.strip()]
    else:
        syllabus_topics = saved_topics

    syllabus = ", ".join(syllabus_topics)

    raw_jobs = load_jobs()
    matched_job = find_job_by_role(role, raw_jobs)
    target_skills = extract_job_skills(matched_job)
    role_label = (
        matched_job.get("title") or matched_job.get("role") or matched_job.get("name") or role
        if isinstance(matched_job, dict) else role
    )

    gap_key = make_gap_key(role_label, syllabus_topics)
    user = auth.current_user()
    if user and not force:
        prog = user_progress_doc(user)
        cached = prog.get("gap_result")
        if prog.get("gap_key") == gap_key and isinstance(cached, dict):
            return jsonify({**cached, "cached": True})

    db_jobs = list(get_db().jobs.find({"role": role_label}, {"_id": 0}))
    job_context = {
        "role": role_label,
        "required_skills": target_skills,
        "job_ads": db_jobs,
    }

    prompt = (
        f"Target role: {role_label}\n"
        f"Syllabus: {syllabus}\n"
        f"Job requirements: {json.dumps(job_context)}\n"
        "Return JSON with three lists of short strings: "
        "covered_skills (required_skills the syllabus teaches), "
        "missing_skills (required_skills it does not teach), "
        "outdated_skills (syllabus items not needed for this role)."
    )

    def save_gap_result(payload):
        if user:
            user_progress_doc(user)
            get_db().user_progress.update_one(
                {"username": user},
                {"$set": {
                    "readiness_score": payload.get("readiness_score", 0),
                    "target_role": role_label,
                    "gap_key": gap_key,
                    "gap_result": payload,
                }},
            )

    try:
        result = ask_ai(prompt, as_json=True)
        covered = result.get("covered_skills") if isinstance(result.get("covered_skills"), list) else []
        missing = result.get("missing_skills") if isinstance(result.get("missing_skills"), list) else []
        outdated = result.get("outdated_skills") if isinstance(result.get("outdated_skills"), list) else []
        have = len(covered)
        need = have + len(missing)
        score = round(100 * have / need) if need else 0
        payload = {
            "covered_skills": covered,
            "missing_skills": missing,
            "outdated_skills": outdated,
            "readiness_score": score,
            "backup": False,
        }
        save_gap_result(payload)
        return jsonify(payload)
    except Exception as e:
        print("AI failed:", e)
        syllabus_items = syllabus_topics
        syllabus_lower = {s.lower() for s in syllabus_items}
        if target_skills:
            covered = [s for s in target_skills if s.lower() in syllabus_lower]
            missing = [s for s in target_skills if s.lower() not in syllabus_lower]
            target_lower = {s.lower() for s in target_skills}
            outdated = [s for s in syllabus_items if s.lower() not in target_lower]
            need = len(target_skills)
            score = round(100 * len(covered) / need) if need else 0
            payload = {
                "covered_skills": covered,
                "missing_skills": missing,
                "outdated_skills": outdated,
                "readiness_score": score,
                "backup": True,
            }
            save_gap_result(payload)
            return jsonify(payload)

        fb = get_db().fallback.find_one({"_id": "default"}, {"_id": 0}) or {}
        sample = fb.get("roles", {}).get(role_label, {
            "covered_skills": [], "missing_skills": [], "outdated_skills": [], "readiness_score": 0
        })
        payload = {**sample, "backup": True}
        save_gap_result(payload)
        return jsonify(payload)


def exam_mode(exam_date):
    if not exam_date:
        return "Normal Mode"
    days = (date.fromisoformat(exam_date) - date.today()).days
    if 0 <= days <= 3:
        return "Exam Shield"
    if 4 <= days <= 14:
        return "Light Mode"
    return "Normal Mode"


@app.get("/get-daily-plan")
def daily_plan():
    mode = exam_mode(request.args.get("exam_date"))
    topics = list(get_db().topics.find({}, {"_id": 0}))
    if mode == "Exam Shield":
        topics = sorted(topics, key=lambda t: not t.get("syllabus_overlap", False))
    count = 2 if mode == "Normal Mode" else 1
    tasks = [{"id": t["id"], "title": t["title"], "task": t["task"],
              "video_unlocked": False} for t in topics[:count]]
    return jsonify({"mode": mode, "tasks": tasks})


@app.post("/mark-stuck")
def mark_stuck():
    t = find_topic(request.get_json()["topic_id"])
    return jsonify({"video_unlocked": True, "slides": t["slides"]})


@app.post("/ask-doubt")
def ask_doubt():
    user = auth.current_user()
    if not user:
        return jsonify({"error": "Please log in first."}), 401

    b = request.get_json(silent=True) or {}
    topic = str(b.get("topic") or "General").strip()
    timestamp = str(b.get("timestamp") or "").strip()
    caption = str(b.get("caption") or "").strip()
    question = str(b.get("question") or "").strip()

    if not question:
        return jsonify({"error": "Question is required."}), 400

    try:
        answer = ask_ai(
            f"Topic: {topic}. At {timestamp} the slide said: "
            f"{caption}. Student asks: {question}. "
            "Answer in 2 short plain-English sentences."
        )
    except Exception as e:
        print("AI failed:", e)
        answer = "I cannot reach the AI now. Read this again: " + (caption or topic)

    try:
        user_progress_doc(user)
        get_db().user_progress.update_one(
            {"username": user},
            {"$push": {"notes": {"topic": topic, "question": question, "answer": answer}}}
        )
    except Exception as e:
        print("Failed to save doubt note:", e)

    return jsonify({"answer": answer})


@app.post("/check-proof")
def check_proof():
    b = request.get_json(silent=True) or {}
    t = find_topic(b["topic_id"])
    proof = str(b.get("proof") or "")
    if not proof.strip():
        return jsonify({"passed": False, "feedback": "Type your answer first.", "bonus": 0})
    try:
        r = ask_ai(f"Task: {t['task']}\nStudent answer: {proof}\nGrade fairly. "
                   'Return JSON {"passed": true or false, "feedback": "one sentence"}',
                   as_json=True)
    except Exception as e:
        print("AI failed:", e)
        return jsonify({"passed": False, "feedback": "Checker is offline.", "bonus": 0})
    user = auth.current_user()
    prog = user_progress_doc(user)
    passed_set = set(prog.get("passed", []))
    bonus = 0
    if r.get("passed") and t["id"] not in passed_set:
        bonus = 5
        new_score = min(100, int(prog.get("readiness_score", 0)) + bonus)
        update_fields = {"readiness_score": new_score}
        if isinstance(prog.get("gap_result"), dict):
            update_fields["gap_result.readiness_score"] = new_score
        get_db().user_progress.update_one(
            {"username": user},
            {
                "$addToSet": {"passed": t["id"]},
                "$push": {"proofs": {"title": t["title"], "proof": proof}},
                "$set": update_fields,
            }
        )
    return jsonify({**r, "bonus": bonus})


@app.post("/step-down")
def step_down():
    t = find_topic(request.get_json()["topic_id"])
    user = auth.current_user()
    user_progress_doc(user)
    get_db().user_progress.update_one(
        {"username": user},
        {"$push": {"notes": {"topic": t["title"], "question": "Still stuck",
                              "answer": "Revise: " + t["warmup"]}}}
    )
    return jsonify({"level": 1, "task": t["warmup"]})


@app.post("/check-warmup")
def check_warmup():
    b = request.get_json(silent=True) or {}
    t = find_topic(b["topic_id"])
    proof = str(b.get("proof") or "")
    ok = proof.strip().lower() == str(t.get("warmup_answer", "")).strip().lower()
    text = "Correct! Now try the full task." if ok else "Not yet. Try again."
    return jsonify({"passed": ok, "feedback": text, "bonus": 0})


@app.get("/portfolio")
def portfolio():
    prog = user_progress_doc(auth.current_user())
    return jsonify({
        "proofs": prog.get("proofs", []),
        "notes": prog.get("notes", []),
        "passed": prog.get("passed", []),
        "readiness_score": prog.get("readiness_score", 0),
        "target_role": prog.get("target_role", ""),
    })


if __name__ == "__main__":
    app.run(port=5000, debug=True)