"use strict";
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const enc = encodeURIComponent;

  // ---------- 文案 ----------
  const I18N = {
    zh: {
      app_name: "gosanke 工作台", search: "搜索议题",

      conn_ok: "实时同步中", conn_lost: "连接中断，重试中…",
      tab_talk: "讨论", tab_plan: "计划", tab_ledger: "账本", tab_log: "运行日志", tab_brief: "议题原文", tab_result: "结论", tab_overview: "概况",
      st_running: "运行中", st_waiting: "等待主人", st_done: "已完结", st_idle: "未在运行", st_cancelled: "已取消",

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

      fixing: "JSON 不合格，正在补交",
      chair: "主席", reused: "复用", failed: "调用失败",
      act_data: "结构化", act_text: "原文", act_prompt: "提示词", act_raw: "原始输出", act_diff: "改动 diff", act_exec: "执行汇报", act_review: "审查意见",
      v_agree: "同意", v_amend: "修改后同意", v_dissent: "反对",
      asks: "向主人提问", labor_req: (n) => `请求力工 ${n} 项`, concerns: "顾虑", agrees: "认同", missing: "遗漏",
      amendments: "修改意见", dissent: "异议", changed: "改动文件", issues: "问题", no_issues: "没有发现问题",

      tasks_n: (n) => `任务 ${n} 个`,
      human: "主人", replied: "已回复",
      action: { approve: "批准", skip: "跳过", reject: "打回", answer: "回答" },
      kind: { local_review: "本地核验", approve_plan: "批准计划", questions: "回答主席的问题", escalation: "裁决分歧", members: "成员不足", budget: "调用次数到预算上限", approve_task: "批准任务开工", task_blocked: "任务卡住", human_task: "主人亲自做的任务", scope_violation: "越界改动暂停" },
      r_approve: "批准", r_reject: "打回修订", r_answer: "回答", r_chair: "按主席计划", r_counter: "采纳反提案（按选项字母）", r_ruling: "自己裁决",
      r_retry: "处理好之后重试", r_budget: "追加调用次数", r_cancel: "放弃议题", r_start: "开工", r_skip: "跳过这个任务", r_guide: "给指示后重试", r_done: "做完后", r_resume: "续跑",
      r_continue: "确认改动并继续", r_scope_guide: "给指示处理或重做",
      ph_opinion: "意见", ph_answer: "你的回答", ph_ruling: "裁决内容", ph_guide: "指示", ph_note: "说明", ph_labor: "查资料",
      render_fallback: "格式异常，只显示摘要", bad_records: (n) => `有 ${n} 条记录格式损坏，已跳过`, topic_fail: "这个议题读取失败",
      lab_done: "完成", lab_skipped: "未派发", lab_running: "进行中", lab_lost: "中断，未收到结果",
      tail_only: "文件太长，只显示最新的一部分。",

      see_plan: "查看计划",
      copy: "复制", copied: "已复制到剪贴板",
      idle_title: "调度器没有在运行",
      members: "成员", budget: "调用预算", tasks: "任务", warnings: "警告", labor: "力工", project: "项目目录",
      m_idle: "待命", m_absent: "缺席", m_off: "未参加", m_done: "已结束",

      plan_none: "还没有计划。主席综合之后会出现在这里。", plan_ver: (n) => `第 ${n} 版计划`, current: "当前",
      owner: "负责", reviewer: "审查", depends: "依赖", files: "文件", acceptance: "验收标准", instructions: "说明",
      open_dis: "未决分歧", questions: "向主人提问", changes: "相比上一版", action_items: "行动项",
      goal: "目标", conclusion: "结论", rationale: "理由",
      loading: "加载中…", empty: "（空）", load_fail: "加载失败", truncated: "文件太长，只显示了一部分。",
      close: "关闭", no_file: "没有这个文件",
      talk_empty: "成员们还没有发言。", attempts: (n) => `尝试 ${n} 次`,

      task_status: { pending: "待做", reviewing: "待审查", rework: "待返工", done: "完成", skipped: "跳过", failed: "失败", blocked: "卡住" },
      outcome: { success: "完成", partial: "部分完成", failed: "失败" },
      mode: { work: "协商加执行", discuss: "只协商出结论" },
      policy: { plan: "计划需主人批准", auto: "全程自主", strict: "逐个任务批准" },
      verdict: { pass: "通过", fail: "不通过", rework: "要返工" },


    },
    en: {
      app_name: "Gosanke Workbench", search: "Search topics",

      conn_ok: "Live", conn_lost: "Disconnected, retrying…",
      tab_talk: "Discussion", tab_plan: "Plan", tab_ledger: "Ledger", tab_log: "Run log", tab_brief: "Brief", tab_result: "Conclusion", tab_overview: "Overview",
      st_running: "Running", st_waiting: "Waiting for you", st_done: "Finished", st_idle: "Not running", st_cancelled: "Cancelled",

      step_propose: "Proposals", step_critique: "Cross-review", step_synthesize: "Synthesis", step_vote: "Vote",
      step_approve: "Your approval", step_execute: "Execute & review", step_finalize: "Wrap-up", step_done: "Done",
      skipped: "skipped", auto: "auto",
      sec_propose: "Independent proposals", sec_propose_sub: "Blind: members cannot see each other's drafts",
      sec_critique: "Cross-review", sec_critique_sub: "Each member critiques the others and revises its own view",
      sec_synth: "Chair synthesis", sec_synth_sub: "The chair drafts a plan; the others vote",
      sec_task: "Task", sec_finalize: "Wrap-up", sec_finalize_sub: "The chair verifies and writes the conclusion",
      sec_live: "In progress", sec_live_sub: "Waiting for these calls to return", sec_other: "Other",
      version: (n) => `v${n}`, attempt: (n) => `attempt ${n}`,
      ph_propose: "Proposal", ph_critique: "Cross-review", ph_synthesize: "Synthesis", ph_vote: "Vote",
      ph_execute: "Execution", ph_review: "Task review", ph_finalize: "Wrap-up",

      fixing: "Invalid JSON, resubmitting",
      chair: "Chair", reused: "reused", failed: "Call failed",
      act_data: "Structured", act_text: "Text", act_prompt: "Prompt", act_raw: "Raw output", act_diff: "Diff", act_exec: "Report", act_review: "Review",
      v_agree: "Agree", v_amend: "Agree with changes", v_dissent: "Dissent",
      asks: "Questions for you", labor_req: (n) => `${n} worker request${n === 1 ? "" : "s"}`, concerns: "Concerns", agrees: "Agrees", missing: "Missing",
      amendments: "Amendments", dissent: "Dissent", changed: "Changed files", issues: "Issues", no_issues: "No issues found",

      tasks_n: (n) => `${n} task${n === 1 ? "" : "s"}`,
      human: "You", replied: "Replied",
      action: { approve: "Approved", skip: "Skipped", reject: "Sent back", answer: "Answered" },
      kind: { local_review: "Local verification", approve_plan: "Approve the plan", questions: "Answer the chair", escalation: "Settle a disagreement", members: "Not enough members", budget: "Call budget reached", approve_task: "Approve a task", task_blocked: "Task blocked", human_task: "Your own task", scope_violation: "Paused on scope violation" },
      r_approve: "Approve", r_reject: "Send back", r_answer: "Answer", r_chair: "Go with the chair", r_counter: "Take the counter-proposal (by letter)", r_ruling: "Your own ruling",
      r_retry: "Retry once fixed", r_budget: "Add calls", r_cancel: "Give up", r_start: "Start", r_skip: "Skip this task", r_guide: "Retry with guidance", r_done: "When done", r_resume: "Resume",
      r_continue: "Approve changes and continue", r_scope_guide: "Reply with guidance",
      ph_opinion: "feedback", ph_answer: "your answer", ph_ruling: "your ruling", ph_guide: "guidance", ph_note: "note", ph_labor: "research",
      render_fallback: "Malformed; summary only", bad_records: (n) => `${n} malformed record${n === 1 ? "" : "s"} skipped`, topic_fail: "Failed to read this topic",
      lab_done: "done", lab_skipped: "not dispatched", lab_running: "running", lab_lost: "interrupted, no result",
      tail_only: "File is long; showing the latest part.",

      see_plan: "View plan",
      copy: "Copy", copied: "Copied",
      idle_title: "The scheduler is not running",
      members: "Members", budget: "Call budget", tasks: "Tasks", warnings: "Warnings", labor: "Workers", project: "Project",
      m_idle: "Idle", m_absent: "Absent", m_off: "Not in this topic", m_done: "Done",

      plan_none: "No plan yet. It appears after the chair's synthesis.", plan_ver: (n) => `Plan v${n}`, current: "current",
      owner: "Owner", reviewer: "Reviewer", depends: "Depends on", files: "Files", acceptance: "Acceptance", instructions: "Instructions",
      open_dis: "Open disagreements", questions: "Questions for you", changes: "Changes from previous", action_items: "Action items",
      goal: "Goal", conclusion: "Conclusion", rationale: "Rationale",
      loading: "Loading…", empty: "(empty)", load_fail: "Failed to load", truncated: "File is long; showing part of it.",
      close: "Close", no_file: "File not found",
      talk_empty: "No one has spoken yet.", attempts: (n) => `${n} attempt${n === 1 ? "" : "s"}`,

      task_status: { pending: "To do", reviewing: "In review", rework: "Rework", done: "Done", skipped: "Skipped", failed: "Failed", blocked: "Blocked" },
      outcome: { success: "Success", partial: "Partial", failed: "Failed" },
      mode: { work: "Discuss & execute", discuss: "Discuss only" },
      policy: { plan: "Plan needs approval", auto: "Fully autonomous", strict: "Approve every task" },
      verdict: { pass: "Pass", fail: "Fail", rework: "Rework" },


    },
  };
  const FIELDS = {
    zh: { summary: "摘要", understanding: "理解", approach: "方案", risks: "风险", tasks: "任务", questions_for_user: "向主人提问", labor_requests: "力工请求", reviews: "评审", of: "评审对象", agree: "认同", concerns: "顾虑", missing: "遗漏", point: "要点", failure_mode: "失败模式", severity: "严重度", self_revision: "自我修订", goal: "目标", open_disagreements: "未决分歧", changes_from_previous: "相比上一版", vote: "表决", amendments: "修改意见", dissent: "异议", counter_proposal: "反提案", status: "状态", changed_files: "改动文件", verification: "自测", needs_human: "需要主人", verdict: "审查结论", issues: "问题", verified: "已核实", outcome: "结局", followups: "后续事项", conclusion: "结论", rationale: "理由", action_items: "行动项", id: "编号", title: "标题", owner: "负责人", reviewer: "审查人", files: "文件", depends: "依赖", instructions: "说明", acceptance: "验收标准", kind: "类型", worker: "力工", prompt: "任务", why: "理由", fix: "建议修法", evidence: "证据", file: "文件", line: "行", text: "内容", question: "问题", options: "选项", recommendation: "建议", decided: "已决定", to_verify: "待核验", verified_by: "核验依据" },
    en: {},
  };
  let lang = (localStorage.getItem("gs.lang") === "en" ? "en" : localStorage.getItem("gs.lang") === "zh" ? "zh" : "") || ((navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en");
  const T = (k, ...a) => { const v = I18N[lang][k] ?? I18N.zh[k] ?? k; return typeof v === "function" ? v(...a) : v; };
  const TM = (k, sub) => Object.hasOwn(I18N[lang][k],sub) ? I18N[lang][k][sub] : str(sub);
  const F = k => (lang === "zh" && Object.hasOwn(FIELDS.zh,k)) ? FIELDS.zh[k] : k.replace(/_/g," ").replace(/^./,c=>c.toUpperCase());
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
    clearTimeout(toast.t); toast.t = setTimeout(() => (el.hidden = true), 3800);
  }
  function codeBlock(code) { return `<pre><code>${esc(code)}</code></pre>`; }
  function md(src, depth = 0) {
    if (depth > 8) return esc(src);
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
        out.push(`<blockquote>${md(buf.join("\n"), depth + 1)}</blockquote>`); continue;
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
  const isMember = id => id === "human" || S.view?.roster.some(m => m.id === id);
  function renderData(obj, depth = 0) {
    if (!obj || typeof obj !== "object") return `<p class="muted">${T("empty")}</p>`;
    const rows = Object.entries(obj).filter(([, v]) => !isEmpty(v));
    if (!rows.length) return `<p class="muted">${T("empty")}</p>`;
    return `<div class="kv">${rows.map(([k, v]) => {
      const val = MEMBER_KEYS.has(k) && isMember(v)
        ? `<span class="row">${avatar(v)}<b>${esc(memName(v))}</b></span>`
        : renderValue(v, depth);
      return `<div class="kv-item" data-field="${esc(k)}"><div class="k">${esc(F(k))}</div><div class="v">${val}</div></div>`;
    }).join("")}</div>`;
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
  // 命令只供复制。参数使用 PowerShell 单引号，待办和状态版本与网页相同。
  function decisionCommand(v,action,arg,resume=true) {
    const quote=s=>"'"+String(s).replace(/['‘’]/g,c=>c+c)+"'";
    const manage=["cancel","revive"].includes(action);
    const parts=["gosanke",action,quote(v.name)];
    if (arg) parts.push(quote(arg));
    if (manage) parts.push("--state-revision",quote(v.state_revision));
    else if (action!=="start") {
      parts.push("--pending-id",quote(v.pending_id));
      if (!resume) parts.push("--no-start");
    }
    return parts.join(" ");
  }
  function canManage(v,k) {
    return !v.running&&v.state_revision&&v.actions.includes(k)&&(k!=="revive"||Object.keys(v.absent).length);
  }
  function decisionLabel(k,p) {
    if (k==="skip") return T("r_skip");
    if (k==="cancel") return L("取消议题","Cancel topic");
    if (k==="revive") return L("恢复缺席成员","Restore members");
    if (k==="start") return L("启动 / 续跑","Start / resume");
    if (k==="approve"&&p.kind==="approve_task") return L("批准开工","Approve task");
    if (k==="answer"&&p.kind==="escalation") return L("裁决分歧","Resolve dispute");
    if (k==="answer"&&p.kind==="budget") return T("r_budget");
    if (k==="answer"&&p.kind==="members") return T("r_retry");
    return T("r_"+k);
  }
  function replyCmds(v,actions) {
    const p=v.pending_human;
    return actions.map(k=>{
      let arg="";
      if (k==="answer") arg=({budget:"20",members:"重试",escalation:"A"})[p.kind]||T("ph_answer");
      if (k==="reject") arg=T("ph_opinion");
      return [decisionLabel(k,p),decisionCommand(v,k,arg)];
    });
  }
  const cmdRow = ([label, cmd]) => `<div class="cmd"><span>${esc(label)}</span><code title="${esc(cmd)}">${esc(cmd)}</code><button class="btn" data-act="copy" data-copy="${esc(cmd)}">${T("copy")}</button></div>`;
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
  // 调度器派活前会先存一条 ok=false 的占位记录防重复，不能直接当成失败。
  function laborState(l, v) {
    if (l.ok) return T("lab_done");
    if (l.ran === false || l.skipped) return T("lab_skipped") + (l.skipped ? `：${str(l.skipped)}` : "");
    if (!("model" in l)) return v.pid ? T("lab_running") : T("lab_lost");
    return T("failed");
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
    const doc=document.createElement("div");
    doc.className="md";
    doc.innerHTML=md(text);
    const headings=$$("h1,h2,h3,h4,h5,h6",doc);
    const nav=headings.length?`<nav class="chapters">${select("chapters",L("章节","Sections"),"",
      Object.fromEntries([["",L("跳转到章节","Jump to section")],...headings.map((h,i)=>["h"+i,h.textContent])]))}
      ${ib("docTop","up",L("回到开头","Back to top"))}</nav>`:"";
    return `<div class="doc">${note}${nav}${doc.outerHTML}</div>`;
  }

  function drawerSpec(ref) {
    const v = S.view; if (!v) return null;
    if (ref.type==="absence" && Object.hasOwn(v.absent,ref.id)) {
      return {title:memName(ref.id),member:ref.id,sub:T("m_absent"),
        tabs:[{label:L("缺席原因","Reason for absence"),error:str(v.absent[ref.id])}]};
    }
    if (ref.type === "result") {
      const r = (v.results || []).find((x) => x.key === ref.key); if (!r) return null;
      const tabs = [{ id: "data", label: L("概览","Overview"), data: r.data || {} }];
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

  // 正文只允许固定的排版标签。地址、HTML 和类似按钮的字符串都作为文本展示。
  function inline(value) {
    return esc(value).replace(/`([^`\n]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  }
  const L = (zh, en) => lang === "zh" ? zh : en;
  const count = (n, zh, en) => L(`${n} ${zh}`, `${n} ${en}${n===1?"":"s"}`);
  const S = {topics: [], current: "", view: null, page: "", tab: "talk", filter: "", route: 0,
    render: 0, detail: 0, planPath: "", online: true, unread: 0, flow: false};
  const app = $("#app"), scroll = $("#scroll"), modal = $("#modal");
  const system = matchMedia("(prefers-color-scheme: dark)");
  const theme = () => localStorage.getItem("gs.theme") || (system.matches ? "dark" : "light");
  const narrow = () => matchMedia("(max-width:959px)").matches;
  const setTheme = () => document.documentElement.dataset.theme = theme();
  system.addEventListener("change", setTheme);
  setTheme();

  // 凭据仅保存在闭包。写请求使用每次确认独有的键，网络重试沿用同一键。
  let token, exchange;
  async function api(url, body, key) {
    const headers = {};
    if (body) {
      headers["Content-Type"] = "application/json";
      if (url !== "/api/v1/session/exchange") {
        await exchange;
        if (!token) throw Error(L("会话已过期，请刷新页面。","Session expired. Reload the page."));
        headers["X-Gosanke-Token"] = token;
      }
      if (key) headers["Idempotency-Key"] = key;
    }
    const response = await fetch(url, {method: body ? "POST" : "GET", cache: "no-store", mode: "same-origin",
      redirect: "error", headers, body: body && JSON.stringify(body), signal: AbortSignal.timeout(30000)});
    const data = await response.json();
    if (!response.ok) {
      if (response.status === 403 && body) token = null;
      const english = {400:"Check the fields, permissions, directory and budgets.",403:"Access denied or session expired. Reload the page.",
        404:"Item not found.",409:"This version expired or the topic is busy. Refresh and review again.",
        413:"The request exceeds 256 KiB.",422:"Local rules block this model.",502:"Model directory unavailable. Keep the current model or enter one manually."};
      const explanation={
        "agy 强度无效或与标签冲突。请使用基名或匹配的强度。":"Invalid agy effort or label conflict. Use the base name or a matching effort.",
        "自动匹配的型号已变化，请重新预览并确认风险":"The selected model changed. Preview again to review the risks.",
        "自动选模暂不可用，请刷新目录或仅创建":"No model match. Refresh the directory or create without starting."
      };
      throw Object.assign(Error(L(data.error || T("load_fail"), explanation[data.error] || english[response.status] || "Operation failed. Refresh to confirm the result.")), {http:response.status});
    }
    return data;
  }
  const post = (path, body, key) => api("/api/v1/" + path, body, key);
  async function bootstrap() {
    const meta = $('meta[name="gosanke-bootstrap"]');
    meta?.remove();
    if (!meta) return;
    const body = {bootstrap_token:meta.content};
    meta.content = "";
    token = (await post("session/exchange", body)).token;
  }
  exchange = bootstrap().catch(() => { token = null; });
  const icons = {
    add:"M12 5v14M5 12h14", left:"M3 4h18v16H3zM9 4v16", right:"M3 4h18v16H3zM15 4v16",
    settings:"M9.5 3l.6-1h3.8l.8 2.7 2.3 1.4 2.8-.5 1.9 3.4-2 2v2l2 2-1.9 3.4-2.8-.5-2.3 1.4-.8 2.7h-3.8l-.8-2.7L7 17.9l-2.8.5L2.3 15l2-2v-2l-2-2 1.9-3.4 2.8.5 2.3-1.4zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0",
    search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6", close:"M6 6l12 12M6 18L18 6",
    dark:"M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11", light:"M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4",
    check:"M4 12l5 5L20 6", down:"M6 9l6 6 6-6", back:"M15 6l-6 6 6 6", next:"M9 6l6 6-6 6",
    talk:"M4 4h16v13H9l-5 4zM8 9h8m-8 4h5", plan:"M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h4",
    result:"M5 21V3m0 1h14l-3 5 3 5H5", brief:"M5 3h10l4 4v14H5zM14 3v6h5", log:"M4 6l6 6-6 6m9 0h7",
    ledger:"M5 4h14v16H5zM9 4v16", edit:"M4 20l4-1L21 6l-3-3L5 16zM14 7l3 3",
    copy:"M9 9h12v12H9zM15 6V3H3v12h3", expand:"M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6",
    wait:"M12 8v5m0 3v.1M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0", stop:"M5 12h14",
    clock:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2", up:"M6 15l6-6 6 6",
  };
  const icon = k => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
  const button = (act, label, cls="", attrs="", symbol="") =>
    `<button type="button" class="${cls}" data-act="${act}" ${attrs}>${symbol ? icon(symbol) : ""}${esc(label)}</button>`;
  const ib = (act, name, label, attrs="") => button(act,"","icon",`title="${esc(label)}" aria-label="${esc(label)}" ${attrs}`,name);
  const attr = value => `data-value="${esc(value)}"`;
  const link = (act,label,value) => button(act,label,"link",attr(value));
  const muted = s => `<span class="muted">${esc(s)}</span>`;
  const empty = s => `<div class="empty">${esc(s)}</div>`;
  const tag = s => `<span class="tag">${esc(s)}</span>`;
  const row = html => `<div class="row">${html}</div>`;
  const gap = '<span class="gap"></span>';
  const sidebarButton = () => ib("sidebar","left",L("议题列表","Topics"));
  const settingsLabel = () => L("设置","Settings");
  const newLabel = () => L("新建议题","New topic");
  const roleLabel = k => k === "executors" ? L("可领执行任务","Eligible executors") : k === "brains" ? L("大脑","Brains") : T("labor");
  const no = () => L("取消","Cancel");
  const back = () => L("返回修改","Back to edit");
  const details = (label,html,id="") => `<details data-fold="${esc(id)}"><summary>${esc(label)}</summary>${html}</details>`;
  const file = (v,path,tail=0) => api(`/api/file?name=${enc(v.name)}&path=${enc(path)}&tail=${tail}`);
  const memName = id => id === "human" ? T("human") : S.view?.roster.find(m=>m.id===id)?.display || str(id);
  const identityColors=new Map([["claude",0],["codex",1],["antigravity",2]]);
  function avatar(id, name=memName(id)) {
    let hash = 0;
    for (const c of str(id)) hash = (Math.imul(hash,31) + c.codePointAt(0)) >>> 0;
    const slot = identityColors.get(id) ?? hash % 7;
    const glyph = id==="codex" ? "X" : Array.from(str(name||id))[0]?.toUpperCase();
    return `<span aria-hidden="true" class="avatar c${slot}">${esc(glyph)}</span>`;
  }
  function status(v) {
    if (v.phase === "cancelled") return ["stop","muted",T("st_cancelled")];
    if (v.phase === "done") return v.outcome && v.outcome !== "success" ?
      ["wait","bad",TM("outcome",v.outcome)] : ["check","ok",L("已完成","Completed")];
    if (v.phase === "await_human") return ["wait","warn",L("待决定","Needs decision")];
    return v.running ? ["clock","info",T("st_running")] : ["stop","muted",L("未运行","Idle")];
  }
  function chrome() {
    document.documentElement.lang=L("zh-CN","en");
    $("#grip").setAttribute("aria-label",L("调整详情宽度","Resize details"));
    $("#detail").setAttribute("aria-label",L("详情","Details"));
    $("#brand").innerHTML=`<img src="/static/icon.svg" alt="" width="28" height="28"><b>gosanke</b>${gap}${sidebarButton()}`;
    $("#tools").innerHTML=`<a class="primary" href="#new" title="${newLabel()}">${icon("add")}<span>${newLabel()}</span></a>
      <label class="search">${icon("search")}<input id="q" type="search" placeholder="${T("search")}" aria-label="${T("search")}" value="${esc(S.filter)}"></label>`;
    $("#foot").innerHTML=`<a href="#settings/models" title="${settingsLabel()}">${icon("settings")}<span>${settingsLabel()}</span></a>
      <div class="row"><small id="conn"></small>${gap}${ib("theme",theme()==="dark"?"light":"dark",L("切换主题","Switch theme"))}
      ${button("lang",L("EN","中"),"icon")}</div>`;
    connection(S.online);
    topics();
  }
  function connection(ok) {
    S.online=ok;
    $("#conn").innerHTML=`<i class="dot ${ok?"ok":"bad"}"></i>${ok?L("已同步","Synced"):T("conn_lost")}`;
  }
  const foldedGroups=new Set(), foldedStages=new Set();
  function topics() {
    const groups=new Map([["pending",[]],["running",[]]]);
    const today=new Date(), yesterday=new Date();
    yesterday.setDate(today.getDate()-1);
    const labels=new Map([["pending",L("待决定","Needs decision")],["running",T("st_running")]]);
    for (const t of S.topics) {
      if (!(t.name+" "+t.title).toLowerCase().includes(S.filter.toLowerCase())) continue;
      const day=t.created.slice(0,10);
      const key=t.phase==="await_human"?"pending":t.running?"running":day;
      if (!groups.has(key)) {
        const date=new Date(parseTime(day+" 12:00:00")).toDateString();
        const label=date===today.toDateString()?L("今天","Today"):date===yesterday.toDateString()?L("昨天","Yesterday"):day;
        groups.set(key,[]);
        labels.set(key,L("历史","History")+(label?" · "+label:""));
      }
      groups.get(key).push(t);
    }
    $("#topics").innerHTML=[...groups].map(([k,items])=>items.length?`<details data-group="${esc(k)}" ${S.filter||!foldedGroups.has(k)?"open":""}>
      <summary>${esc(labels.get(k))}<span>${items.length}</span></summary>`+items.map(t=>{
      const [sym,cls,label]=status(t), active=S.page==="topic"&&t.name===S.current;
      return `<a class="topic ${active?"selected":""}" ${active?'aria-current="page"':""} href="#topic=${enc(t.name)}" title="${esc(t.name)}">
        <span class="${cls}">${icon(sym)}</span><div><b>${esc(t.title)}</b><small>${esc(mdhm(t.created))} · ${esc(label)}</small></div></a>`;
    }).join("")+"</details>":"").join("")||empty(L("暂无匹配议题","No matching topics"));
  }
  document.addEventListener("toggle",e=>{
    const el=e.target;
    if (!el.isConnected || !el.matches("details")) return;
    const key=el.dataset.group??el.dataset.stage;
    if (key===undefined || (el.dataset.group!==undefined&&S.filter)) return;
    const set=el.dataset.group!==undefined?foldedGroups:foldedStages;
    if (el.open) set.delete(key); else set.add(key);
  },true);

  // 议题、名册和时间线
  const tabs = ["talk","plan","result","brief","ledger","log"];
  const tabLink = (v,k) => `#topic=${enc(v.name)}&tab=${k}`;
  function heading(v) {
    const [sym,cls,label]=status(v), steps=stepList(v);
    const current=v.phase==="cancelled"?-1:currentStep(v,steps);
    const duration=(parseTime(v.finished)-parseTime(v.created))/1000;
    const flow=steps.map((s,i)=>`<button ${s.skip?"disabled":""} data-act="phase" ${attr(s.k)} class="${s.skip?"muted":current===i?"info":""}">${s.skip?"–":current>i?"✓":i+1} ${T("step_"+s.k)}${s.skip?" · "+(s.note||T("skipped")):""}</button>`).join("");
    const state=`<span class="state ${cls}">${v.running?'<i class="spinner"></i>':icon(sym)}${esc(label)}</span>`;
    const meta=[v.running && steps[current] && T("step_"+steps[current].k),v.plan_version && T("version",v.plan_version),
      TM("mode",v.mode),v.mode==="work"&&TM("policy",v.policy),count(v.counters.total,"次调用","call"),duration>0 && L("历时 ","Elapsed ")+fmtClock(duration)].filter(Boolean);
    $("#head").innerHTML=`<div class="headline"><span class="mobile">${sidebarButton()}</span><h1 title="${esc(v.title)}">${esc(v.title)}</h1>${gap}
      ${state}${ib("overview","right",L("运行概况","Overview"))}</div>
      <div class="meta">${esc(meta.join("  ·  "))}${button("flow",L("流程","Stages"),"link",`aria-expanded="${S.flow}"`,S.flow?"up":"down")}</div>
      ${S.flow?`<nav class="flow">${flow}</nav>`:""}
      <nav class="tabs">${tabs.map(k=>`<a class="${S.tab===k?"active":""}" href="${tabLink(v,k)}">${icon(k)}${T("tab_"+k)}</a>`).join("")}</nav>`;
    document.title=v.title+" · gosanke";
  }
  function overview(v) {
    const {members:counts,total}=v.counters;
    const heading=(label,n)=>`<h3>${label}${gap}${muted(n)}</h3>`;
    const roster=new Map(v.roster.map(m=>[m.id,m]));
    const names=k=>[...new Set(asArr(v[k]).filter(id=>typeof id==="string"))];
    const groups=["brains","workers"].map(k=>{
      const ids=names(k);
      return `<section>${heading(roleLabel(k),ids.length)}${ids.map(id=>{
        const m=roster.get(id)||{}, dual=names("brains").includes(id)&&names("workers").includes(id);
        const detail=[m.interface,m.resolved_model||m.model,m.effort].filter(Boolean).join(" · ");
        return `<div class="person">${avatar(id)}<div><div class="row"><b>${esc(memName(id))}</b>${id===v.chair?tag(T("chair")):""}${dual?tag(L("兼任","Dual")):""}${gap}
          <span class="num">${Number(counts[id])||0}${m.max_calls!=null?muted(" / "+m.max_calls):""}</span></div>
          <small title="${esc(id)}">${esc(detail)}</small>
          ${Object.hasOwn(v.absent,id)?button("absence",T("m_absent")+" · "+L("查看原因","Details"),"link warn",attr(id),"wait"):m.enabled===false?muted(T("m_off")):""}</div></div>`;
      }).join("") || muted(L("名单为空","No members"))}</section>`;
    }).join("");
    const done=v.tasks.filter(t=>t.status==="done").length;
    const bar=Object.entries(counts).map(([id,n])=>`<i title="${esc(memName(id))} · ${Number(n)}" style="width:${Math.min(100,Math.max(0,100*n/(Number(v.max_calls)||1)))}%"></i>`).join("");
    const record=(title,items,render)=>`<section>${heading(title,items.length)}${items.length?items.slice().reverse().map(x=>`<div class="record">${render(x)}</div>`).join(""):muted(L("暂无记录","No records"))}</section>`;
    $("#rail").innerHTML=`<header class="row"><h2>${L("运行概况","Overview")}</h2>${gap}${ib("overview","close",T("close"))}</header>
      <section>${heading(T("budget"),total+" / "+v.max_calls)}<div class="meter">${bar}</div>
      <small>${L("按模型计次，兼任角色共享额度","Dual roles share one call limit per model.")}</small></section>
      ${groups}
      ${v.tasks.length?`<section>${heading(T("tasks"),done+" / "+v.tasks.length)}${v.tasks.map(t=>`<div class="runTask">${link("task",t.id+" · "+t.title,t.id)}${muted(TM("task_status",t.status))}</div>`).join("")}</section>`:""}
      ${v.warnings.length?record(T("warnings"),v.warnings,x=>`<small>${esc(mdhm(str(x.time)))}</small>${inline(x.text)}`):""}
      ${record(L("力工请求记录","Worker requests"),v.labor,x=>`<small>${esc([x.worker||x.requester,laborState(x,v)].join(" · "))}</small>${inline(str(x.why||x.prompt).slice(0,180))}`)}
      <section>${heading(T("project"),"")}<code>${esc(v.project_dir)}</code>${row(link("snapshot",L("查看议题快照","View topic snapshot")))}</section>`;
  }
  function result(r) {
    const d=r.data||{}, id=r.member;
    const hasPlan=d.approach||d.conclusion;
    const vote=["agree","amend","dissent"].includes(d.vote)?T("v_"+d.vote):str(d.vote);
    const info=[vote,d.verdict&&TM("verdict",d.verdict),r.reused&&T("reused"),!r.ok&&T("failed")].filter(Boolean);
    const summary=r.error||r.summary||d.summary||T("empty");
    const numbers=[["tasks",T("tasks")],["risks",F("risks")],["questions_for_user",L("待确认","Questions")],["issues",F("issues")],["changed_files",T("changed")]]
      .filter(([k])=>asArr(d[k]).length).map(([k,label])=>button("field",label+" "+asArr(d[k]).length,"link",attr(r.key)+` data-field="${k}"`)).join("");
    const reviews=asArr(d.reviews).filter(x=>x&&typeof x==="object").map(x=>row(`<b>→ ${esc(memName(x.of))}</b>${muted([T("agrees")+" "+asArr(x.agree).length,T("concerns")+" "+asArr(x.concerns).length,T("missing")+" "+asArr(x.missing).length].join(" · "))}`)).join("");
    const role=asArr(S.view.brains).includes(id)?L("大脑","Brain"):asArr(S.view.workers).includes(id)?L("力工","Worker"):"";
    return `<article class="event" data-key="${esc(r.key)}" data-phase="${esc(r.phase)}">${avatar(id)}
      <div class="eventText"><div class="row"><b>${esc(memName(id))}</b>${id===S.view.chair?tag(T("chair")):""}
        ${muted([role,phaseName(r.phase)].filter(Boolean).join(" · "))}${info.map(tag).join("")}${gap}
        <time>${esc(hms(r.time))} · ${fmtDur(r.elapsed)}</time></div>
        <div class="summary ${r.ok?"":"bad"}">${inline(str(summary))}</div>${reviews}
        ${r.warnings.map(w=>`<div class="warn">${esc(w)}</div>`).join("")}
        <div class="eventFoot">${numbers}${gap}${hasPlan?button("unfold",L("展开方案","Show proposal"),"link","", "down"):""}
        ${button("result",L("查看详情","Details"),"link",attr(r.key),"next")}</div>
        ${hasPlan?`<div class="proposal md" hidden>${md(str(hasPlan))}</div>`:""}</div></article>`;
  }
  function safeResult(r) {
    try { return result(r); }
    catch { return row(muted(T("render_fallback"))+esc(r.summary)); }
  }
  let filters={};
  function timelineFilters(v,sections) {
    const all=L("全部","All");
    const field=(key,label,items)=>select("filter-"+key,label,filters[key]||"",{"":all,...items},`data-filter="${key}"`);
    const models=Object.fromEntries([...new Set(v.results.map(r=>r.member))].filter(Boolean).map(id=>[id,memName(id)]));
    const tasks=Object.fromEntries(sections.filter(s=>s.tid).map(s=>[s.tid,s.tid]));
    const roles={brains:roleLabel("brains"),workers:roleLabel("workers"),chair:T("chair"),human:T("human")};
    return `<div class="filters">${field("model",modelLabel(),models)}${field("role",L("角色","Role"),roles)}
      ${field("task",T("tasks"),tasks)}${check("issuesOnly",L("仅异常","Issues only"),filters.issues,'data-filter="issues"')}
      ${button("resetFilters",L("清除","Clear"),"link",Object.keys(filters).length?"":"disabled")}</div>`;
  }
  function matchesItem(v,s,{r}) {
    const {model,role,task,issues}=filters;
    if (task&&s.tid!==task || model&&r?.member!==model) return false;
    if (role==="human"&&r || role==="chair"&&r?.member!==v.chair) return false;
    if (["brains","workers"].includes(role)&&!asArr(v[role]).includes(r?.member)) return false;
    return !issues || !!r&&(!r.ok||r.error||r.warnings.length||r.data?.verdict==="fail"||
      r.data?.status==="blocked"||r.data?.vote==="dissent"||asArr(r.data?.issues).length>0);
  }
  function discussion(v) {
    const sections=buildSections(v);
    const html=sections.map((s,i)=>{
      const items=s.items.filter(it=>matchesItem(v,s,it));
      if (!items.length) return "";
      const [title,sub]=sectionTitle(s,v);
      const votes=s.items.filter(it=>it.r?.phase==="vote").map(it=>it.r);
      const tally=votes.length?["agree","amend","dissent"].map(k=>T("v_"+k)+" "+votes.filter(r=>r.ok&&r.data?.vote===k).length).join(" · "):sub;
      return `<details class="stage" data-stage="${esc(s.id)}" ${foldedStages.has(s.id)?"":"open"}>
        <summary class="stageTitle">${icon("down")}<span class="index">${String(i+1).padStart(2,"0")}</span><strong>${esc(title)}</strong>${muted(tally)}${gap}${tag(items.length)}</summary>
        ${items.map(({r,h})=>r?safeResult(r):`<article class="event">${avatar("human")}<div>${row(`<b>${T("human")}</b>${tag(TM("action",str(h.action)))}${gap}${muted(hms(str(h.time)))}`)}<p>${inline(str(h.text||h.about))}</p></div></article>`).join("")}</details>`;
    }).join("");
    return (v.bad_records?muted(T("bad_records",v.bad_records)):"")+timelineFilters(v,sections)+
      (html||empty(sections.length?L("没有符合条件的发言","No matching entries"):T("talk_empty")));
  }
  function filterTimeline(focus) {
    $("#view").innerHTML=discussion(S.view);
    scroll.scrollTop=0;
    $("#"+focus)?.focus({preventScroll:true});
    latest();
  }
  function taskTable(list,historical,v) {
    const cols=[T("tasks"),T("owner"),T("reviewer"),T("depends"),F("status")];
    return table(cols,list.map(t=>{
      const live=!historical && v.tasks.find(x=>x.id===t.id);
      return [live?link("task",t.id+" · "+t.title,t.id):esc(t.id+" · "+t.title),esc(memName(t.owner)),
        esc(asArr(t.reviewers||t.reviewer).map(memName).join(", ")||"—"),esc(asArr(t.depends).join(", ")||"—"),
        esc(live?TM("task_status",live.status):"—")];
    }));
  }
  function table(head,rows) {
    return `<div class="table"><table><thead><tr>${head.map(h=>`<th>${esc(h)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(r=>`<tr>${r.map((v,i)=>`<td data-label="${esc(head[i])}">${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  async function plan(v) {
    if (!v.plan) return empty(T("plan_none"));
    const path=S.planPath, p=path?JSON.parse((await file(v,path)).text):v.plan;
    const ver=s=>Number(s.match(/plan_v(\d+)/)?.[1]);
    const list=asArr(p.tasks).filter(x=>x&&typeof x==="object");
    const block=(name,body)=>body?`<section class="block"><h2>${esc(name)}</h2>${body}</section>`:"";
    const part=k=>isEmpty(p[k])?"":renderValue(p[k]);
    const extra=Object.fromEntries(Object.entries(p).filter(([k])=>!["summary","goal","tasks","approach","conclusion","risks","acceptance","changes_from_previous","action_items"].includes(k)));
    const changes=part("changes_from_previous");
    return `<div class="plan">${row(`<h2>${T("plan_ver",path?ver(path):v.plan_version)}</h2>${gap}
      <select id="versions" aria-label="${T("tab_plan")}">${v.plans.map(f=>option(ver(f)===v.plan_version?"":f,"v"+ver(f)+(ver(f)===v.plan_version?" · "+T("current"):""),path)).join("")}</select>`)}
      ${path?muted(L("历史计划，不显示当前执行状态。","Historical plan. Current execution status is omitted.")):""}
      ${block(L("决议摘要","Decision summary"),part("summary")+(changes?details(T("changes"),changes,"changes"):""))}
      ${block(T("goal"),part("goal"))}
      ${list.length?block(T("tasks"),taskTable(list,path,v)+list.filter(t=>path||!v.tasks.some(live=>live.id===t.id)).map(t=>details(t.id+" · "+t.title,renderData(t),t.id)).join("")):block(T("action_items"),part("action_items"))}
      ${block(L("实施方案","Approach"),part("approach")||part("conclusion"))}
      ${block(L("风险与验收","Risks and acceptance"),part("risks")+part("acceptance")+list.filter(t=>!isEmpty(t.acceptance)).map(t=>`<b>${esc(t.id)}</b>${renderValue(t.acceptance)}`).join(""))}
      ${isEmpty(extra)?"":details(L("依据与其他信息","Rationale and more"),renderData(extra),"more")}</div>`;
  }

  function approvalImpact(v) {
    switch (v.pending_human?.kind) {
      case "scope_violation": return L("批准会接受越界改动并恢复流程，请先核对文件。","Approval accepts out-of-scope changes. Check the files first.");
      case "local_review": case "human_task": return L("批准表示你已核验任务，后续任务可以开始。","Approval confirms your verification and releases dependent tasks.");
      default: return L("批准后将进入执行阶段，模型可能修改项目文件并消耗额度。","Approval allows execution. Models may change files and use your call budget.");
    }
  }
  const resumeImpact = () => L("启动会消耗调用额度，执行任务时可能修改项目文件。","Starting uses the call budget and may change project files during execution.");
  function banner(v) {
    const p=v.pending_human;
    if (["done","cancelled"].includes(v.phase)) return "";
    if (v.running) return `<div class="live">${v.in_flight.map(x=>`<span>${esc(memName(x.member))} · ${esc(x.fixing?T("fixing"):phaseName(x.phase)||x.phase_name)} <time data-since="${esc(x.since)}"></time></span>`).join("")||L("调度器正在推进议题","Scheduler running")}</div>`;
    const actions=["reject","skip","answer","approve"].filter(k=>v.pending_id&&v.actions.includes(k));
    const manage=["revive","cancel"].filter(k=>canManage(v,k));
    const more=details(L("更多 · 复制命令","More · Copy commands"),
      replyCmds(v,[...(p?actions:["start"]),...manage]).map(cmdRow).join(""),"commands");
    const controls=manage.map(k=>button("decide",decisionLabel(k,p),"link "+(k==="cancel"?"bad":""),attr(k))).join("");
    if (!p) return `<section class="notice">${row(`<b>${T("idle_title")}</b>${gap}${controls}${button("start",decisionLabel("start"),"primary")}`)}${more}</section>`;
    const todo=p.kind==="approve_plan"?L("等待批准第 "+v.plan_version+" 版计划","Approve plan v"+v.plan_version):TM("kind",p.kind);
    const tasks=asArr(v.plan?.tasks);
    const text=str(p.text);
    return `<section class="notice"><div class="row warn">${icon("wait")}<h2>${esc(todo)}</h2>${gap}${tasks.length?T("tasks_n",tasks.length):""}</div>
      ${text.length>220?details(text.slice(0,120)+"…",md(text),"pending"):md(text)}${p.options?renderValue(p.options):""}
      ${actions.includes("approve")?`<p>${approvalImpact(v)}</p>`:""}
      ${row(`${v.plan?`<a href="${tabLink(v,"plan")}">${T("see_plan")}</a>`:""}${gap}
        ${controls}${actions.map(k=>button("decide",decisionLabel(k,p),["reject","skip"].includes(k)?"btn":"primary",attr(k))).join("")}`)}${more}</section>`;
  }
  function showDialog(title,body,footer="",panel=false) {
    $("#toast").hidden=true;
    modal.className=panel?"editor":"";
    modal.innerHTML=`<header class="row"><h2>${esc(title)}</h2>${gap}${ib("cancel","close",T("close"))}</header>
      <div class="dialogBody">${body}<p role="alert" class="bad" id="error"></p></div>
      <footer class="row">${footer||button("cancel",T("close"),"btn")}</footer>`;
    modal.setAttribute("aria-label",title);
    if (!modal.open) modal.showModal();
    $(".dialogBody").scrollTop=0;
  }
  function noticeResult(r) {
    toast(r.launch_ok===false?L("已记录，但启动失败。请查看议题后续跑。","Recorded, but launch failed. Check the topic before resuming."):
      r.started?L("已启动","Started"):L("已记录","Recorded"));
  }
  let decision;
  function confirmDecision(action,member="") {
    const v=S.view,p=v.pending_human,manage=["revive","cancel"].includes(action);
    if (v.running || (manage?!canManage(v,action):action!=="start"&&
        (!v.pending_id||!v.actions.includes(action)||!["approve","reject","answer","skip"].includes(action)))) return;
    decision={v,action};
    const label=decisionLabel(action,p);
    let body=`<b>${esc(v.title)}</b>`;
    if (action==="start") body+=`<p>${resumeImpact()}</p>`;
    else if (action==="cancel") body+=`<p class="bad">${L("此议题将结束，不能再续跑。已发生的文件改动不会回滚。","This ends the topic permanently. Existing file changes will remain.")}</p>`;
    else if (action==="revive") {
      const ids=Object.keys(v.absent);
      body+=select("restoreMember",T("members"),member,{"":L("全部缺席成员","All absent members"),...Object.fromEntries(ids.map(id=>[id,memName(id)]))});
      body+=`<p>${L("只清除缺席标记，不增加额度，也不会修复连接。恢复后可单独续跑。","Clears absence only. Limits and connections stay unchanged. Resume separately.")}</p>`;
    } else {
      body+=`<p>${esc([TM("kind",p.kind),p.task,p.kind==="approve_plan"&&T("version",v.plan_version)].filter(Boolean).join(" · "))}</p>`;
      if (action==="approve") body+=`<p class="warn">${approvalImpact(v)}</p>`;
      if (action==="skip") body+=`<p class="warn">${L("任务将标记为跳过，依赖它的任务可能暂停。已做的改动会保留。","Marks the task skipped. Dependent tasks may pause. Existing changes remain.")}</p>`;
      else if (p.kind==="budget") {
        body+=number("addCalls",L("追加调用次数","Additional calls"),10)+`<p id="newBudget"></p>`;
      } else if (p.kind==="members") {
        body+=`<p>${L("将清除全部缺席标记并重新检查人数。","Clear all absences and recheck the quorum.")}</p>`;
      } else {
        if (p.kind==="escalation") {
          const choices={"":L("请选择","Choose a ruling"),A:v.mode==="work"?L("A · 采纳主席方案并进入执行","A · Accept chair plan and execute"):L("A · 采纳主席方案并收尾","A · Accept chair plan and finalize")};
          for (const line of asArr(p.options)) {
            const match=/^([B-Z])\.\s*(.*)/.exec(str(line));
            if (match) choices[match[1]]=match[1]+" · "+match[2];
          }
          choices.custom=L("自定义裁决","Custom ruling");
          body+=select("ruling",L("裁决方式","Ruling"),"",choices)+`<p class="warn">${v.mode==="work"?L("选 A 后无需再批准计划，执行时可能修改文件。","A releases the plan without another approval and may allow file changes."):L("选 A 后进入收尾。","A proceeds to finalization.")}</p>`;
        }
        const hint=action==="reject"?L("修改意见（必填）","Feedback (required)"):action==="answer"?L("回答（必填）","Answer (required)"):L("附言（可选）","Note (optional)");
        body+=`<label id="replyBox">${hint}<textarea id="reply" rows="4"></textarea></label>`;
      }
      body+=check("resume",L("记录后继续运行，会消耗额度","Resume after recording and use the call budget"),true);
    }
    showDialog(label,body+'<div id="decisionCommand"></div>',gap+button("cancel",L("返回","Back"),"btn")+
      button("send",label,action==="cancel"?"btn bad":"primary"));
    refreshCommand();
  }
  function decisionArg() {
    if ($("#restoreMember")) return val("restoreMember");
    if ($("#addCalls")) return val("addCalls");
    if ($("#ruling")&&val("ruling")!=="custom") return val("ruling");
    if (decision.action==="answer"&&decision.v.pending_human?.kind==="members") return "重试";
    return $("#reply")?val("reply"):"";
  }
  function refreshCommand() {
    const {v,action}=decision;
    const arg=decisionArg();
    if ($("#ruling")) $("#replyBox").hidden=val("ruling")!=="custom";
    if ($("#addCalls")) $("#newBudget").textContent=T("budget")+" · "+v.max_calls+" → "+(Number(v.max_calls)+Number(arg));
    const el=$("#decisionCommand"), open=$("details",el)?.open;
    el.innerHTML=details(L("更多 · 复制命令","More · Copy command"),cmdRow(["",decisionCommand(v,action,arg,$("#resume")?.checked)]));
    $("details",el).open=!!open;
  }
  async function sendDecision() {
    const {v,action}=decision, text=decisionArg();
    if (["answer","reject"].includes(action)&&!text) throw Error(L("请先填写内容或选择裁决。","Enter a response or select a ruling."));
    if ($("#addCalls")&&(!/^[1-9]\d*$/.test(text)||!Number.isSafeInteger(Number(text)+v.max_calls)))
      throw Error(L("请输入有效的正整数。","Enter a valid positive whole number."));
    const body=action==="start"?{}:{state_revision:v.state_revision};
    if (action==="revive"&&text) body.member_id=text;
    if ($("#resume")) {
      body.pending_id=v.pending_id;
      body.resume=$("#resume").checked;
      if (action!=="skip") body.text=text;
    }
    const r=await commit("topics/"+enc(v.name)+"/"+action,body);
    modal.close(); closeDetail();
    noticeResult(r);
    await poll();
  }

  // 详情面板与文件读取
  function closeDetail() {
    S.detail++; S.ref=null;
    $("#detail").hidden=true;
    app.classList.remove("inspecting","full");
    $(".chosen")?.classList.remove("chosen");
    if (S.returnTo) (S.returnTo.isConnected?S.returnTo:scroll).focus({preventScroll:true});
    S.returnTo=null;
  }
  async function inspect(ref,index=0) {
    const spec=drawerSpec(ref);
    if (!spec) return;
    if (!S.ref) S.returnTo=document.activeElement;
    S.ref=ref;
    const serial=++S.detail, v=S.view;
    const r=ref.type==="result"&&v.results.find(x=>x.key===ref.key);
    const n=v.results.indexOf(r);
    const tab=spec.tabs[index]||spec.tabs[0];
    const nav=r?ib("prev","back",L("上一条","Previous"),n===0?"disabled":"")+ib("next","next",L("下一条","Next"),n===v.results.length-1?"disabled":""):"";
    $("#detail").hidden=false;
    app.classList.add("inspecting");
    $$(".event").forEach(e=>e.classList.toggle("chosen",e.dataset.key===ref.key&&!!r));
    $("#detailTop").innerHTML=`<div class="row">${avatar(spec.member)}<h2>${esc(spec.title)}</h2>${gap}${nav}${ib("full","expand",L("切换全屏","Toggle full screen"))}${ib("close","close",T("close"))}</div>
      <small>${esc(r?[r.time,fmtDur(r.elapsed),usageText(r.usage)].filter(Boolean).join(" · "):spec.sub)}</small>
      <nav class="tabs">${spec.tabs.map((t,i)=>button("file",t.label,i===index?"active":"",attr(i))).join("")}</nav>`;
    $('#detailTop [data-act="close"]').focus({preventScroll:true});
    const area=$("#detailBody");
    area.scrollTop=0;
    area.innerHTML=empty(T("loading"));
    if (ref.type==="absence") {
      area.innerHTML=`<pre>${esc(tab.error)}</pre>${canManage(v,"revive")?button("revive",L("恢复此成员","Restore member"),"btn",attr(ref.id)):""}`;
      return;
    }
    if (!tab.path) {
      area.innerHTML=(r?.error?`<p class="bad">${esc(r.error)}</p>`:"")+renderData(tab.data)+(r?details(L("技术详情","Technical details"),`<code>${esc(r.key)}</code><pre>${esc(JSON.stringify(r.usage,null,2))}</pre>`):"");
      return;
    }
    try {
      const doc=await file(v,tab.path,tab.tail);
      if (serial!==S.detail) return;
      area.innerHTML=`<small>${esc(doc.path)}</small>${doc.truncated?muted(T(doc.from_end?"tail_only":"truncated")):""}`+
        (tab.kind==="pre"?`<pre>${esc(doc.text)}</pre>`:`<div class="md">${md(doc.text)}</div>`);
    } catch(e) { if (serial===S.detail) area.textContent=e.message; }
  }
  const grip=$("#grip");
  function resizePanel(px) {
    app.style.setProperty("--detail",Math.min(innerWidth-360,Math.max(400,px))+"px");
  }
  grip.onpointerdown=e=>grip.setPointerCapture(e.pointerId);
  grip.onpointermove=e=>{if (grip.hasPointerCapture(e.pointerId)) resizePanel(innerWidth-e.clientX);};
  grip.onkeydown=e=>{if (["ArrowLeft","ArrowRight"].includes(e.key)) resizePanel($("#detail").offsetWidth+(e.key==="ArrowLeft"?32:-32));};

  // 设置和新建议题共用草稿编辑器。只提交用户改过的白名单字段。
  const sections = () => ({
    models:L("模型与强度","Models & effort"),roles:L("成员与分工","Roles & chair"),
    defaults:L("议题默认值","Topic defaults"),connections:L("接口与连接","Connections"),
    risk:L("风险与安全","Risk & security"),backups:L("配置备份","Backups"),appearance:L("外观与语言","Appearance")
  });
  const scope = () => L("全局默认用于新议题。本次覆盖仅用于正在创建的议题。已有议题沿用冻结快照，重新加载时会应用更严格的安全限制。","Defaults apply to new topics. Overrides affect only the topic being created. Existing snapshots retain their settings, subject to stricter safety rules on reload.");
  const modelLabel = () => L("模型","Model");
  const quotaLabel = () => L("调用额度","Call limit");
  const effortLabel = () => L("思考强度","Effort");
  const ifaceLabel = () => L("接口","Interface");
  const stagedLabel = () => L("按阶段设置","By stage");
  const option = (v,s,selected) => `<option value="${esc(v)}" ${String(v)===String(selected)?"selected":""}>${esc(s)}</option>`;
  const input = (id,label,v,attrs="") => `<label>${esc(label)}<input id="${id}" value="${esc(v)}" ${attrs}></label>`;
  const select = (id,label,v,options,attrs="") => `<label>${esc(label)}<select id="${id}" ${attrs}>${Object.entries(options).map(([k,s])=>option(k,s,v)).join("")}</select></label>`;
  const check = (id,label,on,attrs="") => `<label class="check"><input type="checkbox" id="${id}" ${on?"checked":""} ${attrs}>${esc(label)}</label>`;
  const val = id => $("#"+id).value.trim();
  const number = (id,label,n,min=1) => input(id,label,n,`type="number" min="${min}" step="1"`);
  const enabled = m => m?.enabled!==false;
  const effort = level => ({none:L("无","None"),low:L("低","Low"),medium:L("中","Medium"),high:L("高","High"),xhigh:L("极高","Extra high"),max:L("最高","Maximum")})[level]||L("默认","Default");
  const nameOf = id => draft.models[id]?.display||id;
  const pretty = obj => `<pre>${esc(JSON.stringify(obj,null,2))}</pre>`;
  const dict = v => v!==null && typeof v==="object" && !Array.isArray(v);
  const same = (a,b) => JSON.stringify(a)===JSON.stringify(b);
  function difference(base,next) {
    const changes=Object.create(null);
    for (const k of Object.keys(next)) {
      if (same(base[k],next[k])) continue;
      changes[k]=dict(next[k])&&dict(base[k])?difference(base[k],next[k]):next[k];
    }
    return changes;
  }
  function patch() {
    const changes=difference(saved.settings,draft);
    for (const id of Object.keys(saved.settings.models)) {
      if (!Object.hasOwn(draft.models,id)) (changes.models??={})[id]=null;
    }
    return changes;
  }
  let saved, caps, draft, edit, projects, preview, form;
  const creating = () => S.page==="new";
  const activeIds = k => draft[k].filter(id=>enabled(draft.models[id])&&draft.models[id]?.max_calls!==0);
  function riskSummary(data,confirm=false) {
    const blocks=data.risk_blocks||[], warns=data.risk_warnings||[];
    const message = hit => L(hit.message,({google:"Proxy use may violate service terms and lead to suspension. Prefer official agy or direct Google API access.",
      auto:"Unknown downstream provider and billing.",openai:"Proxy use may consume subscription quota."})[hit.category]||"Matched local proxy rule "+hit.rule);
    return [...blocks,...warns].map(hit=>`<div class="notice ${hit.allowed?"warn":"bad"}"><b>${hit.allowed?L("代理风险警告","Proxy warning"):L("本机规则禁止","Blocked locally")} · ${esc(hit.model)}</b>
      <small>${esc([hit.member,hit.route].filter(Boolean).join(" · "))}</small>${esc(message(hit))}</div>`).join("")+
      (confirm&&warns.length?check("acceptRisk",L("我已了解以上风险","I understand these risks"),false):"");
  }
  function modelsTable() {
    const fields=[L("名称","Name"),ifaceLabel(),modelLabel(),effortLabel(),quotaLabel(),L("角色","Roles"),""];
    const rows=Object.entries(draft.models).map(([id,m])=>{
      const who=`<div class="row">${avatar(id,nameOf(id))}<div>${link("edit",nameOf(id),id)}${id!==nameOf(id)?muted(id):""}</div></div>`;
      const roles=["brains","workers"].filter(k=>draft[k].includes(id)).map(k=>tag(roleLabel(k))).join(" ");
      return [who,esc(m.interface),esc(dict(m.model)?stagedLabel():m.model||"—"),
        link("edit",dict(m.effort)?stagedLabel():effort(m.effort),id),esc(m.max_calls??"∞"),
        enabled(m)?roles||muted("—"):muted(L("已停用","Disabled")),
        row(ib("edit","edit",L("编辑","Edit"),attr(id))+(creating()?"":ib("clone","copy",L("复制模型","Duplicate model"),attr(id))))];
    });
    return `<div class="row"><h2>${L("模型清单","Model registry")}</h2>${muted(rows.length)}${gap}
      ${creating()?"":button("add",L("添加模型","Add model"),"btn","","add")}</div>${table(fields,rows)}
      <small>${L("点击名称或强度编辑。兼任两种角色的模型共用一份额度。","Select a name or effort to edit. Dual roles share one call limit.")}</small>`;
  }
  const participants = () => [...new Set([...draft.brains,...draft.workers])].filter(id=>enabled(draft.models[id]));
  function rolesForm() {
    const d=draft, brains=activeIds("brains");
    const options=Object.fromEntries(brains.map(id=>[id,nameOf(id)]));
    const all=participants();
    const choices=["brains","workers","executors"].map(k=>`<div><h3>${roleLabel(k)}</h3>${Object.entries(d.models).map(([id,m],i)=>{
      const eligible=k==="executors"?all.includes(id):enabled(m);
      return check(k+i,nameOf(id),(d[k]??all).includes(id),`data-role="${k}" ${attr(id)} ${eligible?"":"disabled"}`);
    }).join("")}</div>`).join("");
    const order=d.chair_fallback||[];
    const remaining=brains.filter(id=>id!==d.chair&&!order.includes(id));
    return `<div class="grid roleChoices">${choices}</div>
      ${check("allExecutors",L("默认允许全体大脑和力工领执行任务","Allow all brains and workers by default"),d.executors==null)}
      <small>${L("至少两名可用大脑。兼任共用额度。自选执行者时，工作模式至少需要一位可写成员。审查人另按审查名单确定。","At least two available brains. Dual roles share a budget. A custom list needs a writer in work mode. Reviewers are selected separately.")}</small>
      <div class="grid">${select("chair",T("chair"),d.chair,options)}${select("finalizer",L("收尾核验人","Final verifier"),d.finalizer,{"":T("chair"),...options})}</div>
      <h3>${L("主席顺延","Chair succession")}</h3>
      ${order.map((id,i)=>row(`${i+1}. ${esc(nameOf(id))}${gap}${ib("up","up",L("上移","Move up"),attr(i)+(i?"":" disabled"))}
      ${ib("down","down",L("下移","Move down"),attr(i)+(i===order.length-1?" disabled":""))}${ib("remove","close",L("移除","Remove"),attr(i))}`)).join("")}
      ${remaining.map(id=>button("fallback",nameOf(id),"btn",attr(id),"add")).join("")}
      <small>${L("指定顺序用完后，按大脑名单顺延。","Remaining brains follow in roster order.")}</small>`;
  }
  function defaultsForm() {
    const d=draft, discuss=d.mode==="discuss";
    const help=discuss?L("只协商，不执行任务。","Discussion only. No tasks will run."):
      d.policy==="auto"?L("达成共识后可直接修改文件，遇到异常仍会暂停。","Consensus can trigger file changes without approval. Exceptions can still pause execution."):
      d.policy==="strict"?L("批准计划后，每个任务开工前也需确认。","Approve the plan and each task before execution."):
      L("批准计划后，执行者可以修改项目文件。","Executors may edit project files after plan approval.");
    return `<div class="grid">${select("mode",L("运行模式","Mode"),d.mode,I18N[lang].mode)}
      ${select("policy",L("审批策略","Approval"),d.policy,I18N[lang].policy,discuss?"disabled":"")}</div><small>${help}</small>
      <div class="grid">${number("max_calls",T("budget"),d.max_calls)}${number("max_parallel",L("最大并发","Max parallel calls"),d.max_parallel)}
      ${check("critique",T("step_critique"),d.critique)}${number("critique_peers",L("评审人数（留空为全部）","Peers (blank for all)"),d.critique_peers==="all"?"":d.critique_peers)}</div>
      ${creating()?"":input("team_name",L("团队名称","Team name"),d.team_name)}`;
  }
  function settingsContent() {
    switch(S.tab) {
      case "backups": return saved.read_only?muted(L("当前只读，无法浏览本机备份。","Backups are unavailable in read-only mode.")):'<div id="backupList" aria-live="polite">'+T("loading")+'</div>';
      case "roles": return rolesForm();
      case "defaults": return defaultsForm();
      case "connections": return table([modelLabel(),ifaceLabel(),L("密钥环境变量","Key variable"),""],Object.entries(saved.settings.models).map(([id,m])=>[
        esc(m.display||id),esc(m.interface),esc(m.api_key_env||"—"),button("check",L("检查连接","Check connection"),"btn",attr(id))]))+
        muted(L("只检查已保存的连接，不发起模型推理。","Checks saved connections without inference."));
      case "risk": return `<p>${L("公开默认规则对代理渠道发出警告。本机禁止规则优先，网页不能解除。","Public defaults warn about proxy routes. Local blocks take precedence and cannot be removed here.")}</p>
        <div class="grid"><div><h3>${T("warnings")}</h3>${pretty(draft.risk.warn)}</div><div><h3>${L("本机禁止","Local blocks")}</h3>${pretty(draft.risk.block)}</div></div>
        <small>${L("密钥只接受环境变量名。脚本、可执行文件及凭据绑定不开放网页编辑。","Only environment variable names are accepted. Scripts, executables and credential bindings cannot be edited here.")}</small>`;
      case "appearance": return row(button("theme",L("切换深浅主题","Switch theme"),"btn")+button("lang",L("English","简体中文"),"btn"));
      default: return modelsTable();
    }
  }
  function settingsPage() {
    const tabs=Object.entries(sections()).map(([k,label])=>`<a class="${S.tab===k?"active":""}" href="#settings/${k}">${label}</a>`).join("");
    $("#head").innerHTML=`<div class="headline"><span class="mobile">${sidebarButton()}</span><h1>${settingsLabel()}</h1>${gap}
      ${button("discard",L("放弃修改","Discard"),"btn")}${button("previewSave",L("预览并保存","Review & save"),"primary",saved.read_only?"disabled":"")}</div><nav class="tabs">${tabs}</nav>`;
    $("#view").innerHTML=`<div class="workspace"><h1>${sections()[S.tab]}</h1><p class="muted">${scope()}</p>
      ${saved.read_only?`<p class="warn">${L("隔离模式未指定本机配置文件，无法保存。","No local settings file in isolated mode. Saving is disabled.")}</p>`:""}
      <section class="box" id="config">${settingsContent()}</section>
      ${riskSummary(saved)}
      <div class="row"><small>${L("本机默认设置","Local defaults")} · config.local.json</small>${gap}<small id="dirty"></small></div></div>`;
    if ($("#backupList")) loadBackups();
    dirty();
  }
  function dirty() {
    const node=$("#dirty");
    if (node) node.textContent=Object.keys(patch()).length?L("有未保存的修改","Unsaved changes"):L("已与本机设置同步","Up to date");
  }
  function checkRoles() {
    if (activeIds("brains").length<2) throw Error(L("至少需要两名有可用额度的大脑。","At least two brains need available calls."));
  }
  function normalizeRoles() {
    const available=activeIds("brains");
    if (draft.executors!=null) {
      const all=participants();
      draft.executors=draft.executors.filter(id=>all.includes(id));
    }
    if (!available.includes(draft.chair)) draft.chair=[...draft.chair_fallback,...available].find(id=>available.includes(id))||"";
    draft.chair_fallback=draft.chair_fallback.filter(id=>available.includes(id)&&id!==draft.chair);
    if (!available.includes(draft.finalizer)) draft.finalizer="";
  }
  function role(k,id,on) {
    if (on&&!draft[k].includes(id)) draft[k].push(id);
    if (!on) draft[k]=draft[k].filter(x=>x!==id);
  }
  function refreshConfig() {
    const y=scroll.scrollTop;
    const folds=$$("#config details[open]").map(x=>x.dataset.fold);
    $("#config").innerHTML=creating()?newConfig():settingsContent();
    $$("#config details").forEach(x=>x.open=folds.includes(x.dataset.fold));
    scroll.scrollTop=y;
    dirty();
  }

  // 型号和强度分别切换统一值与按阶段值。未更改的阶段保持原有继承关系。
  function stageFields(key) {
    const obj=edit[key], staged=dict(obj);
    const names={default:L("默认","Default"),deliberate:L("协商","Deliberation"),execute:L("执行","Execution"),review:L("审查与收尾","Review & wrap-up"),assist:L("协助","Assistance")};
    const fields=(staged?["default",...caps.kinds.filter(k=>k!=="default")]:["all"]).map(k=>{
      const value=staged?obj[k]:obj;
      const label=staged?names[k]:"";
      const id=key+"-"+k;
      return key==="model"?input(id,label,value,'list="catalog" autocomplete="off"'):
        select(id,label,value??"",Object.fromEntries(caps.efforts.map(x=>[x,effort(x)])));
    });
    return `<div class="row"><h3>${key==="model"?modelLabel():effortLabel()}</h3>${gap}
      ${button("stages",staged?L("改为统一","Use one value"):stagedLabel(),"link",attr(key))}</div>
      <div class="${staged?"grid":""}">${fields.join("")}</div>`;
  }
  function readStage(key) {
    if (!dict(edit[key])) return val(key+"-all");
    const obj={...edit[key]};
    for (const k of caps.kinds) {
      const value=val(key+"-"+k);
      if (value||Object.hasOwn(obj,k)) obj[k]=value;
    }
    return obj;
  }
  const remote = iface => ["magpie","openai-api","anthropic-api"].includes(iface);
  function editModel(id,copy=false) {
    const source=draft.models[id]||{interface:Object.keys(caps.interfaces)[0],enabled:true};
    const original=!!id&&!copy;
    const persisted=original&&Object.hasOwn(saved.settings.models,id);
    edit={id:original?id:"",savedId:persisted?id:"",model:source.model??"",effort:source.effort??""};
    const title=original?L("编辑模型","Edit model")+" · "+nameOf(id):copy?L("复制模型","Duplicate model"):L("添加模型","Add model");
    const fixed=original?"disabled":"";
    const legacy=id.includes(":")&&!copy;
    const locked=creating()||original&&!!source.api_key_env;
    const body=`<div class="grid">${input("display",L("显示名称","Display name"),source.display)}
      ${input("mid",L("模型 ID","Model ID"),edit.id,`required maxlength="32" pattern="[a-zA-Z0-9][a-zA-Z0-9_\\-]{0,31}" ${fixed}`)}</div>
      <div class="row"><h3>${ifaceLabel()}</h3>${gap}
        <button type="button" class="link" disabled>${stagedLabel()}</button></div>
      ${select("interface","",source.interface,Object.fromEntries(Object.keys(caps.interfaces).map(i=>[i,i])),fixed+' aria-label="'+ifaceLabel()+'"')}
      <small>${original?L("每个模型只支持一个固定接口。要更换接口，请在全局设置复制模型。","Each model has one fixed interface. Duplicate it in Settings to change interfaces."):L("每个模型仅支持一个接口，所有阶段共用。","Only one interface per model is supported across stages.")}</small>
      <div id="remote" ${remote(source.interface)?"":"hidden"}>
      ${input("url",L("接口地址","Base URL"),copy?"":source.base_url,locked&&!copy?"disabled":"")}
      ${input("env",L("密钥环境变量名","Key environment variable"),copy?"":source.api_key_env,`pattern="[A-Za-z_][A-Za-z0-9_]*" autocomplete="off" ${creating()?"disabled":""}`)}
      <small>${L("只填变量名，请勿输入密钥。已有密钥不能改绑地址。","Enter a variable name only. Existing keys cannot be redirected.")}</small></div>
      <datalist id="catalog"></datalist><div id="modelFields">${stageFields("model")}</div>
      ${persisted?row(link("refresh",L("刷新已保存的型号","Refresh saved models"),id)+link("check",L("检查已保存的连接","Check saved connection"),id)):""}
      <small id="catalogStatus" aria-live="polite"></small><small id="modelHint"></small>
      <div id="effortFields">${stageFields("effort")}</div>
      <button type="button" class="link" data-act="match" id="matchModel"></button><div id="probe" aria-live="polite"></div>
      ${number("limit",L("单个议题最多调用（留空不限）","Calls per topic (blank for unlimited)"),source.max_calls,0)}
      ${row(check("enabled",L("启用","Enabled"),enabled(source))+["brains","workers"].map(k=>check("edit"+k,roleLabel(k),original&&draft[k].includes(id))).join(""))}
      ${input("note",L("备注","Note"),source.note)}
      ${persisted?`<small>${L("已保存的能力","Saved capabilities")} · ${esc(caps.models[id]?.capabilities.map(k=>L(({text:"文本",read:"读取",write:"写入",commands:"运行命令"})[k]||k,k)).join(" · ")||"—")}</small>`:""}
      ${legacy?muted(L("旧版内部 ID 不能直接编辑，请复制为新模型。","Legacy IDs are read-only. Duplicate to create a new model.")):""}
      ${persisted&&!creating()?muted(L("继承或受保护的模型只能停用，删除资格由保存预览校验。","Inherited and protected models can only be disabled. Preview checks deletion eligibility.")):""}`;
    showDialog(title,body,(original&&!creating()?button("delete",L("删除模型","Delete model"),"link bad",legacy?"disabled":""):"")+
      gap+button("cancel",no(),"btn")+button("apply",L("应用到草稿","Apply to draft"),"primary",legacy?"disabled":""),true);
    showCatalog(edit.savedId,catalogs.has(cacheKey(edit.savedId))?L("缓存","Cached"):"");
  }
  function applyModel() {
    if (!validate(modal)) return;
    const id=val("mid"), iface=val("interface");
    if (!edit.id&&[...Object.keys(draft.models),...Object.keys(saved.settings.models)].some(k=>k.toLowerCase()===id.toLowerCase()))
      throw Error(L("模型 ID 已存在。","Model ID already exists."));
    const m={...(Object.hasOwn(draft.models,id)?draft.models[id]:{}),interface:iface,enabled:$("#enabled").checked};
    const set=(k,v)=>{if (v!==""||Object.hasOwn(m,k)) m[k]=v;};
    set("display",val("display")); set("note",val("note"));
    set("model",readStage("model")); set("effort",readStage("effort"));
    if (val("limit")||m.max_calls!=null) m.max_calls=val("limit")?Number(val("limit")):null;
    if (remote(iface)&&!creating()) {
      if (val("url")&&val("url")!==m.base_url) {
        const url=URL.parse(val("url"));
        if (!url||url.username||url.password||url.search||url.hash) throw Error(L("请填写不含凭据、查询参数或片段的地址。","Enter an endpoint without credentials, query or fragment."));
        m.base_url=val("url");
      }
      if (val("env")) m.api_key_env=val("env");
      else if (m.api_key_env) throw Error(L("不能清空已绑定的密钥变量。","A bound key variable cannot be cleared."));
    }
    draft.models[id]=m;
    for (const k of ["brains","workers"]) role(k,id,$("#edit"+k).checked);
    normalizeRoles();
    modal.close(); refreshConfig();
  }
  function validate(node) {
    for (const el of $$("input,select,textarea",node)) if (!el.reportValidity()) return false;
    return true;
  }
  // 每次工作台会话独立缓存。启动预览始终由服务端重新查询，不信任浏览器目录。
  const catalogs=new Map();
  const cacheKey=id=>saved.base_revision+"/"+id;
  function showCatalog(id,status="") {
    const iface=val("interface"), cache=catalogs.get(cacheKey(id));
    const values=value=>dict(value)?Object.values(value):[value];
    const configured=Object.values(draft.models).filter(m=>m.interface===iface).flatMap(m=>values(m.model));
    const options=[...new Set([...values(readStage("model")),...configured,...(cache?.models||[])].filter(Boolean))];
    $("#catalog").innerHTML=options.map(m=>option(m,m)).join("");
    const stamp=cache?new Date(cache.time).toLocaleTimeString(lang):"";
    const stale=cache&&Date.now()-cache.time>300000;
    const source=cache?.source==="live"?L("在线目录","Live directory"):L("已配置型号","Configured models");
    $("#catalogStatus").textContent=[status,stale?L("缓存已超过 5 分钟，建议刷新","Cache over 5 minutes old. Refresh recommended."):"",cache?source+" · "+stamp:L("可手动填写，未联网验证。","Manual entry available. Not checked online.")].filter(Boolean).join(" · ");
    const agy=iface==="agy", proxy=iface==="magpie";
    $("#modelHint").textContent=agy?L("保留已有完整标签，或填基名并选择强度。下方预览显示实际参数，不验证远端可用性。","Keep the full label or set a base model and effort. Preview shows local arguments, not remote availability."):
      proxy?L("输入 pick:deepseek,kimi 按关键词顺序选模。实际调用时会重新查询。","Use pick:deepseek,kimi to try keywords in order. Calls recheck the directory."):"";
    const preview=$("#matchModel");
    preview.hidden=!agy&&!proxy;
    preview.disabled=proxy&&!id;
    preview.textContent=proxy?(id?L("预览关键词匹配","Preview keyword match"):L("保存连接后可预览匹配","Save connection to preview")):L("预览实际标签与强度","Preview label & effort");
  }
  function matchSummary(data) {
    if (!data.matches?.length) return "";
    return `<h3>${L("当前型号匹配","Current model matches")}</h3>`+
      data.matches.map(x=>`<p>${esc(x.member)} · <code>${esc(x.rule)}</code> → <b>${esc(x.model||L("无可用匹配","No available match"))}</b></p>`).join("");
  }
  async function modelPreview() {
    const place=$("#probe"), id=edit.savedId;
    const data={id,model:readStage("model"),effort:readStage("effort")};
    const iface=val("interface");
    const res=await post("models/preview",data);
    if (!place.isConnected||!modal.open||iface!==val("interface")||!same(data.model,readStage("model"))||!same(data.effort,readStage("effort"))) return;
    if (res.stages) {
      const names={deliberate:L("协商","Deliberation"),execute:L("执行","Execution"),review:L("审查","Review"),assist:L("协助","Assistance")};
      place.innerHTML=table([L("阶段","Stage"),L("实际参数","Arguments")],res.stages.map(s=>[names[s.stage],
        `<code>${esc([s.model&&"--model "+s.model,s.effort&&"--effort "+s.effort].filter(Boolean).join(" ")||effort(""))}</code>`]));
    } else {
      catalogs.set(cacheKey(id),{...res,time:Date.now(),source:"live"});
      showCatalog(id);
      place.innerHTML=matchSummary(res)+riskSummary(res);
    }
  }
  async function probe(id,action) {
    const place=modal.open?$("#probe"):null;
    const key=cacheKey(id);
    let res;
    try {res=await post("connections/"+enc(id)+"/"+action,{});}
    catch(e) {
      if (place?.isConnected&&action==="refresh") {
        showCatalog(id,catalogs.has(key)?L("刷新失败，保留上次缓存","Offline. Using last cached result"):L("目录不可用，保留原值","Directory unavailable. Kept current value"));
      }
      throw e;
    }
    if (place&&(!place.isConnected||!modal.open)) return;
    if (action==="refresh") {
      catalogs.set(key,{...res,time:Date.now()});
      showCatalog(id);
      place.innerHTML=muted(res.models.length?count(res.models.length,"个候选型号","candidate model"):L("未返回型号，可手填","No models returned. Enter manually."));
    } else {
      const local=["anthropic-api","openai-api"].includes(saved.settings.models[id]?.interface);
      const status=local?L("本机配置检查通过。刷新目录可检查远端是否支持列出型号。","Local configuration passed. Refresh models to check the provider directory."):L("连接检查通过","Connection check passed");
      const html=esc(res.ok?status:L("检查未通过","Check failed"))+riskSummary(res);
      if (place) place.innerHTML=html;
      else showDialog(id,html);
    }
  }
  async function loadBackups() {
    const list=$("#backupList");
    try {
      const data=await post("settings/backups",{});
      if (!list.isConnected) return;
      list.innerHTML=`<p>${L("预览只比较备份明确记录的普通设置和已有模型参数。保留当前密钥、地址、权限、脚本和安全规则。","Preview compares recorded preferences and existing model parameters only. Current keys, endpoints, permissions, scripts and safety rules stay in place.")}</p>`+
        (data.backups.length?table([L("备份时间","Backup time"),L("大小","Size"),""],data.backups.map(b=>[
          esc(new Date(b.modified*1000).toLocaleString(lang)),Math.ceil(b.size/1024)+" KiB",
          button("restore",L("预览恢复","Preview restore"),"btn",attr(b.backup_id))])):empty(L("暂无配置备份","No settings backups yet")));
    } catch(e) {list.textContent=e.message;}
  }
  async function reviewBackup(id) {
    if (Object.keys(patch()).length) throw Error(L("请先保存或放弃草稿。","Save or discard your draft first."));
    const seq=S.route;
    const data=await post("settings/restore-preview",{base_revision:saved.base_revision,backup_id:id});
    if (S.route!==seq) return;
    preview=data;
    showDialog(L("恢复预览","Restore preview"),
      `<p>${L("仅恢复下表中的设置。确认时会备份当前文件。","Only the changes below will be applied. The current file will be backed up first.")}</p>`+
      (data.changes.length?diffTable(data.changes):empty(L("没有可恢复的差异","No restorable changes")))+riskSummary(data,true),
      button("cancel",no(),"btn")+gap+button("save",L("确认恢复","Confirm restore"),"primary",data.risk_blocks.length||!data.changes.length?"disabled":""));
  }
  function diffTable(rows,snapshot=false) {
    return table([L("字段","Field"),snapshot?L("快照","Snapshot"):L("原值","Before"),snapshot?L("当前默认","Latest"):L("新值","After"),...(snapshot?[L("实际生效","Effective")]:[])],
      rows.map(x=>[esc(x.path),...[...(snapshot?[x.snapshot,x.latest,x.effective]:[x.before,x.after])].map(y=>`<code>${esc(str(y) || "—")}</code>`)]));
  }
  async function snapshot() {
    const v=S.view;
    const data=await api("/api/v1/topics/"+enc(v.name)+"/settings");
    if (S.view!==v) return;
    showDialog(L("议题设置 · 只读","Topic settings · Read only"),`<p>${scope()}</p>
      <small>${L("无快照的旧议题以兼容配置为准。","Legacy topics without snapshots use compatibility settings.")}</small>
      ${data.config_changes.length?diffTable(data.config_changes,true):muted(L("与当前默认值一致","Matches current defaults"))}
      ${details(L("快照","Snapshot"),pretty(data.snapshot))}${details(L("生效设置","Effective settings"),pretty(data.settings))}`);
  }
  async function reviewSave() {
    if (!validate($("#view"))) return;
    checkRoles();
    const changes=patch();
    if (!Object.keys(changes).length) return toast(L("没有需要保存的修改","No changes to save"));
    const seq=S.route;
    let data;
    try {
      data=await post("settings/preview",{base_revision:saved.base_revision,changes});
    } catch (e) {
      if (e.http===400 && Object.values(changes.models||{}).includes(null))
        throw Error(L("无法预览删除。继承或受保护的模型只能停用，请检查角色和主席。","Deletion unavailable. Inherited or protected models can only be disabled. Check roles and chair."));
      throw e;
    }
    if (seq!==S.route) return;
    if (!same(changes,patch())) throw Error(L("草稿已变化，请重新预览。","Draft changed. Preview again."));
    preview=data;
    showDialog(L("确认设置差异","Review changes"),`<p>${scope()}</p>${diffTable(data.changes)}${riskSummary(data,true)}`,
      button("cancel",back(),"btn")+gap+button("save",L("确认保存","Save changes"),"primary",data.risk_blocks.length||!data.changes.length?"disabled":""));
  }
  function acknowledge() {
    if (["acceptRisk","acceptDir"].some(id=>$("#"+id)&&!$("#"+id).checked)) throw Error(L("请勾选确认项。","Check the confirmation boxes first."));
  }
  async function saveSettings() {
    acknowledge();
    await commit("settings/save",{base_revision:preview.base_revision,preview_id:preview.preview_id});
    modal.close(); toast(L("设置已保存","Settings saved"));
    await route(true);
  }
  function newConfig() {
    return defaultsForm()+details(sections().roles,rolesForm(),"roles")+details(sections().models,modelsTable(),"models");
  }
  function newPage() {
    $("#head").innerHTML=`<div class="headline"><span class="mobile">${sidebarButton()}</span><h1>${newLabel()}</h1>${gap}${muted(L("填写议题  /  预览  /  确认","Compose  /  Preview  /  Confirm"))}</div>`;
    $("#view").innerHTML=`<div class="compose">
      <section class="box">${input("title",L("议题标题","Topic title"),form.title,'required maxlength="200"')}
        ${input("project_dir",T("project"),form.project_dir,'required list="projects" autocomplete="off"')}
        <datalist id="projects">${projects.map(p=>option(p,p)).join("")}</datalist>
        ${projects.length?select("recent",L("最近使用的目录","Recent directories"),form.project_dir,{"":L("选择最近目录","Choose a recent directory"),...Object.fromEntries(projects.map(p=>[p,p]))}):""}
        ${row(muted(L("选择最近目录，或输入现有目录的绝对路径。","Select a recent directory or enter an absolute path."))+gap+link("validate",L("验证目录","Validate path")))}
        <label>${L("议题书","Brief")}<textarea id="brief_text" rows="7" required maxlength="120000" placeholder="${L("写下目标、约束和验收条件","Describe goals, constraints and acceptance criteria")}">${esc(form.brief_text)}</textarea></label>
        <label class="upload">${L("导入 Markdown 或文本","Import Markdown or text")}<input id="import" type="file" accept=".md,.txt"></label>
      </section>
      <section class="box"><h2>${L("本次覆盖","Topic overrides")}</h2><small>${L("仅此议题生效，不修改全局默认。","Applies to this topic only. Defaults are unchanged.")}</small>
        <div id="config">${newConfig()}</div></section>
      <div class="row actions">${check("launch",L("创建后立即启动","Start after creation"),form.start)}${gap}${button("preview",L("预览议题","Preview topic"),"primary","","next")}</div></div>`;
  }
  async function reviewTopic() {
    if (!validate($("#view"))) return;
    checkRoles();
    if (!form.title.trim()||!form.brief_text.trim()) throw Error(L("标题和议题书不能为空。","Enter a title and brief."));
    const seq=S.route, request={...form,overrides:patch(),settings_revision:saved.base_revision};
    const p=await post("topics/preview",request);
    if (seq!==S.route) return;
    if (!same(request,{...form,overrides:patch(),settings_revision:saved.base_revision})) throw Error(L("草稿已变化，请重新预览。","Draft changed. Preview again."));
    preview=p;
    const summary=[[T("project"),p.project_dir],[L("运行模式","Mode"),TM("mode",p.mode)+" · "+(p.mode==="work"?TM("policy",p.policy):"—")],
      [T("budget"),p.max_calls],[T("step_critique"),p.critique?L("开启","On"):L("关闭","Off")],
      ...["brains","workers","executors"].map(k=>[roleLabel(k),p[k].map(nameOf).join(", ")||"—"]),
      [T("chair"),nameOf(p.chair)],[L("收尾核验人","Final verifier"),nameOf(p.finalizer)]];
    showDialog(L("预览议题","Preview topic"),`<h2>${esc(p.title)}</h2>
      <dl>${summary.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
      ${details(L("本次覆盖","Topic overrides"),pretty(request.overrides))}${details(L("议题书","Brief"),md(request.brief_text))}
      <h3>${L("等价命令 · PowerShell","Equivalent PowerShell command")}</h3>
      ${cmdRow(["",p.cli_command])}<small>${L("命令中使用的 议题.md 需包含同样的议题书。","Save the same brief in 议题.md before using this command.")}</small>
      ${matchSummary(p)}${p.start&&p.matches?.some(m=>!m.model)?`<p class="bad">${L("选模不可用，请返回修改或仅创建。","No match. Edit the selection or create without starting.")}</p>`:""}
      ${riskSummary(p,true)}${p.requires_new_dir_confirmation?check("acceptDir",L("确认使用新目录","Confirm new directory")+" · "+p.project_dir,false):""}
      <p class="warn">${p.start?(p.mode==="discuss"?L("启动会消耗调用额度，不执行任务。","Starting uses calls. No tasks will run."):resumeImpact()):L("仅创建，不调用模型。","Create only. No models will be called.")}</p>`,
      button("cancel",back(),"btn")+gap+button("create",p.start?L("确认创建并启动","Create and start"):L("仅创建","Create only"),"primary",p.risk_blocks.length||p.start&&p.matches?.some(m=>!m.model)?"disabled":""));
  }
  async function createTopic() {
    acknowledge();
    const r=await commit("topics",{preview_id:preview.preview_id,confirm_new_dir:!!$("#acceptDir")?.checked,start:preview.start});
    modal.close(); noticeResult(r); form=null;
    location.hash="topic="+enc(r.name);
  }

  // 路由和轮询。跨页、跨版本的迟到响应不能替换当前内容。
  function dismiss() {
    app.classList.remove("show-left","show-right");
    for (const el of [$("#sidebar"),$("main"),$("#rail"),$("#detail")]) el.inert=false;
    if (!$("#veil").hidden) S.sideOpener?.focus({preventScroll:true});
    $("#veil").hidden=true;
  }
  function showSide(side) {
    const open=app.classList.contains("show-"+side);
    dismiss();
    if (!open) {
      S.sideOpener=document.activeElement;
      const pane=$(side==="left"?"#sidebar":"#rail");
      for (const el of [$("#sidebar"),$("main"),$("#rail"),$("#detail")]) el.inert=el!==pane;
      app.classList.add("show-"+side);
      $("#veil").hidden=false;
      $("button",pane)?.focus();
    }
  }
  function tick() {
    $$("[data-since]").forEach(el=>el.textContent=fmtClock((Date.now()-parseTime(el.dataset.since))/1000));
  }
  function latest() {
    const el=$("#latest");
    el.hidden=!S.view||(!S.view.running&&!S.unread&&scroll.scrollTop<120)||S.tab!=="talk"||scroll.scrollHeight-scroll.scrollTop-scroll.clientHeight<120;
    el.textContent=S.unread?L("↓ 新发言 "+S.unread,"↓ "+count(S.unread,"","new message")):L("↓ 回到最新","↓ Latest");
    if (el.hidden) S.unread=0;
  }
  scroll.onscroll=latest;
  async function renderTopic(v,keep=false) {
    const seq=++S.render;
    const active=document.activeElement;
    const focused=keep&&(scroll.contains(active)||$("#head").contains(active)||$("#rail").contains(active));
    const y=scroll.scrollTop, follow=keep&&S.tab==="talk"&&scroll.scrollHeight-y-scroll.clientHeight<80;
    const expanded=new Set($$(".proposal:not([hidden])").map(x=>x.closest("article").dataset.key));
    const folds=$$("#scroll details[open]").map(x=>x.dataset.fold);
    heading(v); overview(v); $("#banner").innerHTML=banner(v); tick();
    const html=S.tab==="talk"?discussion(v):S.tab==="plan"?await plan(v):await renderDoc(v,S.tab);
    if (seq!==S.render) return;
    $("#view").innerHTML=html;
    if (keep) {
      $$("#scroll details[data-fold]").forEach(x=>x.open=folds.includes(x.dataset.fold));
      $$(".event").forEach(x=>{
        if (expanded.has(x.dataset.key)&&$(".proposal",x)) unfold(x);
        if (S.ref?.key===x.dataset.key) x.classList.add("chosen");
      });
    }
    if (focused&&!active.isConnected&&document.activeElement===document.body) {
      const next=$$("main button,main summary,main input,main select,main a,#rail button").find(x=>
        active.id?x.id===active.id:active.tagName===x.tagName&&x.outerHTML===active.outerHTML);
      (next||scroll).focus({preventScroll:true});
    }
    scroll.scrollTop=follow?scroll.scrollHeight:keep?y:0;
    latest();
  }
  function unfold(event) {
    const body=$(".proposal",event);
    body.hidden=!body.hidden;
    $('[data-act="unfold"]',event).innerHTML=icon(body.hidden?"down":"up")+(body.hidden?L("展开方案","Show proposal"):L("收起方案","Hide proposal"));
  }
  async function loadTopic(name,keep) {
    const seq=++S.fetchNo;
    const old=keep?S.view:null;
    const v=await api(`/api/topic?name=${enc(name)}&stamp=${enc(old?.stamp||"")}`);
    if (seq!==S.fetchNo||S.page!=="topic"||name!==S.current||v.unchanged) return;
    if (!old) S.flow=v.running&&!narrow();
    else S.unread+=Math.max(0,v.results.length-old.results.length);
    S.view=v;
    await renderTopic(v,!!old);
  }
  async function poll() {
    if (S.polling) return;
    S.polling=true;
    try {
      const {topics:list}=await api("/api/topics");
      if (!same(list,S.topics)) { S.topics=list; topics(); }
      if (S.page==="topic") {
        if (!S.current&&list.length) await route();
        else if (S.current) await loadTopic(S.current,true);
      }
      connection(true);
    } catch { connection(false); }
    finally {S.polling=false;}
  }
  S.fetchNo=0;
  async function route(force=false) {
    const seq=++S.route, hash=location.hash.slice(1);
    const args=new URLSearchParams(hash);
    const previous=S.page;
    const next=hash.startsWith("settings/")||hash==="settings"?"settings":hash==="new"?"new":"topic";
    const tab=hash.split("/")[1];
    const name=args.get("topic")||S.topics[0]?.name||"";
    dismiss(); closeDetail(); modal.close(); S.render++; S.fetchNo++;
    const sameTopic=next==="topic"&&name===S.current&&S.view;
    S.page=next;
    S.tab=next==="settings"?(Object.hasOwn(sections(),tab)?tab:"models"):tabs.includes(args.get("tab"))?args.get("tab"):"talk";
    S.current=name;
    S.planPath=""; S.unread=0;
    app.classList.toggle("workspaceMode",next!=="topic");
    $("#foot a").classList.toggle("selected",next==="settings");
    $("#banner").innerHTML=""; $("#head").innerHTML=""; $("#latest").hidden=true;
    $("#view").innerHTML=empty(T("loading")); scroll.scrollTop=0;
    topics(); document.title=T("app_name");
    if (next!=="topic") {
      S.view=null;
      if (previous!==next||!saved||saved.page!==next||force) {
        const data=await Promise.all([api("/api/v1/settings"),api("/api/v1/capabilities"),creating()?api("/api/v1/projects"):null]);
        if (seq!==S.route) return;
        [saved,caps]=data; saved.page=next; draft=structuredClone(saved.settings);
        draft.chair_fallback??=[]; projects=data[2]?.projects||[];
        if (creating()) form={title:"",project_dir:"",brief_text:"",start:false};
      }
      if (creating()) newPage(); else settingsPage();
      return;
    }
    if (!sameTopic) { filters={}; foldedStages.clear(); S.view=null; $("#rail").innerHTML=""; }
    if (!name) {
      $("#head").innerHTML=row(sidebarButton()+newLabel());
      $("#view").innerHTML=empty(L("还没有议题","No topics yet"))+row(`<a class="primary" href="#new">${newLabel()}</a>`);
      return;
    }
    if (sameTopic) await renderTopic(S.view);
    else await loadTopic(name,false);
    if (seq===S.route&&args.get("open")) await inspect({type:"result",key:args.get("open")});
  }
  function report(e) {
    const msg=e.name==="TypeError"||e.name==="TimeoutError"?L("请求未完成，请刷新确认操作结果。","Request incomplete. Reload to verify the result."):e.message;
    if (modal.open) { $("#error").textContent=msg; $("#error").scrollIntoView({block:"nearest"}); }
    else toast(msg);
  }
  function routeError(e) {
    $("#view").innerHTML=empty(e.message); report(e);
  }
  let writing=false, retry;
  async function commit(path,body) {
    if (writing) throw Error(L("正在提交","Submitting"));
    writing=true;
    if (retry?.path!==path||!same(retry.body,body)) retry={path,body,key:crypto.randomUUID()};
    try {
      const data=await post(path,body,retry.key);
      retry=null;
      if (!data.ok) throw Error(L("启动未成功，请刷新确认。","Launch failed. Refresh to check."));
      return data;
    } finally {writing=false;}
  }
  function changeConfig(el) {
    const k=el.id;
    if (k==="allExecutors") {
      draft.executors=el.checked?null:participants();
      refreshConfig();
    } else if (el.dataset.role) {
      if (el.dataset.role==="executors") draft.executors??=participants();
      role(el.dataset.role,el.dataset.value,el.checked);
      normalizeRoles(); refreshConfig();
    } else if (["mode","policy","chair","finalizer","team_name","critique","max_calls","max_parallel","critique_peers"].includes(k)) {
      draft[k]=el.type==="checkbox"?el.checked:el.type==="number"?(el.value===""?null:Number(el.value)):el.value;
      if (["mode","policy","chair"].includes(k)) {normalizeRoles(); refreshConfig();}
    }
    dirty();
  }
  document.addEventListener("input",e=>{
    const el=e.target;
    if (modal.open&&$("#decisionCommand")&&modal.contains(el)) refreshCommand();
    if (el.dataset.filter) {
      const value=el.type==="checkbox"?el.checked:el.value;
      if (value) filters[el.dataset.filter]=value; else delete filters[el.dataset.filter];
      return filterTimeline(el.id);
    }
    if (modal.open&&el.closest("#modelFields,#effortFields,#remote,#interface")) {
      $("#probe").replaceChildren(); $("#error").textContent="";
    }
    if (el.id==="q") { S.filter=el.value; topics(); }
    if (el.id==="recent"&&el.value) $("#project_dir").value=form.project_dir=el.value;
    if (el.id==="project_dir"&&$("#recent")) $("#recent").value=projects.includes(el.value)?el.value:"";
    if (el.closest("#config")) changeConfig(el);
    if (creating()&&["title","brief_text","project_dir","launch"].includes(el.id)) {
      if (el.id==="launch") form.start=el.checked;
      else form[el.id]=el.value;
    }
  });
  document.addEventListener("change",async e=>{
    const el=e.target;
    try {
      if (el.id==="interface") {
        $("#remote").hidden=!remote(el.value);
        showCatalog(edit.savedId);
      }
      if (el.id==="chapters"&&el.value) {
        const h=$$(".doc .md :is(h1,h2,h3,h4,h5,h6)")[Number(el.value.slice(1))];
        h.tabIndex=-1; h.focus({preventScroll:true}); h.scrollIntoView();
      }
      if (el.id==="versions") {S.planPath=el.value; await renderTopic(S.view);}
      if (el.id==="import"&&el.files[0]) {
        if (el.files[0].size>256*1024) throw Error(L("文件超过 256 KiB","File exceeds 256 KiB"));
        const text=await el.files[0].text();
        if (el.isConnected) $("#brief_text").value=form.brief_text=text;
      }
    } catch(err) {report(err);}
  });
  async function action(el) {
    const act=el.dataset.act, value=el.dataset.value, v=S.view;
    switch (act) {
      case "sidebar": return narrow()?showSide("left"):app.classList.toggle("collapsed");
      case "overview":
        if (innerWidth<1280) {closeDetail();return showSide("right");}
        if (S.ref) {closeDetail();app.classList.remove("noRail");return;}
        return app.classList.toggle("noRail");
      case "dismiss": return dismiss();
      case "theme": localStorage.setItem("gs.theme",theme()==="dark"?"light":"dark"); setTheme(); chrome(); $("#foot [data-act=theme]").focus(); return;
      case "lang": lang=L("en","zh"); localStorage.setItem("gs.lang",lang); chrome();
        if (creating()) return newPage();
        return route();
      case "flow": S.flow=!S.flow; heading(v); return $('[data-act="flow"]').focus();
      case "phase": {
        const key=value==="approve"?"plan":"talk";
        history.replaceState(null,"",tabLink(v,key)); S.tab=key;
        filters={};
        await renderTopic(v,true);
        const target=$$(".event").find(e=>e.dataset.phase===value);
        if (target) {
          const stage=target.closest(".stage");
          stage.open=true;
          const anchor=value==="vote"?target:$("summary",stage);
          anchor.tabIndex=0; anchor.focus({preventScroll:true}); anchor.scrollIntoView();
        } else scroll.scrollTop=0;
        return;
      }
      case "latest": {
        const last=$$(".stage").at(-1);
        if (last) last.open=true;
        scroll.scrollTop=scroll.scrollHeight; return;
      }
      case "unfold": return unfold(el.closest("article"));
      case "field":
        await inspect({type:"result",key:value});
        $$("#detailBody .kv-item").find(x=>x.dataset.field===el.dataset.field)?.scrollIntoView({block:"start"});
        return;
      case "absence": dismiss(); return inspect({type:"absence",id:value});
      case "resetFilters": filters={}; return filterTimeline("filter-model");
      case "docTop": scroll.scrollTop=0; $("#chapters").selectedIndex=0; return;
      case "result": return inspect({type:"result",key:value});
      case "task": dismiss(); return inspect({type:"task",tid:value});
      case "file": return inspect(S.ref,Number(value));
      case "prev": case "next": {
        const i=v.results.findIndex(r=>r.key===S.ref.key);
        const r=v.results[i+(act==="prev"?-1:1)];
        if (r) return inspect({type:"result",key:r.key});
        return;
      }
      case "close": return closeDetail();
      case "full": return app.classList.toggle("full");
      case "copy": await navigator.clipboard.writeText(el.dataset.copy); el.textContent=L("已复制","Copied"); return;
      case "snapshot": return snapshot();
      case "revive": return confirmDecision("revive",value);
      case "decide": return confirmDecision(value);
      case "start": return confirmDecision("start");
      case "send": return sendDecision();
      case "cancel": return modal.close();
      case "discard": return route(true);
      case "add": return editModel("");
      case "clone": case "edit": return editModel(value,act==="clone");
      case "apply": return applyModel();
      case "delete":
        delete draft.models[edit.id];
        for (const k of ["brains","workers","executors","reviewers"]) if (Array.isArray(draft[k])) role(k,edit.id,false);
        normalizeRoles(); modal.close(); return refreshConfig();
      case "match": return modelPreview();
      case "restore": return reviewBackup(value);
      case "check": case "refresh": return probe(value,act);
      case "stages": {
        const old=readStage(value);
        edit[value]=dict(old)?old.default??old.deliberate??"":Object.fromEntries(caps.kinds.map(k=>[k,old]));
        $("#"+value+"Fields").innerHTML=stageFields(value);
        $("#"+value+"Fields button").focus();
        $("#probe").replaceChildren();
        return;
      }
      case "fallback": draft.chair_fallback.push(value); return refreshConfig();
      case "up": case "down": case "remove": {
        const i=Number(value), list=draft.chair_fallback;
        const [id]=list.splice(i,1);
        if (act!=="remove") list.splice(i+(act==="up"?-1:1),0,id);
        return refreshConfig();
      }
      case "previewSave": return reviewSave();
      case "save": return saveSettings();
      case "validate": {
        const p=await post("projects/validate",{project_dir:form.project_dir});
        return toast(L("目录有效","Valid directory")+" · "+p.path);
      }
      case "preview": return reviewTopic();
      case "create": return createTopic();
    }
  }
  document.addEventListener("click",async e=>{
    if (e.target.closest("a")) dismiss();
    const el=e.target.closest("[data-act]");
    if (!el||el.disabled||writing) return;
    const lock=["restore","match","preview","previewSave","create","save","send","check","refresh","validate"].includes(el.dataset.act);
    if (lock) {
      el.disabled=true;
      if (modal.open) $("#error").textContent="";
    }
    try {await action(el);} catch(err) {report(err);}
    finally {if (lock) el.disabled=false;}
  });
  modal.oncancel=e=>{if (writing) e.preventDefault();};
  document.addEventListener("keydown",e=>{
    if (e.key==="Tab"&&!modal.open&&!$("#veil").hidden) {
      const pane=$(app.classList.contains("show-left")?"#sidebar":"#rail");
      const controls=$("button:enabled,a[href],summary,input",pane).filter(x=>x.getClientRects().length);
      if (document.activeElement===(e.shiftKey?controls[0]:controls.at(-1))) {
        e.preventDefault(); (e.shiftKey?controls.at(-1):controls[0])?.focus();
      }
    }
    if (e.key==="Escape"&&!modal.open) { if (!$("#veil").hidden) dismiss(); else closeDetail(); }
  });
  addEventListener("resize",dismiss);
  addEventListener("hashchange",()=>route().catch(routeError));
  chrome();
  (async()=>{
    try {S.topics=(await api("/api/topics")).topics; await route();}
    catch(e) {connection(false);routeError(e);}
    setInterval(poll,2500);
    setInterval(tick,1000);
  })();
})();
