"use strict";

/* AI Output Evaluation Workbench frontend.
   Vanilla JS, no dependencies. All server data is rendered through
   escapeHtml() before being inserted into the DOM, because prompts and
   model outputs are untrusted text that may contain markup. */

const state = {
  projects: [],
  currentProject: null,
  criteria: [],
  items: [],
  // Per-item draft evaluation: { scores: {criterionId: score}, preference }
  drafts: {},
};

const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function showToast(message, isError = false) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.className = isError ? "toast error" : "toast";
  toast.hidden = false;
  window.clearTimeout(showToast._timer);
  showToast._timer = window.setTimeout(() => { toast.hidden = true; }, 4500);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const text = await response.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = null; }
  if (!response.ok) {
    const error = data && data.error ? data.error : {};
    const fields = error.fields
      ? " " + Object.entries(error.fields)
          .map(([field, problem]) => `${field}: ${typeof problem === "string" ? problem : JSON.stringify(problem)}`)
          .join("; ")
      : "";
    throw new Error((error.message || `Request failed (${response.status})`) + fields);
  }
  return data;
}

function evaluatorName() {
  return $("#evaluator-name").value.trim();
}

/* ------------------------------------------------------------------ */
/* Projects                                                            */
/* ------------------------------------------------------------------ */

async function loadProjects(selectId = null) {
  const data = await api("/api/projects");
  state.projects = data.projects;
  renderProjectList();
  const target = selectId ?? (state.currentProject && state.currentProject.id);
  if (target && state.projects.some((p) => p.id === target)) {
    await selectProject(target);
  } else if (state.projects.length > 0 && !state.currentProject) {
    await selectProject(state.projects[0].id);
  } else if (state.projects.length === 0) {
    state.currentProject = null;
    $("#project-view").hidden = true;
    $("#empty-state").hidden = false;
  }
}

function renderProjectList() {
  const list = $("#project-list");
  if (state.projects.length === 0) {
    list.innerHTML = '<li class="muted">No projects yet.</li>';
    return;
  }
  list.innerHTML = state.projects.map((project) => `
    <li>
      <button type="button" data-project-id="${project.id}"
              class="${state.currentProject && state.currentProject.id === project.id ? "active" : ""}">
        ${escapeHtml(project.name)}
        <span class="meta">${project.item_count} items · ${project.evaluation_count} evaluations</span>
      </button>
    </li>`).join("");
  list.querySelectorAll("button[data-project-id]").forEach((button) => {
    button.addEventListener("click", () => selectProject(Number(button.dataset.projectId)));
  });
}

async function selectProject(projectId) {
  const data = await api(`/api/projects/${projectId}`);
  state.currentProject = data.project;
  state.criteria = data.project.criteria || [];
  state.drafts = {};
  $("#empty-state").hidden = true;
  $("#project-view").hidden = false;
  $("#project-title").textContent = data.project.name;
  $("#project-description").textContent = data.project.description || "";
  $("#export-csv").href = `/api/projects/${projectId}/export?format=csv`;
  $("#export-json").href = `/api/projects/${projectId}/export?format=json`;
  renderProjectList();
  renderCriteria();
  await loadItems();
  await loadStats();
}

async function loadItems() {
  if (!state.currentProject) return;
  const onlyUnevaluated = $("#only-unevaluated").checked;
  const query = onlyUnevaluated ? "?unevaluated=1" : "";
  const data = await api(`/api/projects/${state.currentProject.id}/items${query}`);
  state.items = data.items;
  renderEvaluateList();
  renderItemList();
  renderProgress(data.total);
}

function renderProgress(totalItems) {
  const evaluated = state.items.filter((item) => item.evaluation_count > 0).length;
  // When the unevaluated filter is on, state.items is a subset; fall back to
  // the stats endpoint numbers already rendered in the stats tab instead.
  const percent = totalItems > 0 ? Math.round((100 * evaluated) / totalItems) : 0;
  $("#progress").innerHTML = `
    <div class="progress-bar"><div class="progress-fill" style="width:${percent}%"></div></div>
    <div class="progress-label">${evaluated} of ${totalItems} items have at least one evaluation (${percent}%)</div>`;
}

/* ------------------------------------------------------------------ */
/* Evaluate tab                                                        */
/* ------------------------------------------------------------------ */

function draftFor(itemId) {
  if (!state.drafts[itemId]) {
    state.drafts[itemId] = { scores: {}, preference: null };
  }
  return state.drafts[itemId];
}

