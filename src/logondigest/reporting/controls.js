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
  const dark = one("#dark");
  const views = ["summary", "technical", "tracker"];
  const currentView = () => views.find(key => one("#view-" + key)?.checked) || "technical";
  // Only presentation preferences cross file boundaries. Keep row anchors intact.
  let preferences = "";
  function localLink(href) {
    const [path, anchor] = href.split("#");
    const file = path.split("?")[0];
    if (!exportId || !file.endsWith("-" + exportId + ".html")) return href;
    return file + preferences + (anchor ? "#" + anchor : "");
  }
  function updateLinks() {
    if (!exportId) return;
    const params = new URLSearchParams();
    const view = currentView();
    if (view !== "technical") params.set("view", view);
    if (dark.checked) params.set("dark", "1");
    preferences = params.toString() ? "?" + params : "";
    document.querySelectorAll('a[href]:not([href^="#"])').forEach(link => {
      link.setAttribute("href", localLink(link.getAttribute("href")));
    });
  }
  const jump = one(".jump");
  if (jump) {
    const input = one("#page-number");
    const go = () => {
      if (!input.reportValidity()) return;
      const number = Number(jump.dataset.start) + input.valueAsNumber - 1;
      location.assign(localLink("page-" + String(number).padStart(5, "0") + "-" + exportId + ".html"));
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
  const rows = !tools ? [] : catalog ? readCatalog(catalog) :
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
  const selects = [ownerField, status, due, type].filter(el => el?.tagName === "SELECT");
  const categories = Array.from(document.querySelectorAll('input[name="filter"]'));
  const hasText = () => Boolean(query?.value || (ownerField?.tagName === "INPUT" && ownerField.value));
  const searchable = rows.map(r => normalize([r[0], r[1], r[2], r[4], statuses.get(r[5]), deadlines.get(r[6]), r[7]].join(" ")));
  const menu = new Map(Array.from(document.querySelectorAll(".menu a"), a => [a.hash, a]));
  let filtered = [];
  let pageNumber = 0;
  function showPage(number) {
    pageNumber = number;
    const first = number * pageSize;
    const pages = Math.ceil(filtered.length / pageSize);
    const fragment = document.createDocumentFragment();
    for (const [id, name, evidence, file, reviewer, state, deadline, date] of filtered.slice(first, first + pageSize)) {
      const link = create("a", "");
      // Only generated local filenames from this export can be destinations.
      if (!/^page-[0-9]+-[a-f0-9]{32}\.html$/.test(file) || !file.endsWith("-" + exportId + ".html")) continue;
      link.href = localLink(file + "#row-" + encodeURIComponent(id));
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
      remember();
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

  function filter(page = 0) {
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
      showPage(page >= 0 && page * pageSize < filtered.length ? page : 0);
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
  // Per-entry state contains only option positions, presentation and pagination.
  // Free text stays in the document and is never copied into browser storage.
  function remember() {
    const state = {
      exportId, dark: dark.checked, view: currentView(), page: pageNumber,
      options: selects.map(el => el.selectedIndex),
      category: categories.findIndex(el => el.checked), text: hasText()
    };
    try {
      history.replaceState({logondigest: state}, "");
    } catch {
      // Some local-file contexts restrict history updates. The visible controls
      // still drive the restored list even when the previous page was lost.
    }
  }
  function restore() {
    const saved = history.state?.logondigest;
    const state = saved && saved.exportId === exportId ? saved : null;
    const params = new URLSearchParams(location.search);
    const view = state?.view ?? params.get("view");
    const radio = views.includes(view) && one("#view-" + view);
    if (radio) radio.checked = true;
    if (state || params.has("dark")) dark.checked = state?.dark ?? (params.get("dark") === "1");
    updateLinks();
    if (jump) one("#page-number").value = one("#page-number").defaultValue;
    if (!tools) return;
    if (state) {
      selects.forEach((field, i) => {
        const index = state.options[i];
        field.selectedIndex = field.options[index] ? index : 0;
      });
      if (categories[state.category]) categories[state.category].checked = true;
    }
    // A browser can discard autocomplete=off values when rebuilding the page.
    // In that case the result set has changed, so start at its first page.
    filter(state && state.text === hasText() ? state.page : 0);
  }
  let wait;
  function applyFilters() {
    filter();
    remember();
  }
  tools?.addEventListener("input", event => {
    if (event.target.tagName !== "INPUT") return;
    clearTimeout(wait);
    wait = setTimeout(applyFilters, 90);
  });
  document.addEventListener("change", event => {
    if (event.target.matches('#dark, input[name="view"]')) {
      updateLinks();
      remember();
    } else if (tools && event.target.matches('select, input[name="filter"]')) {
      clearTimeout(wait);
      applyFilters();
    }
  });
  one("#clear")?.addEventListener("click", () => {
    clearTimeout(wait);
    tools.querySelectorAll("input, select").forEach(field => { field.value = ""; });
    if (type) type.value = "both";
    if (one("#all")) one("#all").checked = true;
    applyFilters();
    query.focus();
  });
  if (tools) tools.hidden = false;
  restore();
  reveal();
  // On Back/Forward, form restoration may occur after pageshow. Resync on
  // the next task for both a rebuilt document and the back/forward cache.
  window.addEventListener("pageshow", event => {
    if (event.persisted || history.state?.logondigest ||
        performance.getEntriesByType("navigation")[0]?.type === "back_forward") {
      setTimeout(restore, 0);
    }
  });
})();
