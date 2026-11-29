(function (global) {
  const { t } = WorkPulseI18n;
  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatInline(raw) {
    let s = esc(raw);
    s = s.replace(/`([^`]+)`/g, '<code class="rp-code">$1</code>');
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    return s;
  }

  function formatFriendlyTime(iso) {
    const str = String(iso || "").trim();
    const m = str.match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}:\d{2})/);
    if (m) return `${m[2]}-${m[3]} ${m[4]}`;
    return str || "-";
  }

  function formatEngineBadge(generator) {
    const g = String(generator || "").trim();
    if (!g || g === "heuristic") return t("规则整理", "Rule-based");
    if (g.startsWith("llm:")) return `AI · ${g.slice(4)}`;
    return g;
  }

  function isTableRow(line) {
    const t = line.trim();
    return t.startsWith("|") && t.endsWith("|") && t.length >= 3;
  }

  function isTableSep(line) {
    const t = line.trim();
    return /^\|[\s:|-]+\|$/.test(t) && t.includes("-");
  }

  function splitTableCells(line) {
    const t = line.trim().replace(/^\|/, "").replace(/\|$/, "");
    return t.split("|").map((c) => c.trim());
  }

  function isHr(line) {
    return /^(-{3,}|\*{3,}|_{3,})$/.test(line.trim());
  }

  function renderBlocks(lines) {
    const out = [];
    let i = 0;

    // Trim leading/trailing empty lines and horizontal rules
    let start = 0;
    let end = lines.length;
    while (start < end && (!lines[start].trim() || isHr(lines[start]))) start++;
    while (end > start && (!lines[end - 1].trim() || isHr(lines[end - 1]))) end--;

    i = start;
    while (i < end) {
      const line = lines[i];
      const trimmed = line.trim();
      if (!trimmed) {
        i++;
        continue;
      }

      // Horizontal rule
      if (isHr(trimmed)) {
        out.push('<hr class="rp-hr" />');
        i++;
        continue;
      }

      // Markdown table
      if (isTableRow(trimmed) && i + 1 < end && isTableSep(lines[i + 1])) {
        const headers = splitTableCells(trimmed);
        i += 2;
        const rows = [];
        while (i < end && isTableRow(lines[i])) {
          rows.push(splitTableCells(lines[i]));
          i++;
        }
        const thead = `<thead><tr>${headers.map((h) => `<th>${formatInline(h)}</th>`).join("")}</tr></thead>`;
        const tbody = `<tbody>${rows
          .map(
            (cols) =>
              `<tr>${headers
                .map((_, idx) => `<td>${formatInline(cols[idx] ?? "")}</td>`)
                .join("")}</tr>`
          )
          .join("")}</tbody>`;
        out.push(`<div class="rp-table-wrap"><table class="rp-table">${thead}${tbody}</table></div>`);
        continue;
      }

      // Blockquote
      if (trimmed.startsWith("> ")) {
        const qLines = [];
        while (i < end && lines[i].trim().startsWith("> ")) {
          qLines.push(formatInline(lines[i].trim().slice(2)));
          i++;
        }
        out.push(`<blockquote class="rp-quote">${qLines.join("<br />")}</blockquote>`);
        continue;
      }

      // Unordered list (with optional 2+ space nested sub-items)
      if (/^[-*]\s+/.test(trimmed)) {
        const items = [];
        while (i < end) {
          const raw = lines[i];
          const t = raw.trim();
          if (!t) {
            i++;
            break;
          }
          const isNested = /^\s{2,}[-*]\s+/.test(raw);
          if (isNested && items.length) {
            items[items.length - 1].sub.push(t.replace(/^[-*]\s+/, ""));
            i++;
          } else if (/^[-*]\s+/.test(t)) {
            items.push({ text: t.replace(/^[-*]\s+/, ""), sub: [] });
            i++;
          } else {
            break;
          }
        }
        out.push(
          `<ul class="rp-list">${items
            .map((it) => {
              const subHtml = it.sub.length
                ? `<ul class="rp-sublist">${it.sub.map((s) => `<li>${formatInline(s)}</li>`).join("")}</ul>`
                : "";
              return `<li>${formatInline(it.text)}${subHtml}</li>`;
            })
            .join("")}</ul>`
        );
        continue;
      }

      // Ordered list
      if (/^\d+\.\s+/.test(trimmed)) {
        const items = [];
        while (i < end && /^\d+\.\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
          i++;
        }
        out.push(`<ol class="rp-olist">${items.map((t) => `<li>${formatInline(t)}</li>`).join("")}</ol>`);
        continue;
      }

      // Subheading inside section
      const subH = trimmed.match(/^#{3,5}\s+(.+)$/);
      if (subH) {
        out.push(`<h5 class="rp-subhead">${formatInline(subH[1])}</h5>`);
        i++;
        continue;
      }

      // Paragraph
      out.push(`<p class="rp-p">${formatInline(trimmed)}</p>`);
      i++;
    }
    return out.join("\n");
  }

  function classifySection(title) {
    const heading = String(title || "");
    if (/(产出|成果|亮点|outputs?|deliverables?|highlights)/i.test(heading)) return { type: "output", tag: t("核心产出", "Key outputs"), cls: "rp-sec-output" };
    if (/(员工补充|member notes)/i.test(heading)) return { type: "note", tag: t("员工补充", "Member notes"), cls: "rp-sec-note" };
    if (/(配合|缺口|风险|异常|提醒|覆盖|collection status|coverage|alerts)/i.test(heading)) return { type: "compliance", tag: t("配合与缺口", "Collection status"), cls: "rp-sec-compliance" };
    if (/(辅助|查阅|沟通|网页|识字|线索|supporting|browsing|screen text)/i.test(heading)) return { type: "assist", tag: t("辅助线索", "Supporting activity"), cls: "rp-sec-assist" };
    if (/(推进|软件|过程|速览|进展|progress|apps|work activity)/i.test(heading)) return { type: "progress", tag: t("过程进展", "Progress"), cls: "rp-sec-progress" };
    return { type: "default", tag: "", cls: "rp-sec-default" };
  }

  function stripLeadingTitleAndMeta(lines) {
    let idx = 0;
    while (idx < lines.length && !lines[idx].trim()) idx++;
    if (idx < lines.length) {
      const first = lines[idx].trim();
      if (/^#{1,4}\s+.*(?:工作日报|daily report)/i.test(first) || /^#{1}\s+/.test(first)) {
        idx++;
      }
    }
    while (idx < lines.length) {
      const t = lines[idx].trim();
      if (!t || isHr(t)) {
        idx++;
        continue;
      }
      if (
        /^(部门|日期|员工|设备)\s*[:：]/.test(t) ||
        /·\s*(macOS|Windows|Linux)\b/i.test(t)
      ) {
        idx++;
        continue;
      }
      break;
    }
    return lines.slice(idx);
  }

  function cleanSectionTitle(rawTitle) {
    return String(rawTitle || "")
      .replace(/^(?:[一二三四五六七八九十]+、|\d+\.\s*)/, "")
      .trim();
  }

  function stripMarkdownSyntax(line) {
    return String(line || "")
      .replace(/`([^`]+)`/g, "$1")
      .replace(/\*\*([^*]+)\*\*/g, "$1")
      .replace(/^>\s*/, "")
      .trim();
  }

  function parseEditableSections(md) {
    const base = String(md || "").replace(/\n*#{2,4}\s*(?:员工补充说明|Member notes)[\s\S]*$/i, "").trimEnd();
    const lines = stripLeadingTitleAndMeta(base.split(/\r?\n/));
    const sections = [];
    let current = null;

    for (const raw of lines) {
      const t = raw.trim();
      const h = t.match(/^#{1,4}\s+(.+)$/);
      if (h) {
        current = { title: cleanSectionTitle(h[1]), items: [] };
        sections.push(current);
        continue;
      }
      if (!current || !t || isHr(t)) continue;
      if (/^>\s*规则自动整理/.test(t) || /^>\s*当日暂无采集记录/.test(t)) continue;
      const clean = stripMarkdownSyntax(t).replace(/^[-*]\s+/, "• ");
      if (clean) current.items.push(clean);
    }

    if (!sections.length && base.trim()) {
      const plain = lines
        .map((l) => stripMarkdownSyntax(l).replace(/^[-*]\s+/, "• "))
        .filter(Boolean)
        .join("\n");
      return [{ title: t("今日工作内容", "Today's work"), plainText: plain }];
    }

    return sections.map((s) => ({
      title: s.title,
      plainText: s.items.join("\n"),
    }));
  }

  function buildMarkdownFromSections(sections) {
    return sections
      .map((s) => {
        const bodyLines = String(s.plainText || "")
          .split(/\r?\n/)
          .map((l) => l.trim())
          .filter(Boolean)
          .map((l) => `- ${l.replace(/^[•\-*]\s*/, "")}`);
        return `## ${s.title}\n${bodyLines.length ? bodyLines.join("\n") : t("- 暂无", "- No entries")}`;
      })
      .join("\n\n");
  }

  function toReadablePlainText(md) {
    const rawLines = String(md || "").split(/\r?\n/);
    const out = [];
    let i = 0;
    while (i < rawLines.length) {
      const t = rawLines[i].trim();
      if (!t || isHr(t)) {
        if (out.length && out[out.length - 1] !== "") out.push("");
        i++;
        continue;
      }
      if (isTableRow(t) && i + 1 < rawLines.length && isTableSep(rawLines[i + 1])) {
        const headers = splitTableCells(t);
        i += 2;
        while (i < rawLines.length && isTableRow(rawLines[i])) {
          const cols = splitTableCells(rawLines[i]);
          const rowText = headers
            .map((h, idx) => `${h}：${stripMarkdownSyntax(cols[idx] || "")}`)
            .join("｜");
          out.push(`• ${rowText}`);
          i++;
        }
        continue;
      }
      const h = t.match(/^#{1,4}\s+(.+)$/);
      if (h) {
        out.push(`【${cleanSectionTitle(stripMarkdownSyntax(h[1]))}】`);
        i++;
        continue;
      }
      if (/^\s{2,}[-*]\s+/.test(rawLines[i])) {
        out.push(`  - ${stripMarkdownSyntax(t.replace(/^[-*]\s+/, ""))}`);
      } else if (/^[-*]\s+/.test(t)) {
        out.push(`• ${stripMarkdownSyntax(t.replace(/^[-*]\s+/, ""))}`);
      } else {
        out.push(stripMarkdownSyntax(t));
      }
      i++;
    }
    return out.join("\n").replace(/\n{3,}/g, "\n\n").trim();
  }

  function renderStructuredReport(md, options = {}) {
    if (!md || !String(md).trim()) {
      return `<p class="muted">${t("暂无日报内容", "No report content")}</p>`;
    }

    let rawLines = String(md).split(/\r?\n/);
    if (options.stripTopTitle) {
      rawLines = stripLeadingTitleAndMeta(rawLines);
    }

    const introLines = [];
    const sections = [];
    let current = null;

    for (const line of rawLines) {
      const trimmed = line.trim();
      const h = trimmed.match(/^(#{1,4})\s+(.+)$/);
      if (h) {
        const level = h[1].length;
        const text = h[2].trim();
        // Top-level report title in team summary can go to intro/strip or clean heading
        if (options.isTeamSummary && level === 1 && sections.length === 0 && !introLines.length) {
          continue;
        }
        // Only start a new section card for H1/H2/H3/H4 (when top-level sections use H2/H3/H4)
        if (level <= 4) {
          current = { level, title: text, lines: [] };
          sections.push(current);
          continue;
        }
      }
      if (current) {
        current.lines.push(line);
      } else {
        introLines.push(line);
      }
    }

    // Fallback for plain / minimally structured text
    if (sections.length < 2) {
      return `<div class="rp-fallback">${renderBlocks(rawLines)}</div>`;
    }

    const parts = [];

    // Render intro lines cleanly (e.g. team summary stats or rule notice)
    const nonEmptyIntro = introLines.filter((l) => l.trim() && !isHr(l));
    if (nonEmptyIntro.length) {
      if (options.isTeamSummary) {
        const badges = nonEmptyIntro.map((l) => `<div class="rp-intro-item">${formatInline(l.replace(/^[-*]\s+/, "").trim())}</div>`).join("");
        parts.push(`<div class="rp-intro-strip">${badges}</div>`);
      } else {
        parts.push(`<div class="rp-intro-note">${renderBlocks(nonEmptyIntro)}</div>`);
      }
    }

    if (options.isTeamSummary) {
      const secHtml = sections
        .map((sec, idx) => {
          const meta = classifySection(sec.title);
          const num = String(idx + 1).padStart(2, "0");
          const body = renderBlocks(sec.lines);
          return `
            <section class="rp-section ${meta.cls} rp-span-full">
              <div class="rp-sec-head">
                <span class="rp-sec-num">${num}</span>
                <h4 class="rp-sec-title">${esc(cleanSectionTitle(sec.title))}</h4>
                ${meta.tag ? `<span class="rp-sec-tag">${esc(meta.tag)}</span>` : ""}
              </div>
              <div class="rp-sec-body">${body || `<p class="muted">${t("无记录", "No entries")}</p>`}</div>
            </section>
          `;
        })
        .join("");
      parts.push(`<div class="rp-sections-grid">${secHtml}</div>`);
      return parts.join("\n");
    }

    // Individual employee report: pair progress & assist side-by-side when both exist
    const classified = sections.map((sec) => ({
      ...sec,
      meta: classifySection(sec.title),
    }));
    const hasProgress = classified.some((s) => s.meta.type === "progress");
    const hasAssist = classified.some((s) => s.meta.type === "assist");
    const pairMiddle = hasProgress && hasAssist;

    const secHtml = classified
      .map((sec) => {
        const type = sec.meta.type;
        const isHalf = pairMiddle && (type === "progress" || type === "assist");
        const spanCls = isHalf ? "" : "rp-span-full";
        const body = renderBlocks(sec.lines);
        return `
          <section class="rp-section ${sec.meta.cls} ${spanCls}">
            <div class="rp-sec-head">
              <h4 class="rp-sec-title">${esc(cleanSectionTitle(sec.title))}</h4>
              ${sec.meta.tag ? `<span class="rp-sec-tag">${esc(sec.meta.tag)}</span>` : ""}
            </div>
            <div class="rp-sec-body">${body || `<p class="muted">${t("无记录", "No entries")}</p>`}</div>
          </section>
        `;
      })
      .join("");

    parts.push(`<div class="rp-sections-grid">${secHtml}</div>`);
    return parts.join("\n");
  }

  global.WorkPulseReport = {
    esc,
    formatInline,
    formatFriendlyTime,
    formatEngineBadge,
    renderBlocks,
    renderStructuredReport,
    parseEditableSections,
    buildMarkdownFromSections,
    toReadablePlainText,
  };
})(window);
