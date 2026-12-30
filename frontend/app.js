const $ = id => document.getElementById(id);
let topic, script = [], index = 0, playing = false, warmup = false;

async function api(url, body) {
  const options = body ? {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(body)
  } : { credentials: "include" };

  const r = await fetch(url, options);
  if (r.status === 401) {
    window.location.replace("/login.html");
    throw new Error("Please log in first.");
  }
  if (!r.ok) throw new Error("Server error " + r.status);
  return r.json();
}

function list(id, items) {
  $(id).replaceChildren(...items.map(text => {
    const li = document.createElement("li");
    li.textContent = text;
    return li;
  }));
}

function showScore(n) {
  $("score").textContent = n;
  $("meter").value = n;
}

function stopVoice() {
  playing = false;
  speechSynthesis.cancel();
}

function openTask(t) {
  topic = t;
  warmup = false;
  stopVoice();
  $("taskTitle").textContent = t.title;
  $("taskText").textContent = t.task;
  $("proof").value = "";
  $("feedback").textContent = "";
  $("answer").textContent = "";
  $("video").hidden = true;
}

// Day 1: plan and gap
async function refreshPlan() {
  const plan = await api("/get-daily-plan?exam_date=" + encodeURIComponent($("exam").value));
  $("badge").textContent = plan.mode;
  const colours = { "Exam Shield": "#fca5a5", "Light Mode": "#fde68a" };
  $("badge").style.background = colours[plan.mode] || "#bbf7d0";
  $("tasks").replaceChildren(...plan.tasks.map(t => {
    const b = document.createElement("button");
    b.textContent = t.title;
    b.onclick = () => openTask(t);
    return b;
  }));
  openTask(plan.tasks[0]);
}

async function uploadSyllabus() {
  const file = $("syllabusFile").files[0];
  if (!file) return ""; // no file: server uses the user's saved MongoDB syllabus or default
  const form = new FormData();
  form.append("file", file);
  const r = await fetch("/upload-syllabus", {
    method: "POST",
    credentials: "include",
    body: form
  });
  if (r.status === 401) {
    window.location.replace("/login.html");
    throw new Error("Please log in first.");
  }
  if (r.status === 413) throw new Error("File is too big (100 KB limit).");
  const data = await r.json();
  if (!r.ok) throw new Error(data.error);
  return data.topics.join(", ");
}

$("go").onclick = async () => {
  $("go").textContent = "Thinking...";
  try {
    const syllabus = await uploadSyllabus();
    const g = await api("/analyze-gap", { role: $("role").value, syllabus });
    list("covered", g.covered_skills);
    list("missing", g.missing_skills);
    list("outdated", g.outdated_skills);
    showScore(g.readiness_score);
    $("backup").hidden = !g.backup;
    await refreshPlan();
    $("dash").hidden = false;
    $("taskCard").hidden = false;
  } catch (e) {
    alert(e.message);
  }
  $("go").textContent = "Find my gap";
};
$("exam").onchange = refreshPlan;

// Day 2: video
function showSlide() {
  const s = script[index];
  $("slide").textContent = s.code;
  $("caption").textContent = s.caption;
  $("time").textContent = s.time;
}

function speak() {
  speechSynthesis.cancel();
  showSlide();
  const voice = new SpeechSynthesisUtterance(script[index].caption);
  voice.onend = () => {
    if (playing && index < script.length - 1) {
      index++;
      speak();
    }
  };
  speechSynthesis.speak(voice);
}

$("stuck").onclick = async () => {
  const r = await api("/mark-stuck", { topic_id: topic.id });
  script = r.slides;
  index = 0;
  $("video").hidden = false;
  showSlide();
};
$("play").onclick = () => { playing = true; speak(); };
$("pause").onclick = () => { stopVoice(); $("question").focus(); };
$("skip").onclick = () => {
  $("feedback").textContent = "Skipped. It will come back later.";
};

// Day 2: doubts, proof, step-down
async function askDoubt(question) {
  if (!question) return;
  stopVoice();
  $("answer").textContent = "Thinking...";
  const s = script[index];
  const r = await api("/ask-doubt", {
    topic: topic.title,
    timestamp: s.time,
    caption: s.caption,
    question
  });
  $("answer").textContent = r.answer;
}
$("ask").onclick = () => askDoubt($("question").value);
document.querySelectorAll(".chip").forEach(c => {
  c.onclick = () => askDoubt(c.textContent);
});

$("still").onclick = async () => {
  const r = await api("/step-down", { topic_id: topic.id });
  warmup = true;
  stopVoice();
  $("taskTitle").textContent = "Level 1 warm-up";
  $("taskText").textContent = r.task;
  $("proof").value = "";
  $("feedback").textContent = "";
  $("taskCard").scrollIntoView({ behavior: "smooth" });
};

$("done").onclick = async () => {
  const url = warmup ? "/check-warmup" : "/check-proof";
  const r = await api(url, { topic_id: topic.id, proof: $("proof").value });
  $("feedback").textContent = r.feedback;
  if (r.bonus) showScore(Math.min(100, Number($("score").textContent) + r.bonus));
  if (warmup && r.passed) {
    openTask(topic);
    $("video").hidden = false;
    $("feedback").textContent = r.feedback;
  }
};

// Day 3: portfolio
$("tabPort").onclick = async () => {
  const p = await api("/portfolio");
  list("proofs", p.proofs.map(x => x.title + ": " + x.proof));
  list("notes", p.notes.map(x => x.topic + " | " + x.question + " | " + x.answer));
  $("learn").hidden = true;
  $("portfolio").hidden = false;
  $("tabPort").classList.add("active");
  $("tabLearn").classList.remove("active");}