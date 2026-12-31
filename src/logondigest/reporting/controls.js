// Progressive offline controls. All input is inert text, including the search index.
(() => {
  "use strict";
  const one = selector => document.querySelector(selector);
  const fr = document.documentElement.lang === "fr";
  const label = (en, french) => fr ? french : en;
  const create = (tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  };
  const normalize = text => text.normalize("NFC").trim().toLowerCase();
  const exportId = document.body.dataset.export;
  const jump = one(".jump");
  if (jump) {
    const input = one("#page-number");
    const go = () => {
      if (!input.reportValidity()) return;
      const number = Number(jump.dataset.start) + input.valueAsNumber - 1;
      location.assign("page-" + String(number).padStart(5, "0") + "-" + exportId + ".html");
    };
    jump.hidden = false;
    jump.querySelector("button").addEventListener("click", go);
    input.addEventListener("keydown", event => { if (event.key === "Enter") go(); });
  }

  function reveal() {
    const row = document.getElementById(location.hash.slice(1));
    if (row && row.matches("details[data-row]")) {
      row.open = true;
      row.scrollIntoView({block: "center"});
    }
  }
  window.addEventListener("hashchange", reveal);
  reveal();

  document.querySelectorAll("button.copy").forEach(button => { button.hidden = false; });
  document.addEventListener("click", async event => {
    const button = event.target.closest("button.copy");
    if (!button) return;
    const code = button.previousElementSibling;
    const original = label("Copy ID", "Copier l’identifiant");
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = label("Copied", "Copié");
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(code);
      button.textContent = label("Selected · Ctrl/Cmd+C", "Sélectionné · Ctrl/Cmd+C");
    }
    setTimeout(() => { button.textContent = original; }, 2500);
  });

  const tools = one("#tools");
  if (!tools) return;
  const catalog = one("#catalog");
  const owner = one("#owner");
  const status = one("#status");
  const due = one("#due");
  const query = one("#query");
  const type = one(".type-filter select");
  const matches = one("#matches");
  const hits = one("#hits");
  const more = one("#more");
  const unassigned = label("Unassigned", "Sans responsable");
  const pageSize = 50;
  // [ID, label, evidence, relative file, owner, status, deadline bucket, date]
  function readCatalog(template) {
    const index = JSON.parse(template.content.textContent);
    template.remove();
    for (const row of index.rows) {
      row[2] = index.evidence[row[2]];
      row[3] = index.files[row[3]];
      if (row.length === 5) {
        const review = index.reviews[row.pop()];
        row.push(...review);
      }
    }
    return index.rows;
  }
  const rows = catalog ? readCatalog(catalog) :
    Array.from(document.querySelectorAll("details[data-row]"), el => {
      const data = el.dataset;
      return [data.row, el.querySelector("strong").textContent,
        el.querySelector("summary").textContent, el,
        data.owner, data.status, data.due, data.date];
    });
  const names = select => select ? new Map(Array.from(select.options, o => [o.value, o.textContent])) : new Map();
  const statuses = names(status);
  const deadlines = names(due);
  if (owner) {
    const owners = new Set(rows.map(row => row[4] || ""));
    if (owners.size <= 500) {
      for (const name of Array.from(owners).sort()) {
        owner.add(new Option(name || unassigned, "o:" + name));
      }
    } else {
      const field = document.createElement("input");
      field.type = "search";
      field.id = "owner";
      field.placeholder = label("Owner name", "Nom du responsable");
      field.autocomplete = "off";
      owner.replaceWith(field);
    }
  }
  const ownerField = one("#owner");
  const searchable = rows.map(r => normalize([r[0], r[1], r[2], r[4], statuses.get(r[5]), deadlines.get(r[6]), r[7]].join(" ")));
  const menu = new Map(Array.from(document.querySelectorAll(".menu a"), a => [a.hash, a]));
  let filtered = [];
  function showPage(number) {
    const first = number * pageSize;
    const pages = Math.ceil(filtered.length / pageSize);
    const fragment = document.createDocumentFragment();
    for (const [id, name, evidence, file, reviewer, state, deadline, date] of filtered.slice(first, first + pageSize)) {
      const link = create("a", "");
      // Only generated local filenames from this export can be destinations.
      if (!/^page-[0-9]+-[a-f0-9]{32}\.html$/.test(file) || !file.endsWith("-" + exportId + ".html")) continue;
      link.href = file + "#row-" + encodeURIComponent(id);
      const summary = create("span", "");
      summary.append(create("strong", name), create("small", evidence), create("code", id));
      link.append(summary);
      if (state) {
        const notes = [reviewer || unassigned, statuses.get(state), deadlines.get(deadline), date].filter(Boolean);
        link.append(create("span", notes.join(" · ")));
        if (deadline === "overdue" || state === "needs_review") link.className = "attention";
      }
      fragment.append(link);
    }
    hits.replaceChildren(fragment);
    hits.hidden = !filtered.length;
    more.hidden = pages < 2;
    more.replaceChildren();
    function move(n) {
      showPage(n);
      tools.scrollIntoView({block: "start"});
    }
    for (const n of Array.from(new Set([0, number-2, number-1, number, number+1, number+2, pages-1])).sort((a,b) => a-b)) {
      if (n < 0 || n >= pages) continue;
      const button = create("button", String(n + 1));
      if (n === number) button.setAttribute("aria-current", "page");
      button.addEventListener("click", () => move(n));
      more.append(button);
    }
    if (pages > 1) {
      const target = document.createElement("input");
      Object.assign(target, {type:"number", min:"1", max:String(pages), value:String(number + 1), required:true});
      target.setAttribute("aria-label", label("Results page", "Page de résultats"));
      const go = create("button", label("Go", "Aller"));
      const open = () => { if (target.reportValidity()) move(target.valueAsNumber - 1); };
      target.addEventListener("keydown", e => { if (e.key === "Enter") open(); });
      go.addEventListener("click", open);
      more.append(target, go);
    }
  }

  function filter() {
    const text = normalize(query.value);
    const selected = ownerField ? ownerField.value : "";
    const byName = selected && ownerField.tagName !== "SELECT";
    const ownerQuery = byName ? normalize(selected) : "";
    const state = status ? status.value : "";
    const when = due ? due.value : "";
    const category = one('input[name="filter"]:checked')?.id || "all";
    const scope = type ? type.value : "both";
    filtered = [];
    rows.forEach((row, i) => {
      const person = row[4] || "";
      const byOwner = !selected || (byName ?
        normalize(person || unassigned).includes(ownerQuery) : "o:" + person === selected);
      const match = byOwner && (!state || state === row[5]) && (!when || when === row[6]) &&
        (!text || searchable[i].includes(text));
      if (!catalog) {
        const el = row[3];
        el.classList.toggle("filtered-out", !match);
        if (category !== "all" && !el.classList.contains(category)) return;
        if (scope !== "both" && !el.classList.contains(scope)) return;
      }
      if (match) filtered.push(row);
    });
    if (catalog) {
      showPage(0);
    } else {
      document.querySelectorAll("section.changes").forEach(section => {
        const count = section.querySelectorAll("details:not(.filtered-out)").length;
        section.classList.toggle("filtered-out", !count);
        const counter = section.querySelector("h2 span");
        if (!counter.dataset.total) counter.dataset.total = counter.textContent;
        counter.textContent = String(count) === counter.dataset.total ?
          counter.dataset.total : count + " / " + counter.dataset.total;
        const link = menu.get("#" + section.id);
        link.hidden = !count;
        link.querySelector("span").textContent = count;
      });
    }
    matches.textContent = filtered.length ? filtered.length + " / " + rows.length :
      label("No matches", "Aucun résultat");
  }
  let wait;
  tools.addEventListener("input", event => {
    if (event.target.tagName !== "INPUT") return;
    clearTimeout(wait);
    wait = setTimeout(filter, 90);
  });
  document.addEventListener("change", event => {
    if (event.target.matches("select, input[type=radio]")) {
      clearTimeout(wait);
      filter();
    }
  });
  one("#clear").addEventListener("click", () => {
    clearTimeout(wait);
    tools.querySelectorAll("input, select").forEach(field => { field.value = ""; });
    if (type) type.value = "both";
    if (one("#all")) one("#all").checked = true;
    filter();
    query.focus();
  });
  tools.hidden = false;
  filter();
})();