function renderEvaluateList() {
  const container = $("#evaluate-list");
  if (state.items.length === 0) {
    container.innerHTML = '<p class="muted">No items to evaluate. Add items manually or use bulk import.</p>';
    return;
  }
  container.innerHTML = state.items.map((item) => renderEvaluateCard(item)).join("");
  state.items.forEach((item) => wireEvaluateCard(item));
}

function renderEvaluateCard(item) {
  const draft = draftFor(item.id);
  const doneBadge = item.evaluation_count > 0
    ? `<span class="badge done">${item.evaluation_count} evaluation${item.evaluation_count === 1 ? "" : "s"}</span>`
    : '<span class="badge">not evaluated yet</span>';
  const outputs = item.output_b
    ? `<div class="output-grid">
         <div><div class="output-label">Output A</div><div class="output-box">${escapeHtml(item.output_a)}</div></div>
         <div><div class="output-label">Output B</div><div class="output-box">${escapeHtml(item.output_b)}</div></div>
       </div>`
    : `<div><div class="output-label">Output</div><div class="output-box">${escapeHtml(item.output_a)}</div></div>`;

  const scoreFields = state.criteria.map((criterion) => `
    <div class="score-field">
      <strong>${escapeHtml(criterion.name)}</strong>
      <div class="hint">${escapeHtml(criterion.description || "")}</div>
      <div class="score-buttons" data-criterion-id="${criterion.id}">
        ${[1, 2, 3, 4, 5].map((score) => `
          <button type="button" data-score="${score}"
                  class="${draft.scores[criterion.id] === score ? "selected" : ""}"
                  aria-label="${escapeHtml(criterion.name)} score ${score}">${score}</button>`).join("")}
      </div>
    </div>`).join("");

  const preference = item.output_b ? `
    <div>
      <strong>Which output is better?</strong>
      <div class="preference-row" data-preference-for="${item.id}">
        ${["A", "tie", "B"].map((value) => `
          <button type="button" data-preference="${value}"
                  class="${draft.preference === value ? "selected" : ""}">
            ${value === "tie" ? "Tie" : "Output " + value}
          </button>`).join("")}
      </div>
    </div>` : "";

  return `
  <article class="item-card" id="evaluate-item-${item.id}">
    <h4>Item #${item.id}${item.external_id ? ` · ${escapeHtml(item.external_id)}` : ""}${doneBadge}</h4>
    <div class="output-label">Prompt</div>
    <div class="prompt-box">${escapeHtml(item.prompt)}</div>
    ${outputs}
    <div class="score-grid">${scoreFields}</div>
    ${preference}
    <label>Notes
      <textarea data-notes-for="${item.id}" rows="2" placeholder="Why this score? (optional)"></textarea>
    </label>
    <p><button type="button" class="button primary" data-submit-for="${item.id}">Submit evaluation</button></p>
    <div class="existing-evaluations" data-existing-for="${item.id}"></div>
  </article>`;
}

function wireEvaluateCard(item) {
  const card = document.getElementById(`evaluate-item-${item.id}`);
  if (!card) return;
  const draft = draftFor(item.id);

  card.querySelectorAll(".score-buttons").forEach((group) => {
    const criterionId = Number(group.dataset.criterionId);
    group.querySelectorAll("button[data-score]").forEach((button) => {
      button.addEventListener("click", () => {
        draft.scores[criterionId] = Number(button.dataset.score);
        group.querySelectorAll("button").forEach((b) => b.classList.remove("selected"));
        button.classList.add("selected");
      });
    });
  });

  card.querySelectorAll("[data-preference]").forEach((button) => {
    button.addEventListener("click", () => {
      draft.preference = button.dataset.preference;
      card.querySelectorAll("[data-preference]").forEach((b) => b.classList.remove("selected"));
      button.classList.add("selected");
    });
  });

  card.querySelector(`[data-submit-for="${item.id}"]`).addEventListener("click", async () => {
    const evaluator = evaluatorName();
    if (!evaluator) {
      showToast("Enter your evaluator name at the top of the page first.", true);
      $("#evaluator-name").focus();
      return;
    }
    const notes = card.querySelector(`[data-notes-for="${item.id}"]`).value;
    try {
      const result = await api(`/api/items/${item.id}/evaluations`, {
        method: "POST",
        body: JSON.stringify({
          evaluator,
          preference: draft.preference,
          notes,
          scores: draft.scores,
        }),
      });
      showToast(result.created
        ? `Evaluation saved for item #${item.id}.`
        : `Your previous evaluation for item #${item.id} was updated.`);
      await loadItems();
      await loadStats();
      await loadProjects(state.currentProject.id);
    } catch (error) {
      showToast(error.message, true);
    }
  });

  loadExistingEvaluations(item.id);
}

