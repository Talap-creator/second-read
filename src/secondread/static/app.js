(function () {
  const f = document.getElementById("f"), go = document.getElementById("go"), st = document.getElementById("status");
  const save = document.getElementById("save"), out = document.getElementById("out");
  let last = null;
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append("draft", document.getElementById("draft").value);
    fd.append("source_text", document.getElementById("source_text").value);
    fd.append("urls", document.getElementById("urls").value);
    fd.append("semantic", document.getElementById("semantic").checked ? "true" : "false");
    for (const file of document.getElementById("files").files) fd.append("files", file);
    const audio = [...document.getElementById("files").files].some((x) => /\.(mp3|wav|m4a|ogg|flac|mp4|webm|aac)$/i.test(x.name));
    go.disabled = true;
    st.textContent = audio
      ? "Transcribing the audio on this computer… The first audio file downloads a speech model (about 140 MB); an hour of audio can take several minutes on a slow computer."
      : "Checking…";
    try {
      const r = await fetch("/api/check", { method: "POST", body: fd });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || r.statusText);
      last = data; renderReport(out, data); save.hidden = false; st.textContent = "";
      out.scrollIntoView({ behavior: "smooth" });
    } catch (err) { st.textContent = "Error: " + err.message; }
    finally { go.disabled = false; }
  });
  document.getElementById("example").addEventListener("click", async () => {
    const ex = await (await fetch("/static/example.json")).json();
    document.getElementById("draft").value = ex.d;
    document.getElementById("source_text").value = ex.s;
  });
  save.addEventListener("click", async () => {
    if (!last) return;
    const r = await fetch("/api/report.html", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(last) });
    const blob = await r.blob(), a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "second-read-report.html"; a.click();
  });
})();
