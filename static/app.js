/* BriefReady 2.0 Frontend Controller */
(() => {
  "use strict";

  const SAMPLES = {
    urban: {
      title: "Urban Threads",
      client: "",
      type: "E-Commerce Store",
      text: "Create an online clothing store called Urban Threads. It should have Home, Shop, About Us and Contact pages. Customers should be able to browse men's and women's clothing, view product images and prices, add items to a cart and place online orders. The design should be modern and minimal, using black, white and beige. It should work on mobile and computers. Our budget is ₹40,000.",
    },
    portal: {
      title: "Customer Portal",
      client: "",
      type: "Web Portal",
      text: "We need a customer portal with document uploads, status updates, CRM integration and a dashboard. The deadline is December 15, 2026. Our budget is $25,000. The client will provide branding assets and the test report.",
    },
    vague: {
      title: "",
      client: "",
      type: "",
      text: "Build a modern, simple, user-friendly website quickly for our startup. It should look attractive and professional, be fast and secure, and maybe support Stripe or Razorpay later if needed.",
    },
  };

  const state = {
    analysis: null,
    activeTab: "input",
    activeSubtab: "all",
    activePriority: "all",
    selectedQuote: null,
    highlightAll: false,
    editingSectionIds: new Set(),
    health: { gemini_configured: false, gemini_model: null },
  };

  // DOM helpers
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message) {
    const toast = $("#toast");
    toast.textContent = message;
    toast.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => toast.classList.add("hidden"), 3200);
  }

  function showError(message) {
    $("#globalErrorText").textContent = message;
    $("#globalError").classList.remove("hidden");
  }

  function clearError() {
    $("#globalError").classList.add("hidden");
  }

  // Theme
  function initTheme() {
    const saved = localStorage.getItem("briefready_theme");
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    setTheme(saved || (prefersDark ? "dark" : "light"));
  }

  function setTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("briefready_theme", theme);
    const isDark = theme === "dark";
    $("#themeIconSun").classList.toggle("hidden", !isDark);
    $("#themeIconMoon").classList.toggle("hidden", isDark);
  }

  // Health Check
  async function checkHealth() {
    try {
      const res = await fetch("/api/health");
      if (!res.ok) throw new Error("Health check failed");
      const data = await res.json();
      state.health = data;
      const dot = $("#engineDot");
      const label = $("#engineLabel");
      if (data.gemini_configured) {
        dot.className = "status-dot gemini";
        label.textContent = "Gemini AI Ready";
      } else {
        dot.className = "status-dot offline";
        label.textContent = "Offline Rules Mode";
      }
    } catch {
      $("#engineLabel").textContent = "Offline Mode";
    }
  }

  // Navigation Tabs
  function switchTab(tabName) {
    if (tabName !== "input" && !state.analysis) return;
    state.activeTab = tabName;
    $$(".nav-step").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tabName);
    });
    $$(".tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === `tab-${tabName}`);
    });
  }

  function enableWorkspaceTabs() {
    $$(".nav-step").forEach((btn) => {
      btn.disabled = false;
    });
    $("#newSessionBtn").classList.remove("hidden");
    $("#heroSection").classList.add("hidden");
  }

  // Analyze Request
  async function handleAnalyzeSubmit(e) {
    e.preventDefault();
    clearError();

    const raw = $("#rawRequestInput").value.trim();
    if (!raw) {
      showError("Please paste or enter a client project request before analyzing.");
      $("#rawRequestInput").focus();
      return;
    }
    if (raw.length < 15) {
      showError("The project request is too short (minimum 15 characters). Add a little more context.");
      $("#rawRequestInput").focus();
      return;
    }

    const submitBtn = $("#analyzeSubmitBtn");
    submitBtn.disabled = true;
    $("#analyzeSpinner").classList.remove("hidden");
    $("#analysisSkeleton").classList.remove("hidden");

    const payload = {
      raw_request: raw,
      prefer_offline: $("#preferOfflineToggle").checked,
      context: {
        project_title: $("#ctxTitle").value.trim(),
        client_name: $("#ctxClient").value.trim(),
        project_type: $("#ctxType").value.trim(),
        notes: $("#ctxNotes").value.trim(),
      },
    };

    try {
      const res = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showError(data.error || "Analysis failed. Please check your input and try again.");
        return;
      }
      state.analysis = data;
      state.selectedQuote = null;
      state.editingSectionIds.clear();
      saveSessionState();
      enableWorkspaceTabs();
      renderAll();
      switchTab("analysis");
      showToast(
        data.mode === "gemini"
          ? "Analysis complete using Gemini AI + evidence verification."
          : "Analysis complete using Offline Rules-Based Engine."
      );
    } catch {
      showError("Network error while reaching BriefReady server. Please verify the server is running.");
    } finally {
      submitBtn.disabled = false;
      $("#analyzeSpinner").classList.add("hidden");
      $("#analysisSkeleton").classList.add("hidden");
    }
  }

  // Session persistence across accidental browser refresh
  function saveSessionState() {
    if (state.analysis) {
      try {
        sessionStorage.setItem("briefready_session", JSON.stringify(state.analysis));
      } catch {
        // Ignore storage quota errors
      }
    }
  }

  function restoreSessionState() {
    try {
      const raw = sessionStorage.getItem("briefready_session");
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed && parsed.original_request && Array.isArray(parsed.requirements)) {
        state.analysis = parsed;
        $("#rawRequestInput").value = parsed.original_request;
        updateCharCounter();
        enableWorkspaceTabs();
        renderAll();
        switchTab("analysis");
      }
    } catch {
      sessionStorage.removeItem("briefready_session");
    }
  }

  // Render All Views
  function renderAll() {
    if (!state.analysis) return;
    renderModeBanner();
    renderSummary();
    renderSourceViewer();
    renderAnalysisCards();
    renderQuestions();
    renderBriefSections();
    renderChecklist();
  }

  function renderModeBanner() {
    const a = state.analysis;
    const banner = $("#modeBanner");
    banner.classList.remove("hidden");
    const badge = $("#modeBadge");
    if (a.mode === "gemini") {
      badge.className = "pill pill-confirmed";
      badge.textContent = `Gemini AI (${a.model_name || "gemini"})`;
    } else {
      badge.className = "pill pill-unclear";
      badge.textContent = "Offline Rules-Based Engine";
    }
    $("#modeReasonText").textContent = a.mode_reason;
    $("#projectTitleDisplay").textContent = `Project: ${a.summary.project_name}`;
  }

  function renderSummary() {
    const s = state.analysis.summary;
    $("#statClarity").textContent = `${s.clarity_score}%`;
    $("#clarityBar").style.width = `${s.clarity_score}%`;
    $("#statConfirmed").textContent = s.confirmed_count;
    $("#statUnclear").textContent = s.unclear_count;
    $("#statMissing").textContent = s.missing_count;
    $("#statVague").textContent = s.vague_count;
    $("#statDecisions").textContent = s.unresolved_decisions_count;

    const openQuestions = state.analysis.questions.filter((q) => q.answer_status !== "answered_sufficient").length;
    const badge = $("#navClarifyCount");
    badge.textContent = openQuestions;
    badge.classList.toggle("hidden", openQuestions === 0);
  }

  function renderSourceViewer() {
    const viewer = $("#originalRequestViewer");
    const text = state.analysis.original_request;
    const spans = [];

    if (state.selectedQuote) {
      const idx = text.toLowerCase().indexOf(state.selectedQuote.toLowerCase());
      if (idx !== -1) {
        spans.push({ start: idx, end: idx + state.selectedQuote.length, cls: "active-quote" });
      }
    } else if (state.highlightAll) {
      state.analysis.requirements.forEach((req) => {
        if (req.evidence) {
          const idx = text.toLowerCase().indexOf(req.evidence.toLowerCase());
          if (idx !== -1) {
            spans.push({
              start: idx,
              end: idx + req.evidence.length,
              cls: req.classification === "Confirmed" ? "confirmed" : "unclear",
            });
          }
        }
      });
      state.analysis.vague_phrases.forEach((vp) => {
        const idx = text.toLowerCase().indexOf(vp.phrase.toLowerCase());
        if (idx !== -1) {
          spans.push({ start: idx, end: idx + vp.phrase.length, cls: "unclear" });
        }
      });
    }

    if (spans.length === 0) {
      viewer.textContent = text;
      return;
    }

    // Sort and merge non-overlapping spans
    spans.sort((a, b) => a.start - b.start);
    const merged = [];
    for (const sp of spans) {
      if (!merged.length || sp.start >= merged[merged.length - 1].end) {
        merged.push(sp);
      }
    }

    let html = "";
    let cursor = 0;
    for (const sp of merged) {
      if (sp.start > cursor) {
        html += escapeHtml(text.slice(cursor, sp.start));
      }
      html += `<mark class="ev-mark ${sp.cls}">${escapeHtml(text.slice(sp.start, sp.end))}</mark>`;
      cursor = sp.end;
    }
    if (cursor < text.length) {
      html += escapeHtml(text.slice(cursor));
    }
    viewer.innerHTML = html;

    const activeMark = viewer.querySelector(".active-quote");
    if (activeMark) {
      activeMark.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  function renderAnalysisCards() {
    const container = $("#analysisCardsContainer");
    const a = state.analysis;
    const sub = state.activeSubtab;

    if (sub === "vague") {
      if (!a.vague_phrases.length) {
        container.innerHTML = `<div class="item-card"><p class="item-desc">No vague terms detected in this request.</p></div>`;
        return;
      }
      container.innerHTML = a.vague_phrases
        .map(
          (vp) => `
        <article class="item-card cls-${vp.resolved ? "Confirmed" : "Unclear"}">
          <div class="item-card-top">
            <span class="item-title">Vague Phrase: "${escapeHtml(vp.phrase)}"</span>
            <span class="pill ${vp.resolved ? "pill-clarified" : "pill-unclear"}">${vp.resolved ? "Addressed" : "Vague Language"}</span>
          </div>
          <p class="item-desc"><strong>Why unclear:</strong> ${escapeHtml(vp.why_unclear)}</p>
          <p class="item-desc"><strong>Needs clarification:</strong> ${escapeHtml(vp.needs_clarification)}</p>
          <button type="button" class="quote-btn" data-quote="${escapeHtml(vp.phrase)}">Locate "${escapeHtml(vp.phrase)}" in request</button>
          <p class="text-xs muted">Suggested question: ${escapeHtml(vp.suggested_question)}</p>
        </article>`
        )
        .join("");
    } else if (sub === "decisions") {
      if (!a.decisions.length) {
        container.innerHTML = `<div class="item-card"><p class="item-desc">No project decisions extracted.</p></div>`;
        return;
      }
      container.innerHTML = a.decisions
        .map((d) => {
          const pillCls =
            d.status === "Selected" ? (d.clarified_by_user ? "pill-clarified" : "pill-confirmed") : d.status === "Suggested" ? "pill-unclear" : "pill-missing";
          const borderCls = d.status === "Selected" ? "Confirmed" : d.status === "Suggested" ? "Unclear" : "Missing";
          return `
        <article class="item-card cls-${borderCls}">
          <div class="item-card-top">
            <span class="item-title">${escapeHtml(d.topic)}</span>
            <span class="pill ${pillCls}">${escapeHtml(d.status)}${d.clarified_by_user ? " · User Clarified" : ""}</span>
          </div>
          ${d.selected_option ? `<p class="item-desc"><strong>Selected option:</strong> ${escapeHtml(d.selected_option)}</p>` : ""}
          ${d.mentioned_options.length ? `<p class="item-desc"><strong>Mentioned options:</strong> ${escapeHtml(d.mentioned_options.join(", "))}</p>` : ""}
          <p class="item-desc">${escapeHtml(d.explanation)}</p>
          ${d.evidence ? `<button type="button" class="quote-btn" data-quote="${escapeHtml(d.evidence)}">Quote: "${escapeHtml(d.evidence)}"</button>` : ""}
        </article>`;
        })
        .join("");
    } else {
      const filtered = sub === "all" ? a.requirements : a.requirements.filter((r) => r.classification === sub);
      if (!filtered.length) {
        container.innerHTML = `<div class="item-card"><p class="item-desc">No requirements in this category.</p></div>`;
        return;
      }
      container.innerHTML = filtered
        .map((r) => {
          const cardCls = r.clarified_by_user ? "Clarified" : r.classification;
          const badgeCls =
            r.classification === "Confirmed"
              ? r.clarified_by_user
                ? "pill-clarified"
                : "pill-confirmed"
              : r.classification === "Unclear"
              ? "pill-unclear"
              : "pill-missing";
          const badgeLabel = r.clarified_by_user ? "Confirmed · User Clarified" : r.classification;
          return `
        <article class="item-card cls-${cardCls}">
          <div class="item-card-top">
            <span class="item-title">${escapeHtml(r.name)}</span>
            <div class="item-badges">
              <span class="pill pill-subtle">${escapeHtml(r.category)}</span>
              <span class="pill ${badgeCls}">${escapeHtml(badgeLabel)}</span>
            </div>
          </div>
          <p class="item-desc">${escapeHtml(r.description)}</p>
          ${
            r.clarified_by_user && r.clarification_answer
              ? `<div class="clarification-callout"><strong>User Clarification Answer:</strong> ${escapeHtml(r.clarification_answer)}</div>`
              : ""
          }
          ${
            r.evidence
              ? `<button type="button" class="quote-btn" data-quote="${escapeHtml(r.evidence)}">Original quote: "${escapeHtml(r.evidence)}"</button>`
              : `<p class="text-xs muted">No direct quote in original request${r.classification === "Missing" ? " — not invented" : ""}.</p>`
          }
          ${r.explanation ? `<p class="text-xs muted">${escapeHtml(r.explanation)}</p>` : ""}
        </article>`;
        })
        .join("");
    }

    container.querySelectorAll(".quote-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedQuote = btn.dataset.quote;
        renderSourceViewer();
      });
    });
  }

  // Clarification Workflow
  function renderQuestions() {
    const container = $("#questionsList");
    const questions = state.analysis.questions;
    const resolved = questions.filter((q) => q.answer_status === "answered_sufficient").length;
    $("#clarifyProgressText").textContent = `${resolved} of ${questions.length} resolved`;

    const filtered =
      state.activePriority === "all" ? questions : questions.filter((q) => q.priority === state.activePriority);

    if (!filtered.length) {
      container.innerHTML = `<div class="item-card"><p class="item-desc">No clarification questions match this filter.</p></div>`;
      return;
    }

    container.innerHTML = filtered
      .map((q) => {
        const prioPill = q.priority === "High" ? "pill-missing" : q.priority === "Medium" ? "pill-unclear" : "pill-subtle";
        const stateClass =
          q.answer_status === "answered_sufficient"
            ? "answered"
            : q.answer_status === "answered_insufficient"
            ? "insufficient"
            : "";
        const statusPill =
          q.answer_status === "answered_sufficient"
            ? `<span class="pill pill-clarified">Applied to Brief</span>`
            : q.answer_status === "answered_insufficient"
            ? `<span class="pill pill-unclear">Needs Specific Detail</span>`
            : `<span class="pill pill-subtle">Unanswered</span>`;
        return `
      <div class="question-card ${stateClass}" data-qid="${escapeHtml(q.id)}">
        <div class="item-card-top">
          <div class="item-badges">
            <span class="pill ${prioPill}">${escapeHtml(q.priority)} Priority</span>
            ${statusPill}
          </div>
        </div>
        <p class="item-title" style="margin: 6px 0 4px;">${escapeHtml(q.question)}</p>
        <p class="text-xs muted" style="margin: 0;"><strong>Why it matters:</strong> ${escapeHtml(q.why_it_matters)}</p>
        <input
          type="text"
          class="answer-input"
          data-qid="${escapeHtml(q.id)}"
          value="${escapeHtml(q.answer || "")}"
          placeholder="Enter client's answer or clarification (leave empty to keep open)…"
        />
        ${q.resolution_note ? `<p class="text-xs muted" style="margin: 6px 0 0;">${escapeHtml(q.resolution_note)}</p>` : ""}
      </div>`;
      })
      .join("");
  }

  async function submitClarifications() {
    const answers = $$(".answer-input").map((inp) => ({
      question_id: inp.dataset.qid,
      answer: inp.value,
    }));

    const btn = $("#applyClarificationsBtn");
    btn.disabled = true;
    try {
      const res = await fetch("/api/clarify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ analysis: state.analysis, answers }),
      });
      const data = await res.json();
      if (!res.ok) {
        showError(data.error || "Could not apply clarification answers.");
        return;
      }
      state.analysis = data;
      saveSessionState();
      renderAll();
      showToast("Clarifications applied. Requirements, brief, and checklist updated.");
    } catch {
      showError("Network error while updating clarifications.");
    } finally {
      btn.disabled = false;
    }
  }

  // Brief Editor
  function renderBriefSections() {
    const container = $("#briefSectionsContainer");
    const confirmedOnly = $("#briefConfirmedOnlyToggle").checked;
    const sections = state.analysis.brief_sections.filter((sec) =>
      confirmedOnly ? sec.status === "Confirmed" || sec.status === "Clarified" : true
    );

    if (!sections.length) {
      container.innerHTML = `<div class="brief-section-card"><p class="muted">No fully confirmed sections yet. Uncheck the filter or answer clarification questions first.</p></div>`;
      return;
    }

    container.innerHTML = sections
      .map((sec) => {
        const isEditing = state.editingSectionIds.has(sec.id);
        const statusCls =
          sec.status === "Confirmed"
            ? "pill-confirmed"
            : sec.status === "Clarified"
            ? "pill-clarified"
            : sec.status === "Partially Confirmed"
            ? "pill-unclear"
            : "pill-missing";

        return `
      <article class="brief-section-card" data-sec-id="${escapeHtml(sec.id)}">
        <div class="brief-section-head">
          <h3>${escapeHtml(sec.title)}</h3>
          <span class="pill ${statusCls}">${escapeHtml(sec.status)}</span>
        </div>
        ${
          isEditing
            ? `<textarea class="brief-editor-textarea" data-sec-editor="${escapeHtml(sec.id)}">${escapeHtml(sec.content)}</textarea>`
            : `<div class="brief-content">${escapeHtml(sec.content)}</div>`
        }
        <div class="brief-section-foot">
          <div class="item-badges">
            ${sec.source_tags.map((t) => `<span class="pill pill-subtle">${escapeHtml(t)}</span>`).join("")}
            ${sec.is_edited ? `<span class="pill pill-indigo">Edited</span>` : ""}
          </div>
          <div class="toolbar-actions">
            ${
              isEditing
                ? `<button type="button" class="btn btn-ghost btn-xs cancel-sec-btn" data-sec-id="${escapeHtml(sec.id)}">Cancel</button>
                   <button type="button" class="btn btn-primary btn-xs save-sec-btn" data-sec-id="${escapeHtml(sec.id)}">Save</button>`
                : `<button type="button" class="btn btn-secondary btn-xs edit-sec-btn" data-sec-id="${escapeHtml(sec.id)}">Edit</button>`
            }
          </div>
        </div>
      </article>`;
      })
      .join("");

    container.querySelectorAll(".edit-sec-btn").forEach((b) =>
      b.addEventListener("click", () => {
        state.editingSectionIds.add(b.dataset.secId);
        renderBriefSections();
      })
    );
    container.querySelectorAll(".cancel-sec-btn").forEach((b) =>
      b.addEventListener("click", () => {
        state.editingSectionIds.delete(b.dataset.secId);
        renderBriefSections();
      })
    );
    container.querySelectorAll(".save-sec-btn").forEach((b) =>
      b.addEventListener("click", async () => {
        const sid = b.dataset.secId;
        const ta = container.querySelector(`[data-sec-editor="${sid}"]`);
        const updatedSections = state.analysis.brief_sections.map((s) =>
          s.id === sid ? { ...s, content: ta.value.trim() || "To be confirmed", is_edited: true } : s
        );
        await persistBriefUpdate(updatedSections, null);
        state.editingSectionIds.delete(sid);
        renderBriefSections();
        showToast("Brief section saved.");
      })
    );
  }

  async function persistBriefUpdate(briefSections, checklist) {
    try {
      const res = await fetch("/api/brief/update", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          analysis: state.analysis,
          brief_sections: briefSections,
          checklist: checklist,
        }),
      });
      if (res.ok) {
        state.analysis = await res.json();
        saveSessionState();
      }
    } catch {
      // Local state still updated as fallback
      if (briefSections) state.analysis.brief_sections = briefSections;
      if (checklist) state.analysis.checklist = checklist;
    }
  }

  // Checklist
  function renderChecklist() {
    const items = state.analysis.checklist;
    const done = items.filter((i) => i.completed).length;
    const pct = items.length ? Math.round((done / items.length) * 100) : 0;
    $("#checklistProgressLabel").textContent = `${done} / ${items.length} completed (${pct}%)`;
    $("#checklistProgressBar").style.width = `${pct}%`;

    const confirmedItems = items.filter((i) => i.status !== "Pending Confirmation");
    const pendingItems = items.filter((i) => i.status === "Pending Confirmation");

    const renderList = (list) =>
      list.length
        ? list
            .map(
              (item) => `
          <label class="check-item ${item.completed ? "done" : ""}">
            <input type="checkbox" data-chk-id="${escapeHtml(item.id)}" ${item.completed ? "checked" : ""} />
            <div>
              <span class="check-title">${escapeHtml(item.title)} <span class="pill ${
                item.status === "Clarified" ? "pill-clarified" : item.status === "Confirmed" ? "pill-confirmed" : "pill-unclear"
              }">${escapeHtml(item.status)}</span></span>
              ${item.notes ? `<span class="check-notes">${escapeHtml(item.notes)}</span>` : ""}
            </div>
          </label>`
            )
            .join("")
        : `<p class="text-sm muted">No items in this group.</p>`;

    $("#checklistContainer").innerHTML = `
      <div class="checklist-col">
        <h3>Confirmed &amp; Clarified Deliverables (${confirmedItems.length})</h3>
        ${renderList(confirmedItems)}
      </div>
      <div class="checklist-col">
        <h3>Pending Client Confirmation (${pendingItems.length})</h3>
        ${renderList(pendingItems)}
      </div>`;

    $("#checklistContainer")
      .querySelectorAll('input[type="checkbox"]')
      .forEach((cb) => {
        cb.addEventListener("change", async () => {
          const updated = state.analysis.checklist.map((item) =>
            item.id === cb.dataset.chkId ? { ...item, completed: cb.checked } : item
          );
          await persistBriefUpdate(null, updated);
          renderChecklist();
        });
      });
  }

  async function handleAddChecklistTask(e) {
    e.preventDefault();
    const title = $("#newTaskInput").value.trim();
    if (!title || !state.analysis) return;
    const status = $("#newTaskStatus").value;
    const newItem = {
      id: `chk-custom-${Date.now()}`,
      title,
      status,
      completed: false,
      related_requirement: "Custom",
      notes: "Added by user",
      is_custom: true,
    };
    const updated = [...state.analysis.checklist, newItem];
    $("#newTaskInput").value = "";
    await persistBriefUpdate(null, updated);
    renderChecklist();
    showToast("Checklist task added.");
  }

  // Copy & Export
  async function copyText(text, label) {
    try {
      await navigator.clipboard.writeText(text);
      showToast(`${label} copied to clipboard.`);
    } catch {
      showError(`Clipboard copy failed for ${label}. Use Download instead.`);
    }
  }

  async function exportFile(format) {
    if (!state.analysis) return;
    try {
      const res = await fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          analysis: state.analysis,
          format,
          include_questions: true,
          include_checklist: true,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showError(err.error || `Failed to export ${format.toUpperCase()}.`);
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      const ext = format === "markdown" ? "md" : format;
      const slug = (state.analysis.summary.project_name || "project-brief")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "");
      a.href = url;
      a.download = `${slug || "project-brief"}-brief.${ext}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast(`Exported ${format.toUpperCase()} successfully.`);
    } catch {
      showError(`Export failed for ${format.toUpperCase()}.`);
    }
  }

  function buildMarkdownForCopy() {
    const a = state.analysis;
    const lines = [`# Project Brief: ${a.summary.project_name}`, ""];
    a.brief_sections.forEach((s) => {
      lines.push(`## ${s.title} [${s.status}]`, s.content, "");
    });
    return lines.join("\n");
  }

  function updateCharCounter() {
    const len = $("#rawRequestInput").value.length;
    $("#charCounter").textContent = `${len.toLocaleString()} / 25,000 characters`;
  }

  // Event Wiring
  function bindEvents() {
    $("#themeToggleBtn").addEventListener("click", () => {
      const curr = document.documentElement.getAttribute("data-theme");
      setTheme(curr === "dark" ? "light" : "dark");
    });

    $("#startAnalyzingBtn").addEventListener("click", () => {
      switchTab("input");
      $("#rawRequestInput").focus();
    });

    $("#newSessionBtn").addEventListener("click", () => {
      state.analysis = null;
      state.selectedQuote = null;
      sessionStorage.removeItem("briefready_session");
      $$(".nav-step").forEach((b, idx) => {
        b.disabled = idx !== 0;
      });
      $("#modeBanner").classList.add("hidden");
      $("#newSessionBtn").classList.add("hidden");
      $("#heroSection").classList.remove("hidden");
      switchTab("input");
      $("#rawRequestInput").focus();
    });

    $("#rawRequestInput").addEventListener("input", updateCharCounter);

    $$(".sample-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const s = SAMPLES[btn.dataset.sample];
        if (!s) return;
        $("#rawRequestInput").value = s.text;
        $("#ctxTitle").value = s.title;
        $("#ctxClient").value = s.client;
        $("#ctxType").value = s.type;
        updateCharCounter();
        clearError();
        showToast("Sample request loaded. Click Analyze Request to run.");
      });
    });

    $("#clearInputBtn").addEventListener("click", () => {
      $("#rawRequestInput").value = "";
      $("#ctxTitle").value = "";
      $("#ctxClient").value = "";
      $("#ctxType").value = "";
      $("#ctxNotes").value = "";
      updateCharCounter();
      clearError();
    });

    $("#analyzeForm").addEventListener("submit", handleAnalyzeSubmit);
    $("#dismissErrorBtn").addEventListener("click", clearError);

    $$(".nav-step").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    $$(".subtab").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeSubtab = btn.dataset.subtab;
        $$(".subtab").forEach((b) => {
          b.classList.toggle("active", b === btn);
          b.setAttribute("aria-selected", b === btn ? "true" : "false");
        });
        renderAnalysisCards();
      });
    });

    $("#highlightAllBtn").addEventListener("click", () => {
      state.selectedQuote = null;
      state.highlightAll = !state.highlightAll;
      $("#highlightAllBtn").classList.toggle("active", state.highlightAll);
      renderSourceViewer();
    });

    $("#goToClarifyBtn").addEventListener("click", () => switchTab("clarify"));

    $$(".priority-filters .btn-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activePriority = btn.dataset.prio;
        $$(".priority-filters .btn-chip").forEach((b) => b.classList.toggle("active", b === btn));
        renderQuestions();
      });
    });

    $("#applyClarificationsBtn").addEventListener("click", submitClarifications);

    $("#copyQuestionsBtn").addEventListener("click", () => {
      if (!state.analysis) return;
      const qText = state.analysis.questions
        .map((q, i) => `${i + 1}. [${q.priority}] ${q.question}${q.answer ? `\n   Answer: ${q.answer}` : ""}`)
        .join("\n");
      copyText(qText, "Clarification questions");
    });

    $("#briefConfirmedOnlyToggle").addEventListener("change", renderBriefSections);
    $("#copyBriefBtn").addEventListener("click", () => state.analysis && copyText(buildMarkdownForCopy(), "Project brief"));
    $("#downloadMdBtn").addEventListener("click", () => exportFile("markdown"));
    $("#exportPdfBtn").addEventListener("click", () => exportFile("pdf"));
    $("#exportPdfFromCheckBtn").addEventListener("click", () => exportFile("pdf"));

    $("#copyChecklistBtn").addEventListener("click", () => {
      if (!state.analysis) return;
      const text = state.analysis.checklist
        .map((c) => `- [${c.completed ? "x" : " "}] ${c.title} (${c.status})`)
        .join("\n");
      copyText(text, "Deliverables checklist");
    });

    $("#addChecklistForm").addEventListener("submit", handleAddChecklistTask);

    $("#engineStatusBtn").addEventListener("click", () => {
      const h = state.health;
      $("#engineModalBody").innerHTML = h.gemini_configured
        ? `<p><strong>Google Gemini API is configured</strong> (Model: <code>${escapeHtml(h.gemini_model)}</code>). Keys stay strictly on the server and are never sent to your browser.</p><p>If the API is unreachable or rate-limited, BriefReady automatically falls back to its transparent Offline Rules-Based Engine.</p>`
        : `<p><strong>Offline Rules-Based Engine Active.</strong> No <code>GEMINI_API_KEY</code> is configured on the server.</p><p>BriefReady remains 100% usable offline using deterministic NLP rules—and never pretends offline results came from Gemini AI. To enable Gemini AI, set <code>GEMINI_API_KEY</code> in your server <code>.env</code> file and restart.</p>`;
      $("#engineModal").showModal();
    });

    $("#closeEngineModal").addEventListener("click", () => $("#engineModal").close());
  }

  // Boot
  initTheme();
  bindEvents();
  checkHealth();
  restoreSessionState();
})();
