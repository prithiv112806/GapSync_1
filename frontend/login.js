const form = document.getElementById("authForm");
const loginTab = document.getElementById("loginTab");
const signupTab = document.getElementById("signupTab");
const submitBtn = document.getElementById("submitBtn");
const msg = document.getElementById("authMsg");
let mode = "login";

loginTab.onclick = () => { mode = "login"; submitBtn.textContent = "Log in"; msg.textContent = ""; };
signupTab.onclick = () => { mode = "signup"; submitBtn.textContent = "Create account"; msg.textContent = ""; };

(async () => {
  const r = await fetch("/me", { credentials: "include" });
  const d = await r.json();
  if (d.user) window.location.replace("/app.html");
})();

form.onsubmit = async (e) => {
  e.preventDefault();
  const username = document.getElementById("username").value.trim();
  const password = document.getElementById("password").value;
  const url = mode === "login" ? "/login" : "/register";
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ username, password })
  });
  const d = await r.json();
  if (!r.ok) { msg.textContent = d.error || "Failed"; return; }
  window.location.replace("/app.html");
};