async function loadExistingEvaluations(itemId) {
  const container = document.querySelector(`[data-existing-for="${itemId}"]`);
  if (!container) return;
  try {
    const data = await api(`/api/items/${itemId}/evaluations`);
    if (data.evaluations.length === 0) {
      container.innerHTML = "";
      return;
    }
    const criterionName = (id) => {
      const found = state.criteria.find((c) => String(c.id) === String(id));
      return found ? found.name : `#${id}`;
    };
    container.innerHTML = "<strong>Existing evaluations:</strong><ul>" + data.evaluations.map((evaluation) => {
      const scores = Object.entries(evaluation.scores || {})
        .map(([criterionId, score]) => `${escapeHtml(criterionName(criterionId))}: ${score}`)
        .join(", ");
      const preference = evaluation.preference ? ` · prefers ${escapeHtml(evaluation.preference)}` : "";
      const notes = evaluation.notes ? ` · “${escapeHtml(evaluation.notes)}”` : "";
      return `<li>${escapeHtml(evaluation.evaluator)} — ${escapeHtml(scores)}${preference}${notes}</li>`;
    }).join("") + "</ul>";
  } catch {
    container.innerHTML = "";
  }
}

/* ------------------------------------------------------------------ */
/* Items tab                                                           */
/* ------------------------------------------------------------------ */

function renderItemList() {
  const container = $("#item-list");
  if (state.items.length === 0) {
    container.innerHTML = '<p class="muted">No items yet.</p>';
    return;
  }
  container.innerHTML = `
    <table>
      <thead><tr><th>ID</th><th>Prompt</th><th>Outputs</th><th>Evaluations</th><th></th></tr></thead>
      <tbody>
        ${state.items.map((item) => `
          <tr>
            <td>${item.id}${item.external_id ? `<br><span class="muted">${escapeHtml(item.external_id)}</span>` : ""}</td>
            <td>${escapeHtml(truncate(item.prompt, 120))}</td>
            <td>${item.output_b ? "A + B" : "A only"}</td>
            <td>${item.evaluation_count}</td>
            <td><button type="button" class="button small danger" data-delete-item="${item.id}">Delete</button></td>
          </tr>`).join("")}
      </tbody>
    </table>`;
  container.querySelectorAll("[data-delete-item]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!window.confirm("Delete this item and its evaluations?")) return;
      try {
        await api(`/api/items/${button.dataset.deleteItem}`, { method: "DELETE" });
        showToast("Item deleted.");
        await loadItems();
        await loadStats();
      } catch (error) {
        showToast(error.message, true);
      }
    });
  });
}

function truncate(text, maxLength) {
  return text.length > maxLength ? text.slice(0, maxLength - 1) + "…" : text;
}

/* ------------------------------------------------------------------ */
/* Criteria tab                                                        */
/* ------------------------------------------------------------------ */

function renderCriteria() {
  const container = $("#criteria-list");
  if (state.criteria.length === 0) {
    container.innerHTML = '<p class="muted">No criteria yet. Add at least one to score outputs.</p>';
    return;
  }
  container.innerHTML = `
    <table>
      <thead><tr><th>Criterion</th><th>Description</th><th>Scale</th><th></th></tr></thead>
      <tbody>
        ${state.criteria.map((criterion) => `
          <tr>
            <td><strong>${escapeHtml(criterion.name)}</strong></td>
            <td>${escapeHtml(criterion.description || "")}</td>
            <td>1–5</td>
            <td><button type="button" class="button small danger" data-delete-criterion="${criterion.id}">Delete</button></td>
          </tr>`).join("")}
      </tbody>
    </table>
    <p class="hint">Deleting a criterion also deletes its recorded scores.</p>`;
  container.querySelectorAll("[data-delete-criterion]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!window.confirm("Delete this criterion and all its scores?")) return;
      try {
        await api(`/api/criteria/${button.dataset.deleteCriterion}`, { method: "DELETE" });
        showToast("Criterion deleted.");
        await selectProject(state.currentProject.id);
      } catch (error) {
        showToast(error.message, true);
      }
    });
  });
}

