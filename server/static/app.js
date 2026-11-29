(function () {
  const { t, complianceLabel, complianceHint, errorMessage } = WorkPulseI18n;
  const VALID_VIEWS = new Set(["overview", "timeline", "reports", "employees", "settings"]);

  const state = {
    view: "overview",
    day: new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" }),
    filter: "all",
    timelineKind: "",
    selectedEmpId: "",
    reportFocusEmpId: "",
    overview: null,
    employees: [],
    reports: [],
    teamSummary: null,
    settings: null,
    settingsDirty: false,
    initialized: true,
    modalEmpId: "",
  };

  const $ = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => el.classList.add("hidden"), 2600);
  }

  async function copyText(text) {
    const str = String(text ?? "");
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(str);
        return true;
      }
    } catch (_) {
      // Fallback below for HTTP LAN origins
    }
    const ta = document.createElement("textarea");
    ta.value = str;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (_) {
      ok = false;
    }
    document.body.removeChild(ta);
    return ok;
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(errorMessage(data.error) || t(`请求失败 (${res.status})`, `Request failed (${res.status})`));
    }
    return data;
  }

  function fmtAge(sec) {
    if (sec === null || sec === undefined) return t("从未连接", "Never connected");
    if (sec < 60) return t(`${sec} 秒前`, `${sec}s ago`);
    if (sec < 3600) return t(`${Math.floor(sec / 60)} 分钟前`, `${Math.floor(sec / 60)}m ago`);
    return t(`${Math.floor(sec / 3600)} 小时前`, `${Math.floor(sec / 3600)}h ago`);
  }

  function reportStatusBadge(rep, empId = "") {
    const clickableAttr = empId ? `data-emp-id="${esc(empId)}"` : "";
    const tag = empId ? "button" : "span";
    const clsExtra = empId ? "badge-btn js-go-reports" : "";
    const typeAttr = empId ? 'type="button"' : "";
    if (!rep) {
      return `<${tag} class="badge badge-muted ${clsExtra}" ${clickableAttr} ${typeAttr}>${t("未生成日报", "No report yet")}</${tag}>`;
    }
    const map = {
      published: ["badge-ok", t("已自动汇总", "Published automatically")],
      confirmed: ["badge-ok", t("员工已确认", "Confirmed by member")],
      draft_pending_review: ["badge-warn", t("待员工确认", "Pending member review")],
      auto_published: ["badge-info", t("超时自动汇总", "Published after timeout")],
    };
    const [cls, text] = map[rep.status] || ["badge-muted", rep.status];
    return `<${tag} class="badge ${cls} ${clsExtra}" ${clickableAttr} ${typeAttr}>${text}</${tag}>`;
  }

  function buildHash() {
    if (state.view === "reports" && state.reportFocusEmpId) {
      return `#reports?emp=${encodeURIComponent(state.reportFocusEmpId)}`;
    }
    if (state.view === "timeline" && state.selectedEmpId) {
      return `#timeline?emp=${encodeURIComponent(state.selectedEmpId)}`;
    }
    return `#${state.view}`;
  }

  function syncHash(replace = false) {
    const target = buildHash();
    if (location.hash === target) return;
    if (replace) history.replaceState(null, "", target);
    else location.hash = target;
  }

  function parseHash() {
    const raw = (location.hash || "").replace(/^#/, "");
    if (!raw) return null;
    const [viewPart, qsPart] = raw.split("?");
    if (!VALID_VIEWS.has(viewPart)) return null;
    const params = new URLSearchParams(qsPart || "");
    const emp = params.get("emp") || "";
    return { view: viewPart, emp };
  }

  function switchView(view, opts = {}) {
    if (!VALID_VIEWS.has(view)) view = "overview";
    state.view = view;
    if (opts.scrollTarget) state.pendingScrollTarget = opts.scrollTarget;

    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    document.querySelectorAll(".view-section").forEach((s) => s.classList.add("hidden"));
    $(`view-${view}`).classList.remove("hidden");

    // Date picker is only meaningful for date-scoped views
    const dateScoped = view === "overview" || view === "timeline" || view === "reports";
    $("topbar-date-wrap").classList.toggle("hidden", !dateScoped);

    const titles = {
      overview: [t("配合状态总览", "Team Overview"), t("实时查看各员工电脑采集状态、权限完整度与当日工作信号", "See device status, collection permissions, and recorded work.")],
      timeline: [t("时间线明细", "Timeline"), t("区分真实产出证据与过程活动，支持按员工和关键词检索", "See file changes separately from activity. Filter by member and keyword.")],
      reports: [t("AI 日报中心", "Daily Reports"), t("自动汇总团队全员日报，支持直接出报或员工核对后汇总", "Generate team reports and review individual drafts.")],
      employees: [t("员工与接入", "Members & Devices"), t("生成 Win / Mac 命令行一键接入指令与员工确认页链接", "Manage members, setup commands, and review links.")],
      settings: [t("策略与 AI 配置", "Policy & AI Settings"), t("切换日报确认流程、工作时段、隐私过滤与大模型接口", "Configure the report workflow, work hours, privacy filters, and model endpoint.")],
    };
    $("page-title").textContent = titles[view][0];
    $("page-subtitle").textContent = titles[view][1];

    if (!opts.fromHash) syncHash(false);
    loadActiveView();
  }

  function openEmployeeReport(empId) {
    state.reportFocusEmpId = empId || "";
    if (empId) state.selectedEmpId = empId;
    switchView("reports");
  }

  function openEmployeeTimeline(empId) {
    if (empId) state.selectedEmpId = empId;
    switchView("timeline");
  }

  function setOverviewFilter(filter) {
    state.filter = filter;
    document.querySelectorAll("#overview-filters .chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.filter === filter);
    });
    document.querySelectorAll("#kpi-strip .kpi-card").forEach((k) => {
      k.classList.toggle("active-kpi", k.dataset.filter === filter);
    });
    renderEmployeeCards();
  }

  async function loadOverview() {
    const data = await api(`/api/dashboard/overview?date=${encodeURIComponent(state.day)}`);
    state.overview = data;
    const c = data.summary_counts;
    const kpis = [
      ["all", "", t("团队成员", "Team members"), c.total],
      ["active", "kpi-ok", t("正常采集中", "Recording"), c.active],
      ["paused", "kpi-warn", t("主动暂停中", "Paused"), c.paused],
      ["permission_missing", "kpi-danger", t("权限缺失", "Missing permissions"), c.permission_missing],
      ["offline", "", t("离线 / 待接入", "Offline / not enrolled"), c.offline + c.never_seen],
    ];
    $("kpi-strip").innerHTML = kpis.map(([filter, cls, label, val]) => `
      <button type="button" class="kpi-card clickable ${cls} ${state.filter === filter ? "active-kpi" : ""}" data-filter="${filter}">
        <div class="kpi-label">${label}</div>
        <div class="kpi-value">${val}</div>
      </button>
    `).join("");

    document.querySelectorAll("#kpi-strip .kpi-card").forEach((card) => {
      card.addEventListener("click", () => setOverviewFilter(card.dataset.filter));
    });

    const s = data.settings;
    $("overview-policy-summary").innerHTML = `
      <button type="button" class="badge badge-info badge-btn js-go-settings" data-target="settings-sec-workflow">
        ${s.report_mode === "direct" ? t("当前流程：直接汇总给老板", "Workflow: direct publishing") : t("当前流程：员工先确认再汇总", "Workflow: member review")}
      </button>
      <button type="button" class="badge ${s.screenshot_ocr_enabled ? "badge-ok" : "badge-muted"} badge-btn js-go-settings" data-target="settings-sec-policy">
        ${t("定时截屏识字：", "Scheduled OCR: ")}${s.screenshot_ocr_enabled ? t("默认开启", "Enabled") : t("已关闭", "Off")}
      </button>
      <button type="button" class="badge ${s.has_llm_api_key ? "badge-ok" : "badge-muted"} badge-btn js-go-settings" data-target="settings-sec-llm">
        ${s.has_llm_api_key ? t("AI 模型已接入", "AI model connected") : t("规则整理模式", "Rule-based summaries")}
      </button>
    `;
    document.querySelectorAll(".js-go-settings").forEach((btn) => {
      btn.addEventListener("click", () => switchView("settings", { scrollTarget: btn.dataset.target }));
    });
    renderEmployeeCards();
  }

  function renderEmployeeCards() {
    if (!state.overview) return;
    const list = state.overview.employees.filter((e) => {
      if (state.filter === "all") return true;
      if (state.filter === "offline") return e.compliance.code === "offline" || e.compliance.code === "never_seen";
      return e.compliance.code === state.filter;
    });
    if (!list.length) {
      $("employee-cards").innerHTML = `<div class="panel"><p class="muted">${t("当前筛选条件下没有员工记录。可切换筛选或点击左侧「员工与接入」添加成员。", "No members match this filter. Change the filter or add a member from Members & Devices.")}</p></div>`;
      return;
    }
    $("employee-cards").innerHTML = list.map((emp) => {
      const comp = emp.compliance;
      const osTag = emp.os_type ? `${esc(emp.os_type)} · ${esc(emp.device_name || t("未命名", "Unnamed"))}` : t("未绑定设备", "No device enrolled");
      const sevClass = `badge-${comp.severity}`;
      const events = comp.today_work_signals;
      const files = comp.today_file_outputs;
      const queued = emp.queue_backlog || 0;
      const workSignals = t(
        `${events} 条 / ${files} 文件`,
        `${events} ${events === 1 ? "event" : "events"} / ${files} ${files === 1 ? "file" : "files"}`,
      );
      return `
        <article class="emp-card">
          <div class="emp-card-head">
            <div>
              <div class="emp-name">${esc(emp.name)} <span class="muted">${esc(emp.department || "")}</span></div>
              <div class="emp-sub">${osTag}</div>
            </div>
            <span class="badge ${sevClass}">${esc(complianceLabel(comp))}</span>
          </div>
          <div class="muted">${esc(complianceHint(comp))}${emp.active_app ? t(` · 当前窗口：${esc(emp.active_app)}`, ` · Active window: ${esc(emp.active_app)}`) : ""}</div>
          <div class="emp-meta-grid">
            <div class="meta-item"><span>${t("最近心跳", "Last check-in")}</span><strong>${fmtAge(comp.heartbeat_age_seconds)}</strong></div>
            <div class="meta-item"><span>${t("今日有效信号 / 产出", "Work signals / files")}</span><strong>${workSignals}</strong></div>
            <div class="meta-item"><span>${t("今日手动暂停", "Paused today")}</span><strong>${comp.paused_minutes_today} ${t("分钟", "min")}</strong></div>
            <div class="meta-item"><span>${t("待补传队列", "Pending uploads")}</span><strong>${queued} ${t("条", queued === 1 ? "event" : "events")}</strong></div>
          </div>
          <div class="perm-row">
            <span class="perm-pill ${emp.accessibility ? "ok" : "bad"}">${t("窗口文字：", "Window text: ")}${emp.accessibility ? t("正常", "OK") : t("未授权", "Not granted")}</span>
            <span class="perm-pill ${emp.screen_recording ? "ok" : "bad"}">${t("屏幕识字：", "Screenshot OCR: ")}${emp.screen_recording ? t("正常", "OK") : t("未授权", "Not granted")}</span>
          </div>
          <div class="emp-card-foot">
            ${reportStatusBadge(emp.report, emp.id)}
            <div class="btn-row">
              <button class="btn btn-secondary btn-sm js-go-timeline" data-id="${esc(emp.id)}" type="button">${t("时间线", "Timeline")}</button>
              <button class="btn btn-secondary btn-sm js-go-reports" data-emp-id="${esc(emp.id)}" type="button">${t("看日报", "Open report")}</button>
            </div>
          </div>
        </article>
      `;
    }).join("");

    document.querySelectorAll("#employee-cards .js-go-timeline").forEach((btn) => {
      btn.addEventListener("click", () => openEmployeeTimeline(btn.dataset.id));
    });
    document.querySelectorAll("#employee-cards .js-go-reports").forEach((btn) => {
      btn.addEventListener("click", () => openEmployeeReport(btn.dataset.empId));
    });
  }

  async function loadTimeline() {
    const ov = await api(`/api/dashboard/overview?date=${encodeURIComponent(state.day)}`);
    const sel = $("timeline-employee");
    const emps = ov.employees;
    if (!emps.length) {
      sel.innerHTML = `<option value=''>${t("暂无员工", "No members")}</option>`;
      $("timeline-list").innerHTML = `<div class="panel"><p class="muted">${t("暂无员工数据。", "No member data.")}</p></div>`;
      return;
    }
    const prev = state.selectedEmpId || sel.value || emps[0].id;
    sel.innerHTML = emps.map((e) => `<option value="${esc(e.id)}">${esc(e.name)} (${esc(complianceLabel(e.compliance))})</option>`).join("");
    sel.value = emps.some((e) => e.id === prev) ? prev : emps[0].id;
    state.selectedEmpId = sel.value;
    syncHash(true);

    const q = $("timeline-search").value.trim();
    const url = `/api/employees/${encodeURIComponent(sel.value)}/timeline?date=${encodeURIComponent(state.day)}&kind=${encodeURIComponent(state.timelineKind)}&q=${encodeURIComponent(q)}`;
    const data = await api(url);
    if (!data.events.length) {
      $("timeline-list").innerHTML = `<div class="panel"><p class="muted">${t("该筛选条件下当天暂无采集事件。", "No matching events on this date.")}</p></div>`;
      return;
    }
    const kindLabels = {
      file_change: [t("产出证据 · 文件变化", "Output evidence · File change"), "kind-output", "badge-ok"],
      activity: [t("过程活动 · 软件窗口", "Activity · App window"), "", "badge-muted"],
      browser_visit: [t("过程活动 · 网页访问", "Activity · Web visit"), "", "badge-muted"],
      screen: [t("本地识字 · 屏幕抽样", "Local OCR · Screenshot"), "kind-ocr", "badge-info"],
      visible_text: [t("本地识字 · 窗口文字", "Captured text · Window"), "kind-ocr", "badge-info"],
      pause: [t("配合状态 · 员工暂停", "Collection · Paused by member"), "kind-control", "badge-warn"],
      resume: [t("配合状态 · 恢复采集", "Collection · Resumed"), "kind-control", "badge-ok"],
      permission_change: [t("配合状态 · 权限变化", "Collection · Permissions changed"), "kind-control", "badge-danger"],
      gap: [t("系统说明 · 采集间隔", "System · Collection gap"), "kind-control", "badge-warn"],
    };
    const CODE_EXTS = /\.(py|js|jsx|ts|tsx|json|sql|sh|ps1|swift|css|html|yaml|yml|toml)$/i;
    const DOC_EXTS = /\.(md|txt|docx|pptx)$/i;
    function formatTimelineBody(ev) {
      if (!ev.text) return "";
      const snippet = ev.text.slice(0, 800);
      const title = ev.title || "";
      if (ev.kind === "file_change" && CODE_EXTS.test(title)) {
        return `<pre class="event-code">${esc(snippet)}</pre>`;
      }
      if (ev.kind === "file_change" && (DOC_EXTS.test(title) || /^#{1,4}\s/m.test(snippet))) {
        return `<div class="event-body-rich">${WorkPulseReport.renderBlocks(snippet.split(/\r?\n/))}</div>`;
      }
      return `<div class="event-body">${esc(snippet)}</div>`;
    }

    $("timeline-list").innerHTML = data.events.map((ev) => {
      const [label, rowCls, badgeCls] = kindLabels[ev.kind] || [ev.kind, "", "badge-muted"];
      const timeStr = (ev.captured_at || "").slice(11, 19);
      const title = ev.title || ev.app || "";
      const meta = [];
      if (ev.payload && ev.payload.slide_count) meta.push(t(`${ev.payload.slide_count} 页 PPT`, `${ev.payload.slide_count} slides`));
      if (ev.payload && ev.payload.size_bytes) meta.push(`${Math.max(1, Math.round(ev.payload.size_bytes / 1024))} KB`);
      if (ev.payload && ev.payload.url) meta.push(ev.payload.url);
      if (ev.payload && ev.payload.reason) meta.push(ev.payload.reason);
      return `
        <div class="event-row ${rowCls}">
          <div class="event-top">
            <div>
              <span class="event-time">${esc(timeStr)}</span>
              <span class="badge ${badgeCls}" style="margin-left:6px;">${esc(label)}</span>
              <span class="event-title" style="margin-left:8px;">${esc(ev.app ? `[${ev.app}] ` : "")}${esc(title)}</span>
            </div>
            <span class="muted">#${ev.id}${meta.length ? ` · ${esc(meta.join(" · "))}` : ""}</span>
          </div>
          ${formatTimelineBody(ev)}
        </div>
      `;
    }).join("");
  }

  async function generateSingleReport(empId, force = true) {
    try {
      showToast(t("正在生成该员工日报…", "Generating this report…"));
      await api("/api/reports/generate", {
        method: "POST",
        body: JSON.stringify({ date: state.day, employee_id: empId, force }),
      });
      showToast(t("日报已更新", "Report updated"));
      await loadReports();
    } catch (err) {
      showToast(err.message);
    }
  }

  async function loadReports() {
    const [repData, setData, ovData] = await Promise.all([
      api(`/api/reports?date=${encodeURIComponent(state.day)}`),
      api("/api/settings"),
      api(`/api/dashboard/overview?date=${encodeURIComponent(state.day)}`),
    ]);
    state.reports = repData.reports;
    state.teamSummary = repData.team_summary;
    const allEmps = ovData.employees || [];
    const mode = setData.settings.report_mode;
    $("reports-mode-badge").textContent = mode === "direct" ? t("模式 A：AI 直接汇总给老板", "Mode A: Publish directly") : t("模式 B：先出草稿给员工确认", "Mode B: Member review");

    const filterSel = $("reports-employee-filter");
    filterSel.innerHTML = `<option value="">${t("全部成员（含全员汇总）", "All members and team summary")}</option>` +
      allEmps.map((e) => `<option value="${esc(e.id)}">${esc(e.name)} · ${esc(e.department || t("团队成员", "Team members"))}</option>`).join("");
    if (state.reportFocusEmpId && allEmps.some((e) => e.id === state.reportFocusEmpId)) {
      filterSel.value = state.reportFocusEmpId;
    } else {
      state.reportFocusEmpId = "";
      filterSel.value = "";
    }
    syncHash(true);

    const focusId = state.reportFocusEmpId;
    const focusedEmp = focusId ? allEmps.find((e) => e.id === focusId) : null;

    if (focusedEmp) {
      $("team-summary-card").classList.add("hidden");
      $("report-focus-banner").classList.remove("hidden");
      $("focus-banner-title").textContent = t(`正在查看：${focusedEmp.name} 的 ${state.day} 工作日报`, `${focusedEmp.name} · Daily report for ${state.day}`);
      $("focus-banner-sub").textContent = `${focusedEmp.department || t("团队成员", "Team members")} · ${focusedEmp.os_type || t("未接入设备", "No device enrolled")} · ${t("配合状态：", "Collection: ")}${complianceLabel(focusedEmp.compliance)}`;
    } else {
      $("report-focus-banner").classList.add("hidden");
      $("team-summary-card").classList.remove("hidden");

      if (repData.team_summary) {
        const ts = repData.team_summary;
        $("team-summary-meta").innerHTML =
          t(`更新于 ${esc(WorkPulseReport.formatFriendlyTime(ts.generated_at))} `, `Updated ${esc(WorkPulseReport.formatFriendlyTime(ts.generated_at))} `) +
          `<span class="rp-engine-pill">${esc(WorkPulseReport.formatEngineBadge(ts.generator))}</span>`;
        $("team-summary-body").innerHTML = WorkPulseReport.renderStructuredReport(ts.markdown, { isTeamSummary: true });
      } else {
        $("team-summary-meta").textContent = t("当天尚未生成全员汇总日报，点击右上角「生成今日全部日报」即可生成。", "No team summary for this date. Select Generate all reports to create one.");
        $("team-summary-body").innerHTML = `<p class="muted">${t("暂无汇总内容。", "No summary yet.")}</p>`;
      }
      $("team-quick-jump").innerHTML = allEmps.length
        ? `<span class="muted">${t("快速定位单人日报：", "Jump to a member:")}</span>` + allEmps.map((e) =>
            `<button type="button" class="chip js-quick-jump-emp" data-emp-id="${esc(e.id)}">${esc(e.name)}</button>`
          ).join("")
        : "";
      document.querySelectorAll(".js-quick-jump-emp").forEach((btn) => {
        btn.addEventListener("click", () => openEmployeeReport(btn.dataset.empId));
      });
    }

    const visibleReports = focusId
      ? repData.reports.filter((r) => r.employee_id === focusId)
      : repData.reports;

    if (!visibleReports.length) {
      if (focusedEmp) {
        $("employee-reports-list").innerHTML = `
          <div class="panel">
            <h3 style="margin-bottom:6px;">${esc(focusedEmp.name)} · ${esc(state.day)} · ${t("尚未生成日报", "No report yet")}</h3>
            <p class="muted" style="margin-bottom:12px;">${t("可能尚未到每日自动汇总时间，或该成员当天暂未上传工作记录。", "Reports are generated at the scheduled time or after events have been uploaded.")}</p>
            <div class="btn-row">
              <button id="btn-empty-gen-one" class="btn btn-primary" type="button">${t(`立即为 ${esc(focusedEmp.name)} 生成今日日报`, `Generate report for ${esc(focusedEmp.name)}`)}</button>
              <button id="btn-empty-view-tl" class="btn btn-secondary" type="button">${t("查看 TA 的时间线", "Open member timeline")}</button>
            </div>
          </div>
        `;
        $("btn-empty-gen-one").addEventListener("click", () => generateSingleReport(focusedEmp.id, true));
        $("btn-empty-view-tl").addEventListener("click", () => openEmployeeTimeline(focusedEmp.id));
      } else {
        $("employee-reports-list").innerHTML = `<div class="panel"><p class="muted">${t("当天暂无员工个人日报，点击上方「生成今日全部日报」。", "No member reports on this date. Select Generate all reports to create them.")}</p></div>`;
      }
      return;
    }

    $("employee-reports-list").innerHTML = visibleReports.map((r) => {
      const m = r.metadata || {};
      const initial = esc((r.employee_name || "?").trim().slice(0, 1));
      const compCode = m.compliance_code || "active";
      const files = Number(m.file_output_count ?? 0);
      const events = Number(m.event_count ?? 0);
      const dotCls = { active: "ok", paused: "warn", permission_missing: "danger" }[compCode] || "muted";
      const kpiStrip = `
        <div class="rp-kpi-strip">
          <span class="rp-kpi-pill"><strong>${files}</strong> ${t("项文件产出", files === 1 ? "file output" : "file outputs")}</span>
          <span class="rp-kpi-pill"><strong>${events}</strong> ${t("条采集记录", events === 1 ? "event" : "events")}</span>
          <span class="rp-kpi-pill">${t("暂停", "Paused")} <strong>${Number(m.paused_minutes ?? 0)}</strong> ${t("分钟", "min")}</span>
          <span class="rp-kpi-pill"><i class="rp-dot rp-dot-${dotCls}"></i>${t("配合状态：", "Collection: ")}${esc(complianceLabel({code:m.compliance_code,label:m.compliance_label}) || t("正常", "OK"))}</span>
        </div>
      `;
      return `
        <article class="report-card" data-emp-id="${esc(r.employee_id)}">
          <div class="report-head">
            <div class="rp-head-left">
              <div class="rp-avatar">${initial}</div>
              <div>
                <div class="rp-title-line">
                  <h3>${esc(r.employee_name)}</h3>
                  ${r.department ? `<span class="rp-dept-pill">${esc(r.department)}</span>` : ""}
                  ${r.os_type ? `<span class="rp-os-pill">${esc(r.os_type)}</span>` : ""}
                </div>
                <p class="muted rp-meta-line">
                  ${t("更新于", "Updated")} ${esc(WorkPulseReport.formatFriendlyTime(r.generated_at))}
                  <span class="rp-engine-pill">${esc(WorkPulseReport.formatEngineBadge(r.generator))}</span>
                  ${r.confirmed_at ? `<span class="rp-confirmed-note">· ${t("员工已确认", "Confirmed")} ${esc(WorkPulseReport.formatFriendlyTime(r.confirmed_at))}</span>` : ""}
                </p>
              </div>
            </div>
            <div class="btn-row">
              ${reportStatusBadge(r)}
              <button class="btn btn-secondary btn-sm js-rep-timeline" data-emp-id="${esc(r.employee_id)}" type="button">${t("看 TA 时间线", "Open timeline")}</button>
              <button class="btn btn-secondary btn-sm js-rep-regen" data-emp-id="${esc(r.employee_id)}" type="button">${t("重新生成", "Regenerate")}</button>
              <button class="btn btn-secondary btn-sm js-rep-copy" data-emp-id="${esc(r.employee_id)}" type="button">${t("复制日报", "Copy report")}</button>
              <a class="btn ${mode === "employee_review" ? "btn-primary" : "btn-secondary"} btn-sm" href="/employee.html?token=${encodeURIComponent(r.review_token)}&date=${encodeURIComponent(state.day)}" target="_blank">${mode === "employee_review" ? t("打开员工核对页", "Open review page") : t("员工核对页", "Review page")}</a>
            </div>
          </div>
          ${kpiStrip}
          <div class="rp-structured-body">${WorkPulseReport.renderStructuredReport(r.final_markdown, { stripTopTitle: true })}</div>
        </article>
      `;
    }).join("");

    document.querySelectorAll(".js-rep-timeline").forEach((b) => {
      b.addEventListener("click", () => openEmployeeTimeline(b.dataset.empId));
    });
    document.querySelectorAll(".js-rep-regen").forEach((b) => {
      b.addEventListener("click", () => generateSingleReport(b.dataset.empId, true));
    });
    document.querySelectorAll(".js-rep-copy").forEach((b) => {
      b.addEventListener("click", async () => {
        const rep = visibleReports.find((x) => x.employee_id === b.dataset.empId);
        if (!rep) return;
        const ok = await copyText(WorkPulseReport.toReadablePlainText(rep.final_markdown));
        showToast(ok ? t(`已复制 ${rep.employee_name} 的日报（纯文本排版）`, `Copied ${rep.employee_name}’s report as plain text`) : t("复制失败，请手动选中复制", "Could not copy. Select the text and copy it manually."));
      });
    });
  }

  async function loadEmployees() {
    const data = await api("/api/employees");
    state.employees = data.employees;
    $("employees-tbody").innerHTML = data.employees.map((e) => `
      <tr>
        <td><button class="btn-link js-emp-tl" data-id="${esc(e.id)}" type="button">${esc(e.name)}</button></td>
        <td>${esc(e.department || "-")}</td>
        <td>${e.os_type ? `${esc(e.os_type)} (${esc(e.device_name || "-")})` : `<span class="muted">${t("未接入", "Not enrolled")}</span>`}</td>
        <td>${e.enrolled_at ? `${t("已绑定 · 最近心跳", "Enrolled · Last check-in")} ${esc(e.last_heartbeat_at || t("暂无", "None"))}` : `<span class="badge badge-muted">${t("待绑定", "Pending enrollment")} ${e.pending_onboarding ? esc(e.pending_onboarding.invite_code) : ""}</span>`}</td>
        <td>
          <span class="perm-pill ${e.accessibility ? "ok" : "bad"}">${t("文字", "Text")}</span>
          <span class="perm-pill ${e.screen_recording ? "ok" : "bad"}">${t("识字", "OCR")}</span>
        </td>
        <td>
          <div class="btn-row">
            <button class="btn btn-secondary btn-sm js-emp-rep" data-id="${esc(e.id)}" type="button">${t("日报", "Report")}</button>
            <button class="btn btn-secondary btn-sm js-edit-emp" data-id="${esc(e.id)}" type="button">${t("编辑", "Edit")}</button>
            <button class="btn btn-secondary btn-sm js-reinvite" data-id="${esc(e.id)}" type="button">${e.pending_onboarding ? t("查看安装命令", "View setup commands") : t("生成安装命令", "Generate setup commands")}</button>
            <a class="btn btn-secondary btn-sm" href="${esc(e.review_url)}&date=${encodeURIComponent(state.day)}" target="_blank">${t("核对页", "Review")}</a>
            <button class="btn btn-danger btn-sm js-del-emp" data-id="${esc(e.id)}" data-name="${esc(e.name)}" type="button">${t("移除", "Remove")}</button>
          </div>
        </td>
      </tr>
    `).join("") || `<tr><td colspan="6" class="muted" style="text-align:center;padding:24px;">${t("暂无员工，点击右上角「+ 添加员工」开始接入", "No members yet. Select Add member to get started.")}</td></tr>`;

    document.querySelectorAll(".js-emp-tl").forEach((btn) => {
      btn.addEventListener("click", () => openEmployeeTimeline(btn.dataset.id));
    });
    document.querySelectorAll(".js-emp-rep").forEach((btn) => {
      btn.addEventListener("click", () => openEmployeeReport(btn.dataset.id));
    });
    document.querySelectorAll(".js-edit-emp").forEach((btn) => {
      btn.addEventListener("click", () => {
        const emp = state.employees.find((x) => x.id === btn.dataset.id);
        if (!emp) return;
        $("edit-emp-id").value = emp.id;
        $("edit-emp-name").value = emp.name;
        $("edit-emp-dept").value = emp.department || "";
        $("edit-emp-modal").classList.remove("hidden");
      });
    });
    document.querySelectorAll(".js-reinvite").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const emp = state.employees.find((x) => x.id === btn.dataset.id);
        if (!emp) return;
        if (emp.pending_onboarding) {
          showOnboardingModal(emp.name, emp.pending_onboarding, emp.id, true);
        } else {
          const res = await api(`/api/employees/${encodeURIComponent(emp.id)}/invite`, { method: "POST", body: "{}" });
          showOnboardingModal(emp.name, res.onboarding, emp.id, false);
        }
      });
    });
    document.querySelectorAll(".js-del-emp").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!confirm(t(`确定移除员工「${btn.dataset.name}」及其记录吗？`, `Remove ${btn.dataset.name} and their records?`))) return;
        await api(`/api/employees/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
        showToast(t("已移除员工", "Member removed"));
        loadEmployees();
      });
    });
  }

  async function loadSettings() {
    const data = await api("/api/settings");
    const s = data.settings;
    state.settings = s;
    state.settingsDirty = false;
    document.querySelectorAll("input[name='report_mode']").forEach((r) => { r.checked = r.value === s.report_mode; });
    $("set-report-language").value = s.report_language || "zh-CN";
    $("set-auto-time").value = s.auto_report_time || "18:00";
    $("set-deadline-mins").value = s.review_deadline_minutes || 90;
    $("set-ocr-enabled").checked = !!s.screenshot_ocr_enabled;
    $("set-workhours-enabled").checked = !!s.work_hours_enabled;
    $("set-wh-start").value = s.work_hours_start || "09:00";
    $("set-wh-end").value = s.work_hours_end || "19:00";
    $("set-exclude-apps").value = (s.exclude_apps || []).join("\n");
    $("set-llm-url").value = s.llm_base_url || "";
    $("set-llm-model").value = s.llm_model || "deepseek-chat";
    $("set-llm-key").value = s.llm_api_key || "";
    $("set-public-url").value = s.server_public_url || "";
    $("settings-feedback").textContent = "";
    if (state.pendingScrollTarget) {
      const targetEl = $(state.pendingScrollTarget);
      state.pendingScrollTarget = "";
      if (targetEl) targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  async function loadActiveView() {
    try {
      if (state.view === "overview") await loadOverview();
      else if (state.view === "timeline") await loadTimeline();
      else if (state.view === "reports") await loadReports();
      else if (state.view === "employees") await loadEmployees();
      else if (state.view === "settings") await loadSettings();
    } catch (err) {
      showToast(err.message);
    }
  }

  function showOnboardingModal(empName, ob, empId = "", allowRegen = false) {
    state.modalEmpId = empId;
    $("modal-title").textContent = t(`${empName} · 一键安装命令`, `${empName} · Setup commands`);
    $("add-emp-form").classList.add("hidden");
    $("onboarding-result").classList.remove("hidden");
    $("ob-code").textContent = ob.invite_code;
    $("ob-mac-cmd").textContent = ob.mac_command;
    $("ob-win-cmd").textContent = ob.windows_command;
    $("ob-review-url").textContent = ob.review_url;
    $("btn-regen-invite").classList.toggle("hidden", !allowRegen || !empId);
    $("onboarding-modal").classList.remove("hidden");
  }

  function closeAllModals() {
    $("onboarding-modal").classList.add("hidden");
    $("edit-emp-modal").classList.add("hidden");
  }

  function applyHashRoute() {
    const parsed = parseHash();
    if (!parsed) {
      switchView("overview", { fromHash: true });
      return;
    }
    if (parsed.view === "reports") {
      state.reportFocusEmpId = parsed.emp || "";
    } else if (parsed.view === "timeline" && parsed.emp) {
      state.selectedEmpId = parsed.emp;
    }
    switchView(parsed.view, { fromHash: true });
  }

  async function init() {
    $("global-date").value = state.day;
    const auth = await api("/api/auth/status");
    state.initialized = auth.initialized;
    if (!auth.authenticated) {
      $("auth-screen").classList.remove("hidden");
      $("app-shell").classList.add("hidden");
      if (!auth.initialized) {
        $("auth-setup-note").classList.remove("hidden");
        $("auth-submit").textContent = t("创建管理员并进入后台", "Create admin account");
      } else {
        $("auth-setup-note").classList.add("hidden");
        $("auth-submit").textContent = t("登录后台", "Sign in");
      }
      return;
    }
    $("current-user-label").textContent = auth.username || "admin";
    $("auth-screen").classList.add("hidden");
    $("app-shell").classList.remove("hidden");
    applyHashRoute();
  }

  // Event bindings
  window.addEventListener("hashchange", () => {
    if (!$("app-shell").classList.contains("hidden")) applyHashRoute();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeAllModals();
  });

  ["onboarding-modal", "edit-emp-modal"].forEach((id) => {
    $(id).addEventListener("click", (e) => {
      if (e.target.id === id) closeAllModals();
    });
  });

  $("auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("auth-error").classList.add("hidden");
    const endpoint = state.initialized ? "/api/auth/login" : "/api/auth/setup";
    try {
      await api(endpoint, {
        method: "POST",
        body: JSON.stringify({
          username: $("auth-username").value.trim(),
          password: $("auth-password").value,
        }),
      });
      await init();
    } catch (err) {
      $("auth-error").textContent = err.message;
      $("auth-error").classList.remove("hidden");
    }
  });

  $("btn-logout").addEventListener("click", async () => {
    await api("/api/auth/logout", { method: "POST", body: "{}" });
    init();
  });

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.view === "reports") {
        // Clicking sidebar t("AI 日报中心", "Daily Reports") resets focus to full team view
        state.reportFocusEmpId = "";
      }
      switchView(btn.dataset.view);
    });
  });

  $("global-date").addEventListener("change", (e) => {
    state.day = e.target.value || state.day;
    loadActiveView();
  });

  $("btn-refresh").addEventListener("click", () => {
    if (state.view === "settings" && state.settingsDirty) {
      if (!confirm(t("当前策略页面有未保存的修改，刷新将丢失改动，确定继续吗？", "You have unsaved settings. Refresh and discard them?"))) return;
    }
    loadActiveView();
  });

  $("overview-filters").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    setOverviewFilter(chip.dataset.filter);
  });

  $("timeline-employee").addEventListener("change", (e) => {
    state.selectedEmpId = e.target.value;
    loadTimeline();
  });
  $("btn-timeline-search").addEventListener("click", loadTimeline);
  $("timeline-search").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      loadTimeline();
    }
  });
  $("timeline-search").addEventListener("search", loadTimeline);
  $("btn-timeline-to-report").addEventListener("click", () => {
    openEmployeeReport($("timeline-employee").value || state.selectedEmpId);
  });
  $("timeline-kinds").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    document.querySelectorAll("#timeline-kinds .chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    state.timelineKind = chip.dataset.kind;
    loadTimeline();
  });

  $("reports-employee-filter").addEventListener("change", (e) => {
    openEmployeeReport(e.target.value);
  });
  $("btn-reports-all").addEventListener("click", () => openEmployeeReport(""));
  $("btn-focus-timeline").addEventListener("click", () => openEmployeeTimeline(state.reportFocusEmpId));
  $("btn-focus-regen").addEventListener("click", () => {
    if (state.reportFocusEmpId) generateSingleReport(state.reportFocusEmpId, true);
  });

  async function triggerGenerate(force) {
    try {
      showToast(t("正在生成今日日报…", "Generating daily reports…"));
      const res = await api("/api/reports/generate", {
        method: "POST",
        body: JSON.stringify({ date: state.day, force }),
      });
      showToast(t(`已更新 ${res.count} 份个人日报及全员汇总`, `Updated ${res.count} individual reports and the team summary`));
      await loadReports();
    } catch (err) {
      showToast(err.message);
    }
  }
  $("btn-generate-reports").addEventListener("click", () => triggerGenerate(false));
  $("btn-force-reports").addEventListener("click", () => triggerGenerate(true));

  $("btn-copy-team").addEventListener("click", async () => {
    if (!state.teamSummary) return;
    const ok = await copyText(WorkPulseReport.toReadablePlainText(state.teamSummary.markdown));
    showToast(ok ? t("已复制全员汇总日报（纯文本排版）", "Team summary copied as plain text") : t("复制失败，请手动选中复制", "Could not copy. Select the text and copy it manually."));
  });

  $("btn-open-add-emp").addEventListener("click", () => {
    $("modal-title").textContent = t("添加员工并生成一键安装命令", "Add a member and generate installation commands");
    $("add-emp-form").classList.remove("hidden");
    $("onboarding-result").classList.add("hidden");
    $("new-emp-name").value = "";
    $("new-emp-dept").value = "";
    $("onboarding-modal").classList.remove("hidden");
  });
  $("btn-close-modal").addEventListener("click", closeAllModals);
  $("btn-close-edit-modal").addEventListener("click", closeAllModals);
  $("btn-cancel-edit").addEventListener("click", closeAllModals);

  $("btn-regen-invite").addEventListener("click", async () => {
    if (!state.modalEmpId) return;
    const emp = state.employees.find((x) => x.id === state.modalEmpId);
    const res = await api(`/api/employees/${encodeURIComponent(state.modalEmpId)}/invite`, { method: "POST", body: "{}" });
    showOnboardingModal(emp ? emp.name : t("员工", "Member"), res.onboarding, state.modalEmpId, false);
    showToast(t("已生成新的绑定码", "New enrollment code generated"));
    loadEmployees();
  });

  $("add-emp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/employees", {
        method: "POST",
        body: JSON.stringify({
          name: $("new-emp-name").value.trim(),
          department: $("new-emp-dept").value.trim(),
        }),
      });
      showOnboardingModal(res.employee.name, res.onboarding, res.employee.id, false);
      loadEmployees();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("edit-emp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const id = $("edit-emp-id").value;
      await api(`/api/employees/${encodeURIComponent(id)}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: $("edit-emp-name").value.trim(),
          department: $("edit-emp-dept").value.trim(),
        }),
      });
      closeAllModals();
      showToast(t("员工信息已更新", "Member updated"));
      loadEmployees();
    } catch (err) {
      showToast(err.message);
    }
  });

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const text = $(btn.dataset.target).textContent;
      const ok = await copyText(text);
      showToast(ok ? t("已复制到剪贴板", "Copied to clipboard") : t("复制失败，请手动选中复制", "Could not copy. Select the text and copy it manually."));
    });
  });

  document.addEventListener("workpulse-language-change", (event) => {
    if (state.settingsDirty && !confirm(t("切换语言会丢失未保存的设置，确定继续吗？", "Switch languages and discard unsaved settings?"))) {
      event.preventDefault();
    }
  });

  $("settings-form").addEventListener("input", () => {
    state.settingsDirty = true;
  });

  document.querySelectorAll(".llm-preset").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("set-llm-url").value = btn.dataset.url;
      $("set-llm-model").value = btn.dataset.model;
      state.settingsDirty = true;
    });
  });

  $("btn-test-llm").addEventListener("click", async () => {
    $("settings-feedback").textContent = t("正在测试模型连接…", "Testing model connection…");
    try {
      const res = await api("/api/settings/test-llm", {
        method: "POST",
        body: JSON.stringify({
          llm_base_url: $("set-llm-url").value.trim(),
          llm_model: $("set-llm-model").value.trim(),
          llm_api_key: $("set-llm-key").value.trim(),
        }),
      });
      $("settings-feedback").textContent = t(`连接成功：${res.reply}`, `Connection succeeded: ${res.reply}`);
    } catch (err) {
      $("settings-feedback").textContent = t(`测试失败：${err.message}`, `Test failed: ${err.message}`);
    }
  });

  $("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const mode = document.querySelector("input[name='report_mode']:checked")?.value || "direct";
    try {
      const res = await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({
          report_mode: mode,
          report_language: $("set-report-language").value,
          auto_report_time: $("set-auto-time").value,
          review_deadline_minutes: Number($("set-deadline-mins").value || 90),
          screenshot_ocr_enabled: $("set-ocr-enabled").checked,
          work_hours_enabled: $("set-workhours-enabled").checked,
          work_hours_start: $("set-wh-start").value,
          work_hours_end: $("set-wh-end").value,
          exclude_apps: $("set-exclude-apps").value,
          llm_base_url: $("set-llm-url").value.trim(),
          llm_model: $("set-llm-model").value.trim(),
          llm_api_key: $("set-llm-key").value.trim(),
          server_public_url: $("set-public-url").value.trim(),
        }),
      });
      $("set-llm-key").value = res.settings.llm_api_key || "";
      state.settingsDirty = false;
      $("settings-feedback").textContent = t("配置已保存，员工端将在 30 秒内心跳同步最新策略。", "Settings saved. Devices pick up the policy at their next check-in.");
      showToast(t("策略配置已保存", "Policy saved"));
    } catch (err) {
      $("settings-feedback").textContent = t(`保存失败：${err.message}`, `Save failed: ${err.message}`);
    }
  });

  init();
})();
