const $ = id => document.getElementById(id);
let topic = null, script = [], index = 0, playing = false, warmup = false;
let latestReadinessScore = 0, latestRole = "", savedSyllabusTopics = [];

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
  const safeItems = Array.isArray(items) ? items : [];
  $(id).replaceChildren(...safeItems.map(text => {
    const li = document.createElement("li");
    li.textContent = text;
    return li;
  }));
}

function showScore(n) {
  const val = Math.max(0, Math.min(100, Number(n) || 0));
  latestReadinessScore = val;
  $("score").textContent = val;
  $("meter").value = val;
}

function applyGapResult(g) {
  if (!g || typeof g !== "object") return;
  list("covered", g.covered_skills);
  list("missing", g.missing_skills);
  list("outdated", g.outdated_skills);
  showScore(g.readiness_score);
  $("backup").hidden = !g.backup;
  $("dash").hidden = false;
  $("taskCard").hidden = false;
}

function stopVoice() {
  playing = false;
  speechSynthesis.cancel();
}

function renderSyllabusStatus(topics, hasCustom) {
  const input = $("syllabusFile");
  if (!input || !input.parentElement) return;
  let status = document.getElementById("syllabusStatus");
  if (!status) {
    status = document.createElement("small");
    status.id = "syllabusStatus";
    status.className = "muted";
    status.style.display = "block";
    input.parentElement.appendChild(status);
  }
  const count = Array.isArray(topics) ? topics.length : 0;
  status.textContent = hasCustom
    ? `Saved syllabus active (${count} topics) — stays until you upload a new file`
    : `Default syllabus active (${count} topics) — upload a file to save your own`;
}

function openTask(t) {
  stopVoice();
  warmup = false;
  if (!t || typeof t !== "object") {
    topic = null;
    $("taskTitle").textContent = "No task available";
    $("taskText").textContent = "No tasks were returned for this plan yet.";
    $("proof").value = "";
    $("feedback").textContent = "";
    $("answer").textContent = "";
    $("video").hidden = true;
    return;
  }
  topic = t;
  $("taskTitle").textContent = t.title || "Untitled task";
  $("taskText").textContent = t.task || "";
  $("proof").value = "";
  $("feedback").textContent = "";
  $("answer").textContent = "";
  $("video").hidden = true;
}

async function loadRoles() {
  const select = $("role");
  if (!select) return;
  try {
    const data = await api("/jobs");
    const jobs = Array.isArray(data?.jobs) ? data.jobs : [];
    if (!jobs.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No jobs found in jobs.json";
      select.replaceChildren(opt);
      return;
    }
    select.replaceChildren(...jobs.map(job => {
      const opt = document.createElement("option");
      opt.value = job.id ?? job.title;
      opt.textContent = job.title || "Untitled role";
      return opt;
    }));
  } catch (e) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "Could not load roles";
    select.replaceChildren(opt);
  }
}

async function loadSavedSyllabusState() {
  try {
    const data = await api("/my-syllabus");
    savedSyllabusTopics = Array.isArray(data?.topics) ? data.topics : [];
    if (data?.target_role) {
      latestRole = data.target_role;
      const select = $("role");
      if (select) {
        const match = Array.from(select.options).find(
          o => o.value === data.target_role || o.textContent === data.target_role
        );
        if (match) select.value = match.value;
      }
    }
    if (typeof data?.readiness_score === "number") {
      showScore(data.readiness_score);
    }
    renderSyllabusStatus(savedSyllabusTopics, Boolean(data?.has_custom));

    // Auto-restore cached gap result across logins until role or syllabus changes
    if (data?.gap_result && typeof data.gap_result === "object") {
      applyGapResult(data.gap_result);
      await refreshPlan();
    }
  } catch (_) {
    // Ignore if unauthenticated; api() handles redirect
  }
}

