(() => {
  const I18N = {
    en: {
      studio: "Review Studio",
      safetyPill: "🔒 Review-Only · Writes Disabled",
      refresh: "Refresh",
      copyWrite: "Copy --write CLI",
      kpiProposals: "Proposals",
      kpiWaiting: "Waiting Review",
      kpiWaitingHint: "Requires approval fingerprint",
      kpiApproved: "Approved",
      kpiApprovedHint: "Ready for explicit --write",
      kpiBlocked: "Gate Blocked",
      kpiApplied: "Applied Idempotency",
      kpiAppliedHint: "SQLite deduplicated keys",
      queueTitle: "Review Queue",
      approveAll: "Approve All Waiting",
      filterAll: "All",
      filterWaiting: "Waiting",
      filterApproved: "Approved",
      filterBlocked: "Blocked",
      filterRejected: "Rejected",
      selectPrompt: "Select an item on the left to inspect its diff, RuleGate findings, and approval token.",
      tabRegister: "Audit Register",
      tabEvents: "Pipeline Events",
      beforeCap: "Snapshot (Before)",
      afterCap: "Draft Proposal (After)",
      dropField: "Drop field",
      notePlaceholder: "Optional reviewer note...",
      approveBtn: "Approve Proposal",
      rejectBtn: "Reject Proposal",
      noChanges: "No writable text changes; review findings below.",
      noRows: "No records yet.",
      searchPlaceholder: "Filter item_id, title, or city...",
    },
    zh: {
      studio: "审核工作台",
      safetyPill: "🔒 仅审核预览 · 禁止直接写回目标库",
      refresh: "刷新",
      copyWrite: "复制 --write 发布命令",
      kpiProposals: "总提案数",
      kpiWaiting: "待人工审核",
      kpiWaitingHint: "需校验审批 SHA 指纹",
      kpiApproved: "已批准",
      kpiApprovedHint: "等待终端显式 --write 发布",
      kpiBlocked: "规则门禁拦截",
      kpiApplied: "已写回幂等键",
      kpiAppliedHint: "SQLite 已去重字段键",
      queueTitle: "审核队列",
      approveAll: "一键批准全部待审",
      filterAll: "全部",
      filterWaiting: "待审核",
      filterApproved: "已批准",
      filterBlocked: "有拦截",
      filterRejected: "已拒绝",
      selectPrompt: "从左侧选择任意条目，查看原文与草稿 Diff、规则拦截依据和审批指纹。",
      tabRegister: "审核登记台账",
      tabEvents: "流水线事件日志",
      beforeCap: "快照原文（Before）",
      afterCap: "拟发布草稿（After）",
      dropField: "剔除此字段",
      notePlaceholder: "可选审核备注...",
      approveBtn: "批准此提案",
      rejectBtn: "拒绝此提案",
      noChanges: "本条无写回字段变更，仅需关注下方规则提示。",
      noRows: "暂无记录。",
      searchPlaceholder: "筛选 item_id、标题或城市...",
    },
  };

  const qs = new URLSearchParams(window.location.search);
  const state = {
    lang: (qs.get("lang") || localStorage.getItem("oc_lang")) === "zh" ? "zh" : "en",
    theme: (qs.get("theme") || localStorage.getItem("oc_theme")) === "dark" ? "dark" : "light",
    runId: qs.get("run_id") || "",
    runData: null,
    selectedItemId: qs.get("item") || "",
    filter: qs.get("filter") || "all",
    search: "",
    tab: qs.get("tab") === "events" ? "events" : "register",
    drops: new Set(),
  };

  const el = (id) => document.getElementById(id);

  function t(key) {
    return (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || key;
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg) {
    const node = el("toast");
    node.textContent = msg;
    node.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => node.classList.add("hidden"), 2400);
  }

  function applyThemeAndLang() {
    document.documentElement.dataset.theme = state.theme;
    el("themeBtn").textContent = state.theme === "dark" ? "Light" : "Dark";
    el("langBtn").textContent = state.lang === "zh" ? "中文" : "EN";
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      node.textContent = t(node.dataset.i18n);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
      node.placeholder = t(node.dataset.i18nPlaceholder);
    });
    el("filterPills").querySelectorAll(".pill").forEach((pill) => {
      pill.classList.toggle("active", pill.dataset.filter === state.filter);
    });
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === state.tab);
    });
    el("registerTab").classList.toggle("hidden", state.tab !== "register");
    el("eventsTab").classList.toggle("hidden", state.tab !== "events");
  }

  function tokenizeDiff(text) {
    return String(text || "").match(/\S+|\s+/g) || [];
  }

  function renderWordDiff(oldText, newText) {
    const a = tokenizeDiff(oldText);
    const b = tokenizeDiff(newText);
    if (a.length * b.length > 40000) {
      return { left: esc(oldText), right: esc(newText) };
    }
    const n = a.length;
    const m = b.length;
    const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) {
      for (let j = m - 1; j >= 0; j--) {
        dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
    const leftParts = [];
    const rightParts = [];
    let i = 0;
    let j = 0;
    while (i < n && j < m) {
      if (a[i] === b[j]) {
        const safe = esc(a[i]);
        leftParts.push(safe);
        rightParts.push(safe);
        i++;
        j++;
      } else if (dp[i + 1][j] >= dp[i][j + 1]) {
        const tok = a[i++];
        leftParts.push(/^\s+$/.test(tok) ? esc(tok) : `<span class="tok-del">${esc(tok)}</span>`);
      } else {
        const tok = b[j++];
        rightParts.push(/^\s+$/.test(tok) ? esc(tok) : `<span class="tok-ins">${esc(tok)}</span>`);
      }
    }
    while (i < n) {
      const tok = a[i++];
      leftParts.push(/^\s+$/.test(tok) ? esc(tok) : `<span class="tok-del">${esc(tok)}</span>`);
    }
    while (j < m) {
      const tok = b[j++];
      rightParts.push(/^\s+$/.test(tok) ? esc(tok) : `<span class="tok-ins">${esc(tok)}</span>`);
    }
    return { left: leftParts.join(""), right: rightParts.join("") };
  }

  async function apiGet(url) {
    const res = await fetch(url);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function apiPost(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function statusBadgeClass(status) {
    if (status === "APPROVED") return "badge-approved";
    if (status === "REJECTED") return "badge-rejected";
    return "badge-waiting";
  }

  function filteredProposals() {
    const list = (state.runData && state.runData.proposals) || [];
    const q = state.search.trim().toLowerCase();
    return list.filter((p) => {
      if (state.filter === "waiting" && p.status !== "WAITING_FOR_HUMAN") return false;
      if (state.filter === "approved" && p.status !== "APPROVED") return false;
      if (state.filter === "rejected" && p.status !== "REJECTED") return false;
      if (state.filter === "blocked" && !(p.blocked && p.blocked.length)) return false;
      if (q) {
        const hay = `${p.item_id} ${p.context?.title || ""} ${p.context?.city || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderKpis() {
    const data = state.runData;
    if (!data) return;
    const c = data.counts;
    el("kpiProposals").textContent = c.proposals;
    el("kpiWaiting").textContent = c.waiting;
    el("kpiApproved").textContent = c.approved;
    el("kpiBlocked").textContent = c.blocked;
    el("kpiApplied").textContent = c.applied;
    el("kpiRunMeta").textContent = `run: ${data.run_id} · pack: ${data.meta?.pack || "travel_ticket"}`;
    el("kpiRegisterHint").textContent = `register open: ${c.register_open} · info: ${c.register_info}`;
    el("writeCmdCode").textContent = data.write_command;
  }

  function renderQueue() {
    const list = filteredProposals();
    const root = el("queueList");
    if (!list.length) {
      root.innerHTML = `<div class="empty-state">${esc(t("noRows"))}</div>`;
      return;
    }
    if (!list.some((p) => p.item_id === state.selectedItemId)) {
      state.selectedItemId = list[0].item_id;
      state.drops.clear();
    }
    root.innerHTML = list
      .map((p) => {
        const selected = p.item_id === state.selectedItemId ? "selected" : "";
        const blockedTag = p.blocked?.length
          ? `<span class="status-badge badge-blocked">${p.blocked.length} blocked</span>`
          : "";
        return `
          <button class="queue-item ${selected}" data-item-id="${esc(p.item_id)}" type="button">
            <div class="queue-top">
              <span class="queue-id">${esc(p.item_id)}</span>
              <span>
                ${blockedTag}
                <span class="status-badge ${statusBadgeClass(p.status)}">${esc(p.status)}</span>
              </span>
            </div>
            <div class="queue-sub">${esc(p.context?.city || "")} · ${esc(p.context?.title || "(no title)")}</div>
            <div class="queue-sub">${p.changes.length} diff(s) ${p.written_status ? "· " + esc(p.written_status) : ""}</div>
          </button>`;
      })
      .join("");

    root.querySelectorAll(".queue-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedItemId = btn.dataset.itemId;
        state.drops.clear();
        renderQueue();
        renderInspector();
      });
    });
  }

  function renderInspector() {
    const list = (state.runData && state.runData.proposals) || [];
    const prop = list.find((p) => p.item_id === state.selectedItemId);
    if (!prop) {
      el("inspectorEmpty").classList.remove("hidden");
      el("inspectorBody").classList.add("hidden");
      return;
    }
    el("inspectorEmpty").classList.add("hidden");
    const body = el("inspectorBody");
    body.classList.remove("hidden");

    const findingsHtml = [...(prop.blocked || []).map((f) => ({ ...f, kind: "blocked" })), ...(prop.info || []).map((f) => ({ ...f, kind: "info" }))]
      .map(
        (f) => `
        <div class="finding-card ${f.kind}">
          <strong>${esc(f.kind.toUpperCase())} · ${esc(f.field)} [${esc(f.code)}]</strong>: ${esc(f.reason)}
        </div>`
      )
      .join("");

    const waiting = prop.status === "WAITING_FOR_HUMAN";
    const diffsHtml = prop.changes.length
      ? prop.changes
          .map((chg) => {
            const pair = renderWordDiff(chg.old || "", chg.new || "");
            const dropped = prop.dropped_fields?.includes(chg.field) || state.drops.has(chg.field);
            const dropControl = waiting
              ? `<label class="drop-toggle"><input type="checkbox" class="drop-cb" data-field="${esc(chg.field)}" ${dropped ? "checked" : ""} /> ${esc(t("dropField"))}</label>`
              : dropped
                ? `<span class="status-badge badge-rejected">dropped</span>`
                : "";
            return `
              <div class="diff-card">
                <div class="diff-head">
                  <span class="field-name">${esc(chg.field)}</span>
                  ${dropControl}
                </div>
                <div class="diff-cols">
                  <div class="diff-pane">
                    <div class="pane-cap">${esc(t("beforeCap"))}</div>
                    <div>${pair.left}</div>
                  </div>
                  <div class="diff-pane">
                    <div class="pane-cap">${esc(t("afterCap"))}</div>
                    <div>${pair.right}</div>
                  </div>
                </div>
              </div>`;
          })
          .join("")
      : `<div class="empty-state">${esc(t("noChanges"))}</div>`;

    const actionHtml = waiting
      ? `
        <div class="action-bar">
          <input id="noteInput" class="note-input" type="text" placeholder="${esc(t("notePlaceholder"))}" />
          <button id="rejectBtn" class="btn-reject" type="button">${esc(t("rejectBtn"))}</button>
          <button id="approveBtn" class="btn-approve" type="button">${esc(t("approveBtn"))}</button>
        </div>`
      : `
        <div class="action-bar">
          <span class="status-badge ${statusBadgeClass(prop.status)}">${esc(prop.status)}</span>
          <span class="brand-meta">by ${esc(prop.approved_by || "reviewer")} ${prop.approved_at ? "at " + esc(prop.approved_at) : ""} ${prop.note ? "· " + esc(prop.note) : ""}</span>
        </div>`;

    body.innerHTML = `
      <div class="inspector-header">
        <div>
          <div class="item-title">${esc(prop.item_id)} — ${esc(prop.context?.title || "")}</div>
          <div class="item-context">${esc(prop.context?.city || "")} · ${esc(prop.context?.attraction || "")}</div>
        </div>
        <div class="token-chip">token: ${esc(prop.approval_token)}</div>
      </div>
      ${findingsHtml ? `<div class="findings-list">${findingsHtml}</div>` : ""}
      <div class="diff-list">${diffsHtml}</div>
      ${actionHtml}
    `;

    body.querySelectorAll(".drop-cb").forEach((cb) => {
      cb.addEventListener("change", () => {
        if (cb.checked) state.drops.add(cb.dataset.field);
        else state.drops.delete(cb.dataset.field);
      });
    });

    if (waiting) {
      el("approveBtn").addEventListener("click", () => submitDecision(prop, false));
      el("rejectBtn").addEventListener("click", () => submitDecision(prop, true));
    }
  }

  async function submitDecision(prop, reject) {
    const note = el("noteInput") ? el("noteInput").value.trim() : "";
    try {
      await apiPost("/api/approve", {
        run_id: state.runId,
        item_id: prop.item_id,
        token: prop.approval_token,
        reject,
        note,
        drop_fields: Array.from(state.drops),
      });
      showToast(reject ? `Rejected ${prop.item_id}` : `Approved ${prop.item_id}`);
      await loadRun(state.runId);
    } catch (err) {
      showToast(err.message);
    }
  }

  function renderTables() {
    const data = state.runData;
    if (!data) return;
    const rows = data.register || [];
    el("registerTab").innerHTML = rows.length
      ? `<table>
          <thead><tr><th>Item</th><th>Field</th><th>Code</th><th>Stage</th><th>Status</th><th>Reason &amp; Suggestion</th></tr></thead>
          <tbody>${rows
            .map(
              (r) => `<tr>
                <td><code>${esc(r.item_id)}</code></td>
                <td><code>${esc(r.field)}</code></td>
                <td><span class="status-badge ${r.status === "open" ? "badge-blocked" : "badge-info"}">${esc(r.reason_code)}</span></td>
                <td>${esc(r.stage)}</td>
                <td>${esc(r.status)}</td>
                <td><div>${esc(r.reason)}</div><div class="brand-meta">${esc(r.suggestion)}</div></td>
              </tr>`
            )
            .join("")}</tbody>
        </table>`
      : `<div class="empty-state">${esc(t("noRows"))}</div>`;

    const events = data.events || [];
    el("eventsTab").innerHTML = events.length
      ? `<table>
          <thead><tr><th>Item</th><th>Stage</th><th>Status</th><th>Detail</th><th>Time</th></tr></thead>
          <tbody>${events
            .map(
              (e) => `<tr>
                <td><code>${esc(e.item_id)}</code></td>
                <td>${esc(e.stage)}</td>
                <td><code>${esc(e.status)}</code></td>
                <td><code>${esc(e.detail ? JSON.stringify(e.detail) : "")}</code></td>
                <td>${esc(e.created_at)}</td>
              </tr>`
            )
            .join("")}</tbody>
        </table>`
      : `<div class="empty-state">${esc(t("noRows"))}</div>`;
  }

  async function loadRunsAndData() {
    const meta = await apiGet("/api/runs");
    el("workspaceMeta").textContent = `Workspace: ${meta.workspace} · v${meta.version}`;
    const select = el("runSelect");
    const runs = meta.runs || [];
    if (!runs.length) {
      select.innerHTML = `<option value="">(no runs found)</option>`;
      state.runData = null;
      el("queueList").innerHTML = `<div class="empty-state">Run <code>opencurator demo</code> or <code>opencurator ui --demo</code> first.</div>`;
      return;
    }
    if (!state.runId || !runs.some((r) => r.run_id === state.runId)) {
      state.runId = meta.default_run_id || runs[0].run_id;
    }
    select.innerHTML = runs
      .map((r) => `<option value="${esc(r.run_id)}" ${r.run_id === state.runId ? "selected" : ""}>${esc(r.run_id)} (${r.proposals} items)</option>`)
      .join("");
    await loadRun(state.runId);
  }

  async function loadRun(runId) {
    state.runData = await apiGet(`/api/run?run_id=${encodeURIComponent(runId)}`);
    renderKpis();
    renderQueue();
    renderInspector();
    renderTables();
  }

  function wireEvents() {
    el("runSelect").addEventListener("change", (ev) => {
      state.runId = ev.target.value;
      state.selectedItemId = "";
      state.drops.clear();
      loadRun(state.runId);
    });
    el("refreshBtn").addEventListener("click", () => loadRunsAndData());
    el("copyWriteBtn").addEventListener("click", async () => {
      const cmd = el("writeCmdCode").textContent;
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(cmd);
      }
      showToast("Copied explicit --write CLI command");
    });
    el("themeBtn").addEventListener("click", () => {
      state.theme = state.theme === "dark" ? "light" : "dark";
      localStorage.setItem("oc_theme", state.theme);
      applyThemeAndLang();
    });
    el("langBtn").addEventListener("click", () => {
      state.lang = state.lang === "zh" ? "en" : "zh";
      localStorage.setItem("oc_lang", state.lang);
      applyThemeAndLang();
      renderInspector();
    });
    el("searchInput").addEventListener("input", (ev) => {
      state.search = ev.target.value;
      renderQueue();
    });
    el("filterPills").querySelectorAll(".pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        el("filterPills").querySelectorAll(".pill").forEach((n) => n.classList.remove("active"));
        pill.classList.add("active");
        state.filter = pill.dataset.filter;
        renderQueue();
        renderInspector();
      });
    });
    el("approveAllBtn").addEventListener("click", async () => {
      if (!state.runId) return;
      try {
        const res = await apiPost("/api/approve-all", { run_id: state.runId, note: "Batch approved in Review Studio" });
        showToast(`Approved ${res.approved.length} waiting proposal(s)`);
        await loadRun(state.runId);
      } catch (err) {
        showToast(err.message);
      }
    });
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((n) => n.classList.remove("active"));
        btn.classList.add("active");
        state.tab = btn.dataset.tab;
        el("registerTab").classList.toggle("hidden", state.tab !== "register");
        el("eventsTab").classList.toggle("hidden", state.tab !== "events");
      });
    });
  }

  applyThemeAndLang();
  wireEvents();
  loadRunsAndData().catch((err) => showToast(err.message));
})();
