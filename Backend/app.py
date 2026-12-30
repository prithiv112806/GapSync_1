import json
import os
from datetime import date
from flask import Flask, jsonify, redirect, request
import auth
from db import get_db

app = Flask(__name__, static_folder="../frontend", static_url_path="")
auth.setup(app)
MODEL = os.getenv("MODEL", "gemini-flash-latest")
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024  # 100 KB


def ask_ai(prompt, as_json=False):
    from google import genai

    client = genai.Client(http_options={"timeout": 25000})
    config = {"response_mime_type": "application/json"} if as_json else None
    models = [MODEL, "gemini-3.1-flash-lite", "gemini-3.8-flash"]
    error = None
    for model in models:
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
        doc = {"username": username, "proofs": [], "notes": [], "passed": []}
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


@app.get("/roles")
def roles():
    rows = list(get_db().jobs.find({}, {"_id": 0, "role": 1}))
    return jsonify(sorted({r["role"] for r in rows}))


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
    return jsonify({"topics": topics})


@app.post("/analyze-gap")
def analyze_gap():
    body = request.get_json() or {}
    role = body.get("role", "")
    syllabus = body.get("syllabus") or ", ".join(auth.get_user_syllabus_topics())
    jobs = list(get_db().jobs.find({"role": role}, {"_id": 0}))
    prompt = (f"Syllabus: {syllabus}\nJob ads: {json.dumps(jobs)}\n"
              "Return JSON with three lists of short strings: "
              "covered_skills (job skills the syllabus teaches), "
              "missing_skills (job skills it does not teach), "
              "outdated_skills (syllabus items these ads do not value).")
    try:
        result = ask_ai(prompt, as_json=True)
        have = len(result["covered_skills"])
        need = have + len(result["missing_skills"])
        result["readiness_score"] = round(100 * have / need) if need else 0
        result.setdefault("outdated_skills", [])
        return jsonify(result)
    except Exception as e:
        print("AI failed:", e)
        fb = get_db().fallback.find_one({"_id": "default"}, {"_id": 0}) or {}
        sample = fb.get("roles", {}).get(role, {
            "covered_skills": [], "missing_skills": [], "outdated_skills": [], "readiness_score": 0
        })
        return jsonify({**sample, "backup": True})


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
    b = request.get_json()
    try:
        answer = ask_ai(f"Topic: {b['topic']}. At {b['timestamp']} the slide said: "
                        f"{b['caption']}. Student asks: {b['question']}. "
                        "Answer in 2 short plain-English sentences.")
    except Exception as e:
        print("AI failed:", e)
        answer = "I cannot reach the AI now. Read this again: " + b["caption"]
    user = auth.current_user()
    user_progress_doc(user)
    get_db().user_progress.update_one(
        {"username": user},
        {"$push": {"notes": {"topic": b["topic"], "question": b["question"], "answer": answer}}}
    )
    return jsonify({"answer": answer})


@app.post("/check-proof")
def check_proof():
    b = request.get_json()
    t = find_topic(b["topic_id"])
    if not b["proof"].strip():
        return jsonify({"passed": False, "feedback": "Type your answer first.", "bonus": 0})
    try:
        r = ask_ai(f"Task: {t['task']}\nStudent answer: {b['proof']}\nGrade fairly. "
                   'Return JSON {"passed": true or false, "feedback": "one sentence"}',
                   as_json=True)
    except Exception as e:
        print("AI failed:", e)
        return jsonify({"passed": False, "feedback": "Checker is offline.", "bonus": 0})
    user = auth.current_user()
    prog = user_progress_doc(user)
    passed_set = set(prog.get("passed", []))
    bonus = 0
    if r["passed"] and t["id"] not in passed_set:
        bonus = 5
        get_db().user_progress.update_one(
            {"username": user},
            {
                "$addToSet": {"passed": t["id"]},
                "$push": {"proofs": {"title": t["title"], "proof": b["proof"]}},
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
    b = request.get_json()
    t = find_topic(b["topic_id"])
    ok = b["proof"].strip().lower() == t["warmup_answer"]
    text = "Correct! Now try the full task." if ok else "Not yet. Try again."
    return jsonify({"passed": ok, "feedback": text, "bonus": 0})


@app.get("/portfolio")
def portfolio():
    prog = user_progress_doc(auth.current_user())
    return jsonify({"proofs": prog.get("proofs", []), "notes": prog.get("notes", [])})


if __name__ == "__main__":
    app.run(port=5000, debug=True)