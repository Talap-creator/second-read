/* Renders a Second Read report (shared by the web page and the saved HTML report). */
(function () {
  const LABEL = { found: "Found", differs: "Differs", not_found: "Not found" };
  const KIND = { quote: "Quote", name: "Name", title: "Title", number: "Number", date: "Date" };
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function diffHtml(diff) {
    return diff.map((d) => {
      if (d.op === "equal") return `<span class="eq">${esc(d.draft)}</span>`;
      let h = "";
      if (d.draft) h += `<del title="in draft, not in source">${esc(d.draft)}</del>`;
      if (d.source) h += `<ins title="in source">${esc(d.source)}</ins>`;
      return h;
    }).join(" ");
  }

  function draftHtml(draft, results) {
    const spans = results.map((r, i) => ({ s: r.claim.start, e: r.claim.end, i, st: r.status }))
      .filter((x) => x.e > x.s).sort((a, b) => a.s - b.s || b.e - a.e);
    let out = "", pos = 0;
    for (const x of spans) {
      if (x.s < pos) continue; // nested inside a longer item (e.g. a name inside a quote)
      out += esc(draft.slice(pos, x.s));
      out += `<mark class="${x.st}" data-i="${x.i}" title="${LABEL[x.st]}">${esc(draft.slice(x.s, x.e))}</mark>`;
      pos = x.e;
    }
    return out + esc(draft.slice(pos));
  }

  function card(r, i) {
    const c = r.claim;
    const who = c.speaker ? ` <span class="who">attributed to ${esc(c.speaker)}</span>` : "";
    const of = c.person ? ` <span class="who">of ${esc(c.person)}</span>` : "";
    let body = "";
    if (r.diff && r.diff.length) body += `<div class="diff"><div class="cap">Draft vs source</div>${diffHtml(r.diff)}</div>`;
    if (r.snippet) body += `<blockquote class="src"><div class="cap">${esc(r.source)} · ${esc(r.location)} · ${esc(r.method)}</div>${esc(r.snippet)}</blockquote>`;
    if (r.notes && r.notes.length) body += `<ul class="notes">${r.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>`;
    if (!body) body = `<p class="muted">Nothing similar in the sources.</p>`;
    return `<article class="item ${r.status}" id="item-${i}" data-status="${r.status}">
      <header><span class="badge ${r.status}">${LABEL[r.status]}</span><span class="kind">${KIND[c.kind] || c.kind}</span>${who}${of}</header>
      <p class="claim">${c.kind === "quote" ? "“" + esc(c.text) + "”" : esc(c.text)}</p>${body}</article>`;
  }

  window.renderReport = function (el, rep) {
    const s = rep.summary;
    const order = { differs: 0, not_found: 1, found: 2 };
    const idx = rep.results.map((r, i) => i).sort((a, b) => order[rep.results[a].status] - order[rep.results[b].status] || rep.results[a].claim.start - rep.results[b].claim.start);
    const errs = (rep.errors || []).map((e) => `<li>${esc(e)}</li>`).join("");
    el.innerHTML = `
      <div class="summary">
        <button class="chip all on" data-f="all">All <b>${s.total}</b></button>
        <button class="chip differs" data-f="differs">Differs <b>${s.differs}</b></button>
        <button class="chip not_found" data-f="not_found">Not found <b>${s.not_found}</b></button>
        <button class="chip found" data-f="found">Found <b>${s.found}</b></button>
        ${rep.semantic ? "" : '<span class="muted small">meaning-level search was off</span>'}
      </div>
      ${errs ? `<ul class="errors">${errs}</ul>` : ""}
      <p class="muted small">Only exact matches are marked <b>Found</b>. “Not found” means not in the sources you gave, not that it is false.</p>
      <div class="cols">
        <div class="draft"><div class="cap">Your text (unchanged)</div><div class="drafttext">${draftHtml(rep.draft || "", rep.results)}</div></div>
        <div class="items">${idx.map((i) => card(rep.results[i], i)).join("")}</div>
      </div>`;
    el.querySelectorAll("mark[data-i]").forEach((m) => m.addEventListener("click", () => {
      const it = el.querySelector("#item-" + m.dataset.i);
      if (!it) return;
      it.style.display = "";
      it.scrollIntoView({ behavior: "smooth", block: "center" });
      it.classList.add("flash"); setTimeout(() => it.classList.remove("flash"), 1200);
    }));
    el.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => {
      el.querySelectorAll(".chip").forEach((x) => x.classList.toggle("on", x === b));
      el.querySelectorAll(".item").forEach((it) => { it.style.display = b.dataset.f === "all" || it.dataset.status === b.dataset.f ? "" : "none"; });
    }));
  };
})();