/* ------------------------------------------------------------------ */
/* Statistics tab                                                      */
/* ------------------------------------------------------------------ */

function formatNumber(value, digits = 2) {
  return value === null || value === undefined ? "—" : Number(value).toFixed(digits);
}

function formatPercent(rate) {
  return rate === null || rate === undefined ? "—" : `${(rate * 100).toFixed(1)}%`;
}

async function loadStats() {
  if (!state.currentProject) return;
  try {
    const stats = await api(`/api/projects/${state.currentProject.id}/stats`);
    renderStats(stats);
  } catch (error) {
    $("#stats-view").innerHTML = `<p class="error-list">${escapeHtml(error.message)}</p>`;
  }
}

function renderStats(stats) {
  const progress = stats.progress;
  const percent = progress.percent_complete ?? 0;
  $("#progress").innerHTML = `
    <div class="progress-bar"><div class="progress-fill" style="width:${percent}%"></div></div>
    <div class="progress-label">${progress.evaluated_items} of ${progress.total_items} items have at least one evaluation (${percent}%)</div>`;
  const pairwise = stats.pairwise;
  const cards = `
    <div class="stat-cards">
      <div class="stat-card"><div class="value">${progress.evaluated_items}/${progress.total_items}</div><div class="label">Items evaluated (${progress.percent_complete ?? "—"}%)</div></div>
      <div class="stat-card"><div class="value">${stats.total_evaluations}</div><div class="label">Total evaluations</div></div>
      <div class="stat-card"><div class="value">${formatPercent(pairwise.win_rate_a)}</div><div class="label">Output A win rate (${pairwise.wins_a} wins)</div></div>
      <div class="stat-card"><div class="value">${formatPercent(pairwise.win_rate_b)}</div><div class="label">Output B win rate (${pairwise.wins_b} wins)</div></div>
      <div class="stat-card"><div class="value">${pairwise.ties}</div><div class="label">Pairwise ties</div></div>
    </div>`;

  const criteriaRows = stats.criteria.map((criterion) => {
    const maxCount = Math.max(1, ...Object.values(criterion.distribution));
    const bars = [1, 2, 3, 4, 5].map((score) => {
      const count = criterion.distribution[String(score)] || 0;
      const height = Math.max(2, Math.round((count / maxCount) * 32));
      return `<div class="bar-wrap"><div class="bar" style="height:${height}px" title="Score ${score}: ${count}"></div>${score}</div>`;
    }).join("");
    return `
      <tr>
        <td><strong>${escapeHtml(criterion.name)}</strong></td>
        <td>${criterion.count}</td>
        <td>${formatNumber(criterion.mean)}</td>
        <td>${formatNumber(criterion.median, 1)}</td>
        <td>${formatNumber(criterion.stdev)}</td>
        <td><div class="distribution">${bars}</div></td>
      </tr>`;
  }).join("");

  const agreement = stats.agreement.length === 0
    ? '<p class="muted">Inter-rater agreement appears once two evaluators have judged the same items. Try evaluating the sample items as a second evaluator name.</p>'
    : stats.agreement.map((pair) => `
        <h4>${escapeHtml(pair.evaluator_a)} vs ${escapeHtml(pair.evaluator_b)}
            <span class="muted">(${pair.common_items} common items)</span></h4>
        <p>Preference agreement: ${formatPercent(pair.preference_agreement.percent_agreement)}
           · Cohen's kappa: ${formatNumber(pair.preference_agreement.cohens_kappa, 3)}
           · based on ${pair.preference_agreement.pairs} paired preferences</p>
        ${pair.criteria.length ? `
        <table>
          <thead><tr><th>Criterion</th><th>Pairs</th><th>Exact agreement</th><th>Cohen's kappa</th><th>Mean |difference|</th></tr></thead>
          <tbody>
            ${pair.criteria.map((criterion) => `
              <tr>
                <td>${escapeHtml(criterion.name)}</td>
                <td>${criterion.pairs}</td>
                <td>${formatPercent(criterion.percent_agreement)}</td>
                <td>${formatNumber(criterion.cohens_kappa, 3)}</td>
                <td>${formatNumber(criterion.mean_absolute_difference)}</td>
              </tr>`).join("")}
          </tbody>
        </table>` : ""}`).join("");

  const evaluators = stats.evaluators.length
    ? `<p>${stats.evaluators.map((entry) =>
        `${escapeHtml(entry.evaluator)} (${entry.evaluations})`).join(" · ")}</p>`
    : '<p class="muted">No evaluations yet.</p>';

  $("#stats-view").innerHTML = `
    ${cards}
    <h4>Criterion scores</h4>
    <table>
      <thead><tr><th>Criterion</th><th>Scores</th><th>Mean</th><th>Median</th><th>Std dev</th><th>Distribution (1–5)</th></tr></thead>
      <tbody>${criteriaRows}</tbody>
    </table>
    <h4>Evaluators</h4>
    ${evaluators}
    <h4>Inter-rater agreement</h4>
    ${agreement}`;
}