function setActiveTab(tabName) {
  const isPortfolio = tabName === "portfolio";
  $("learn").hidden = isPortfolio;
  $("portfolio").hidden = !isPortfolio;
  $("tabLearn").classList.toggle("active", !isPortfolio);
  $("tabPort").classList.toggle("active", isPortfolio);
}

function renderPortfolioSummary(portfolioData, proofs, notes) {
  const portfolioEl = $("portfolio");
  if (!portfolioEl) return;

  let summary = document.getElementById("portfolioSummary");
  if (!summary) {
    summary = document.createElement("section");
    summary.id = "portfolioSummary";
    summary.className = "card";
    portfolioEl.prepend(summary);
  }

  const score = Number(portfolioData?.readiness_score ?? latestReadinessScore ?? 0);
  const role = portfolioData?.target_role || latestRole || "Not selected yet";
  const passedCount = Array.isArray(portfolioData?.passed) ? portfolioData.passed.length : proofs.length;

  summary.replaceChildren();

  const heading = document.createElement("h2");
  heading.textContent = "Readiness & Snapshot";

  const scoreLine = document.createElement("p");
  scoreLine.innerHTML = `<strong>Readiness Score:</strong> ${score}/100`;

  const metaLine = document.createElement("p");
  metaLine.className = "muted";
  metaLine.textContent = `Target role: ${role} · Tasks passed: ${passedCount} · Proofs: ${proofs.length} · Doubt notes: ${notes.length}`;

  summary.append(heading, scoreLine, metaLine);
}

// Day 1: plan and gap
async function refreshPlan() {
  const plan = await api("/get-daily-plan?exam_date=" + encodeURIComponent($("exam").value));
  const mode = plan?.mode || "Normal";
  $("badge").textContent = mode;
  const colours = { "Exam Shield": "#fca5a5", "Light Mode": "#fde68a" };
  $("badge").style.background = colours[mode] || "#bbf7d0";

  const tasks = Array.isArray(plan?.tasks) ? plan.tasks : [];
  $("tasks").replaceChildren(...tasks.map(t => {
    const b = document.createElement("button");
    b.textContent = t?.title || "Untitled task";
    b.onclick = () => openTask(t);
    return b;
  }));
  openTask(tasks[0]);
}

async function uploadSyllabusIfSelected() {
  const file = $("syllabusFile").files[0];
  if (!file) return null;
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
  if (!r.ok) throw new Error(data.error || "Upload failed.");
  savedSyllabusTopics = Array.isArray(data.topics) ? data.topics : [];
  renderSyllabusStatus(savedSyllabusTopics, true);
  $("syllabusFile").value = "";
  return savedSyllabusTopics;
}

$("go").onclick = async () => {
  const role = $("role").value;
  if (!role) return alert("Please select a target role first.");
  latestRole = $("role").selectedOptions?.[0]?.textContent || role;
  $("go").textContent = "Thinking...";
  try {
    const uploadedTopics = await uploadSyllabusIfSelected();
    const payload = uploadedTopics
      ? { role, syllabus: uploadedTopics }
      : { role };
    const g = await api("/analyze-gap", payload);
    applyGapResult(g);
    await refreshPlan();
  } catch (e) {
    alert(e?.message || "Something went wrong.");
  }
  $("go").textContent = "Find my gap";
};
$("exam").onchange = refreshPlan;

// Day 2: video
function showSlide() {
  const s = script[index];
  if (!s) return;
  $("slide").textContent = s.code || "";
  $("caption").textContent = s.caption || "";
  $("time").textContent = s.time || "";
}

function speak() {
  const s = script[index];
  if (!s) {
    stopVoice();
    return;
  }
  speechSynthesis.cancel();
  showSlide();
  const voice = new SpeechSynthesisUtterance(s.caption || "");
  voice.onend = () => {
    if (playing && index < script.length - 1) {
      index++;
      speak();
    } else {
      playing = false;
    }
  };
  speechSynthesis.speak(voice);
}

