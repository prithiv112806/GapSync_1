import json
import os
import tempfile
from datetime import date

from flask import Flask, jsonify, request

app = Flask(__name__, static_folder="../frontend", static_url_path="")
MODEL = os.getenv("MODEL", "gemini-flash-latest")
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
notes, proofs, passed = [], [], set()  # in memory: resets on restart


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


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
    return next(t for t in load("topics.json") if t["id"] == topic_id)


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/roles")
def roles():
    return jsonify(sorted({j["role"] for j in load("jobs.json")}))

# Syllabus upload
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024  # 100 KB


def save_syllabus(data):
    # write a temporary file first, so a failed save cannot damage the old one
    fd, temp = tempfile.mkstemp(dir=DATA, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(temp, os.path.join(DATA, "syllabus.json"))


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
    save_syllabus({"topics": topics})
    return jsonify({"topics": topics})

# Gap finder
@app.post("/analyze-gap")
def analyze_gap():
    body = request.get_json()
    syllabus = body.get("syllabus") or ", ".join(load("syllabus.json")["topics"])
    jobs = [j for j in load("jobs.json") if j["role"] == body["role"]]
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
        return jsonify({**load("fallback.json")[body["role"]], "backup": True})


# Exam-aware plan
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
    topics = load("topics.json")
    if mode == "Exam Shield":
        topics = sorted(topics, key=lambda t: not t["syllabus_overlap"])
    count = 2 if mode == "Normal Mode" else 1
    tasks = [{"id": t["id"], "title": t["title"], "task": t["task"],
              "video_unlocked": False} for t in topics[:count]]
    return jsonify({"mode": mode, "tasks": tasks})


# Video, doubts, proof, step-down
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
    notes.append({"topic": b["topic"], "question": b["question"], "answer": answer})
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
    bonus = 0
    if r["passed"] and t["id"] not in passed:
        passed.add(t["id"])
        proofs.append({"title": t["title"], "proof": b["proof"]})
        bonus = 5
    return jsonify({**r, "bonus": bonus})


@app.post("/step-down")
def step_down():
    t = find_topic(request.get_json()["topic_id"])
    notes.append({"topic": t["title"], "question": "Still stuck",
                  "answer": "Revise: " + t["warmup"]})
    return jsonify({"level": 1, "task": t["warmup"]})


@app.post("/check-warmup")
def check_warmup():
    b = request.get_json()
    t = find_topic(b["topic_id"])
    ok = b["proof"].strip().lower() == t["warmup_answer"]
    text = "Correct! Now try the full task." if ok else "Not yet. Try again."
    return jsonify({"passed": ok, "feedback": text, "bonus": 0})


# Portfolio
@app.get("/portfolio")
def portfolio():
    return jsonify({"proofs": proofs, "notes": notes})


if __name__ == "__main__":
    app.run(port=5000, debug=True)