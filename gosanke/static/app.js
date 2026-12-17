"use strict";
/* 御三家观察台：只读，每 2 秒拉一次议题状态（没变化时服务端只回 unchanged）。 */
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const enc = encodeURIComponent;

  // ---------- 文案 ----------
  const I18N = {
    zh: {
      app_name: "御三家观察台", app_sub: "gosanke · 实时议事", search: "搜索议题",
      no_topics: "还没有议题。用 gosanke new 立项后会出现在这里。", pick: "从左边选一个议题",
      conn_ok: "实时同步中", conn_lost: "连接中断，重试中…",
      tab_talk: "讨论", tab_plan: "计划", tab_ledger: "账本", tab_log: "运行日志", tab_brief: "议题原文", tab_result: "结论", tab_overview: "概况",
      st_running: "运行中", st_waiting: "等待主人", st_done: "已完结", st_idle: "未在运行", st_cancelled: "已取消",
      created: "立项", took: "历时",
      step_propose: "各自出方案", step_critique: "交叉评审", step_synthesize: "主席综合", step_vote: "表决",
      step_approve: "主人批准", step_execute: "执行与审查", step_finalize: "收尾总结", step_done: "完结",
      skipped: "已跳过", auto: "自动",
      sec_propose: "各自出方案", sec_propose_sub: "盲写：成员之间看不到彼此的方案",
      sec_critique: "交叉评审", sec_critique_sub: "读完彼此的方案，互相挑错，修正自己",
      sec_synth: "主席综合", sec_synth_sub: "主席拟出计划，其余成员表决",
      sec_task: "执行", sec_finalize: "收尾总结", sec_finalize_sub: "主席核验并写结论",
      sec_live: "正在进行", sec_live_sub: "调用还没返回，返回后会出现在上面", sec_other: "其他",
      version: (n) => `第 ${n} 版`, attempt: (n) => `第 ${n} 次`,
      ph_propose: "出方案", ph_critique: "评审", ph_synthesize: "综合", ph_vote: "表决",
      ph_execute: "执行", ph_review: "审查", ph_finalize: "收尾",
      thinking: (p) => `正在${p}`, fixing: "JSON 不合格，正在补交",
      chair: "主席", reused: "复用", failed: "调用失败",
      act_data: "结构化", act_text: "原文", act_prompt: "提示词", act_raw: "原始输出", act_diff: "改动 diff", act_exec: "执行汇报", act_review: "审查意见",
      v_agree: "同意", v_amend: "修改后同意", v_dissent: "反对",
      asks: "向主人提问", labor_req: (n) => `请求力工 ${n} 项`, concerns: "顾虑", agrees: "认同", missing: "遗漏",
      amendments: "修改意见", dissent: "异议", changed: "改动文件", issues: "问题", no_issues: "没有发现问题",
      followups: "后续事项", approach: "方案", risks: (n) => `风险 ${n} 条`, tasks_n: (n) => `任务 ${n} 个`,
      human: "主人", replied: "已回复",
      action: { approve: "批准", skip: "跳过", reject: "打回", answer: "回答" },
      kind: { approve_plan: "批准计划", questions: "回答主席的问题", escalation: "裁决分歧", members: "成员不足", budget: "调用次数到预算上限", approve_task: "批准任务开工", task_blocked: "任务卡住", human_task: "主人亲自做的任务", scope_violation: "越界改动暂停" },
      r_approve: "批准", r_reject: "打回修订", r_answer: "回答", r_chair: "按主席计划", r_counter: "采纳反提案（按选项字母）", r_ruling: "自己裁决",
      r_retry: "处理好之后重试", r_budget: "追加调用次数", r_cancel: "放弃议题", r_start: "开工", r_skip: "跳过这个任务", r_guide: "给指示后重试", r_done: "做完后", r_resume: "续跑",
      r_continue: "确认改动并继续", r_scope_guide: "给指示处理或重做",
      ph_opinion: "意见", ph_answer: "你的回答", ph_ruling: "裁决内容", ph_guide: "指示", ph_note: "说明", ph_labor: "查资料",
      render_fallback: "格式异常，只显示摘要", bad_records: (n) => `有 ${n} 条记录格式损坏，已跳过`, topic_fail: "这个议题读取失败",
      lab_done: "完成", lab_skipped: "未派发", lab_running: "进行中", lab_lost: "中断，未收到结果",
      tail_only: "文件太长，只显示最新的一部分。", server_gone: "观察台服务已退出，请重新打开窗口",
      pending_title: "等待主人决定", see_plan: "查看计划", pending_tip: "在 Claude Code 里告诉 Claude 你的决定，或在终端运行：",
      copy: "复制", copied: "已复制到剪贴板",
      idle_title: "调度器没有在运行", idle_tip: "可能被中断了。在终端运行下面的命令续跑：",
      members: "成员", budget: "调用预算", tasks: "任务", warnings: "警告", labor: "力工", project: "项目目录",
      m_idle: "待命", m_absent: "缺席", m_off: "未参加", m_done: "已结束",
      member_calls: "成员", labor_calls: "力工",
      plan_none: "还没有计划。主席综合之后会出现在这里。", plan_ver: (n) => `第 ${n} 版计划`, current: "当前",
      owner: "负责", reviewer: "审查", depends: "依赖", files: "文件", acceptance: "验收标准", instructions: "说明",
      open_dis: "未决分歧", questions: "向主人提问", changes: "相比上一版", action_items: "行动项",
      goal: "目标", conclusion: "结论", rationale: "理由",
      loading: "加载中…", empty: "（空）", load_fail: "加载失败", truncated: "文件太长，只显示了一部分。",
      close: "关闭", no_file: "没有这个文件",
      talk_empty: "成员们还没有发言。", attempts: (n) => `尝试 ${n} 次`,
      theme_dark: "深色", theme_light: "浅色",
      task_status: { pending: "待做", reviewing: "待审查", rework: "待返工", done: "完成", skipped: "跳过", failed: "失败", blocked: "卡住" },
      outcome: { success: "完成", partial: "部分完成", failed: "失败" },
      mode: { work: "协商加执行", discuss: "只协商出结论" },
      policy: { plan: "计划需主人批准", auto: "全程自主", strict: "逐个任务批准" },
      verdict: { pass: "通过", fail: "不通过", rework: "要返工" },
      exec_status: { done: "完成", partial: "部分完成", blocked: "卡住" },
      names: { claude: "Claude", codex: "Codex", antigravity: "反重力", human: "主人" },
    },
    en: {
      app_name: "Gosanke Observer", app_sub: "live council of three", search: "Search topics",
      no_topics: "No topics yet. Create one with gosanke new.", pick: "Pick a topic on the left",
      conn_ok: "Live", conn_lost: "Disconnected, retrying…",
      tab_talk: "Discussion", tab_plan: "Plan", tab_ledger: "Ledger", tab_log: "Run log", tab_brief: "Brief", tab_result: "Conclusion", tab_overview: "Overview",
      st_running: "Running", st_waiting: "Waiting for you", st_done: "Finished", st_idle: "Not running", st_cancelled: "Cancelled",
      created: "Created", took: "Elapsed",
      step_propose: "Proposals", step_critique: "Cross-review", step_synthesize: "Synthesis", step_vote: "Vote",
      step_approve: "Your approval", step_execute: "Execute & review", step_finalize: "Wrap-up", step_done: "Done",
      skipped: "skipped", auto: "auto",
      sec_propose: "Independent proposals", sec_propose_sub: "Blind: members cannot see each other's drafts",
      sec_critique: "Cross-review", sec_critique_sub: "Each member critiques the others and revises its own view",
      sec_synth: "Chair synthesis", sec_synth_sub: "The chair drafts a plan; the others vote",
      sec_task: "Task", sec_finalize: "Wrap-up", sec_finalize_sub: "The chair verifies and writes the conclusion",
      sec_live: "In progress", sec_live_sub: "Waiting for these calls to return", sec_other: "Other",
      version: (n) => `v${n}`, attempt: (n) => `attempt ${n}`,
      ph_propose: "propose", ph_critique: "review", ph_synthesize: "synthesize", ph_vote: "vote",
      ph_execute: "execute", ph_review: "review", ph_finalize: "wrap up",
      thinking: (p) => `Working: ${p}`, fixing: "Invalid JSON, resubmitting",
      chair: "Chair", reused: "reused", failed: "Call failed",
      act_data: "Structured", act_text: "Text", act_prompt: "Prompt", act_raw: "Raw output", act_diff: "Diff", act_exec: "Report", act_review: "Review",
      v_agree: "Agree", v_amend: "Agree with changes", v_dissent: "Dissent",
      asks: "Questions for you", labor_req: (n) => `${n} worker request(s)`, concerns: "Concerns", agrees: "Agrees", missing: "Missing",
      amendments: "Amendments", dissent: "Dissent", changed: "Changed files", issues: "Issues", no_issues: "No issues found",
      followups: "Follow-ups", approach: "Approach", risks: (n) => `${n} risk(s)`, tasks_n: (n) => `${n} task(s)`,
      human: "You", replied: "Replied",
      action: { approve: "Approved", skip: "Skipped", reject: "Sent back", answer: "Answered" },
      kind: { approve_plan: "Approve the plan", questions: "Answer the chair", escalation: "Settle a disagreement", members: "Not enough members", budget: "Call budget reached", approve_task: "Approve a task", task_blocked: "Task blocked", human_task: "Your own task", scope_violation: "Paused on scope violation" },
      r_approve: "Approve", r_reject: "Send back", r_answer: "Answer", r_chair: "Go with the chair", r_counter: "Take the counter-proposal (by letter)", r_ruling: "Your own ruling",
      r_retry: "Retry once fixed", r_budget: "Add calls", r_cancel: "Give up", r_start: "Start", r_skip: "Skip this task", r_guide: "Retry with guidance", r_done: "When done", r_resume: "Resume",
      r_continue: "Approve changes and continue", r_scope_guide: "Reply with guidance",
      ph_opinion: "feedback", ph_answer: "your answer", ph_ruling: "your ruling", ph_guide: "guidance", ph_note: "note", ph_labor: "research",
      render_fallback: "Malformed; summary only", bad_records: (n) => `${n} malformed record(s) skipped`, topic_fail: "Failed to read this topic",
      lab_done: "done", lab_skipped: "not dispatched", lab_running: "running", lab_lost: "interrupted, no result",
      tail_only: "File is long; showing the latest part.", server_gone: "Observer server stopped; reopen the window",
      pending_title: "Waiting for your decision", see_plan: "View plan", pending_tip: "Tell Claude in Claude Code, or run in a terminal:",
      copy: "Copy", copied: "Copied",
      idle_title: "The scheduler is not running", idle_tip: "It may have been interrupted. Resume with:",
      members: "Members", budget: "Call budget", tasks: "Tasks", warnings: "Warnings", labor: "Workers", project: "Project",
      m_idle: "Idle", m_absent: "Absent", m_off: "Not in this topic", m_done: "Done",
      member_calls: "members", labor_calls: "workers",
      plan_none: "No plan yet. It appears after the chair's synthesis.", plan_ver: (n) => `Plan v${n}`, current: "current",
      owner: "Owner", reviewer: "Reviewer", depends: "Depends on", files: "Files", acceptance: "Acceptance", instructions: "Instructions",
      open_dis: "Open disagreements", questions: "Questions for you", changes: "Changes from previous", action_items: "Action items",
      goal: "Goal", conclusion: "Conclusion", rationale: "Rationale",
      loading: "Loading…", empty: "(empty)", load_fail: "Failed to load", truncated: "File is long; showing part of it.",
      close: "Close", no_file: "File not found",
      talk_empty: "No one has spoken yet.", attempts: (n) => `${n} attempt(s)`,
      theme_dark: "Dark", theme_light: "Light",
      task_status: { pending: "To do", reviewing: "In review", rework: "Rework", done: "Done", skipped: "Skipped", failed: "Failed", blocked: "Blocked" },
      outcome: { success: "Success", partial: "Partial", failed: "Failed" },
      mode: { work: "Discuss & execute", discuss: "Discuss only" },
      policy: { plan: "Plan needs approval", auto: "Fully autonomous", strict: "Approve every task" },
      verdict: { pass: "Pass", fail: "Fail", rework: "Rework" },
      exec_status: { done: "Done", partial: "Partial", blocked: "Blocked" },
      names: { claude: "Claude", codex: "Codex", antigravity: "Antigravity", human: "You" },
    },
  };
  const FIELDS = {
    zh: { summary: "摘要", understanding: "理解", approach: "方案", risks: "风险", tasks: "任务", questions_for_user: "向主人提问", labor_requests: "力工请求", reviews: "评审", of: "评审对象", agree: "认同", concerns: "顾虑", missing: "遗漏", point: "要点", failure_mode: "失败模式", severity: "严重度", self_revision: "自我修订", goal: "目标", open_disagreements: "未决分歧", changes_from_previous: "相比上一版", vote: "表决", amendments: "修改意见", dissent: "异议", counter_proposal: "反提案", status: "状态", changed_files: "改动文件", verification: "自测", needs_human: "需要主人", verdict: "审查结论", issues: "问题", verified: "已核实", outcome: "结局", followups: "后续事项", conclusion: "结论", rationale: "理由", action_items: "行动项", id: "编号", title: "标题", owner: "负责人", reviewer: "审查人", files: "文件", depends: "依赖", instructions: "说明", acceptance: "验收标准", kind: "类型", worker: "力工", prompt: "任务", why: "理由", fix: "建议修法", evidence: "证据", file: "文件", line: "行", text: "内容", question: "问题", options: "选项", recommendation: "建议" },
    en: {},
  };
  let lang = localStorage.getItem("gs.lang") || ((navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en");
  const T = (k, ...a) => { const v = I18N[lang][k] ?? I18N.zh[k] ?? k; return typeof v === "function" ? v(...a) : v; };
  const TM = (k, sub) => (I18N[lang][k] || {})[sub] ?? (I18N.zh[k] || {})[sub] ?? sub;
  const F = (k) => (lang === "zh" ? FIELDS.zh[k] : null) ?? k.replace(/_/g, " ");

  // ---------- 状态 ----------
  function parseHash() {
    return Object.fromEntries(location.hash.slice(1).split("&").filter((x) => x.includes("=")).map((kv) => {
      const i = kv.indexOf("="); try { return [kv.slice(0, i), decodeURIComponent(kv.slice(i + 1))]; } catch { return [kv.slice(0, i), ""]; }
    }));
  }
  const H = parseHash();
  let pendingOpen = H.open && H.topic ? { topic: H.topic, key: H.open } : null;
  const S = {
    topics: [], current: H.topic || "",
    view: null, stamp: "", tab: H.tab || "talk", filter: "", seen: new Set(), first: true,
    planPath: null, planCache: {}, drawer: null, conn: true, fails: 0,
    renderSeq: 0, drawerSeq: 0, polling: false, loadError: "", sig: "",
  };
  let theme = localStorage.getItem("gs.theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");

  // ---------- 工具 ----------
  async function api(url, ms = 25000) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), ms);
    try {
      const r = await fetch(url, { cache: "no-store", signal: ctl.signal });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { const e = new Error(d.error || String(r.status)); e.http = r.status; throw e; }
      return d;
    } finally { clearTimeout(timer); }
  }
  // 模型交来的结构化数据只保证过了协议检查，字段类型不一定是页面以为的那样：统一收口。
  const str = (x) => (x == null ? "" : typeof x === "string" ? x : typeof x === "object" ? JSON.stringify(x) : String(x));
  const asArr = (x) => (Array.isArray(x) ? x : x == null || x === "" ? [] : [x]);
  const parseTime = (s) => (s ? new Date(String(s).replace(" ", "T")).getTime() : NaN);
  function fmtDur(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    if (sec < 60) return `${sec}s`;
    if (sec < 3600) return `${Math.floor(sec / 60)}m ${String(sec % 60).padStart(2, "0")}s`;
    return `${Math.floor(sec / 3600)}h ${String(Math.floor(sec / 60) % 60).padStart(2, "0")}m`;
  }
  function fmtClock(sec) {
    sec = Math.max(0, Math.floor(sec));
    const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, s = sec % 60;
    return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
  }
  const hhmm = (s) => (s || "").slice(11, 16);
  const mdhm = (s) => (s || "").slice(5, 16);
  const hms = (s) => (s || "").slice(11, 19);
  function kfmt(n) { n = Number(n) || 0; return n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n); }
  function usageText(u) {
    if (!u || typeof u !== "object") return "";
    if (u.total_cost_usd) return `$${Number(u.total_cost_usd).toFixed(2)}`;
    const x = u.usage || u;
    const tot = x.total_tokens || ((x.input_tokens || 0) + (x.output_tokens || 0));
    return tot ? `${kfmt(tot)} tok` : "";
  }
  function toast(msg) {
    const el = $("#toast"); el.textContent = msg; el.hidden = false;
    clearTimeout(toast.t); toast.t = setTimeout(() => (el.hidden = true), 1600);
  }
  const memClass = (m) => (!m || typeof m !== "string" ? "m-sys" : m.startsWith("labor:") ? "m-labor" : m === "human" ? "m-human" : ["claude", "codex", "antigravity"].includes(m) ? `m-${m}` : "m-sys");
  function memName(m) {
    if (!m || typeof m !== "string") return "";
    if (m.startsWith("labor:")) return (lang === "zh" ? "力工 " : "Worker ") + m.slice(6);
    const v = S.view && (S.view.members || []).find((x) => x.id === m);
    if (lang === "zh" && v) return v.display;
    return TM("names", m);
  }
  const LETTER = { claude: "C", codex: "X", antigravity: "A" };
  function avatar(m, opt = {}) {
    if (typeof m !== "string") m = "";
    const letter = m && m.startsWith("labor:") ? (lang === "zh" ? "力" : "W") : m === "human" ? (lang === "zh" ? "主" : "Y") : LETTER[m] || "·";
    const crown = opt.chair ? '<svg class="crown" viewBox="0 0 24 24"><path d="M3 8l4.6 4.2L12 5l4.4 7.2L21 8l-2 11H5z"/></svg>' : "";
    return `<span class="av ${memClass(m)} ${opt.size || ""} ${opt.thinking ? "thinking" : ""} ${opt.off ? "off" : ""}" title="${esc(memName(m))}">${esc(letter)}${crown}</span>`;
  }
  function topicStatus(t) {
    if (t.phase === "cancelled") return "cancelled";
    if (t.phase === "done") return "done";
    if (t.phase === "await_human") return "waiting";
    return t.running ? "running" : "idle";
  }
  const ICON = {
    sun: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    moon: '<svg viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
    check: '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  };

  // ---------- Markdown（先转义再排版，不信任任何内容） ----------
  function inline(s) {
    const codes = [];
    let t = esc(s).replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
    t = t.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, "$1<em>$2</em>")
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, txt, url) => {
        const u = url.replace(/&amp;/g, "&");
        return /^https?:\/\//i.test(u) ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${txt}</a>` : `<span title="${esc(u)}">${txt}</span>`;
      });
    return t.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[i]}</code>`);
  }
  function hiJson(text) {
    return esc(text).replace(/(&quot;(?:\\.|[^\\&]|&(?!quot;))*?&quot;)(\s*:)?|\b(true|false|null)\b|-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b/g,
      (m, str, colon, kw) => str ? (colon ? `<span class="j-k">${str}</span>${colon}` : `<span class="j-s">${str}</span>`) : kw ? `<span class="j-b">${m}</span>` : `<span class="j-n">${m}</span>`);
  }
  function codeBlock(code, langTag) {
    let body;
    if (/^jsonc?$/i.test(langTag) || (!langTag && /^\s*[{[]/.test(code))) {
      try { body = hiJson(JSON.stringify(JSON.parse(code), null, 2)); } catch { body = /^jsonc?$/i.test(langTag) ? hiJson(code) : esc(code); }
    } else body = esc(code);
    return `<pre>${langTag ? `<span class="lang">${esc(langTag)}</span>` : ""}<code>${body}</code></pre>`;
  }
  function md(src) {
    const lines = String(src ?? "").replace(/\r\n?/g, "\n").split("\n");
    const out = []; let para = []; let i = 0;
    const flush = () => { if (para.length) { out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; } };
    while (i < lines.length) {
      const l = lines[i];
      const fence = l.match(/^\s*(`{3,}|~{3,})\s*([\w+.-]*)/);
      if (fence) {
        flush();
        const mark = fence[1]; const buf = []; i++;
        while (i < lines.length && !(lines[i].trim().startsWith(mark[0].repeat(mark.length)) && /^\s*[`~]+\s*$/.test(lines[i]))) { buf.push(lines[i]); i++; }
        i++; out.push(codeBlock(buf.join("\n"), fence[2])); continue;
      }
      if (!l.trim()) { flush(); i++; continue; }
      const h = l.match(/^(#{1,6})\s+(.*)$/);
      if (h) { flush(); out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); i++; continue; }
      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { flush(); out.push("<hr>"); i++; continue; }
      if (/^\s*>/.test(l)) {
        flush(); const buf = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) { buf.push(lines[i].replace(/^\s*>\s?/, "")); i++; }
        out.push(`<blockquote>${md(buf.join("\n"))}</blockquote>`); continue;
      }
      if (/^\s*\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        flush();
        const row = (x) => x.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        const head = row(l); i += 2; const rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) { rows.push(row(lines[i])); i++; }
        out.push(`<table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
        continue;
      }
      if (/^\s*([-*+]|\d+[.)])\s+/.test(l)) {
        flush(); const items = [];
        while (i < lines.length) {
          const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
          if (m) { items.push({ ind: m[1].replace(/\t/g, "    ").length, ord: /\d/.test(m[2]), text: m[3] }); i++; continue; }
          if (lines[i].trim() && /^\s{2,}/.test(lines[i]) && items.length) { items[items.length - 1].text += "\n" + lines[i].trim(); i++; continue; }
          break;
        }
        out.push(listHtml(items)); continue;
      }
      para.push(l); i++;
    }
    flush();
    return out.join("");
  }
  function listHtml(items) {
    let html = ""; const stack = [];
    for (const it of items) {
      while (stack.length && it.ind < stack[stack.length - 1].ind) { html += `</li></${stack.pop().tag}>`; }
      const top = stack[stack.length - 1];
      if (!top || it.ind > top.ind) { const tag = it.ord ? "ol" : "ul"; stack.push({ ind: it.ind, tag }); html += `<${tag}>`; }
      else html += "</li>";
      html += `<li>${it.text.split("\n").map(inline).join("<br>")}`;
    }
    while (stack.length) html += `</li></${stack.pop().tag}>`;
    return html;
  }

  // ---------- 结构化数据 ----------
  const isEmpty = (v) => v == null || v === "" || (Array.isArray(v) && !v.length) || (typeof v === "object" && !Array.isArray(v) && !Object.values(v).some((x) => !isEmpty(x)));
  function renderValue(v, depth = 0) {
    if (v == null) return "";
    if (typeof v === "string") return `<div class="md">${md(v)}</div>`;
    if (typeof v !== "object") return esc(String(v));
    if (Array.isArray(v)) {
      if (v.every((x) => typeof x !== "object" || x === null)) return `<ul>${v.map((x) => `<li>${inline(String(x ?? ""))}</li>`).join("")}</ul>`;
      return v.map((x) => `<div class="kv-sub">${typeof x === "object" && x ? renderData(x, depth + 1) : esc(String(x))}</div>`).join("");
    }
    return `<div class="kv-sub">${renderData(v, depth + 1)}</div>`;
  }
  const MEMBER_KEYS = new Set(["of", "owner", "reviewer", "executor", "member", "worker", "chair"]);
  const isMember = (v) => typeof v === "string" && (["claude", "codex", "antigravity", "human"].includes(v.toLowerCase()) || v.startsWith("labor:"));
  function renderData(obj, depth = 0) {
    if (!obj || typeof obj !== "object") return `<p class="muted">${T("empty")}</p>`;
    const rows = Object.entries(obj).filter(([, v]) => !isEmpty(v));
    if (!rows.length) return `<p class="muted">${T("empty")}</p>`;
    return `<div class="kv">${rows.map(([k, v]) => {
      const val = MEMBER_KEYS.has(k) && isMember(v)
        ? `<span class="who-inline ${memClass(v.toLowerCase())}">${avatar(v.toLowerCase(), { size: "sm" })}<b>${esc(memName(v.toLowerCase()))}</b></span>`
        : renderValue(v, depth);
      return `<div class="kv-item"><div class="k">${esc(F(k))}</div><div class="v">${val}</div></div>`;
    }).join("")}</div>`;
  }

  // ---------- 侧栏 ----------
  function renderTopics() {
    const box = $("#topics");
    const f = S.filter.trim().toLowerCase();
    const list = S.topics.filter((t) => !f || (t.title + t.name).toLowerCase().includes(f));
    box.innerHTML = list.length ? list.map((t) => {
      const st = topicStatus(t);
      const okCls = st === "done" ? (t.outcome === "success" ? "ok" : t.outcome ? "bad" : "") : "";
      const label = st === "done" && t.outcome ? TM("outcome", t.outcome) : T(`st_${st}`);
      return `<button class="topic ${t.name === S.current ? "active" : ""}" data-act="select" data-name="${esc(t.name)}">
        <i class="dot st-${st} ${okCls}"></i>
        <span class="topic-main"><span class="topic-title">${esc(t.title)}</span>
        <span class="topic-meta">${esc(mdhm(t.created))} · ${esc(label)} · ${esc(t.calls)}/${esc(t.max_calls)}</span></span></button>`;
    }).join("") : `<p class="muted" style="padding:12px">${esc(f ? "—" : T("no_topics"))}</p>`;
    // 窄窗口没有侧栏，用顶栏的下拉框切换议题
    $("#topicSel").innerHTML = (S.current ? "" : `<option value="">${esc(T("pick"))}</option>`) + S.topics.map((t) =>
      `<option value="${esc(t.name)}" ${t.name === S.current ? "selected" : ""}>${esc(t.title)} · ${esc(T(`st_${topicStatus(t)}`))}</option>`).join("");
  }

  // ---------- 头部、进度、横幅 ----------
  function renderHead(v) {
    const st = topicStatus(v);
    const stChip = st === "done"
      ? `<span class="chip ${v.outcome === "success" ? "ok" : "bad"}">${esc(TM("outcome", v.outcome) || T("st_done"))}</span>`
      : `<span class="chip ${st === "running" ? "ok" : st === "waiting" ? "warn" : st === "cancelled" ? "bad" : "info"}"><i class="dot st-${st}"></i>${T(`st_${st}`)}</span>`;
    const live = v.in_flight || [];
    const avs = (v.members || []).filter((m) => m.enabled).map((m) => avatar(m.id, { chair: m.id === v.chair, thinking: live.some((x) => x.member === m.id), off: !!(v.absent || {})[m.id] })).join("");
    const until = v.finished ? ` data-until="${esc(v.finished)}"` : "";
    $("#head").innerHTML = `<div><h1>${esc(v.title)}</h1><div class="chips">${stChip}
        <span class="chip">${esc(TM("mode", v.mode))}</span><span class="chip">${esc(TM("policy", v.policy))}</span>
        ${v.revision ? `<span class="chip">${esc(T("version", v.revision + 1))}</span>` : ""}</div></div>
      <div class="head-right"><div class="av-stack">${avs}</div>
        <div class="head-time">${T("created")} ${esc(mdhm(v.created))} · ${T("took")} <span class="mono" data-since="${esc(v.created)}"${until}></span></div></div>`;
    document.title = `${v.title} · ${T("app_name")}`;
  }
  function stepList(v) {
    const s = [{ k: "propose" }, { k: "critique", skip: !v.critique }, { k: "synthesize" }, { k: "vote" }];
    if (v.mode === "work") s.push({ k: "approve", skip: v.policy === "auto", note: v.policy === "auto" ? T("auto") : "" }, { k: "execute" });
    s.push({ k: "finalize" });
    return s;
  }
  function currentStep(v, steps) {
    const p = v.pending_human || {};
    let k = v.phase;
    if (k === "await_human") {
      if (p.kind === "approve_plan") k = "approve";
      else if (["approve_task", "task_blocked", "human_task"].includes(p.kind) || (p.kind === "scope_violation" && p.task)) k = "execute";
      else k = p.resume === "execute" || p.resume === "review" ? "execute" : p.resume || "synthesize";
    }
    if (k === "review") k = "execute";
    if (k === "done") return steps.length;
    const idx = steps.findIndex((s) => s.k === k);
    return idx < 0 ? 0 : idx;
  }
  function renderStepper(v) {
    const steps = stepList(v);
    const cur = v.phase === "cancelled" ? -1 : currentStep(v, steps);
    const waiting = v.phase === "await_human";
    $("#stepper").innerHTML = `<ol class="steps">${steps.map((s, i) => {
      let cls = s.skip ? "skip" : i < cur ? "done" : i === cur ? (waiting ? "wait" : "active") : "todo";
      if (v.phase === "cancelled") cls = s.skip ? "skip" : "todo";
      const dot = cls === "done" ? ICON.check : cls === "wait" ? "!" : String(i + 1);
      const extra = s.skip ? `<small>${esc(s.note || T("skipped"))}</small>` : s.k === "synthesize" && v.revision ? `<small>${esc(T("version", v.revision + 1))}</small>` : "";
      return `<li class="step ${cls}"><span class="step-dot">${dot}</span><span>${esc(T(`step_${s.k}`))}${extra}</span></li>`;
    }).join("")}</ol>`;
  }
  // 回复命令按待办类型在页面上生成，不从后端的中文提示里拆（议题名里的冒号、[附言] 之类不会混进命令）。
  function replyCmds(kind, v) {
    const cli = v.cli || "gosanke";
    const c = (sub, arg) => `${cli} ${sub} "${v.name}"${arg != null ? ` "${arg}"` : ""}`;
    switch (kind) {
      case "approve_plan": return [[T("r_approve"), c("approve")], [T("r_reject"), c("reject", T("ph_opinion"))]];
      case "questions": return [[T("r_answer"), c("answer", T("ph_answer"))]];
      case "escalation": return [[T("r_chair"), c("answer", "A")], [T("r_counter"), c("answer", "B")], [T("r_ruling"), c("answer", T("ph_ruling"))]];
      case "members": return [[T("r_retry"), c("answer", "重试")]];
      case "budget": return [[T("r_budget"), c("answer", "20")], [T("r_cancel"), c("cancel")]];
      case "approve_task": return [[T("r_start"), c("approve")], [T("r_skip"), c("skip")]];
      case "task_blocked": return [[T("r_guide"), c("answer", T("ph_guide"))], [T("r_skip"), c("skip")]];
      case "scope_violation": {
        const cmds = [[T("r_continue"), c("approve", T("ph_note"))], [T("r_scope_guide"), c("answer", T("ph_guide"))]];
        if (v.pending_human && v.pending_human.task) cmds.push([T("r_skip"), c("skip")]);
        return cmds;
      }
      case "human_task": return [[T("r_done"), c("approve", T("ph_note"))], [T("r_skip"), c("skip")]];
      case "resume": return [[T("r_resume"), c("start")]];
      default: return [[T("r_answer"), c("answer", T("ph_answer"))]];
    }
  }
  const cmdRow = ([label, cmd]) => `<div class="cmd"><span>${esc(label)}</span><code title="${esc(cmd)}">${esc(cmd)}</code><button class="btn" data-act="copy" data-copy="${esc(cmd)}">${T("copy")}</button></div>`;
  function renderBanner(v) {
    const p = v.pending_human;
    const st = topicStatus(v);
    let html = "";
    if (st === "waiting" && p) {
      const opts = asArr(p.options).length ? `<ul class="options">${asArr(p.options).map((o) => `<li>${inline(str(o))}</li>`).join("")}</ul>` : "";
      html = `<div class="banner pending"><div class="banner-icon">!</div><div class="banner-body">
        <b>${T("pending_title")} · ${esc(TM("kind", str(p.kind)))}</b><div class="md">${md(str(p.text))}</div>${opts}
        ${p.kind === "approve_plan" ? `<div class="banner-actions"><button class="btn on" data-act="tab" data-tab="plan">${T("see_plan")}</button></div>` : ""}
        <p class="tip">${T("pending_tip")}</p>${replyCmds(p.kind, v).map(cmdRow).join("")}</div></div>`;
    } else if (st === "idle") {
      html = `<div class="banner idle"><div class="banner-icon">i</div><div class="banner-body"><b>${T("idle_title")}</b>
        <p class="tip">${T("idle_tip")}</p>${replyCmds("resume", v).map(cmdRow).join("")}</div></div>`;
    }
    $("#banner").innerHTML = html;
  }
  function renderTabs(v) {
    const tabs = [["talk", T("tab_talk"), (v.results || []).length], ["plan", T("tab_plan"), v.plan_version || 0]];
    if (v.files.ledger) tabs.push(["ledger", T("tab_ledger")]);
    if (v.files.log) tabs.push(["log", T("tab_log")]);
    if (v.files.brief) tabs.push(["brief", T("tab_brief")]);
    if (v.files.conclusion) tabs.push(["result", T("tab_result")]);
    tabs.push(["overview", T("tab_overview")]);
    if (!tabs.some((t) => t[0] === S.tab)) S.tab = "talk";
    $("#tabs").innerHTML = tabs.map(([k, label, n]) => `<button class="tab ${k === "overview" ? "overview" : ""} ${S.tab === k ? "on" : ""}" data-act="tab" data-tab="${k}">${esc(label)}${n ? `<span class="n">${n}</span>` : ""}</button>`).join("");
  }

  // ---------- 讨论 ----------
  const phaseName = (p) => (p ? I18N[lang][`ph_${p}`] ?? I18N.zh[`ph_${p}`] ?? p : "");
  function sectionKey(key) {
    let m;
    if (/^propose:/.test(key)) return { id: "propose", kind: "propose" };
    if (/^critique:/.test(key)) return { id: "critique", kind: "critique" };
    if ((m = key.match(/^(?:synthesize|vote):r(\d+)/))) return { id: `synth-${m[1]}`, kind: "synth", rev: +m[1] };
    if ((m = key.match(/^(?:execute|review):([^:]+):a(\d+)/))) return { id: `task-${m[1]}-${m[2]}`, kind: "task", tid: m[1], att: +m[2] };
    if (/^finalize/.test(key)) return { id: "finalize", kind: "finalize" };
    return { id: "other", kind: "other" };
  }
  function sectionTitle(s, v) {
    switch (s.kind) {
      case "propose": return [T("sec_propose"), T("sec_propose_sub")];
      case "critique": return [T("sec_critique"), T("sec_critique_sub")];
      case "synth": return [`${T("sec_synth")} · ${T("version", s.rev + 1)}`, T("sec_synth_sub")];
      case "task": {
        const t = (v.tasks || []).find((x) => x.id === s.tid);
        return [`${T("sec_task")} ${s.tid} · ${T("attempt", s.att)}`, t ? str(t.title) : ""];
      }
      case "finalize": return [T("sec_finalize"), T("sec_finalize_sub")];
      default: return [T("sec_other"), ""];
    }
  }
  function buildSections(v) {
    const items = (v.results || []).map((r) => ({ type: "r", time: r.time, r }));
    for (const h of v.human_inputs || []) items.push({ type: "h", time: str(h.time), h });
    items.sort((a, b) => String(a.time).localeCompare(String(b.time)));
    const secs = []; const byId = new Map();
    for (const it of items) {
      if (it.type === "h") {
        let last = secs[secs.length - 1];
        if (!last) { last = { id: "human", kind: "other", items: [] }; secs.push(last); byId.set("human", last); }
        last.items.push(it); continue;
      }
      const sk = sectionKey(it.r.key);
      let s = byId.get(sk.id);
      if (!s) { s = { ...sk, items: [] }; byId.set(sk.id, s); secs.push(s); }
      s.items.push(it);
    }
    return secs;
  }
  function voteBadge(vote) {
    const k = { agree: "agree", amend: "amend", dissent: "dissent" }[vote];
    return k ? `<span class="vote ${k}">${k === "agree" ? "✓" : k === "amend" ? "✎" : "✕"} ${T(`v_${k}`)}</span>` : vote ? `<span class="chip">${esc(str(vote))}</span>` : "";
  }
  const sev = (x) => (x ? `<span class="sev ${esc(str(x).toLowerCase())}">${esc(str(x))}</span>` : "");
  const pointOf = (x) => (x && typeof x === "object" ? str(x.point || x.text || x.question || x.prompt || JSON.stringify(x)) : str(x));
  function listBlock(label, arr, fn = (x) => inline(pointOf(x))) {
    const a = asArr(arr);
    if (!a.length) return "";
    return `<div><div class="label">${esc(label)}</div><ul>${a.map((x) => `<li>${fn(x)}</li>`).join("")}</ul></div>`;
  }
  function extraFor(r) {
    const d = r.data && typeof r.data === "object" ? r.data : {};
    const parts = [];
    switch (r.phase) {
      case "propose": {
        if (d.approach) parts.push(`<div><div class="label">${T("approach")}</div><div class="clamp">${inline(str(d.approach))}</div></div>`);
        const nt = asArr(d.tasks).length, nr = asArr(d.risks).length;
        if (nt || nr) parts.push(`<div class="chips">${nt ? `<span class="chip">${T("tasks_n", nt)}</span>` : ""}${nr ? `<span class="chip">${T("risks", nr)}</span>` : ""}</div>`);
        break;
      }
      case "critique":
        for (const rv of asArr(d.reviews)) {
          if (!rv || typeof rv !== "object") { parts.push(`<div class="review-of">${inline(str(rv))}</div>`); continue; }
          const of = str(rv.of).toLowerCase();
          const agree = asArr(rv.agree).map(pointOf);
          const concerns = asArr(rv.concerns).map((c) => (c && typeof c === "object"
            ? `${sev(c.severity)}${inline(pointOf(c))}${c.failure_mode ? ` <span class="muted">— ${inline(str(c.failure_mode))}</span>` : ""}`
            : inline(str(c))));
          parts.push(`<div class="review-of"><div class="who">${avatar(of, { size: "sm" })}${esc(memName(of) || str(rv.of))}</div>
            ${agree.length ? `<div class="muted">✓ ${T("agrees")} ${agree.length}：${inline(agree.slice(0, 2).join("；"))}${agree.length > 2 ? "…" : ""}</div>` : ""}
            ${concerns.length ? `<ul>${concerns.map((c) => `<li>${c}</li>`).join("")}</ul>` : ""}
            ${listBlock(T("missing"), rv.missing)}</div>`);
        }
        break;
      case "synthesize": {
        const ts = asArr(d.tasks).filter((t) => t && typeof t === "object");
        if (ts.length) parts.push(`<div class="mini-tasks">${ts.map((t) => `<div class="mini-task"><span class="tid">${esc(str(t.id))}</span><span class="tt">${esc(str(t.title))}</span>${avatar(str(t.owner), { size: "sm" })}<span class="arrow">→</span>${avatar(str(t.reviewer), { size: "sm" })}</div>`).join("")}</div>`);
        if (d.conclusion) parts.push(`<div><div class="label">${T("conclusion")}</div><div class="clamp">${inline(str(d.conclusion))}</div></div>`);
        parts.push(listBlock(T("open_dis"), d.open_disagreements));
        break;
      }
      case "vote":
        parts.push(`<div>${voteBadge(d.vote)}</div>`);
        parts.push(listBlock(T("amendments"), d.amendments));
        if (d.dissent && typeof d.dissent === "object" && d.dissent.point) parts.push(`<div><div class="label">${T("dissent")}</div>${inline(str(d.dissent.point))}${d.dissent.counter_proposal ? `<div class="muted">→ ${inline(str(d.dissent.counter_proposal))}</div>` : ""}</div>`);
        break;
      case "execute": {
        const k = { done: "ok", partial: "warn", blocked: "bad" }[d.status] || "";
        if (d.status) parts.push(`<div><span class="chip ${k}">${esc(TM("exec_status", str(d.status)))}</span></div>`);
        const files = asArr(d.changed_files);
        if (files.length) parts.push(`<div><div class="label">${T("changed")}</div><div class="filechips">${files.map((f) => `<span class="fchip">${esc(f && typeof f === "object" ? str(f.path || JSON.stringify(f)) : str(f))}</span>`).join("")}</div></div>`);
        if (d.needs_human) parts.push(`<div class="warnline">⚑ ${inline(str(d.needs_human))}</div>`);
        break;
      }
      case "review": {
        const k = d.verdict === "pass" ? "agree" : "dissent";
        if (d.verdict) parts.push(`<div><span class="vote ${k}">${d.verdict === "pass" ? "✓" : "✕"} ${esc(TM("verdict", str(d.verdict)))}</span></div>`);
        parts.push(listBlock(T("issues"), d.issues, (x) => (x && typeof x === "object" ? `${sev(x.severity)}${inline(pointOf(x))}` : inline(str(x)))));
        break;
      }
      case "finalize":
        if (d.outcome) parts.push(`<div><span class="chip ${d.outcome === "success" ? "ok" : "warn"}">${esc(TM("outcome", str(d.outcome)))}</span></div>`);
        parts.push(listBlock(T("followups"), d.followups));
        break;
    }
    parts.push(listBlock(T("asks"), d.questions_for_user));
    const lr = asArr(d.labor_requests).length;
    if (lr) parts.push(`<div class="chips"><span class="chip m-labor mem">${T("labor_req", lr)}</span></div>`);
    for (const w of r.warnings || []) parts.push(`<div class="warnline">⚠ ${inline(str(w))}</div>`);
    return parts.filter(Boolean).join("");
  }
  function resultActions(r) {
    const b = (view, label) => `<button class="mini" data-act="open" data-key="${esc(r.key)}" data-view="${view}">${label}</button>`;
    const acts = [b("data", T("act_data"))];
    if (r.file) acts.push(b("text", T("act_text")));
    if (r.prompt) acts.push(b("prompt", T("act_prompt")));
    if (r.raw) acts.push(b("raw", T("act_raw")));
    if (r.diff) acts.push(b("diff", T("act_diff"))); // 每次执行自己的 diff
    return acts.join("");
  }
  // 综合和收尾由当时的主席执笔（指定主席缺席时是代班主席），按作者显示主席身份。
  const isChairPhase = (p) => p === "synthesize" || p === "finalize";
  function renderResult(r) {
    const fresh = !S.first && !S.seen.has(r.key);
    const meta = [hms(r.time), r.elapsed ? `<b>${fmtDur(r.elapsed)}</b>` : "", usageText(r.usage)].filter(Boolean).join(" · ");
    const html = `<div class="msg ${memClass(r.member)} ${fresh ? "fresh" : ""}">${avatar(r.member, { chair: isChairPhase(r.phase) })}
      <div class="bubble ${r.ok ? "" : "fail"}"><div class="msg-head"><span class="msg-name">${esc(memName(r.member))}</span>
        <span class="chip mem">${esc(phaseName(r.phase))}</span>${isChairPhase(r.phase) ? `<span class="chip warn">${T("chair")}</span>` : ""}${r.reused ? `<span class="chip">${T("reused")}</span>` : ""}
        <span class="msg-meta">${meta}</span></div>
        ${r.ok ? "" : `<div class="err">${T("failed")}：${esc(r.error)}</div>`}
        ${r.summary ? `<div class="msg-summary">${inline(r.summary)}</div>` : ""}
        <div class="msg-extra">${extraFor(r)}</div>
        <div class="msg-actions">${resultActions(r)}</div></div></div>`;
    S.seen.add(r.key);
    return html;
  }
  // 单张卡片出错只影响它自己：退回到摘要加原始数据入口。
  function safeResult(r) {
    try { return renderResult(r); } catch (e) {
      console.error(e);
      S.seen.add(r.key);
      return `<div class="msg ${memClass(r.member)}">${avatar(r.member)}<div class="bubble"><div class="msg-head"><span class="msg-name">${esc(memName(r.member))}</span>
        <span class="chip mem">${esc(phaseName(r.phase))}</span><span class="chip warn">${T("render_fallback")}</span><span class="msg-meta">${esc(hms(r.time))}</span></div>
        ${r.summary ? `<div class="msg-summary">${inline(str(r.summary))}</div>` : ""}<div class="msg-actions">${resultActions(r)}</div></div></div>`;
    }
  }
  // 主人的决定看 action（批准、跳过、打回、回答），附言另起一行；旧议题没有 action 时只写“已回复”，不替主人猜。
  function renderHuman(h) {
    const action = str(h.action);
    const cls = { approve: "ok", skip: "warn", reject: "bad", answer: "info" }[action] || "";
    const text = str(h.text);
    return `<div class="msg human m-human">${avatar("human")}<div class="bubble"><div class="msg-head"><span class="msg-name">${T("human")}</span>
      <span class="chip mem">${esc(TM("kind", str(h.kind)))}</span><span class="chip ${cls}">${esc(action ? TM("action", action) : T("replied"))}</span>
      <span class="msg-meta">${esc(hms(str(h.time)))}</span></div>
      ${text ? `<div class="msg-summary">${inline(text)}</div>` : ""}
      ${h.about ? `<div class="quote">${inline(str(h.about).slice(0, 400))}</div>` : ""}</div></div>`;
  }
  function liveLabel(x) { return x.fixing ? T("fixing") : T("thinking", x.phase ? phaseName(x.phase) : x.phase_name); }
  function renderLive(v) {
    const live = v.in_flight || [];
    if (!live.length) return "";
    return `<section class="sec"><div class="sec-head"><span class="sec-no">●</span><div><h3>${T("sec_live")}</h3><p>${T("sec_live_sub")}</p></div></div>
      <div class="sec-body">${live.map((x) => `<div class="msg ${memClass(x.member)}">${avatar(x.member, { thinking: true, chair: isChairPhase(x.phase) })}
        <div class="bubble live"><div class="msg-head"><span class="msg-name">${esc(memName(x.member) || x.who)}</span>
        <span class="chip mem">${esc(x.phase ? phaseName(x.phase) : x.phase_name)}</span><span class="msg-meta"><span class="clock" data-since="${esc(x.since)}"></span></span></div>
        <div class="msg-summary"><span class="typing"><i></i><i></i><i></i></span>${esc(liveLabel(x))}</div></div></div>`).join("")}</div></section>`;
  }
  function renderTalk(v) {
    const secs = buildSections(v);
    const live = renderLive(v);
    const bad = v.bad_records ? `<p class="note">⚠ ${esc(T("bad_records", v.bad_records))}</p>` : "";
    if (!secs.length && !live) return bad + `<div class="empty"><div><div class="big">🫖</div>${T("talk_empty")}</div></div>`;
    const html = secs.map((s, i) => {
      const [title, sub] = sectionTitle(s, v);
      let chips = "";
      if (s.kind === "synth") {
        const votes = s.items.filter((it) => it.type === "r" && it.r.phase === "vote").map((it) => (it.r.data || {}).vote);
        chips = votes.length ? `<div class="chips">${votes.map(voteBadge).join("")}</div>` : "";
      }
      return `<section class="sec"><div class="sec-head"><span class="sec-no">${String(i + 1).padStart(2, "0")}</span>
        <div><h3>${esc(title)}</h3>${sub ? `<p>${esc(sub)}</p>` : ""}</div>${chips}</div>
        <div class="sec-body">${s.items.map((it) => (it.type === "h" ? renderHuman(it.h) : safeResult(it.r))).join("")}</div></section>`;
    }).join("");
    return bad + html + live;
  }

  // ---------- 计划 ----------
  function renderPlanBody(plan, ver, v) {
    if (!plan || typeof plan !== "object") return `<div class="empty"><div><div class="big">🗺️</div>${T("plan_none")}</div></div>`;
    const vers = (v.plans || []).map((p) => {
      const n = +(p.match(/plan_v(\d+)/) || [])[1];
      const on = S.planPath ? S.planPath === p : n === v.plan_version;
      return `<button class="btn ${on ? "on" : ""}" data-act="plan-ver" data-path="${esc(p)}">v${n}${n === v.plan_version ? ` · ${T("current")}` : ""}</button>`;
    }).join("");
    const card = (k, label) => (plan[k] && typeof plan[k] === "string" ? `<div class="card ${plan[k].length > 360 ? "wide" : ""}"><h4>${esc(label)}</h4><div class="md">${md(plan[k])}</div></div>` : "");
    const status = Object.fromEntries((v.tasks || []).map((t) => [t.id, t]));
    const tasks = asArr(plan.tasks).filter((t) => t && typeof t === "object").map((t) => {
      const live = status[t.id] || {};
      const st = live.status ? `<span class="chip"><i class="ts ${esc(live.status)}"></i>${esc(TM("task_status", live.status))}</span>` : "";
      const owner = str(t.owner), reviewer = str(t.reviewer);
      return `<article class="tcard"><header><span class="tid">${esc(str(t.id))}</span><b>${esc(str(t.title))}</b>${st}</header>
        <div class="trow">${avatar(owner, { size: "sm" })} ${esc(memName(owner) || owner)} <span class="arrow">→</span> ${avatar(reviewer, { size: "sm" })} ${esc(memName(reviewer) || reviewer)}
        ${asArr(t.depends).length ? ` · ${T("depends")} ${asArr(t.depends).map((d) => `<span class="fchip">${esc(str(d))}</span>`).join(" ")}` : ""}
        ${live.attempt ? ` · ${T("attempts", live.attempt)}` : ""}</div>
        ${asArr(t.files).length ? `<div class="filechips">${asArr(t.files).map((f) => `<span class="fchip">${esc(str(f))}</span>`).join("")}</div>` : ""}
        ${t.instructions ? `<details><summary>${T("instructions")}</summary><div class="md">${md(str(t.instructions))}</div></details>` : ""}
        ${asArr(t.acceptance).length ? `<details open><summary>${T("acceptance")}</summary><ul>${asArr(t.acceptance).map((a) => `<li>${inline(str(a))}</li>`).join("")}</ul></details>` : ""}</article>`;
    }).join("");
    const rest = Object.fromEntries(Object.entries(plan).filter(([k]) => !["summary", "goal", "approach", "conclusion", "rationale", "tasks", "labor_requests"].includes(k)));
    return `<div class="plan"><div class="plan-top"><h2>${T("plan_ver", ver)}</h2><div class="ver-switch">${vers}</div></div>
      ${plan.summary ? `<p class="plan-summary">${inline(str(plan.summary))}</p>` : ""}
      <div class="cards">${card("goal", T("goal"))}${card("approach", T("approach"))}${card("conclusion", T("conclusion"))}${card("rationale", T("rationale"))}</div>
      ${tasks ? `<h3 class="h3">${T("tasks")}</h3><div class="tcards">${tasks}</div>` : ""}
      ${isEmpty(rest) ? "" : `<div class="card">${renderData(rest)}</div>`}</div>`;
  }
  async function renderPlan(v) {
    const path = S.planPath;
    if (!path) return renderPlanBody(v.plan, v.plan_version, v);
    const cache = S.planCache; // 发请求前记下版本路径和这个议题的缓存：乱序返回也写不串
    let plan = cache[path];
    if (!plan) {
      plan = JSON.parse((await api(`/api/file?name=${enc(v.name)}&path=${enc(path)}`)).text);
      cache[path] = plan;
    }
    return renderPlanBody(plan, +(path.match(/plan_v(\d+)/) || [])[1], v);
  }

  // ---------- 右栏 ----------
  // 调度器派活前会先存一条 ok=false 的占位记录防重复，不能直接当成失败。
  function laborState(l, v) {
    if (l.ok) return T("lab_done");
    if (l.ran === false || l.skipped) return T("lab_skipped") + (l.skipped ? `：${str(l.skipped)}` : "");
    if (!("model" in l)) return v.pid ? T("lab_running") : T("lab_lost");
    return T("failed");
  }
  function renderRail(v) {
    const counts = (v.counters || {}).members || {};
    const live = v.in_flight || [];
    const mems = (v.members || []).filter((m) => m.enabled || counts[m.id]).map((m) => {
      const busy = live.find((x) => x.member === m.id);
      const absent = (v.absent || {})[m.id];
      const state = !m.enabled ? `<div class="mem-state">${T("m_off")}</div>`
        : busy ? `<div class="mem-state busy">${esc(liveLabel(busy))} · <span class="clock" data-since="${esc(busy.since)}"></span></div>`
        : absent ? `<div class="mem-state absent" title="${esc(str(absent))}">${T("m_absent")}：${esc(str(absent).slice(0, 60))}</div>`
        : `<div class="mem-state">${v.phase === "done" ? T("m_done") : T("m_idle")}</div>`;
      return `<div class="mem ${memClass(m.id)}">${avatar(m.id, { size: "lg", chair: m.id === v.chair, thinking: !!busy, off: !m.enabled || !!absent })}
        <div class="mem-main"><b>${esc(memName(m.id))}</b><small>${esc([m.model, m.effort].filter(Boolean).join(" · "))}</small>${state}</div>
        <div class="mem-calls">${esc(counts[m.id] || 0)}${m.max_calls ? `<small>/ ${esc(m.max_calls)}</small>` : ""}</div></div>`;
    }).join("");
    const total = Number((v.counters || {}).total) || 0;
    const max = v.max_calls || 1;
    const segs = Object.entries(counts).map(([k, n]) => [k, Number(n) || 0]).filter(([, n]) => n > 0);
    const labor = segs.filter(([k]) => k.startsWith("labor:")).reduce((a, [, n]) => a + n, 0);
    const bar = segs.map(([k, n]) => `<i class="${memClass(k)}" style="width:${Math.min(100, (n / max) * 100).toFixed(2)}%" title="${esc(memName(k))} ${n}"></i>`).join("");
    const legend = segs.map(([k, n]) => `<span class="${memClass(k)}"><i></i>${esc(memName(k))} ${n}</span>`).join("");
    const tasks = (v.tasks || []).map((t) => `<button class="task-row" data-act="task" data-tid="${esc(t.id)}"><i class="ts ${esc(t.status)}"></i><span class="tid">${esc(t.id)}</span><span class="tt">${esc(str(t.title))}</span>${avatar(str(t.owner), { size: "sm" })}</button>`).join("");
    const warns = (v.warnings || []).slice(-8).reverse().map((w) => `<div class="warn-item"><time>${esc(mdhm(str(w.time)))}</time>${inline(str(w.text))}</div>`).join("");
    const laborItems = (v.labor || []).slice(-8).reverse().map((l) => `<div class="warn-item"><time>${esc(str(l.phase))} · ${esc(str(l.worker || l.requester))} · ${esc(laborState(l, v))}</time>${inline(str(l.why || l.prompt).slice(0, 160))}</div>`).join("");
    return `<div class="panel"><h4>${T("members")}</h4>${mems}</div>
      <div class="panel"><h4>${T("budget")}</h4><div class="budget-num"><b>${total}</b><span>/ ${esc(max)}</span><span class="spacer"></span><span class="muted">${T("member_calls")} ${total - labor} · ${T("labor_calls")} ${labor}</span></div>
        <div class="budget-bar">${bar}</div><div class="legend">${legend}</div></div>
      ${tasks ? `<div class="panel"><h4>${T("tasks")}<span class="n">${v.tasks.length}</span></h4>${tasks}</div>` : ""}
      ${warns ? `<div class="panel"><h4>${T("warnings")}<span class="n">${v.warnings.length}</span></h4>${warns}</div>` : ""}
      ${laborItems ? `<div class="panel"><h4>${T("labor")}<span class="n">${v.labor.length}</span></h4>${laborItems}</div>` : ""}
      <div class="panel"><h4>${T("project")}</h4><div class="path">${esc(v.project_dir)}</div></div>`;
  }

  // ---------- 文档标签 ----------
  // 账本和日志都是越往后越新：超长时读最新的一段。
  const TAIL = { ledger: 1000000, log: 200000 };
  async function renderDoc(v, which) {
    const path = { ledger: v.files.ledger, log: v.files.log, brief: v.files.brief, result: v.files.conclusion }[which];
    if (!path) return `<p class="muted">${T("no_file")}</p>`;
    const d = await api(`/api/file?name=${enc(v.name)}&path=${enc(path)}${TAIL[which] ? `&tail=${TAIL[which]}` : ""}`);
    const cutHead = d.truncated && d.from_end;
    const note = d.truncated ? `<p class="note">${cutHead ? T("tail_only") : T("truncated")}</p>` : "";
    let text = d.text;
    if (cutHead) { const rest = text.slice(text.indexOf("\n") + 1); if (rest.trim()) text = rest; } // 丢掉被截断的半行，只剩一行时保留
    if (which === "log") return `${note}<pre class="doc-pre">${esc(text)}</pre>`;
    return `<div class="doc">${note}<div class="md">${md(text)}</div></div>`;
  }

  // ---------- 主渲染 ----------
  async function renderView(keepScroll) {
    const v = S.view; if (!v) return;
    const seq = ++S.renderSeq;
    const tab = S.tab;
    let html, ok = true;
    try {
      if (tab === "talk") html = renderTalk(v);
      else if (tab === "plan") html = await renderPlan(v);
      else if (tab === "overview") html = renderRail(v);
      else html = await renderDoc(v, tab);
    } catch (e) {
      console.error(e);
      ok = false;
      html = `<p class="muted">${T("load_fail")}：${esc(e.message)}</p>`;
    }
    if (seq !== S.renderSeq || v !== S.view) return ok;
    const el = $("#view");
    // 替换前才读滚动位置：加载期间主人可能已经滚动过
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    const top = el.scrollTop;
    el.innerHTML = html;
    if (keepScroll) el.scrollTop = atBottom && ["talk", "log", "ledger"].includes(tab) ? el.scrollHeight : top;
    else el.scrollTop = (tab === "log" || tab === "ledger" || (tab === "talk" && topicStatus(v) === "running")) ? el.scrollHeight : 0;
    tick();
    return ok;
  }
  function renderEmpty() {
    for (const id of ["#head", "#stepper", "#banner", "#tabs", "#rail"]) $(id).innerHTML = "";
    let msg;
    if (S.current && S.loadError) msg = `<div class="big">⚠️</div>${T("topic_fail")}<p class="muted">${esc(S.loadError)}</p>`;
    else if (S.current) msg = `<div class="big">⏳</div>${T("loading")}`;
    else msg = `<div class="big">🏯</div>${esc(S.topics.length ? T("pick") : T("no_topics"))}`;
    $("#view").innerHTML = `<div class="empty"><div>${msg}</div></div>`;
    document.title = T("app_name");
  }
  async function renderAll(keepScroll) {
    const v = S.view;
    if (!v) { renderEmpty(); return true; }
    renderHead(v); renderStepper(v); renderBanner(v); renderTabs(v);
    $("#rail").innerHTML = renderRail(v);
    const ok = await renderView(keepScroll);
    S.first = false;
    return ok;
  }
  function applyI18n() {
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    $$("[data-i18n]").forEach((el) => (el.textContent = T(el.dataset.i18n)));
    $$("[data-i18n-ph]").forEach((el) => (el.placeholder = T(el.dataset.i18nPh)));
    $$("[data-lang-btn]").forEach((el) => (el.textContent = lang === "zh" ? "EN" : "中"));
    setConn(S.conn, true);
  }
  function applyTheme() {
    document.documentElement.dataset.theme = theme;
    $$("[data-theme-btn]").forEach((el) => { el.innerHTML = theme === "dark" ? ICON.sun : ICON.moon; el.title = theme === "dark" ? T("theme_light") : T("theme_dark"); });
  }
  function setConn(ok, relabel) {
    if (!relabel) S.fails = ok ? 0 : S.fails + 1;
    S.conn = ok;
    const el = $("#conn"); el.classList.toggle("lost", !ok);
    // 连续几次连不上，多半是观察台服务已经退出（比如窗口被判定关闭）
    el.querySelector("span").textContent = ok ? T("conn_ok") : S.fails >= 3 ? T("server_gone") : T("conn_lost");
  }
  function tick() {
    const now = Date.now();
    for (const el of $$("[data-since]")) {
      const a = parseTime(el.dataset.since);
      const b = el.dataset.until ? parseTime(el.dataset.until) : now;
      if (!isNaN(a)) el.textContent = fmtClock((b - a) / 1000);
    }
  }

  // ---------- 数据同步 ----------
  let topicsBusy = false;
  async function pollTopics() {
    if (topicsBusy) return; // 上一次还没回来就不叠请求
    topicsBusy = true;
    try {
      const d = await api("/api/topics");
      S.topics = d.topics || []; setConn(true);
      if (!S.current || !S.topics.some((t) => t.name === S.current)) {
        const pick = S.topics.find((t) => t.running) || S.topics.find((t) => t.phase === "await_human") || S.topics[0];
        if (pick) { select(pick.name); return; }
        if (S.current || S.view) { closeDrawer(); Object.assign(S, { current: "", view: null, stamp: "", sig: "" }); S.renderSeq++; setHash(); }
      }
      renderTopics();
      if (!S.view) renderEmpty();
    } catch (e) { if (!e.http) setConn(false); } finally { topicsBusy = false; }
  }
  // mode：不写是普通轮询（带 stamp）；"refresh" 是定时兜底，不带 stamp，但上一次还没回来就不发；
  // "switch" 是切换议题，直接作废旧请求。
  let reqId = 0;
  async function pollTopic(mode) {
    if (!S.current || (S.polling && mode !== "switch")) return;
    const my = ++reqId; const name = S.current;
    const stale = () => my !== reqId || name !== S.current;
    S.polling = true;
    try {
      const d = await api(`/api/topic?name=${enc(name)}&stamp=${mode ? "" : enc(S.stamp)}`);
      setConn(true);
      if (stale() || d.unchanged) return;
      const sig = JSON.stringify(d);
      if (sig === S.sig) { S.stamp = d.stamp; return; } // 内容没变（兜底强刷时常见），不重绘
      const same = !!S.view && S.view.name === d.name;
      S.view = d; S.loadError = "";
      let ok = false;
      try { ok = await renderAll(same); } catch (e) { console.error(e); }
      if (stale() || S.view !== d) return; // 渲染期间换了议题或来了更新的数据：不能再动共享状态
      // 渲染（含账本、计划这类文件）成功才记下，失败时下一轮重新拉、重新试
      if (ok) { S.stamp = d.stamp; S.sig = sig; } else { S.stamp = ""; S.sig = ""; }
      if (pendingOpen && pendingOpen.topic === name) { const k = pendingOpen.key; pendingOpen = null; openDrawer({ type: "result", key: k }, "data"); }
      else if (S.drawer) refreshDrawer(true);
    } catch (e) {
      if (stale()) return;
      if (e.http) { S.loadError = e.message; if (!S.view) renderEmpty(); } else setConn(false);
    } finally { if (my === reqId) S.polling = false; }
  }
  function setHash() {
    let h = S.current ? `#topic=${enc(S.current)}` : "#";
    if (S.current && S.tab !== "talk") h += `&tab=${enc(S.tab)}`;
    if (S.drawer && S.drawer.ref.type === "result") h += `&open=${enc(S.drawer.ref.key)}`;
    history.replaceState(null, "", h);
  }
  function select(name, tab) {
    if (S.current !== name) {
      closeDrawer();
      Object.assign(S, { view: null, stamp: "", sig: "", seen: new Set(), first: true, planPath: null, planCache: {}, tab: tab || "talk", loadError: "" });
      S.renderSeq++; // 让旧议题还在路上的渲染作废
      if (pendingOpen && pendingOpen.topic !== name) pendingOpen = null;
      S.current = name;
      renderEmpty(); // 立刻清掉旧议题，显示加载中
    }
    setHash();
    renderTopics();
    pollTopic("switch");
  }

  // ---------- 抽屉：只记引用，每次按最新数据重建 ----------
  function drawerSpec(ref) {
    const v = S.view; if (!v) return null;
    if (ref.type === "result") {
      const r = (v.results || []).find((x) => x.key === ref.key); if (!r) return null;
      const tabs = [{ id: "data", label: T("act_data"), data: r.data || {} }];
      if (r.file) tabs.push({ id: "text", label: T("act_text"), path: r.file });
      if (r.prompt) tabs.push({ id: "prompt", label: T("act_prompt"), path: r.prompt });
      if (r.raw) tabs.push({ id: "raw", label: T("act_raw"), path: r.raw, kind: "pre", tail: 400000 });
      if (r.diff) tabs.push({ id: "diff", label: T("act_diff"), path: r.diff });
      return { title: `${memName(r.member)} · ${phaseName(r.phase)}`, sub: `${r.key} · ${r.time}`, member: r.member, tabs };
    }
    if (ref.type === "task") {
      const t = (v.tasks || []).find((x) => x.id === ref.tid); if (!t) return null;
      const tabs = [{ id: "data", label: T("act_data"), data: t }];
      if (t.last_exec_file) tabs.push({ id: "exec", label: T("act_exec"), path: t.last_exec_file });
      if (t.last_diff_file) tabs.push({ id: "diff", label: T("act_diff"), path: t.last_diff_file });
      const rv = (t.reviews || []).filter((x) => x.file).slice(-1)[0];
      if (rv) tabs.push({ id: "review", label: T("act_review"), path: rv.file });
      return { title: `${t.id} · ${str(t.title)}`, sub: TM("task_status", t.status), member: str(t.owner), tabs };
    }
    return null;
  }
  function openDrawer(ref, active) {
    const spec = drawerSpec(ref); if (!spec) return;
    S.drawer = { ref, active: spec.tabs.some((t) => t.id === active) ? active : spec.tabs[0].id, name: S.current, key: "", loading: "" };
    $("#scrim").hidden = false;
    $("#drawer").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false");
    setHash();
    refreshDrawer(false);
  }
  function closeDrawer() {
    if (!S.drawer) return;
    S.drawer = null; S.drawerSeq++;
    $("#scrim").hidden = true;
    $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true");
    setHash();
  }
  async function refreshDrawer(fromPoll) {
    const d = S.drawer; if (!d) return;
    if (d.name !== S.current) { closeDrawer(); return; }
    const spec = drawerSpec(d.ref); if (!spec) { closeDrawer(); return; }
    if (!spec.tabs.some((t) => t.id === d.active)) d.active = spec.tabs[0].id;
    $("#drawerHead").innerHTML = `${spec.member ? avatar(spec.member, { size: "lg" }) : ""}<div class="t"><b>${esc(spec.title)}</b><small>${esc(spec.sub || "")}</small></div>
      <button class="icon-btn" data-act="close" title="${T("close")}">✕</button>`;
    $("#drawerTabs").innerHTML = spec.tabs.length > 1 ? spec.tabs.map((t) => `<button class="btn ${t.id === d.active ? "on" : ""}" data-act="dtab" data-id="${t.id}">${esc(t.label)}</button>`).join("") : "";
    const tab = spec.tabs.find((t) => t.id === d.active);
    const body = $("#drawerBody");
    if (tab.data !== undefined) { S.drawerSeq++; d.key = ""; body.innerHTML = renderData(tab.data); return; }
    const key = `${tab.id}|${tab.path}`;
    if (fromPoll && (d.key === key || d.loading === key)) return; // 已加载或正在加载的文件不随轮询重载
    d.key = ""; d.loading = key;
    const seq = ++S.drawerSeq;
    body.innerHTML = `<p class="muted">${T("loading")}</p>`;
    try {
      const f = await api(`/api/file?name=${enc(d.name)}&path=${enc(tab.path)}${tab.tail ? `&tail=${tab.tail}` : ""}`);
      if (seq !== S.drawerSeq) return;
      d.key = key; d.loading = "";
      const note = f.truncated ? `<p class="note">${f.from_end ? T("tail_only") : T("truncated")}</p>` : "";
      body.innerHTML = note + (tab.kind === "pre" ? `<pre class="doc-pre">${esc(f.text)}</pre>` : `<div class="md">${md(f.text)}</div>`);
    } catch (e) {
      if (seq !== S.drawerSeq) return; // 失败分支同样检查：旧请求失败不能盖掉当前标签
      d.loading = ""; // 不记 key：数据更新时会再试
      body.innerHTML = `<p class="muted">${T("load_fail")}：${esc(e.message)}</p>`;
    }
  }

  // ---------- 事件 ----------
  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-act]"); if (!a) return;
    const act = a.dataset.act;
    if (act === "select") select(a.dataset.name);
    else if (act === "tab") { if (!S.view) return; S.tab = a.dataset.tab; setHash(); renderTabs(S.view); renderView(false); }
    else if (act === "open") openDrawer({ type: "result", key: a.dataset.key }, a.dataset.view);
    else if (act === "task") openDrawer({ type: "task", tid: a.dataset.tid }, "diff");
    else if (act === "dtab") { if (S.drawer) { S.drawer.active = a.dataset.id; refreshDrawer(false); } }
    else if (act === "close") closeDrawer();
    else if (act === "plan-ver") { if (!S.view) return; const n = +(a.dataset.path.match(/plan_v(\d+)/) || [])[1]; S.planPath = n === S.view.plan_version ? null : a.dataset.path; renderView(false); }
    else if (act === "copy") { navigator.clipboard.writeText(a.dataset.copy).then(() => toast(T("copied")), () => toast(a.dataset.copy)); }
    else if (act === "theme") { theme = theme === "dark" ? "light" : "dark"; localStorage.setItem("gs.theme", theme); applyTheme(); }
    else if (act === "lang") {
      lang = lang === "zh" ? "en" : "zh"; localStorage.setItem("gs.lang", lang);
      applyI18n(); applyTheme(); renderTopics(); renderAll(true).catch(console.error);
      if (S.drawer) { S.drawer.key = ""; refreshDrawer(false); }
    }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && S.drawer) closeDrawer(); });
  $("#q").addEventListener("input", (e) => { S.filter = e.target.value; renderTopics(); });
  $("#topicSel").addEventListener("change", (e) => { if (e.target.value) select(e.target.value); });
  window.addEventListener("hashchange", () => {
    const h = parseHash();
    if (h.topic && h.topic !== S.current) { pendingOpen = h.open ? { topic: h.topic, key: h.open } : null; select(h.topic, h.tab); return; }
    const tab = h.tab || "talk"; // 去掉 tab 参数就回到讨论页
    if (tab !== S.tab && S.view) { S.tab = tab; renderTabs(S.view); renderView(false); }
    if (h.open) { if (!S.drawer || S.drawer.ref.key !== h.open) openDrawer({ type: "result", key: h.open }, "data"); }
    else if (S.drawer && S.drawer.ref.type === "result") closeDrawer();
  });

  applyTheme(); applyI18n(); renderEmpty();
  pollTopics();
  if (S.current) pollTopic("switch");
  setInterval(pollTopics, 5000);
  setInterval(() => pollTopic(false), 2000);
  setInterval(() => pollTopic("refresh"), 30000); // 兜底：哪怕 stamp 漏了某种变化，最多半分钟也会刷新
  setInterval(tick, 1000);
})();