$("stuck").onclick = async () => {
  if (!topic?.id) return alert("Select a task first.");
  const r = await api("/mark-stuck", { topic_id: topic.id });
  script = Array.isArray(r?.slides) ? r.slides : [];
  index = 0;
  $("video").hidden = script.length === 0;
  showSlide();
};
$("play").onclick = () => {
  if (!script.length) return;
  playing = true;
  speak();
};
$("pause").onclick = () => { stopVoice(); $("question").focus(); };
$("skip").onclick = () => {
  $("feedback").textContent = "Skipped. It will come back later.";
};

// Day 2: doubts, proof, step-down
async function askDoubt(question) {
  if (!question) return;
  stopVoice();
  $("answer").textContent = "Thinking...";
  const s = script[index] || {};
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const r = await fetch("/ask-doubt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      signal: controller.signal,
      body: JSON.stringify({
        topic: topic?.title || "General",
        timestamp: s.time || "",
        caption: s.caption || "",
        question
      })
    });
    if (r.status === 401) {
      window.location.replace("/login.html");
      return;
    }
    const data = await r.json();
    if (!r.ok) {
      $("answer").textContent = data?.error || "Could not get an answer.";
      return;
    }
    $("answer").textContent = data?.answer || "No answer returned.";
  } catch (e) {
    $("answer").textContent = e?.name === "AbortError"
      ? "AI took too long. Try again or reread: " + (s.caption || topic?.title || "")
      : "Could not reach tutor right now.";
  } finally {
    clearTimeout(timer);
  }
}
$("ask").onclick = () => askDoubt($("question").value);
document.querySelectorAll(".chip").forEach(c => {
  c.onclick = () => askDoubt(c.textContent);
});

$("still").onclick = async () => {
  if (!topic?.id) return alert("Select a task first.");
  const r = await api("/step-down", { topic_id: topic.id });
  warmup = true;
  stopVoice();
  $("taskTitle").textContent = "Level 1 warm-up";
  $("taskText").textContent = r?.task || "";
  $("proof").value = "";
  $("feedback").textContent = "";
  $("taskCard").scrollIntoView({ behavior: "smooth" });
};

$("done").onclick = async () => {
  if (!topic?.id) return alert("Select a task first.");
  const btn = $("done");
  const prevText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Checking...";
  $("feedback").textContent = "Submitting your answer...";
  try {
    const url = warmup ? "/check-warmup" : "/check-proof";
    const r = await api(url, { topic_id: topic.id, proof: $("proof").value });
    $("feedback").textContent = r?.feedback || "Checked.";
    if (r?.bonus) showScore(Math.min(100, Number($("score").textContent) + Number(r.bonus)));
    if (warmup && r?.passed) {
      openTask(topic);
      $("video").hidden = false;
      $("feedback").textContent = r?.feedback || "Warm-up passed.";
    }
  } catch (e) {
    $("feedback").textContent = e?.message || "Could not check answer.";
  } finally {
    btn.disabled = false;
    btn.textContent = prevText;
  }
};

// Day 3: portfolio & navigation
$("tabLearn").onclick = () => {
  stopVoice();
  setActiveTab("learn");
};

$("tabPort").onclick = async () => {
  stopVoice();
  const p = await api("/portfolio");
  const proofs = Array.isArray(p?.proofs) ? p.proofs : [];
  const notes = Array.isArray(p?.notes) ? p.notes : [];
  list("proofs", proofs.map(x => (x?.title || "Proof") + ": " + (x?.proof || "")));
  list("notes", notes.map(x => (x?.topic || "Note") + " | " + (x?.question || "") + " | " + (x?.answer || "")));
  renderPortfolioSummary(p, proofs, notes);
  setActiveTab("portfolio");
};

$("logoutBtn").onclick = async () => {
  stopVoice();
  try {
    await fetch("/logout", { method: "POST", credentials: "include" });
  } catch (_) {
    // Ignore network error and still redirect to login
  }
  window.location.replace("/login.html");
};

(async function init() {
  await loadRoles();
  await loadSavedSyllabusState();
})();