/* ------------------------------------------------------------------ */
/* Wiring                                                              */
/* ------------------------------------------------------------------ */

function switchTab(tabName) {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.hidden = panel.id !== `tab-${tabName}`;
  });
  if (tabName === "stats") loadStats();
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => switchTab(tab.dataset.tab));
});

$("#project-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  try {
    const result = await api("/api/projects", {
      method: "POST",
      body: JSON.stringify({
        name: form.get("name"),
        description: form.get("description"),
      }),
    });
    event.target.reset();
    showToast(`Project “${result.project.name}” created with the default rubric.`);
    await loadProjects(result.project.id);
  } catch (error) {
    showToast(error.message, true);
  }
});

$("#delete-project").addEventListener("click", async () => {
  if (!state.currentProject) return;
  if (!window.confirm(`Delete project “${state.currentProject.name}” with all items and evaluations?`)) return;
  try {
    await api(`/api/projects/${state.currentProject.id}`, { method: "DELETE" });
    state.currentProject = null;
    showToast("Project deleted.");
    await loadProjects();
  } catch (error) {
    showToast(error.message, true);
  }
});

$("#load-sample").addEventListener("click", async () => {
  try {
    const result = await api("/api/sample-data", { method: "POST", body: "{}" });
    showToast(result.created
      ? "Sample dataset loaded — explore the Evaluate and Statistics tabs."
      : "Sample dataset is already loaded.");
    await loadProjects(result.project.id);
  } catch (error) {
    showToast(error.message, true);
  }
});

$("#item-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.currentProject) return;
  const form = new FormData(event.target);
  try {
    await api(`/api/projects/${state.currentProject.id}/items`, {
      method: "POST",
      body: JSON.stringify({
        prompt: form.get("prompt"),
        output_a: form.get("output_a"),
        output_b: form.get("output_b") || null,
        source: form.get("source") || null,
        external_id: form.get("external_id") || null,
      }),
    });
    event.target.reset();
    showToast("Item added.");
    await loadItems();
    await loadProjects(state.currentProject.id);
  } catch (error) {
    showToast(error.message, true);
  }
});

$("#criterion-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.currentProject) return;
  const form = new FormData(event.target);
  try {
    await api(`/api/projects/${state.currentProject.id}/criteria`, {
      method: "POST",
      body: JSON.stringify({
        name: form.get("name"),
        description: form.get("description"),
      }),
    });
    event.target.reset();
    showToast("Criterion added.");
    await selectProject(state.currentProject.id);
  } catch (error) {
    showToast(error.message, true);
  }
});

$("#import-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.currentProject) return;
  const form = new FormData(event.target);
  const resultBox = $("#import-result");
  try {
    const result = await api(`/api/projects/${state.currentProject.id}/items/import`, {
      method: "POST",
      body: JSON.stringify({
        format: form.get("format"),
        content: form.get("content"),
      }),
    });
    const errors = result.errors && result.errors.length
      ? `<ul class="error-list">${result.errors.map((entry) =>
          `<li>Row ${entry.row}: ${escapeHtml(typeof entry.error === "string" ? entry.error : JSON.stringify(entry.error))}</li>`).join("")}</ul>`
      : "";
    resultBox.innerHTML = `<p class="success-text">Imported ${result.imported} item(s), skipped ${result.skipped}.</p>${errors}`;
    showToast(`Imported ${result.imported} item(s).`);
    await loadItems();
    await loadProjects(state.currentProject.id);
  } catch (error) {
    resultBox.innerHTML = `<p class="error-list">${escapeHtml(error.message)}</p>`;
    showToast(error.message, true);
  }
});

$("#only-unevaluated").addEventListener("change", loadItems);
$("#refresh-stats").addEventListener("click", loadStats);

loadProjects().catch((error) => showToast(error.message, true));
