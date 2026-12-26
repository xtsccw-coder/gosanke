"use strict";
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const enc = encodeURIComponent;

  // ---------- 文案 ----------
  const I18N = {
    zh: {
      app_name: "AI 讨论助手 · gosanke", search: "搜索议题",

      conn_ok: "实时同步中", conn_lost: "连接中断，正在重连…",
      tab_talk: "讨论", tab_plan: "计划", tab_ledger: "账本", tab_log: "日志", tab_brief: "问题原文", tab_result: "结论", tab_overview: "概况",
      st_running: "讨论中", st_waiting: "等待决定", st_done: "已结束", st_idle: "未运行", st_cancelled: "已取消",

      step_propose: "独立提案", step_critique: "交叉评审", step_synthesize: "主持人汇总", step_vote: "成员表决",
      step_approve: "等待批准", step_execute: "执行与审查", step_finalize: "收尾总结", step_done: "完结",
      skipped: "已跳过", auto: "自动",
      sec_propose: "独立提案", sec_propose_sub: "先独立作答，再看其他成员的提案",
      sec_critique: "交叉评审", sec_critique_sub: "阅读彼此方案、互相挑错并修正自己",
      sec_synth: "主持人汇总", sec_synth_sub: "主持人整合计划，其余成员表决",
      sec_task: "执行任务", sec_finalize: "收尾总结", sec_finalize_sub: "主持人核验结果并撰写结论",
      sec_live: "正在进行", sec_live_sub: "等待模型返回，完成后显示在上方", sec_other: "其他",
      version: (n) => `第 ${n} 版`, attempt: (n) => `第 ${n} 次`,
      ph_propose: "提案", ph_critique: "评审", ph_synthesize: "综合", ph_vote: "表决",
      ph_execute: "执行", ph_review: "审查", ph_finalize: "收尾",

      fixing: "输出格式异常，正在补交",
      chair: "主持人", reused: "复用", failed: "调用失败",
      act_data: "结构化", act_text: "原文", act_prompt: "提示词", act_raw: "原始输出", act_diff: "改动 diff", act_exec: "执行汇报", act_review: "审查意见",
      v_agree: "同意", v_amend: "修改后同意", v_dissent: "反对",
      asks: "向你提问", labor_req: (n) => `请求助手 ${n} 项`, concerns: "顾虑", agrees: "认同", missing: "遗漏",
      amendments: "修改意见", dissent: "异议", changed: "改动文件", issues: "问题", no_issues: "未发现问题",

      tasks_n: (n) => `${n} 个任务`,
      human: "你", replied: "已回复",
      action: { approve: "批准", skip: "跳过", reject: "打回", answer: "回答" },
      kind: { local_review: "本地核验", approve_plan: "批准计划", questions: "回答主持人提问", escalation: "裁决分歧", members: "可用成员不足", budget: "已达调用预算上限", approve_task: "批准任务开始执行", task_blocked: "任务受阻", human_task: "需你完成的任务", scope_violation: "越界改动已暂停" },
      r_approve: "批准", r_reject: "打回修订", r_answer: "回答", r_chair: "采纳主持人方案", r_counter: "采纳反提案（按选项字母）", r_ruling: "自定义裁决",
      r_retry: "处理后重试", r_budget: "追加调用次数", r_cancel: "取消议题", r_start: "开始执行", r_skip: "跳过任务", r_guide: "补充说明后重试", r_done: "完成后继续", r_resume: "继续运行",
      r_continue: "确认改动并继续", r_scope_guide: "给出指示处理或重做",
      ph_opinion: "修改意见", ph_answer: "你的回答", ph_ruling: "裁决内容", ph_guide: "补充说明", ph_note: "说明", ph_labor: "查资料",
      render_fallback: "格式异常，仅显示摘要", bad_records: (n) => `已跳过 ${n} 条格式损坏的记录`, topic_fail: "读取该议题失败",
      lab_done: "完成", lab_skipped: "未派发", lab_running: "进行中", lab_lost: "已中断，未收到结果",
      tail_only: "文件较长，仅展示最新部分。",

      see_plan: "查看计划",
      copy: "复制", copied: "已复制到剪贴板",
      idle_title: "讨论已暂停",
      members: "成员", budget: "调用预算", tasks: "任务", warnings: "警告", labor: "助手", project: "项目目录",
      m_idle: "待命", m_absent: "缺席", m_off: "未参与", m_done: "已结束",

      plan_none: "尚无计划，主持人汇总后会显示在这里。", plan_ver: (n) => `第 ${n} 版计划`, current: "当前",
      owner: "负责", reviewer: "审查", depends: "依赖", files: "文件", acceptance: "验收标准", instructions: "说明",
      open_dis: "未决分歧", questions: "向你提问", changes: "相比上一版", action_items: "行动项",
      goal: "目标", conclusion: "结论", rationale: "理由",
      loading: "加载中…", empty: "（空）", load_fail: "加载失败", truncated: "文件较长，仅展示部分内容。",
      close: "关闭", no_file: "未找到该文件",
      talk_empty: "成员尚未发言。", attempts: (n) => `尝试 ${n} 次`,

      task_status: { pending: "待办", reviewing: "待审查", rework: "待返工", done: "完成", skipped: "跳过", failed: "失败", blocked: "受阻" },
      outcome: { success: "完成", partial: "部分完成", failed: "失败" },
      mode: { work: "讨论并执行", discuss: "仅讨论" },
      policy: { plan: "计划需你批准", auto: "全程自主", strict: "逐个任务批准" },
      verdict: { pass: "通过", fail: "不通过", rework: "需返工" },


    },
    en: {
      app_name: "gosanke · AI discussion assistant", search: "Search topics",

      conn_ok: "Live", conn_lost: "Reconnecting…",
      tab_talk: "Discussion", tab_plan: "Plan", tab_ledger: "Ledger", tab_log: "Log", tab_brief: "Brief", tab_result: "Conclusion", tab_overview: "Overview",
      st_running: "Running", st_waiting: "Needs decision", st_done: "Finished", st_idle: "Paused", st_cancelled: "Cancelled",

      step_propose: "Proposals", step_critique: "Cross-review", step_synthesize: "Synthesis", step_vote: "Vote",
      step_approve: "Your approval", step_execute: "Execute & review", step_finalize: "Wrap-up", step_done: "Done",
      skipped: "skipped", auto: "auto",
      sec_propose: "Independent proposals", sec_propose_sub: "Blind drafts: members cannot see each other",
      sec_critique: "Cross-review", sec_critique_sub: "Read each other's drafts, flag flaws and revise",
      sec_synth: "Chair synthesis", sec_synth_sub: "Chair drafts a plan; others vote",
      sec_task: "Task", sec_finalize: "Wrap-up", sec_finalize_sub: "Chair verifies and writes the conclusion",
      sec_live: "In progress", sec_live_sub: "Waiting for replies to arrive", sec_other: "Other",
      version: (n) => `v${n}`, attempt: (n) => `attempt ${n}`,
      ph_propose: "Proposal", ph_critique: "Cross-review", ph_synthesize: "Synthesis", ph_vote: "Vote",
      ph_execute: "Execution", ph_review: "Task review", ph_finalize: "Wrap-up",

      fixing: "Invalid format, resubmitting",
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
      r_retry: "Retry once fixed", r_budget: "Add calls", r_cancel: "Cancel topic", r_start: "Start", r_skip: "Skip this task", r_guide: "Retry with guidance", r_done: "When done", r_resume: "Resume",
      r_continue: "Approve changes and continue", r_scope_guide: "Reply with guidance",
      ph_opinion: "feedback", ph_answer: "your answer", ph_ruling: "your ruling", ph_guide: "guidance", ph_note: "note", ph_labor: "research",
      render_fallback: "Malformed; summary only", bad_records: (n) => `${n} malformed record${n === 1 ? "" : "s"} skipped`, topic_fail: "Failed to read this topic",
      lab_done: "done", lab_skipped: "not dispatched", lab_running: "running", lab_lost: "interrupted, no result",
      tail_only: "File is long; showing the latest part.",

      see_plan: "View plan",
      copy: "Copy", copied: "Copied",
      idle_title: "Discussion paused",
      members: "Members", budget: "Call budget", tasks: "Tasks", warnings: "Warnings", labor: "Workers", project: "Project",
      m_idle: "Idle", m_absent: "Absent", m_off: "Not in this topic", m_done: "Done",

      plan_none: "No plan yet. It appears after the chair's synthesis.", plan_ver: (n) => `Plan v${n}`, current: "current",
      owner: "Owner", reviewer: "Reviewer", depends: "Depends on", files: "Files", acceptance: "Acceptance", instructions: "Instructions",
      open_dis: "Open disagreements", questions: "Questions for you", changes: "Changes from previous", action_items: "Action items",
      goal: "Goal", conclusion: "Conclusion", rationale: "Rationale",
      loading: "Loading…", empty: "(empty)", load_fail: "Failed to load", truncated: "File is long; showing part of it.",
      close: "Close", no_file: "File not found",
      talk_empty: "No responses yet.", attempts: (n) => `${n} attempt${n === 1 ? "" : "s"}`,

      task_status: { pending: "To do", reviewing: "In review", rework: "Rework", done: "Done", skipped: "Skipped", failed: "Failed", blocked: "Blocked" },
      outcome: { success: "Success", partial: "Partial", failed: "Failed" },
      mode: { work: "Discuss & execute", discuss: "Discuss only" },
      policy: { plan: "Plan needs approval", auto: "Fully autonomous", strict: "Approve every task" },
      verdict: { pass: "Pass", fail: "Fail", rework: "Rework" },


    },
  };
  const FIELDS = {
    zh: { summary: "摘要", understanding: "理解", approach: "方案", risks: "风险", tasks: "任务", questions_for_user: "向你提问", labor_requests: "助手请求", reviews: "评审", of: "评审对象", agree: "认同", concerns: "顾虑", missing: "遗漏", point: "要点", failure_mode: "失败模式", severity: "严重度", self_revision: "自我修订", goal: "目标", open_disagreements: "未决分歧", changes_from_previous: "相比上一版", vote: "表决", amendments: "修改意见", dissent: "异议", counter_proposal: "反提案", status: "状态", changed_files: "改动文件", verification: "自测", needs_human: "需要你介入", verdict: "审查结论", issues: "问题", verified: "已核实", outcome: "结局", followups: "后续事项", conclusion: "结论", rationale: "理由", action_items: "行动项", id: "编号", title: "标题", owner: "负责人", reviewer: "审查人", files: "文件", depends: "依赖", instructions: "说明", acceptance: "验收标准", kind: "类型", worker: "助手", prompt: "任务", why: "理由", fix: "建议修法", evidence: "证据", file: "文件", line: "行", text: "内容", question: "问题", options: "选项", recommendation: "建议", decided: "已决定", to_verify: "待核验", verified_by: "核验依据" },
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
  function codeBlock(code,language,atConclusionEnd) {
    const block=`<pre><code>${esc(code)}</code></pre>`;
    if (atConclusionEnd && /^json$/i.test(language)) {
      try {
        const data=JSON.parse(code);
        if (typeof data?.summary==="string" && ["success","partial","failed"].includes(data.outcome))
          return details(L("机器可读数据（JSON）","Machine-readable data (JSON)"),block,"final-json");
      } catch { /* Keep unrecognized or incomplete examples visible. */ }
    }
    return block;
  }
  function md(src, depth = 0, conclusion = false) {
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
        const closed=i<lines.length;
        i++;
        let tail=i;
        if (conclusion) while (tail<lines.length && !lines[tail].trim()) tail++;
        const last=conclusion && closed && (tail===lines.length ||
          /^(?:# 结论（调度器兜底汇总，主持人未提交有效结果）|\*\*调度器核对\*\*：)/.test(lines[tail]));
        out.push(codeBlock(buf.join("\n"), fence[2], last)); continue;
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
    if (k==="approve"&&p.kind==="approve_task") return L("批准开始执行","Approve task");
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
      case "synth": return [T("sec_synth"), T("version", s.rev + 1)];
      case "task": {
        const t = (v.tasks || []).find((x) => x.id === s.tid);
        return [s.tid, (t ? str(t.title) : "") + (s.att > 1 ? " · " + T("attempt", s.att) : "")];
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
    doc.innerHTML=md(text,0,which==="result"&&!d.truncated);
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
  const S = {topics: [], topicsStamp: "", current: "", view: null, page: "", tab: "talk", filter: "", route: 0,
    render: 0, detail: 0, planPath: "", online: true, unread: 0};
  const app = $("#app"), scroll = $("#scroll"), modal = $("#modal");
  const system = matchMedia("(prefers-color-scheme: dark)");
  const theme = () => localStorage.getItem("gs.theme") || (system.matches ? "dark" : "light");
  const setTheme = () => document.documentElement.dataset.theme = theme();
  system.addEventListener("change", ()=>{ setTheme(); repaintBeams(); });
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
      redirect: "error", headers, body: body && JSON.stringify(body), signal: AbortSignal.timeout(
        url.endsWith("/credentials/manage")?195000:url.endsWith("/check")?100000:30000)});
    const data = await response.json();
    if (!response.ok) {
      if (response.status === 403 && body) token = null;
      const english = {400:"Check the fields, permissions, directory and budgets.",403:"Access denied or session expired. Reload the page.",
        404:"Item not found.",409:"This version expired or the topic is busy. Refresh and review again.",
        413:"The request exceeds 256 KiB.",422:"Local rules block this model.",502:"Model directory unavailable. Keep the current model or enter one manually."};
      const explanation={
        "模型 ID 格式不正确或使用了保留名":"Use a valid model ID that is not a reserved name.",
        "模型 ID 已存在":"This model ID already exists.",
        "不同接口地址请分别使用独立的密钥变量":"Use a separate key variable for each endpoint.",
        "不能将已绑定的密钥转至另一地址":"This key variable is bound to another endpoint. Choose a separate variable.",
        "请填写接口的基础地址":"Enter the service base URL.",
        "请检查接口地址，只有本机回环地址可用 HTTP":"Check the base URL. Only loopback addresses allow HTTP.",
        "只填基础地址，请去掉请求路径":"Enter only the base URL, without the request path.",
        "请填写密钥环境变量名":"Enter the key environment variable name.",
        "请填写默认型号或补齐各阶段的型号":"Enter a default model or fill in every stage.",
        "请在 pick: 后填写选模关键词":"Add keywords after pick:.",
        "请检查型号，只有 magpie 支持 pick: 规则":"Check the model ID. Only magpie supports pick: rules.",
        "已有同名模板，请更换名称或选择更新":"That name is in use. Pick a different name or update the existing team.",
        "模板已变化，请刷新模板列表后重试":"Teams changed in another window. Refresh the team list and try again.",
        "请先保存并启用模板中的模型，检查调用额度":"Save and enable the models first and check their call limits.",
        "模板与当前模式或权限不符，请检查执行者和审查人":"Check executors and reviewers for this mode and their permissions.",
        "模板名称须为 1～48 个可见字符，不能含凭据":"Use 1–48 printable characters without credentials.",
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
    play:"M8 5v14l11-7Z",scan:"M20 10a8 8 0 1 0-1.4 6.5M20 4v6h-6",
    key:"M15 13a5.5 5.5 0 1 0-4-4L3 17v4h4v-3h3l5-5ZM17 7h.1",
    layers:"m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5",
    shield:"m12 2 8 3v6c0 6-5 9-8 11-3-2-8-5-8-11V5ZM8 11l3 3 5-5",
    info:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v5m0-9v.5",
    computer:"M4 4h16a1 1 0 0 1 1 1v11H3V5a1 1 0 0 1 1-1ZM12 16v4m-5 0h10",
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
  const tag = (s, cls = "") => `<span class="tag${cls ? " " + esc(cls) : ""}">${esc(s)}</span>`;
  const row = html => `<div class="row">${html}</div>`;
  const gap = '<span class="gap"></span>';
  const settingsLabel = () => L("设置","Settings");
  const newLabel = () => L("新建讨论","New discussion");
  const roleLabel = k => k === "executors" ? L("可领执行任务","Eligible executors") : k === "brains" ? L("大脑 · 讨论成员","Brains") : L("力工 · 助手","Workers");
  const no = () => L("取消","Cancel");
  const back = () => L("返回修改","Back to edit");
  const details = (label,html,id="") => `<details data-fold="${esc(id)}"><summary>${esc(label)}</summary>${html}</details>`;
  const file = (v,path,tail=0) => api(`/api/file?name=${enc(v.name)}&path=${enc(path)}&tail=${tail}`);
  const viaMagpie=()=>L("经 magpie 中转","via magpie");
  function memberName(id,m) {
    const label=m?.display||str(id);
    if (m?.interface!=="magpie") return label;
    const variants=dict(m.model)?Object.values(m.model):[m.model];
    const names=[...new Set(variants.filter(s=>typeof s==="string"&&s&&s.toLowerCase()!=="magpie"))];
    const route=names.map(s=>s.startsWith("pick:")?L("按规则选型 ","Model rule ")+s:s).join(" / ");
    const alias=label!==id&&!/^magpie\d*$/i.test(label)&&!names.includes(label)?label:"";
    return [alias,route||L("待核对型号","Model pending")].filter(Boolean).join(" · ");
  }
  const memName = id => id === "human" ? T("human") : memberName(id,S.view?.roster.find(m=>m.id===id));
  const identityColors=new Map([["claude",0],["codex",1],["antigravity",2]]);
  let palette=new Map();
  function assignColors(ids) {
    palette=new Map(ids.filter(id=>identityColors.has(id)).map(id=>[id,identityColors.get(id)]));
    const used=new Set(palette.values());
    for (const id of ids) if (!palette.has(id)) {
      let slot=seatSlot(id);
      while (used.size<7&&used.has(slot)) slot=(slot+1)%7;
      palette.set(id,slot); used.add(slot);
    }
  }
  function seatSlot(id) {
    if (palette.has(id)) return palette.get(id);
    let hash = 0;
    for (const c of str(id)) hash = (Math.imul(hash,31) + c.codePointAt(0)) >>> 0;
    return identityColors.get(id) ?? hash % 7;
  }
  // 成员只用一道本色光标识，不画头像。
  function avatar(id) {
    return `<i aria-hidden="true" class="avatar c${seatSlot(id)}"></i>`;
  }
  function status(v) {
    if (v.phase === "cancelled") return ["stop","muted",T("st_cancelled")];
    if (v.phase==="done" && (v.unconfirmed || (v.conclusion && !v.conclusion.summary)))
      return ["wait","warn",L("收尾未确认","Wrap-up unconfirmed")];
    if (v.phase === "done") return v.outcome && v.outcome !== "success" ?
      ["wait","bad",TM("outcome",v.outcome)] : ["check","ok",L("已完成","Completed")];
    if (v.phase === "await_human") return ["wait","warn",L("待决定","Needs decision")];
    return v.running ? ["clock","info",T("st_running")] : ["stop","muted",L("未运行","Idle")];
  }
  function chrome() {
    document.documentElement.lang=L("zh-CN","en");
    $("#sidebar").ariaLabel=L("全部讨论","All discussions");
    $("#topics").ariaLabel=L("议题列表","Topics");
    $("#rail").ariaLabel=L("运行概况","Overview");
    $("#grip").setAttribute("aria-label",L("调整详情宽度","Resize details"));
    $("#detail").setAttribute("aria-label",L("详情","Details"));
    $("#bar").innerHTML=`<a class="mark" href="#" title="${L("首页","Home")}"><img src="/static/icon.svg" alt="" width="22" height="22"><b>gosanke</b></a>
      <button type="button" class="switcher" data-act="sidebar" title="${L("全部讨论","All discussions")} (Ctrl+K)">${icon("search")}<span>${L("找一场讨论","Find a discussion")}</span><kbd>Ctrl K</kbd></button>${gap}
      <span id="conn" role="status"></span><a href="#settings/updates" id="updateBadge" hidden></a>
      <a class="nav" data-page="welcome" href="#welcome">${L("上手","Guide")}</a>
      <a class="nav" data-page="settings" href="#settings/models">${settingsLabel()}</a>
      ${button("lang",L("EN","中"),"nav",`title="${L("Switch to English","切换为中文")}"`)}
      ${ib("theme",theme()==="dark"?"light":"dark",L("切换主题","Switch theme"))}
      <a class="primary" data-page="new" href="#new">${newLabel()}</a>`;
    $("#brand").innerHTML=`<label class="search">${icon("search")}<input id="q" type="search" placeholder="${T("search")}" aria-label="${T("search")}" value="${esc(S.filter)}"></label>${ib("dismiss","close",T("close"))}`;
    connection(S.online); here(); topics();
  }
  function here() {
    $$("#bar [data-page]").forEach(a=>a.dataset.page===S.page?a.setAttribute("aria-current","page"):a.removeAttribute("aria-current"));
  }
  function connection(ok) {
    S.online=ok;
    $("#conn").innerHTML=ok?"":`<span class="bad">${T("conn_lost")}</span>`;
  }
  // 议题索引。首页和 Ctrl+K 面板用同一份列表。
  function topicGroups(filter) {
    const groups=new Map([["pending",[]],["running",[]]]);
    const query=filter.trim().toLowerCase();
    const today=new Date(), yesterday=new Date();
    yesterday.setDate(today.getDate()-1);
    const labels=new Map([["pending",L("待决定","Needs decision")],["running",T("st_running")]]);
    for (const t of S.topics) {
      if (query&&!(t.name+" "+t.title).toLowerCase().includes(query)) continue;
      const day=t.created.slice(0,10);
      const key=t.phase==="await_human"?"pending":t.running?"running":day;
      if (!groups.has(key)) {
        const at=new Date(parseTime(day+" 12:00:00")), date=at.toDateString();
        groups.set(key,[]);
        labels.set(key,date===today.toDateString()?L("今天","Today"):date===yesterday.toDateString()?L("昨天","Yesterday"):
          isNaN(at)?L("更早","Earlier"):L(`${at.getMonth()+1} 月 ${at.getDate()} 日`,at.toLocaleDateString("en",{month:"short",day:"numeric"})));
      }
      groups.get(key).push(t);
    }
    return [...groups].filter(([,items])=>items.length).map(([k,items])=>`<section class="day ${esc(k)}"><h3>${esc(labels.get(k))}</h3><div>`+items.map(t=>{
      const [,cls,label]=status(t), active=S.page==="topic"&&t.name===S.current;
      const took=(parseTime(t.finished)-parseTime(t.created))/1000;
      return `<a class="topic" ${active?'aria-current="page"':""} href="#topic=${enc(t.name)}" title="${esc(t.name)}">
        <b>${esc(t.title)}</b><span class="${cls==="ok"?"muted":cls}">${esc(label)}</span>
        <small>${esc([t.created.slice(11,16),took>0&&fmtDur(took),count(Number(t.calls)||0,"次调用","call")].filter(Boolean).join(" · "))}</small></a>`;
    }).join("")+"</div></section>").join("");
  }
  function topics(filterOnly=false) {
    const sidebar=$("#topics"), home=$("#homeList"), active=document.activeElement;
    const pane=home?.contains(active)?home:sidebar;
    const html=topicGroups(S.filter);
    sidebar.innerHTML=html||empty(S.filter?L("没找到相关讨论","No matching discussions"):L("讨论记录会出现在这里","Your discussions will appear here"));
    if (home&&!filterOnly) home.innerHTML=S.filter?topicGroups(""):html;
    if (active?.matches("a.topic")&&!active.isConnected) {
      $$("a.topic",pane).find(a=>a.hash===active.hash)?.focus({preventScroll:true});
    }
  }

  // ---------- 光轨舞台 ----------
  // 同一套图形画真实讨论、首页回顾、新讨论的预演和演示。
  let stage=null, strip=null;
  function disposeBeams() {
    stage?.destroy(); strip?.destroy();
    stage=strip=null;
  }
  function repaintBeams() {
    stage?.repaint(); strip?.repaint();
  }
  function durationText(sec) {
    return Number.isFinite(sec)&&sec>0?fmtDur(sec):L("时长未知","Duration unknown");
  }
  const kindOf={propose:"propose",critique:"critique",synthesize:"synth",vote:"synth",execute:"task",review:"task",finalize:"finalize"};
  function actLabel(s) {
    if (s.kind==="synth") return L("汇总","Synthesis")+(s.rev?" "+(s.rev+1):"");
    if (s.kind==="task") return s.tid+(s.att>1?" · "+s.att:"");
    return {propose:L("提案","Drafts"),critique:L("互评","Review"),finalize:L("收尾","Wrap-up")}[s.kind]||T("sec_other");
  }
  function beamOf(v) {
    const seconds=s=>parseTime(s)/1000;
    const acts=buildSections(v).filter(s=>s.kind!=="other").map(s=>({id:s.id,kind:s.kind,label:actLabel(s),
      items:s.items.filter(i=>i.r).map(({r})=>{
        const end=seconds(r.time), elapsed=Number(r.elapsed);
        const t1=Number.isFinite(end)?end:null;
        return {key:r.key,member:r.member,phase:r.phase,t1,t0:t1===null?null:t1-(elapsed>0?elapsed:1),
          elapsed,ok:!!r.ok&&r.data?.status!=="blocked",vote:str(r.data?.vote),
          targets:asArr(r.data?.reviews).map(x=>str(x?.of)).filter(Boolean)};
      })})).filter(a=>a.items.length);
    const now=Math.floor(Date.now()/1000);
    for (const x of v.in_flight) {
      const kind=kindOf[x.phase];
      if (!Object.hasOwn(kindOf,x.phase)) continue;
      const t0=seconds(x.since)||now;
      const item={key:"live:"+x.phase+":"+x.member,member:x.member,phase:x.phase,t0,t1:Math.max(t0+1,now),ok:true,live:true,targets:[]};
      // The log only exposes a phase and member, never a task ID or attempt.
      const rev=v.revision||0;
      const id=kind==="synth"?"synth-"+rev:kind==="task"?"live-"+x.phase:kind;
      const act=acts.find(a=>a.id===id);
      if (act) act.items.push(item);
      else acts.push({id,kind,label:kind==="task"?phaseName(x.phase):actLabel({kind,rev}),items:[item]});
    }
    // Preserve undated replies as ordered slots, without presenting invented clock times.
    for (const act of acts) {
      const dated=act.items.filter(i=>i.t1!==null);
      let cursor=dated.length?Math.max(...dated.map(i=>i.t1)):0;
      const step=dated.length?Math.max(1,(cursor-Math.min(...dated.map(i=>i.t0)))/dated.length):1;
      for (const i of act.items) if (i.t1===null) {
        i.undated=true; i.t0=cursor; cursor+=step; i.t1=cursor;
      }
    }
    const ids=[...new Set([...asArr(v.brains),...acts.flatMap(a=>a.items.map(i=>i.member))])];
    assignColors(ids);
    return {members:ids.map(id=>({id,slot:seatSlot(id),absent:Object.hasOwn(v.absent,id),
      note:[v.chair===id, v.roster.find(m=>m.id===id)?.display, v.results.find(r=>r.member===id&&r.identity)?.identity]})),acts,
      live:!!v.running,gate:!v.running&&!["done","cancelled"].includes(v.phase)};
  }
  const stagePad=w=>w<480?{left:14,right:14,top:14,bottom:32}:w<760?{left:132,right:26,top:12,bottom:34}:{left:Math.min(250,w*.17),right:Math.max(40,w*.045),top:12,bottom:36};
  function mountStage(host,lanes,clickable) {
    const legend=document.createElement("div");
    legend.className="beamLegend";
    host.after(legend);
    const compactAt=(w,h,m)=>w<480||(h-48)/Math.max(1,m.members.length)<56||m.members.some(x=>x.absent);
    const instance=Beam.mount(host,{pad:(w,h,m)=>compactAt(w,h,m)?
      {left:14,right:14,top:14,bottom:34}:stagePad(w),overlay(layer,lay,W,H,model) {
      const spread=new Map(model.members.map((m,i)=>[m.id,(i-(model.members.length-1)/2)*Math.min(30,lay.room/lay.n*.6)]));
      const merged=k=>k==="synth"||k==="finalize";
      const px=n=>n.toFixed(1)+"px";
      const compact=compactAt(W,H,model);
      const active=document.activeElement;
      const ref=layer.contains(active)||legend.contains(active)?active.dataset:null;
      const labels=model.members.map(m=>`<div class="laneName c${m.slot}" ${compact?"":`style="top:${px(lay.lane.get(m.id))}"`}>${lanes(m)}</div>`).join("");
      legend.hidden=!compact;
      legend.innerHTML=compact?labels:"";
      const names=compact?"":labels;
      const acts=lay.acts.map(a=>{
        const label=esc(a.label||(a.kind==="task"?T("ph_execute"):actLabel({kind:a.kind,rev:0})));
        const style=`style="left:${px(a.x0)};width:${px(Math.max(20,a.x1-a.x0+4))}"`;
        return clickable&&a.items.some(i=>!i.live)?`<button type="button" class="actName" data-act="phase" ${attr(a.id)} ${style}>${label}</button>`:`<span class="actName" ${style}>${label}</span>`;
      }).join("");
      const hits=!clickable?"":lay.acts.flatMap(a=>a.items.filter(i=>!i.live).map(i=>{
        const vote=i.phase==="vote", y=merged(a.kind)?lay.mid+(vote?spread.get(i.member):0):lay.lane.get(i.member);
        const h=merged(a.kind)?vote?Math.min(28,lay.room/lay.n*.56):lay.room*.5:Math.min(56,lay.room/lay.n*.8);
        return `<button type="button" class="hit c${seatSlot(i.member)}" data-act="goto" ${attr(i.key)} aria-label="${esc(memName(i.member)+" · "+phaseName(i.phase)+" · "+durationText(i.elapsed)+(i.undated?L(" · 时间未知"," · Time unknown"):""))}"
          style="left:${px(i.x0)};width:${px(i.x1-i.x0)};top:${px(y-h/2)};height:${px(h)}"></button>`;
      })).join("")+'<div class="tip" hidden></div>';
      layer.innerHTML=names+acts+hits+(model.gate?`<i class="gate" style="left:${px(lay.end+26)}"></i>`:"");
      if (ref) {
        const next=[...$$("button",legend),...$$("button",layer)].find(el=>el.dataset.act===ref.act&&el.dataset.value===ref.value);
        next?.focus({preventScroll:true});
      }
    }});
    const release=instance.destroy;
    instance.destroy=()=>{ release(); legend.remove(); };
    return instance;
  }
  function showTip(el) {
    const tip=$(".tip",el.closest(".beamLayer")), r=S.view?.results.find(x=>x.key===el.dataset.value);
    if (!tip||!r) return;
    tip.innerHTML=`<b class="who c${seatSlot(r.member)}">${esc(memName(r.member))}</b> ${esc(phaseName(r.phase))} · ${durationText(r.elapsed)}${Number.isFinite(parseTime(r.time))?"":L(" · 时间未知"," · Time unknown")}<p>${esc(Array.from(str(r.error||r.summary)).slice(0,72).join(""))}</p>`;
    tip.hidden=false;
    const w=tip.offsetWidth, x=el.offsetLeft+el.offsetWidth/2-w/2, top=el.offsetTop-tip.offsetHeight-8;
    const host=tip.closest(".beam");
    tip.style.left=Math.max(host.scrollLeft+8,Math.min(host.scrollLeft+host.clientWidth-w-8,x))+"px";
    tip.style.top=(top<0?el.offsetTop+el.offsetHeight+8:top)+"px";
  }
  for (const [on,off] of [["pointerover","pointerout"],["focusin","focusout"]]) {
    document.addEventListener(on,e=>{const el=e.target.closest?.(".hit"); if (el) showTip(el);});
    document.addEventListener(off,e=>{const el=e.target.closest?.(".hit"), tip=el&&$(".tip",el.closest(".beamLayer")); if (tip) tip.hidden=true;});
  }
  const glide=top=>scroll.scrollTo({top,behavior:matchMedia("(prefers-reduced-motion:reduce)").matches?"auto":"smooth"});
  const topOf=el=>scroll.scrollTop+el.getBoundingClientRect().top-scroll.getBoundingClientRect().top;
  // 跳到某条发言，并让它短暂亮起。
  const folded=new Set();
  function foldAct(section,collapse) {
    if (!section) return;
    const id=section.dataset.stage;
    if (collapse) folded.add(id); else folded.delete(id);
    section.classList.toggle("folded",collapse);
    $(".actBody",section).hidden=collapse;
    $(".actToggle",section).setAttribute("aria-expanded",String(!collapse));
  }
  function goTo(key) {
    const el=$$(".event").find(x=>x.dataset.key===key);
    if (!el) return;
    foldAct(el.closest(".act"),false);
    el.tabIndex=-1; el.focus({preventScroll:true});
    glide(topOf(el)-96);
    el.classList.remove("lit"); void el.offsetWidth; el.classList.add("lit");
  }

  // ---------- 首页 ----------
  let homeText="", recentStamp="", recentName="";
  function homePage() {
    $("#view").innerHTML=`<div class="home">
      <form class="ask" id="askForm">${unsent?`<h1>${L("有一份还没提交的草稿","You have an unsent draft")}</h1>
        <p class="askDraft">${esc(unsent.fields.title||unsent.fields.brief_text.slice(0,80)||unsent.fields.project_dir)}</p><a class="primary" href="#new">${L("接着写","Continue")}</a>`:
        `<label for="ask"><h1>${L("这次想讨论什么？","What should they discuss?")}</h1></label>
        <div><textarea id="ask" rows="1" maxlength="10000" placeholder="${L("写下一个问题，让几个模型各自作答、互相挑错","Write a question. Several models answer, then critique each other.")}">${esc(homeText)}</textarea>
        <button type="submit" class="primary">${L("组织讨论","Set it up")}</button></div>`}</form>
      <section class="recent"><a id="recentTopic"><small>${L("最近一场","Latest")}</small><b></b></a><div class="beam" id="homeBeam"></div></section>
      <div id="homeList">${topicGroups("")}</div></div>`;
    recentName=recentStamp="";
    refreshRecent().catch(()=>{});
  }
  async function refreshRecent() {
    const last=S.topics[0], host=$("#homeBeam"), link=$("#recentTopic");
    if (!host||!last) return;
    if (recentName!==last.name) {
      disposeBeams(); host.replaceChildren();
      recentName=last.name; recentStamp="";
    }
    link.href="#topic="+enc(last.name);
    $("b",link).textContent=last.title;
    const request=++S.fetchNo;
    const v=await api(`/api/topic?name=${enc(last.name)}&stamp=${enc(recentStamp)}`);
    if (request!==S.fetchNo||!host.isConnected||v.unchanged) return;
    recentStamp=v.stamp;
    const names=new Map(v.roster.map(m=>[m.id,memberName(m.id,m)]));
    if (!stage) stage=mountStage(host,m=>`<b>${esc(m.name)}</b>`,false);
    const model=beamOf(v);
    for (const m of model.members) m.name=names.get(m.id)||m.id;
    stage.set(model);
  }
  function submitAsk() {
    const text=$("#ask").value.trim();
    if (!text) return $("#ask").focus();
    nextQuestion={title:Array.from(text.split("\n")[0]).slice(0,60).join(""),brief_text:text,home:true};
    location.hash="new";
  }
  document.addEventListener("submit",e=>{ if (e.target.id==="askForm") { e.preventDefault(); submitAsk(); } });

  // 议题、名册和时间线
  const tabs = ["talk","plan","result","brief","ledger","log"];
  const tabLink = (v,k) => `#topic=${enc(v.name)}&tab=${k}`;
  function heading(v) {
    const [,cls,label]=status(v), steps=stepList(v);
    const current=v.phase==="cancelled"?-1:currentStep(v,steps);
    const duration=(parseTime(v.finished)-parseTime(v.created))/1000;
    const meta=[v.running && steps[current] && T("step_"+steps[current].k),TM("mode",v.mode),v.mode==="work"&&TM("policy",v.policy),
      duration>0&&fmtDur(duration),v.usage?.priced&&"$"+Number(v.usage.usd).toFixed(2)].filter(Boolean);
    if ($("#head").dataset.name!==v.name||!$("#beam")) {
      disposeBeams(); $("#head").dataset.name=v.name;
      $("#head").innerHTML='<div id="headline"></div><div class="beam" id="beam"></div>';
      stage=mountStage($("#beam"),laneName,true);
      $("#strip").innerHTML='<nav class="tabs"></nav><div id="mini"></div>';
      strip=Beam.mount($("#mini"),{mini:true});
    }
    const left=Math.max(0,v.max_calls-v.counters.total);
    const flow=steps.map(({k,skip},i)=>{
      const record=v.results.find(r=>r.phase===k||k==="execute"&&r.phase==="review");
      const title=T("step_"+k)+(skip?" · "+T("skipped"):"");
      return button(k==="approve"?"planStep":"goto",title,"",(!skip&&(record||k==="approve"&&v.plan)?
        attr(record?.key||""):"disabled")+(i===current?' aria-current="step"':""));
    }).join("");
    const showFlow=!!$("#headline details")?.open;
    $("#headline").innerHTML=`<div><h1 title="${esc(v.title)}">${esc(v.title)}</h1>
      <p><span class="state ${cls}">${esc(label)}</span>${meta.map(x=>`<span>${esc(x)}</span>`).join("")}</p>
      <details class="flow" ${showFlow?"open":""}><summary>${L("讨论流程","Stages")}</summary><div class="flowList">${flow}</div></details></div>
      <div class="headTools">${v.phase==="done"&&v.conclusion?.summary?button("followUp",L("继续追问","Follow up"),"btn"):""}
        ${button("reportPreview",L("导出报告","Export"),"btn")}
        <button type="button" class="calls ${left<=2&&v.phase!=="done"?"warn":""}" data-act="overview" title="${L("运行概况","Overview")}"><b>${esc(v.counters.total)}</b><span>/ ${esc(v.max_calls)} ${L("次调用","calls")}</span></button></div>`;
    const names={plan:v.mode==="discuss"?L("草案","Draft"):T("tab_plan")};
    $("#strip .tabs").innerHTML=tabs.map((k,i)=>`<a class="${i>2?"minor":""}" ${S.tab===k?'aria-current="page"':""} href="${tabLink(v,k)}">${names[k]||T("tab_"+k)}</a>`).join("");
    $("#mini").title=L("点一下，跳到那一刻的发言","Click to jump to that moment");
    const model=beamOf(v);
    stage.set(model); strip.set(model);
    document.title=v.title+" · gosanke";
  }
  function laneName(m) {
    const v=S.view, r=v.roster.find(x=>x.id===m.id)||{};
    const spec=v.results.find(x=>x.member===m.id&&x.phase==="propose"&&x.identity)?.identity;
    const title=r.interface==="magpie"&&spec?.model&&spec.model.toLowerCase()!=="magpie"?spec.model:memName(m.id);
    const line=[r.interface==="magpie"?viaMagpie():spec?.model||r.resolved_model||r.model,spec?.effort||r.effort].filter(x=>typeof x==="string"&&x).join(" · ");
    return `<button type="button" data-act="lane" ${attr(m.id)} aria-pressed="${filters.model===m.id}" title="${esc(title)} · ${L("只看这位成员的发言","Show only this member")}"><b>${esc(title)}</b>${m.id===v.chair?`<em>${T("chair")}</em>`:""}</button>
      <small title="${esc(line)}">${esc(line)}</small>
      ${m.absent?button("absence",T("m_absent")+L("，看原因",", why?"),"link warn",attr(m.id)):""}`;
  }
  function usageSummary(v) {
    const u=v.usage||{}, left=Math.max(0,v.max_calls-v.counters.total);
    const note=[L(`剩余 ${left} 次`,`${left} calls left`)];
    if (u.retries) note.push(L(`重试 ${u.retries} 次`,`Retries ${u.retries}`));
    if (u.fixes) note.push(L(`补交 ${u.fixes} 次`,`Repairs ${u.fixes}`));
    const missing=Math.max(0,v.counters.total-(u.priced||0));
    return `<div class="usageSummary"><b class="${left<=2?"warn":""}">${esc(note.join(" · "))}</b>
      ${u.tokens?muted(L("已报告 ","Reported ")+u.tokens.toLocaleString()+" tokens"):""}
      ${u.priced?muted(L(`${u.priced} 次提供费用，合计约 $`,`${u.priced} priced calls, approx. $`)+Number(u.usd).toFixed(6)+" USD"):""}
      ${missing?muted(L(`${missing} 次暂无费用数据，请以服务商账单为准。`,`${missing} calls without pricing. Check your provider’s bill.`)):""}
      ${u.legacy?muted(L("旧记录仅统计留存的回复。","Only retained replies are available for older topics.")):""}</div>`;
  }
  let nextQuestion=null;
  async function followUp(v) {
    const seq=S.route;
    const data=await post("topics/follow-up",{name:v.name,state_revision:v.state_revision});
    if (seq!==S.route) return;
    showDialog(L("接着上次结论继续问","Follow up on this conclusion"),
      `<small>${L("请先删去不想发给 AI 的私密信息。新议题使用当前阵容且仅做讨论，不继承旧会话或项目权限，需要重新确认项目目录。","Remove private details first. The new discussion uses your current team in discussion-only mode, without prior sessions or permissions. Confirm the project folder again.")}</small>
      ${unsent?check("replaceDraft",L("用这次追问替换窗口中未提交的草稿","Replace the unsent draft in this window"),false):""}
      <label>${L("带入上次摘要（可编辑或清空）","Context to carry over (edit or clear)")}<textarea id="followContext" rows="6" maxlength="5000">${esc(data.excerpt)}</textarea></label>
      <label>${L("这次想追问什么？","What would you like to ask next?")}<textarea id="followQuestion" rows="3" maxlength="10000" required></textarea></label>`,
      button("cancel",no(),"btn")+gap+button("followDraft",L("生成草稿（暂不调用 AI）","Prepare draft (no AI calls)"),"primary",attr(data.title)));
    $("#followQuestion").focus();
  }
  function followDraft(title) {
    const question=val("followQuestion"), context=val("followContext");
    if (!question) throw Error(L("请先写下新问题。","Enter a new question."));
    if (unsent&&!$("#replaceDraft")?.checked) throw Error(L("已有未提交的草稿，请先确认是否替换。","Confirm replacement of the unsent draft first."));
    nextQuestion={title,brief_text:context?context+"\n\n"+L("本次问题","New question")+"\n"+question:question};
    modal.close(); location.hash="new";
  }
  async function previewReport(v) {
    const seq=S.route, data=await api("/api/v1/topics/"+enc(v.name)+"/report");
    if (seq!==S.route) return;
    showDialog(L("导出讨论报告","Export discussion report"),
      `<small>${L("保存到议题文件夹。分享前请检查摘要、异议和核对记录里是否含有私人信息。","Saved in the topic folder. Check summaries, disagreements and verification notes for private information before sharing.")}</small>
      <pre id="reportBody" class="welcomeReport">${esc(data.markdown)}</pre>`,
      button("copyReport",L("复制全文","Copy text"),"btn")+gap+button("reportSave",L("保存 Markdown","Save Markdown"),"primary",attr(data.digest)));
  }
  async function saveReport(v,digest) {
    const seq=S.route;
    const data=await commit("topics/"+enc(v.name)+"/report",{digest});
    if (seq!==S.route) return;
    showDialog(L("报告已保存","Report saved"),`<p>${L("在文件资源管理器的地址栏粘贴下面的路径，即可打开报告。","Paste this path into File Explorer to open the report.")}</p>
      <code id="reportBody">${esc(data.path)}</code>`,
      button("copyReport",L("复制路径","Copy path"),"btn")+gap+button("cancel",T("close"),"primary"));
  }
  function performanceDialog(v) {
    const rows=asArr(v.performance);
    const stats=rows.map(s=>{
      const rate=s.completed?`${s.returned} / ${s.completed} (${Math.round(100*s.returned/s.completed)}%)`:"—";
      const cost=s.priced?`$${s.usd.toFixed(6)} · ${s.priced}/${s.attempts}`:"—";
      return `<section class="statMember"><h3>${esc(memName(s.member))}</h3>
        <dl>${[[L("成功返回","Successful responses"),rate],
          [L("平均耗时","Average duration"),s.average_ms==null?"—":(s.average_ms/1000).toFixed(2)+" s"],
          [L("重试 / 补交","Retries / repairs"),s.retries+" / "+s.fixes],
          [L("已报告用量","Reported tokens"),s.tokens?s.tokens.toLocaleString()+" tokens":"—"],
          [L("美元小计 · 报价覆盖","USD subtotal · coverage"),cost],
          [L("无结果记录","No recorded outcome"),s.attempts-s.completed]]
          .map(([k,x])=>`<dt>${k}</dt><dd>${esc(x)}</dd>`).join("")}</dl></section>`;
    }).join("");
    showDialog(L("本次讨论的成员表现","Member performance for this topic"),
      `<small>${L("按每次实际尝试统计，包含重试和补交。成功只表示接口正常返回。耗时含工具等待。旧版和进行中的调用可能缺少记录，缺失项不当作失败或零费用。","Includes retries and repairs. Success means the adapter returned a response. Timing includes tool waits. Missing data in older or active calls does not count as failure or zero cost.")}</small>
      ${stats||empty(L("还没有调用记录。","No attempts yet."))}`);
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
        const proposal=v.results.find(r=>r.member===id && r.phase==="propose" && r.ok && r.data?.status!=="blocked");
        const detail=proposal?.identity?L("提案 · ","Proposal · ")+replyModel(proposal):
          [m.interface,m.resolved_model||m.model,m.effort].filter(Boolean).join(" · ");
        return `<div class="person">${avatar(id)}<div><div class="row"><b>${esc(memName(id))}</b>${id===v.chair?tag(T("chair"),"tag-chair"):""}${dual?tag(L("兼任","Dual")):""}${gap}
          <span class="num">${Number(counts[id])||0}${m.max_calls!=null?muted(" / "+m.max_calls):""}</span></div>
          <small class="personMeta" title="${esc(id)}">${esc(detail)}</small>
          ${Object.hasOwn(v.absent,id)?button("absence",T("m_absent")+" · "+L("查看原因","Details"),"link warn",attr(id),"wait"):m.enabled===false?muted(T("m_off")):""}</div></div>`;
      }).join("") || muted(L("未添加成员","No members"))}</section>`;
    }).join("");
    const done=v.tasks.filter(t=>t.status==="done").length;
    const budgetMax=Math.max(Number(v.max_calls)||0, Number(total)||0, 1);
    let offset=0;
    const segs=Object.entries(counts).map(([id,n])=>{
      const countNum=Math.max(0,Number(n)||0);
      if (!countNum || offset>=100) return "";
      const w=Math.min(100-offset, (100*countNum)/budgetMax);
      const x=offset;
      offset+=w;
      const gapAdj=w;
      return `<rect class="meterSeg c${seatSlot(id)}" x="${x.toFixed(2)}" y="0" width="${gapAdj.toFixed(2)}" height="8"><title>${esc(memName(id))} · ${countNum}</title></rect>`;
    }).join("");
    const meterSvg=`<svg class="meterSvg" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true"><rect class="meterTrack" x="0" y="0" width="100" height="8"/>${segs}</svg>`;
    const record=(title,items,render,cls="")=>`<section>${heading(title,items.length)}${items.length?items.slice().reverse().map(x=>`<div class="record${cls?" "+cls:""}">${render(x)}</div>`).join(""):muted(L("暂无记录","No records"))}</section>`;
    $("#rail").innerHTML=`<header class="row"><h2>${L("运行概况","Overview")}</h2>${gap}${ib("dismiss","close",T("close"))}</header>
      <section>${heading(T("budget"),total+" / "+v.max_calls)}<div class="meter">${meterSvg}</div>
      ${usageSummary(v)}<small>${L("按模型分别计次，兼任多角色共用额度。","Dual roles share one call limit per model.")}</small>
      ${button("performance",L("查看成员表现","Member performance"),"link")}</section>
      ${groups}
      ${v.tasks.length?`<section>${heading(T("tasks"),done+" / "+v.tasks.length)}${v.tasks.map(t=>`<div class="runTask">${link("task",t.id+" · "+t.title,t.id)}${muted(TM("task_status",t.status))}</div>`).join("")}</section>`:""}
      ${v.warnings.length?record(T("warnings"),v.warnings,x=>`<small>${esc(mdhm(str(x.time)))}</small>${inline(x.text)}`,"railWarn"):""}
      ${record(L("协助记录","Worker requests"),v.labor,x=>`<small>${esc([x.worker||x.requester,laborState(x,v)].join(" · "))}</small>${inline(str(x.why||x.prompt).slice(0,180))}`)}
      <section>${heading(T("project"),"")}<code class="railPath">${esc(v.project_dir)}</code>${row(link("snapshot",L("查看议题快照","View topic snapshot")))}</section>`;
  }
  function replyModel(r) {
    return modelLine(r.identity,false,S.view?.roster.find(m=>m.id===r.member)?.interface);
  }
  function modelLine(info,previewing=false,iface="") {
    if (!info) return "";
    const source=s=>({estimated:L("预估","Estimate"),reported:L("工具记录","CLI"),selected:L("实际选型","Selected"),configured:L("配置","Configured")})[s]||"";
    const value=(v,s)=>v?(source(s)?L(v+"（"+source(s)+"）",v+" ("+source(s)+")"):v):previewing?L("未指定","Unspecified"):L("未记录","Not recorded");
    const relay=iface==="magpie";
    const model=relay&&/^magpie$/i.test(info.model)?"":info.model;
    return L("型号 ","Model ")+value(model,info.model_source)+(relay?" · "+viaMagpie():"")+" · "+
      L("思考强度 ","Reasoning effort ")+value(info.effort,info.effort_source);
  }
  function result(r,longest=0) {
    const d=r.data||{}, id=r.member;
    const hasPlan=d.approach||d.conclusion;
    const blocked=d.status==="blocked";
    const vote=!r.ok||blocked?"":["agree","amend","dissent"].includes(d.vote)?T("v_"+d.vote):str(d.vote);
    const tone={agree:"ok",amend:"warn",dissent:"bad",pass:"ok",rework:"warn",fail:"bad"};
    const badges=[
      vote&&tag(vote,tone[d.vote]),
      d.verdict&&tag(TM("verdict",d.verdict),tone[d.verdict]),
      r.reused&&tag(T("reused")),
      blocked?tag(L("受阻","Blocked"),"warn"):!r.ok&&tag(T("failed"),"bad")
    ].filter(Boolean).join("");
    const summary=r.error||r.summary||d.summary||T("empty");
    const numbers=[["tasks",T("tasks")],["risks",F("risks")],["questions_for_user",L("待确认","Questions")],["issues",F("issues")],["changed_files",T("changed")]]
      .filter(([k])=>asArr(d[k]).length).map(([k,label])=>button("field",label+" "+asArr(d[k]).length,"link",attr(r.key)+` data-field="${k}"`)).join("");
    const reviews=asArr(d.reviews).filter(x=>x&&typeof x==="object").map(x=>`<li><b class="who c${seatSlot(x.of)}">${esc(memName(x.of))}</b>
      <span>${T("agrees")} ${asArr(x.agree).length}</span><span>${T("concerns")} ${asArr(x.concerns).length}</span><span>${T("missing")} ${asArr(x.missing).length}</span></li>`).join("");
    const share=longest?Math.max(4,Math.min(100,(Number(r.elapsed)||0)/longest*100)):100;
    return `<article class="event c${seatSlot(id)}" data-key="${esc(r.key)}" data-phase="${esc(r.phase)}">
      <i class="took" style="width:${share.toFixed(1)}%"></i>
      <header><b class="who">${esc(memName(id))}</b>${id===S.view.chair?`<em>${T("chair")}</em>`:""}${badges}${gap}<time title="${esc(r.time)}">${durationText(r.elapsed)}</time></header>
      ${r.identity?`<small class="modelLine">${esc(replyModel(r))}</small>`:""}
      <div class="summary ${r.ok?"":"bad"}">${inline(str(summary))}</div>
      ${reviews?`<ul class="reviews">${reviews}</ul>`:""}
      ${r.warnings.map(w=>`<div class="warn">${esc(w)}</div>`).join("")}
      <footer>${hasPlan?button("unfold",L("展开方案","Show proposal"),"link","", "down"):""}${numbers}${gap}${button("result",L("全文","Full text"),"link",attr(r.key))}</footer>
      ${hasPlan?`<div class="proposal md" hidden>${md(str(hasPlan))}</div>`:""}</article>`;
  }
  function safeResult(r,longest) {
    try { return result(r,longest); }
    catch { return row(muted(T("render_fallback"))+esc(r.summary)); }
  }
  let filters={};
  // 点光轨上的名字只看一位成员。这一行只在筛选生效或有异常时出现。
  function timelineFilters(v) {
    const odd=v.results.some(unusual);
    if (!odd&&!filters.model&&!filters.issues) return "";
    return `<div class="filters">${filters.model?`<span>${L("只看","Only")} <b class="who c${seatSlot(filters.model)}">${esc(memName(filters.model))}</b></span>`:""}
      ${odd||filters.issues?check("issuesOnly",L("只看失败、反对和返工","Failures, dissent and rework only"),filters.issues,'data-filter="issues"'):""}
      ${Object.keys(filters).length?button("resetFilters",L("看全部","Show all"),"link"):""}</div>`;
  }
  const unusual=r=>!r.ok||!!r.error||r.warnings.length>0||["fail","rework"].includes(r.data?.verdict)||
    r.data?.status==="blocked"||r.data?.vote==="dissent"||asArr(r.data?.issues).length>0;
  function matchesItem({r}) {
    return (!filters.model||r?.member===filters.model)&&(!filters.issues||!!r&&unusual(r));
  }
  // 每一幕按内容排版：提案和评审并排比较，汇总独占一行、表决列在下面，执行和审查成对。
  function discussion(v) {
    const sections=buildSections(v);
    const html=sections.map(s=>{
      const items=s.items.filter(matchesItem);
      if (!items.length) return "";
      const [title,sub]=sectionTitle(s,v), said=items.filter(i=>i.r).map(i=>i.r);
      const votes=said.filter(r=>r.phase==="vote");
      const tally=votes.length?["agree","amend","dissent"].map(k=>[k,votes.filter(r=>r.ok&&r.data?.status!=="blocked"&&r.data?.vote===k).length])
        .filter(([,n])=>n).map(([k,n])=>T("v_"+k)+" "+n).join(" · "):"";
      const longest=Math.max(0,...said.map(r=>Number(r.elapsed)||0));
      const lead=said.filter(r=>r.phase==="synthesize"||s.kind==="finalize"), rest=said.filter(r=>!lead.includes(r));
      const human=items.filter(i=>i.h).map(({h})=>`<article class="humanEvent"><header><b>${T("human")}</b>${tag(TM("action",str(h.action)))}${gap}<time>${esc(str(h.time).slice(11,16))}</time></header>${str(h.text)?`<div class="md">${md(shortSummary(str(h.text)))}</div>`:""}</article>`).join("");
      const closed=folded.has(s.id);
      return `<section class="act ${s.kind}${closed?" folded":""}" data-stage="${esc(s.id)}"><header tabindex="-1"><h2>
        <button type="button" class="actToggle" data-act="foldAct" ${attr(s.id)} aria-expanded="${!closed}">${icon("down")}${esc(title)}</button></h2><p>${esc(sub)}</p>${tally?`<p>${esc(tally)}</p>`:""}</header>
        <div class="actBody" ${closed?"hidden":""}>${lead.map(r=>safeResult(r)).join("")}${rest.length?`<div class="cols" data-n="${Math.min(4,rest.length)}">${rest.map(r=>safeResult(r,longest)).join("")}</div>`:""}${human}</div></section>`;
    }).join("");
    return (v.bad_records?muted(T("bad_records",v.bad_records)):"")+timelineFilters(v)+
      (html||empty(sections.length?L("没有符合条件的发言","No matching entries"):T("talk_empty")));
  }
  function filterTimeline(focus) {
    $("#view").innerHTML=discussion(S.view);
    stage?.repaint();
    if (focus) $("#"+focus)?.focus({preventScroll:true});
    latest(); track();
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
    const version=path?ver(path):v.plan_version, discuss=v.mode==="discuss";
    return `<div class="plan">${row(`<h2>${discuss?L("结论草案 · 第 "+version+" 版","Draft v"+version):T("plan_ver",version)}</h2>${gap}
      <select id="versions" aria-label="${discuss?L("结论草案","Draft"):T("tab_plan")}">${v.plans.map(f=>option(ver(f)===v.plan_version?"":f,"v"+ver(f)+(ver(f)===v.plan_version?" · "+T("current"):""),path)).join("")}</select>`)}
      ${path?muted(discuss?L("历史草案","Previous draft"):L("历史计划，不显示当前执行状态。","Historical plan. Current execution status is omitted.")):""}
      ${block(L("决议摘要","Decision summary"),part("summary")+(changes?details(T("changes"),changes,"changes"):""))}
      ${block(T("goal"),part("goal"))}
      ${list.length?block(T("tasks"),taskTable(list,path,v)+list.filter(t=>path||!v.tasks.some(live=>live.id===t.id)).map(t=>details(t.id+" · "+t.title,renderData(t),t.id)).join("")):block(T("action_items"),part("action_items"))}
      ${block(discuss?L("建议结论","Proposed conclusion"):L("实施方案","Approach"),part("approach")||part("conclusion"))}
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
  function shortSummary(text) {
    const chars=Array.from(text);
    return chars.length>280?chars.slice(0,280).join("")+"…":text;
  }
  function conclusionCard(v) {
    const c=v.conclusion;
    if (!c || S.tab!=="talk") return "";
    const names=ids=>esc(ids.map(id=>memName(id)).join(L("、",", ")));
    const note=(ids,label)=>ids.length?`<div class="warn">${label} · ${names(ids)}</div>`:"";
    const group=(key,label)=>{
      const items=c[key];
      if (!items.length) return "";
      const list=xs=>`<ul>${xs.map(t=>`<li>${inline(t)}</li>`).join("")}</ul>`;
      const brief=items.slice(0,2).map(t=>t.length>90?t.slice(0,90)+"…":t), more=items.length>2||items.some(t=>t.length>90);
      return `<div><h3>${label}${c.draft.includes(key)?muted(L("草案","draft")):""}</h3>${list(brief)}
        ${more?`<details data-fold="conclusion-${key}"><summary>${L("看全部 "+items.length+" 条","All "+items.length)}</summary>${list(items)}</details>`:""}</div>`;
    };
    const ballot=c.ballots?.find(b=>b.version===v.plan_version);
    const tally=ballot?[...["agree","amend","dissent"].filter(k=>ballot[k]).map(k=>T("v_"+k)+" "+ballot[k]),
      ballot.excluded&&L("未计入 ","Excluded ")+ballot.excluded].filter(Boolean).join(" · "):"";
    const proposals=v.results.filter(r=>r.phase==="propose"&&r.ok&&r.data?.status!=="blocked"&&r.identity);
    const ready=!!c.summary, [,tone,label]=status(v);
    const summary=c.summary||L("没有收到有效的最终摘要。请结合讨论记录核对草案。","No valid wrap-up summary was received. Review the discussion and treat any draft as provisional.");
    const excerpt=shortSummary(summary);
    const alerts=[note(c.absent,L("缺席","Absent")),note(c.blocked,L("遇到阻碍","Reported a blocker")),note(c.unchecked,L("同意但未写核对依据","Agreed without describing checks"))].filter(Boolean).join("");
    const groups=[group("open_disagreements",L("异议与取舍","Disagreements")),group("to_verify",L("待核验","To verify")),group("verified_by",L("核对记录","Verification"))].filter(Boolean).join("");
    return `<section class="conclusion">
      <h2>${ready?L("结论","Conclusion"):L("收尾未确认","Wrap-up unconfirmed")}${ready&&tone!=="ok"?`<span class="${tone}">${esc(label)}</span>`:""}</h2>
      <p class="takeaway">${esc(excerpt)}</p>
      <div class="row">${v.files.conclusion?`<a class="primary" href="${tabLink(v,"result")}">${L("阅读完整结论","Read conclusion")}</a>`:""}
        ${ready?button("copySummary",L("复制","Copy"),"btn"):""}
        ${excerpt!==summary?button("expandSummary",L("展开摘要","Expand summary"),"link",'aria-expanded="false"'):""}
        ${muted([L(c.proposals+" 份提案",count(c.proposals,"","proposal")),tally].filter(Boolean).join(" · "))}</div>
      ${proposals.length?details(L("提案型号、思考强度与来源","Proposal models, effort & sources"),
        proposals.map(r=>`<div class="proposalRow"><b class="who c${seatSlot(r.member)}">${esc(memName(r.member))}</b><span class="proposalSpec">${esc(replyModel(r))}</span></div>`).join(""),"authors"):""}
      ${alerts?`<div class="row alerts">${alerts}</div>`:""}${groups?`<div class="findings">${groups}</div>`:""}
    </section>`;
  }

  function banner(v) {
    const p=v.pending_human;
    if (v.phase==="done") return conclusionCard(v);
    if (v.phase==="cancelled") return "";
    if (v.running) return `<div class="live">${v.in_flight.map(x=>`<span class="c${seatSlot(x.member)}"><b class="who">${esc(memName(x.member))}</b> ${esc(x.fixing?T("fixing"):phaseName(x.phase)||x.phase_name)} <time data-since="${esc(x.since)}"></time></span>`).join("")||`<span>${L("正在推进讨论…","Discussion in progress…")}</span>`}</div>`;
    const actions=["reject","skip","answer","approve"].filter(k=>v.pending_id&&v.actions.includes(k));
    const manage=["revive","cancel"].filter(k=>canManage(v,k));
    const more=details(L("复制等价命令","Copy CLI commands"),
      replyCmds(v,[...(p?actions:["start"]),...manage]).map(cmdRow).join(""),"commands");
    const controls=manage.map(k=>button("decide",decisionLabel(k,p),"link "+(k==="cancel"?"bad":""),attr(k))).join("");
    if (!p) return `<section class="decide">${row(`<h2>${T("idle_title")}</h2>${gap}${controls}${button("start",decisionLabel("start"),"primary")}`)}${more}</section>`;
    const todo=p.kind==="approve_plan"?L("等待批准第 "+v.plan_version+" 版计划","Approve plan v"+v.plan_version):TM("kind",p.kind);
    const tasks=asArr(v.plan?.tasks);
    const text=str(p.text);
    return `<section class="decide"><h2>${esc(todo)}${tasks.length?muted(T("tasks_n",tasks.length)):""}</h2>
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
        body+=usageSummary(v)+number("addCalls",L("追加调用次数","Additional calls"),10)+`<p id="newBudget"></p>`;
      } else if (p.kind==="members") {
        body+=`<p>${L("将清除全部缺席标记并重新检查人数。","Clear all absences and recheck the quorum.")}</p>`;
      } else {
        if (p.kind==="escalation") {
          const choices={"":L("请选择","Choose a ruling"),A:v.mode==="work"?L("A · 采纳主持人方案并进入执行","A · Accept chair plan and execute"):L("A · 采纳主持人方案并收尾","A · Accept chair plan and finalize")};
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
    $("#bar").inert=$("main").inert=false;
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
      ${r?.identity?`<small class="modelLine">${esc(replyModel(r))}</small>`:""}
      <small>${esc(r?[r.time,durationText(r.elapsed),usageText(r.usage)].filter(Boolean).join(" · "):spec.sub)}</small>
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
    risk:L("风险与安全","Risk & security"),backups:L("配置备份","Backups"),appearance:L("外观与语言","Appearance"),
    updates:L("软件更新","Updates")
  });
  const scope = () => L("改动只用于新讨论。已有讨论保留原设置，重新加载时会采用更严格的安全限制。","Defaults apply to new topics. Overrides affect only the topic being created. Existing snapshots retain their settings, subject to stricter safety rules on reload.");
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
  const nameOf = id => memberName(id,draft.models[id]);
  function rosterName(id) {
    return nameOf(id)+(draft.models[id]?.interface==="magpie"?" · "+viaMagpie():"");
  }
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
  // Keep unsent text in this window only. Never persist a request to launch.
  let unsent=null, importRequest=0, pendingImport=null;
  function rememberDraft() {
    if (!form || saved?.page!=="new") return;
    unsent=form.title||form.brief_text||form.project_dir||!same(saved.settings,draft)?
      {fields:{...form,start:false},settings:draft,revision:saved.base_revision}:null;
    form=null;
  }
  function resetComposer() {
    unsent=null; pendingImport=null; importRequest++;
    form={title:"",project_dir:"",brief_text:"",start:false};
    draft=structuredClone(saved.settings);
    draft.chair_fallback??=[]; undoTeam=null;
  }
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
    const added=newDiscussionBrains();
    const fields=[L("名称","Name"),L("接入渠道","Connection"),modelLabel(),effortLabel(),quotaLabel(),L("角色","Roles"),""];
    const rows=Object.entries(draft.models).map(([id,m])=>{
      const who=`<div class="row">${avatar(id)}<div>${link("edit",nameOf(id),id)}${id.toLowerCase()!==nameOf(id).toLowerCase()?muted(id):""}</div></div>`;
      const roles=["brains","workers"].filter(k=>draft[k].includes(id)).map(k=>tag(roleLabel(k))).join(" ");
      return [who,esc(m.interface==="magpie"?viaMagpie():m.interface),esc(dict(m.model)?stagedLabel():m.model||L("跟随工具","CLI default")),
        link("edit",dict(m.effort)?stagedLabel():effort(m.effort),id),esc(m.max_calls??"∞"),
        enabled(m)?roles||muted("—"):muted(L("已停用","Disabled")),
        row(ib("edit","edit",L("编辑","Edit"),attr(id))+(creating()||saved.read_only?"":ib("clone","copy",L("复制模型","Duplicate model"),attr(id))))];
    });
    return `<div class="row"><h2>${L("模型清单","Model registry")}</h2>${muted(rows.length)}${gap}
      ${creating()?"":button("add",L("添加模型","Add model"),"primary",saved.read_only?"disabled":"","add")}</div>${table(fields,rows)}
      ${creating()?"":`<div class="row rosterHint"><span>${L("已选成员","Current brains")} · ${esc(activeIds("brains").map(nameOf).join(", ")||"—")}</span>${gap}<a href="#settings/roles">${L("调整成员与分工","Adjust roles")} ${icon("next")}</a></div>`}
      ${!creating()&&added.length>=2&&(!same(added,draft.brains)||draft.mode!=="discuss"||draft.workers.length)?
        row(button("onlyNewBrains",L("仅使用新成员","Discuss with new brains only"),"btn")+
        muted(L("先核对名单，再应用到草稿。","Check the roster before applying it."))):""}
      <small>${L("点击名称或思考强度即可编辑。兼任多个角色时共用调用额度。","Select a name or effort to edit. Dual roles share one call limit.")}</small>`;
  }
  const newDiscussionBrains = () => activeIds("brains").filter(id=>!Object.hasOwn(saved.settings.models,id));
  function onlyNewBrains(confirm) {
    const ids=newDiscussionBrains();
    if (creating()||ids.length<2) return;
    if (!confirm) {
      showDialog(L("仅使用新成员","Discuss with new brains only"),
        `<p>${esc(ids.map(nameOf).join(", "))}</p><p>${T("chair")} · ${esc(nameOf(ids[0]))}</p>
        <p>${L("草稿将切换为只讨论，清空助手名单，由主持人收尾。原有模型仍保留在清单中。自选执行者和审查人只保留仍在场的成员。","Switch the draft to discussion only, clear workers and let the chair wrap up. Existing models stay registered. Custom executor and reviewer lists keep only remaining participants.")}</p>`,
        button("cancel",no(),"btn")+gap+button("confirmBrains",L("应用到草稿","Apply to draft"),"primary"));
      return;
    }
    draft.brains=ids; draft.workers=[]; draft.mode="discuss";
    draft.chair=ids[0]; draft.chair_fallback=ids.slice(1); draft.finalizer="";
    normalizeRoles(); modal.close(); refreshConfig();
  }
  const participants = () => [...new Set([...draft.brains,...draft.workers])].filter(id=>enabled(draft.models[id]));
  const eligibleReviewers = () => participants().filter(id=>draft.brains.includes(id)||
    caps.models[id]?.capabilities.includes("write"));
  // 模板是独立的本机名册。只在草稿间复制角色，不复制连接、型号、权限或议题内容。
  let teams, undoTeam, teamRequest=0;
  const teamLabel = () => L("阵容模板","Saved teams");
  const teamFields = ["brains","workers","executors","chair","chair_fallback","finalizer","reviewers"];
  function currentTeam() {
    const {brains,workers,chair,chair_fallback=[],finalizer="",executors=null,reviewers="brains"}=draft;
    return structuredClone({brains,workers,executors,chair,chair_fallback,finalizer,reviewers});
  }
  function matchesTeam(roles) {
    const current=currentTeam();
    return teamFields.every(k=>same(roles[k],current[k]));
  }
  function unavailable(team) {
    return Object.entries(team.interfaces).filter(([id,iface])=>{
      const m=draft.models[id];
      return !Object.hasOwn(draft.models,id)||!enabled(m)||m.interface!==iface||m.max_calls===0;
    }).map(([id])=>id);
  }
  function teamDescription(roles) {
    const names=ids=>ids.map(id=>nameOf(id).toLowerCase()===id.toLowerCase()?nameOf(id):`${nameOf(id)} (${id})`).join(", ")||"—";
    return [[roleLabel("brains"),names(roles.brains)],[roleLabel("workers"),names(roles.workers)],
      [T("chair"),nameOf(roles.chair)],[L("候补主持人","Fallback chairs"),names(roles.chair_fallback)],
      [L("最终核验人","Final verifier"),roles.finalizer?nameOf(roles.finalizer):T("chair")],
      [roleLabel("executors"),roles.executors===null?L("默认全体","All by default"):names(roles.executors)],
      [L("审查人","Reviewers"),roles.reviewers==="brains"?L("所有讨论成员","All brains"):names(roles.reviewers)]]
      .map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  }
  function teamBar() {
    if (saved.read_only) return "";
    if (undoTeam&&(!matchesTeam(undoTeam.applied)||[...undoTeam.before.brains,...undoTeam.before.workers]
      .some(id=>!Object.hasOwn(draft.models,id)||!enabled(draft.models[id])))) undoTeam=null;
    const header=`<div class="row"><h2>${teamLabel()}</h2>${gap}
      ${undoTeam?button("undoTeam",L("撤销切换","Undo switch"),"link"):""}
      ${button("reloadTeams",L("刷新列表","Refresh list"),"link")}
      ${teams&&!teams.error?button("newTeam",L("保存为模板","Save as team"),"btn","","add"):""}</div>`;
    if (!teams||teams.error) return `<div class="teamBar">${header}<small class="warn">${esc(teams?.error||T("loading"))}</small></div>`;
    const cards=teams.teams.map((team,i)=>{
      const r=team.roles, missing=unavailable(team), current=!missing.length&&matchesTeam(r);
      const info=L(`${r.brains.length} 位讨论成员 · ${r.workers.length} 位助手`,`${r.brains.length} brains · ${r.workers.length} workers`);
      const title=missing.length?L("不可用，请检查成员","Unavailable members")+": "+missing.join(", "):
        L("套用到草稿","Apply to draft")+" · "+r.brains.map(nameOf).join(", ");
      return `<div class="teamCard${current?" current":""}">
        <button type="button" class="pickTeam" data-act="useTeam" ${attr(i)} title="${esc(title)}" aria-pressed="${current}" ${missing.length?"disabled":""}>
          <strong>${current?icon("check"):""}${esc(team.name)}</strong>
          <small>${esc(info)} · ${esc(T("chair"))} ${esc(nameOf(r.chair))}</small>
          ${missing.length?`<small class="warn">${esc(title)}</small>`:""}</button>
        ${ib("manageTeam","edit",L("管理模板","Manage team")+" · "+team.name,attr(i))}</div>`;
    }).join("");
    const hint=creating()?L("点击模板只切换本次议题的分工。","Select a team for this topic only."):
      L("点击模板套用到草稿。预览并保存后才会更改默认分工。","Select a team to change the draft. Review and save to change defaults.");
    return `<div class="teamBar">${header}${cards?`<div class="teamCards">${cards}</div>`:""}
      <small>${cards?hint:L("选好成员和分工后，保存为模板，下次一键切换。","Choose roles and save a team to switch to it later.")}</small></div>`;
  }
  async function reloadTeams() {
    const page=saved, request=++teamRequest;
    teams=null;
    if ($(".teamBar")) $(".teamBar").outerHTML=teamBar();
    try {
      const data=await post("settings/teams",{});
      if (page===saved&&request===teamRequest) teams=data;
    } catch(e) {
      if (page===saved&&request===teamRequest) teams={error:e.message};
    }
    if (page===saved&&request===teamRequest&&$(".teamBar")) $(".teamBar").outerHTML=teamBar();
  }
  async function useTeam(team) {
    if (team&&unavailable(team).length) throw Error(L("请检查模板中的成员。","Check unavailable team members."));
    const seq=S.route, before=currentTeam(), mode=draft.mode, request=++teamRequest;
    let roles=undoTeam?.before;
    if (team) {
      try {
        ({roles}=await post("settings/teams/resolve",{base_revision:saved.base_revision,
          teams_revision:teams.teams_revision,name:team.name,mode}));
      } catch(e) {
        if (seq!==S.route||request!==teamRequest) return;
        if (e.http===409) await reloadTeams();
        throw e;
      }
      if (seq!==S.route||request!==teamRequest||modal.open) return;
      if (!matchesTeam(before)||mode!==draft.mode||unavailable(team).length)
        throw Error(L("草稿已变化，请重新选择模板。","The draft changed. Select the team again."));
    }
    if (!roles||matchesTeam(roles)) return;
    undoTeam=team?{before,applied:roles}:null;
    for (const k of teamFields) draft[k]=structuredClone(roles[k]);
    refreshConfig();
    toast(team?L("已套用到草稿","Applied to draft")+" · "+team.name:L("已撤销切换","Switch undone"));
  }
  function editTeam(index) {
    const old=teams.teams[index], roles=currentTeam();
    const title=old?L("管理模板","Manage team"):L("保存为模板","Save as team");
    const body=`${input("teamName",L("模板名称","Team name"),old?.name||"",'required maxlength="48" autocomplete="off"')}
      ${old?`<h3>${L("原阵容","Saved team")}</h3><dl>${teamDescription(old.roles)}</dl>`:""}
      ${old&&matchesTeam(old.roles)?"":`<h3>${L("当前草稿","Current draft")}</h3><dl>${teamDescription(roles)}</dl>`}
      <small>${L("仅保存成员 ID 和分工。型号、强度和连接沿用模型清单，预算与审批策略保持不变。","Saves member IDs and roles only. Models, effort and connections follow the registry. Budgets and approval settings stay unchanged.")}</small>`;
    const actions=(old?button("deleteTeam",L("删除模板","Delete team"),"link bad",attr(index)):"")+gap+
      button("cancel",no(),"btn")+
      (old&&!matchesTeam(old.roles)&&!unavailable(old).length?button("renameTeam",L("仅改名","Rename only"),"btn",attr(index)):"")+
      button("saveTeam",old?(matchesTeam(old.roles)&&!unavailable(old).length?L("保存名称","Save name"):L("用当前阵容更新","Update from draft")):L("保存模板","Save team"),"primary",attr(index));
    showDialog(title,body,actions);
    $("#teamName").focus();
  }
  function confirmTeamDelete(index) {
    const team=teams.teams[index];
    showDialog(L("删除模板","Delete team"),`<b>${esc(team.name)}</b><p>${L("只删除这份模板。当前草稿、默认分工和历史议题都会保留。","Deletes this template only. The draft, default roles and existing topics stay unchanged.")}</p>`,
      button("cancel",no(),"btn")+gap+button("confirmTeamDelete",L("确认删除","Confirm deletion"),"primary",attr(index)));
  }
  async function writeTeam(index,action) {
    const remove=action==="confirmTeamDelete", rename=action==="renameTeam";
    const old=teams.teams[index],page=saved;
    const data={teams_revision:teams.teams_revision,base_revision:saved.base_revision,name:remove?old.name:val("teamName")};
    if (!remove) {
      if (!validate(modal)) return;
      if (!rename) checkRoles();
      if (!data.name) throw Error(L("请输入模板名称。","Enter a team name."));
      if (teams.teams.some(t=>t!==old&&t.name.toLowerCase()===data.name.toLowerCase()))
        throw Error(L("已有同名模板，请换个名称。","This name is already taken."));
      if (old) data.previous=old.name;
      data.roles=rename?old.roles:currentTeam();
      const missing=[...new Set([...data.roles.brains,...data.roles.workers])].filter(id=>
        !Object.hasOwn(saved.settings.models,id)||!enabled(saved.settings.models[id])||!enabled(draft.models[id])||draft.models[id].max_calls===0);
      if (missing.length) throw Error(L("请先保存并启用这些模型，检查额度","Save and enable these models and check their call limits")+": "+missing.join(", "));
    }
    const result=await commit("settings/teams/"+(remove?"delete":"save"),data);
    if (page!==saved) return;
    teams=result;
    modal.close();
    if ($(".teamBar")) refreshConfig();
    toast(remove?L("模板已删除","Team deleted"):L("模板已保存，默认分工未变","Team saved. Defaults unchanged."));
  }
  function rolesForm() {
    const d=draft, brains=activeIds("brains");
    const options=Object.fromEntries(brains.map(id=>[id,nameOf(id)]));
    const all=participants();
    const choices=["brains","workers","executors"].map(k=>`<div><h3>${roleLabel(k)}</h3>${Object.entries(d.models).map(([id,m],i)=>{
      const eligible=k==="executors"?all.includes(id):enabled(m);
      return check(k+i,rosterName(id),(d[k]??all).includes(id),`data-role="${k}" ${attr(id)} ${eligible?"":"disabled"}`);
    }).join("")}</div>`).join("");
    const order=d.chair_fallback||[];
    const remaining=brains.filter(id=>id!==d.chair&&!order.includes(id));
    return `<div class="row roleIntro"><span>${L("每个已启用的模型都能当大脑、力工或兼任。建议先选 2～3 位大脑。","Any enabled model can be a brain, a worker, or both. Start with 2–3 brains.")}</span>
      ${saved.read_only?"":`<a href="#settings/models/add">${L("接入其他模型","Connect another model")}</a>`}</div>
      <div class="grid roleChoices">${choices}</div>
      ${check("laborEnabled",L("讨论时允许大脑向力工求助","Allow brains to ask workers for help during discussion"),d.labor.enabled)}
      <small>${L("求助会额外调用模型。纯文本力工可分析和写作，修改文件需要相应权限。关闭求助时，力工仍可按权限执行任务。","Assistance uses extra calls. Workers can still take eligible tasks when this is off.")}</small>
      ${check("allExecutors",L("允许讨论成员和助手执行任务","Allow all brains and workers by default"),d.executors==null)}
      <small>${L("至少两名可用讨论成员。兼任共用额度。自选执行者时，工作模式至少需要一位可写成员。审查人另按审查名单确定。","At least two available brains. Dual roles share a budget. A custom list needs a writer in work mode. Reviewers are selected separately.")}</small>
      ${check("allReviewers",L("默认由所有讨论成员审查任务","Use all brains as task reviewers by default"),d.reviewers==="brains")}
      ${Array.isArray(d.reviewers)?`<div class="row">${eligibleReviewers().map((id,i)=>
        check("reviewers"+i,nameOf(id),d.reviewers.includes(id),`data-role="reviewers" ${attr(id)}`)).join("")}</div>
        <small>${L("可选讨论成员和有写权限的助手。任务执行者不能自审。","Choose brains or write-capable workers. Executors cannot review their own tasks.")}</small>`:""}
      <div class="grid">${select("chair",T("chair"),d.chair,options)}${select("finalizer",L("最终核验人","Final verifier"),d.finalizer,{"":T("chair"),...options})}</div>
      <h3>${L("候补主持人顺序","Chair succession")}</h3>
      ${order.map((id,i)=>row(`${i+1}. ${esc(nameOf(id))}${gap}${ib("up","up",L("上移","Move up"),attr(i)+(i?"":" disabled"))}
      ${ib("down","down",L("下移","Move down"),attr(i)+(i===order.length-1?" disabled":""))}${ib("remove","close",L("移除","Remove"),attr(i))}`)).join("")}
      ${remaining.map(id=>button("fallback",nameOf(id),"btn",attr(id),"add")).join("")}
      <small>${L("指定顺序用完后，按讨论成员名单顺延。","Remaining brains follow in roster order.")}</small>`;
  }
  const roundCalls=()=>activeIds("brains").length*(draft.critique?3:2)+1;
  function budgetHint() {
    const n=roundCalls(), limit=draft.max_calls, count=activeIds("brains").length;
    if (count<2) return muted(L("先选择至少两位可用讨论成员。","Choose at least two available participants."));
    return `<div class="row"><b>${L(`${count} 位成员，预计调用 ${n} 次`,`${count} brains · about ${n} calls including wrap-up`)}</b>${gap}
      ${link("roundLimit",L(`设为 ${n} 次`,`Set to ${n}`),1)}${link("roundLimit",L(`设为 ${2*n} 次`,`Set to ${2*n}`),2)}</div>
      ${limit&&limit<n?`<small class="warn">${L("按当前上限，可能在收尾前暂停。","This limit may pause the discussion before wrap-up.")}</small>`:""}
      <small>${L("重试、补交、求助和执行也占次数。用完会暂停，等你决定是否追加。每次价格可能不同。","Retries, repairs, worker requests and execution also count. At the limit the topic pauses for your decision. Prices per call vary.")}</small>`;
  }
  function retryField(key,label) {
    const n=draft[key]??1, choices={0:L("关闭","Off"),1:L("1 次","Once"),2:L("2 次","Twice"),3:L("3 次","3 times")};
    if (!Object.hasOwn(choices,n)) choices[n]=L("沿用原值 ","Keep existing ")+n;
    return select(key,label,n,choices);
  }
  function defaultsForm() {
    const d=draft, discuss=d.mode==="discuss";
    const help=discuss?L("只协商，不执行任务。","Discussion only. No tasks will run."):
      d.policy==="auto"?L("达成共识后可直接修改文件，遇到异常仍会暂停。","Consensus can trigger file changes without approval. Exceptions can still pause execution."):
      d.policy==="strict"?L("批准计划后，每个任务开始执行前也需确认。","Approve the plan and each task before execution."):
      L("批准计划后，执行者可以修改项目文件。","Executors may edit project files after plan approval.");
    return `<div class="grid">${select("mode",L("运行模式","Mode"),d.mode,I18N[lang].mode)}
      ${select("policy",L("审批策略","Approval"),d.policy,I18N[lang].policy,discuss?"disabled":"")}</div><small>${help}</small>
      <div class="grid">${number("max_calls",L("本议题最多调用几次","Call limit per topic"),d.max_calls)}${number("max_parallel",L("最大并发","Max parallel calls"),d.max_parallel)}</div>
      <div id="budgetHint" class="rosterHint" aria-live="polite">${budgetHint()}</div>
      <div class="grid">${retryField("call_retries",L("临时失败后自动重试","Automatic retries per request"))}${retryField("invalid_json_retries",L("回答格式出错时允许补交","Format repairs per reply"))}</div>
      <small>${L("执行任务不会因接口故障自动重做。旧会话失效时，可能额外新开一次会话，也占预算。","A connection failure will not rerun an execution task. An expired session may trigger one extra fresh session within the budget.")}</small>
      <div class="grid">
      ${check("critique",T("step_critique"),d.critique)}${input("critique_peers",L("每人评审的方案数","Proposals per reviewer"),d.critique_peers,
        `pattern="all|[1-9][0-9]*" placeholder="${L("自动","Auto")}" ${d.critique?"":"disabled"}`)}</div>
      ${d.critique?`<small>${L("留空为自动。不超过 4 份提案时，大家互相评审。超过 4 份时，每人默认评 2 份。也可填正整数或 all（全部）。","Leave blank for automatic review. Each brain reviews all other proposals for up to 4 submissions, then 2 each. Enter a positive number or all to override.")}</small>`:""}
      ${creating()?"":input("team_name",L("团队名称","Team name"),d.team_name)}`;
  }
  function settingsContent() {
    switch(S.tab) {
      case "backups": return saved.read_only?muted(L("当前只读，无法浏览本机备份。","Backups are unavailable in read-only mode.")):'<div id="backupList" aria-live="polite">'+T("loading")+'</div>';
      case "roles": return teamBar()+rolesForm();
      case "defaults": return defaultsForm();
      case "connections": return connectionsPage();
      case "risk": return `<p>${L("公开默认规则对代理渠道发出警告。本机禁止规则优先，网页不能解除。","Public defaults warn about proxy routes. Local blocks take precedence and cannot be removed here.")}</p>
        <div class="grid"><div><h3>${T("warnings")}</h3>${pretty(draft.risk.warn)}</div><div><h3>${L("本机禁止","Local blocks")}</h3>${pretty(draft.risk.block)}</div></div>
        <small>${L("桌面版在独立 Windows 窗口填写密钥。网页只填变量名。脚本、可执行文件和密钥路径无法在网页中编辑。","Use the native Windows prompt for keys. Web forms accept variable names only. Scripts, executables and credential paths cannot be edited here.")}</small>`;
      case "appearance": return `<div class="grid"><div><h3>${L("颜色主题","Color theme")}</h3>
        <small>${L("当前：","Current: ")}${theme()==="dark"?L("深色","Dark"):L("浅色","Light")}</small>
        <div class="row">${button("theme",theme()==="dark"?L("切换为浅色主题","Switch to light theme"):L("切换为深色主题","Switch to dark theme"),"btn","",theme()==="dark"?"light":"dark")}</div></div>
        <div><h3>${L("界面语言","Interface language")}</h3>
        <small>${L("当前：简体中文","Current: English")}</small>
        <div class="row">${button("lang",L("Switch to English","切换为简体中文"),"btn")}</div></div></div>`;
      default: return modelsTable();
    }
  }
  let updateState, updateSeq=0, updateTimer;
  function updatePanel(u) {
    if (!u) return muted(T("loading"));
    const messages={
      idle:L("尚未检查","Not checked yet"),
      checking:L("正在检查正式版…","Checking stable releases…"),
      downloading:L("正在下载并校验…","Downloading and verifying…"),
      current:L("当前已是最新可用版本。","You have the latest available version."),
      available:L("有新版可用。","An update is available."),
      ready:L("已校验。请从托盘退出工作台，再打开原目录的 gosanke.exe。使用 Start.cmd 时请先关闭启动窗口。","Verified. Quit from the tray and reopen the original gosanke.exe. For Start.cmd, close its console before restarting."),
      installed:L("已切换版本。","Version switched."),
      rollback:L("下次启动将回到上一版，自动更新已关闭。","The previous version will open next time. Automatic updates are off."),
      cancelled:L("已取消切换，自动更新已关闭。","Switch cancelled. Automatic updates are off."),
      failed_start:L("新版未能启动，已保留可用版本并关闭自动更新。","Startup failed. Kept a working version and disabled automatic updates."),
      unpublished:L("暂时没有可公开访问的正式版。","No publicly accessible stable release yet."),
      no_package:L("正式版缺少 Windows x64 便携包。","This release has no Windows x64 portable package."),
      invalid:L("更新信息或压缩包无效，未切换版本。","Invalid release details or archive. Version unchanged."),
      integrity:L("文件大小或 SHA-256 校验失败，已拒绝更新。","Size or SHA-256 mismatch. Update rejected."),
      offline:L("无法连接 GitHub，稍后可重试。","Cannot reach GitHub. Try again later."),
      rate_limit:L("GitHub 暂时限制了检查次数。可以去发布页手动下载。","GitHub rate limit reached. You can still visit the releases page."),
      denied:L("GitHub 拒绝访问。请核对网络访问权限。","GitHub denied access. Check your network permissions."),
      service:L("GitHub 服务暂时异常，请稍后再试。","GitHub is temporarily unavailable. Please retry later."),
      busy:L("另一份工作台正在更新，请稍后重试。","Another workbench is updating. Try again later."),
      storage:L("请检查更新目录权限、可用空间和文件。","Check the update folder, permissions and free space."),
      changed:L("版本信息已变化，请重新检查。","Release changed. Check again.")
    };
    const heading=`<div class="row"><h2>gosanke ${esc(u.current)}</h2>${gap}${tag(L("更新通道 · 正式版","Stable channel"))}</div>`;
    if (!u.supported) return heading+`<p>${u.status==="storage"?messages.storage:L("自动更新适用于 Windows x64 安装版和便携版。源码、pip 安装和隔离模式不会自动更新。","Automatic updates are available for the Windows x64 installer and portable ZIP. Source, pip and isolated copies remain unchanged.")}</p>`;
    if (u.stale) return heading+`<p>${L("已在另一个窗口切换版本。请关闭此窗口，从原目录重新启动。","Another window switched versions. Close this window and restart from the original folder.")}</p>`;
    const act=(key,label,cls="btn")=>button("updateAction",label,cls,attr(key)+(u.busy?" disabled":""));
    const when=u.checked?new Date(u.checked*1000).toLocaleString(lang):"—";
    const retryAt=u.retry_at?new Date(u.retry_at*1000).toLocaleString(lang):"";
    const manual=["offline","service","denied","rate_limit","no_package","invalid","integrity"].includes(u.status);
    return heading+`<p role="status">${esc(messages[u.status]||messages.idle)}</p>
      ${retryAt?`<p>${L("可再次检查的时间","Check again after")} · ${esc(retryAt)}</p>`:""}
      ${manual?cmdRow([L("复制发布页网址","Release page"),"https://github.com/xtsccw-coder/gosanke/releases/latest"]):""}
      <small>${L("上次检查","Last check")} · ${esc(when)}${u.latest?" · "+L("最新正式版","Latest release")+" "+esc(u.latest):""}</small>
      <div class="row updateActions">${u.pending?tag(L("待切换","Pending")+" "+u.pending)+act("cancel",L("取消切换","Cancel switch")):
        act("check",L("检查更新","Check for updates"))+
        (u.status==="available"?act("download",L("下载并在下次启动时更新","Download for next start"),"primary"):"")+
        (u.previous?act("rollback",L("下次启动切换至 ","Switch on next start to ")+u.previous):"")}</div>
      <hr><div class="row"><h3>${L("自动更新","Automatic updates")}</h3>${tag(u.auto?L("已开启","On"):L("已关闭","Off"))}${gap}
      ${u.auto?act("disable",L("关闭自动更新","Turn off")):!u.pending?act("enable",L("开启自动更新","Turn on")):""}</div>
      <p>${L("开启后，启动工作台时每 24 小时最多检查一次。有新版就后台下载并核对 SHA-256，下次启动时切换。保留旧版和个人设置，不中断后台任务。","When enabled, the workbench checks at launch at most once every 24 hours. New releases download in the background and pass a SHA-256 check before switching on the next launch. Earlier versions, settings and running tasks are kept.")}</p>
      <small>${L("更新来源为 GitHub 上的 xtsccw-coder/gosanke。检查和下载不会上传议题、配置或模型密钥。","Updates come from xtsccw-coder/gosanke on GitHub. No topics, settings or model credentials are uploaded.")}</small>`;
  }
  async function refreshUpdates(action="") {
    clearTimeout(updateTimer);
    const seq=++updateSeq;
    const body=action==="download"?{action,version:updateState.latest}:{action};
    const data=action?await post("updates",body):await api("/api/v1/updates");
    if (seq!==updateSeq) return;
    updateState=data;
    const panel=$("#updatePanel"), badge=$("#updateBadge");
    if (panel) panel.innerHTML=updatePanel(data);
    if (badge) {
      badge.hidden=!data.pending&&data.status!=="available"&&data.status!=="failed_start";
      badge.textContent=data.pending?L("待重启","Restart"):data.status==="failed_start"?L("已回退","Restored"):L("有新版","Update");
    }
    if (data.busy) updateTimer=setTimeout(()=>refreshUpdates().catch(report),1200);
  }
  function settingsPage() {
    const nav=`<nav class="index" aria-label="${settingsLabel()}">${Object.entries(sections()).map(([k,label])=>`<a ${S.tab===k?'aria-current="page"':""} href="#settings/${k}">${label}</a>`).join("")}</nav>`;
    const updates=S.tab==="updates";
    $("#view").innerHTML=`<div class="settings">${nav}<div class="sheet"><header><h1>${sections()[S.tab]}</h1>${updates?"":`<p>${scope()}</p>`}</header>
      ${updates?`<section id="updatePanel" aria-live="polite">${updatePanel(updateState)}</section>`:`
      ${saved.read_only?`<p class="warn">${L("隔离模式未指定本机配置文件，无法保存。","No local settings file in isolated mode. Saving is disabled.")}</p>`:""}
      <section id="config">${settingsContent()}</section>${riskSummary(saved)}`}</div>
      ${updates?"":`<div class="saveBar"><span id="dirty"></span>${unsent?`<a href="#new">${L("返回讨论草稿","Return to draft")}</a>`:""}${gap}${button("discard",L("放弃修改","Discard"),"btn")}${button("previewSave",L("预览并保存","Review & save"),"primary",saved.read_only?"disabled":"")}</div>`}</div>`;
    if (updates) { refreshUpdates().catch(report); return; }
    if ($("#backupList")) loadBackups();
    dirty();
  }
  function dirty() {
    const node=$("#dirty");
    if (!node) return;
    const changed=Object.keys(patch()).length>0;
    node.textContent=changed?L("有未保存的修改","Unsaved changes"):L("已与本机设置同步 · config.local.json","In sync with config.local.json");
    node.closest(".saveBar").classList.toggle("changed",changed);
  }
  function checkRoles() {
    if (activeIds("brains").length<2) throw Error(L("至少需要两名有可用额度的讨论成员。","At least two brains need available calls."));
  }
  function normalizeRoles() {
    const available=activeIds("brains");
    if (draft.executors!=null) {
      const all=participants();
      draft.executors=draft.executors.filter(id=>all.includes(id));
    }
    if (Array.isArray(draft.reviewers)) {
      const eligible=eligibleReviewers();
      draft.reviewers=draft.reviewers.filter(id=>eligible.includes(id));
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
    const input=$("#config").contains(document.activeElement)?document.activeElement.id:"";
    const folds=$$("#config details[open]").map(x=>x.dataset.fold);
    $("#config").innerHTML=creating()?newConfig():settingsContent();
    if (creating()) showCurrentMode();
    $$("#config details").forEach(x=>x.open=folds.includes(x.dataset.fold));
    scroll.scrollTop=y;
    if (input) document.getElementById(input)?.focus({preventScroll:true});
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
      const aria=`aria-label="${esc((key==="model"?modelLabel():effortLabel())+(label?" · "+label:""))}"`;
      return key==="model"?input(id,label,value,'list="catalog" autocomplete="off" '+aria):
        select(id,label,value??"",Object.fromEntries(caps.efforts.map(x=>[x,effort(x)])),aria);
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
      if (edit.wizard&&!value) delete obj[k];
      else if (value||Object.hasOwn(obj,k)) obj[k]=value;
    }
    return obj;
  }
  const remote = iface => ["magpie","openai-api","anthropic-api"].includes(iface);
  const officialNotice=()=>L("使用 Antigravity 或 Claude Code 订阅时，请登录官方客户端。不要使用反向代理（反代）或向他人提供登录凭据。","For Antigravity or Claude Code subscriptions, sign in through the official client. Do not relay subscription requests through a reverse proxy or share login credentials with third parties.");
  const providers = () => ({
    "openai-api":["OpenAI API",L("Chat Completions 或兼容服务","Chat Completions or compatible services"),"https://api.openai.com/v1","OPENAI_API_KEY"],
    "anthropic-api":["Anthropic API",L("Messages 或兼容服务","Messages or compatible services"),"https://api.anthropic.com","ANTHROPIC_API_KEY"],
    "magpie":[L("magpie 中转站","magpie gateway"),L("填写中转站地址和具体型号的完整线路名","Enter the gateway address and the full route for a specific model"),"http://127.0.0.1:3425",""],
    "claude-cli":["Claude Code",L("已登录的 claude 命令行","Signed-in claude CLI")],
    "codex-cli":["Codex",L("通过 codex exec 直接运行","Run directly with codex exec")],
    "agy":["Google Antigravity",L("仅使用经过签名验证的 agy","Google-signed agy only")]
  });
  const wizardSteps = step => `<ol class="wizardSteps">${[L("选接口","Interface"),L("配模型","Model & roles"),L("核对","Review")].map((label,i)=>
    `<li ${step===i+1?'aria-current="step"':""} class="${step>i?"reached":""}"><span>${i+1}</span>${label}</li>`).join("")}</ol>`;
  function chooseProvider(copyId="",resume=null) {
    if (creating()||saved.read_only) return;
    const list=providers();
    const choices=keys=>`<div class="providerList">${keys.map(k=>`<button type="button" data-act="provider" ${attr(k)}>
      <strong>${list[k][0]}</strong><small>${list[k][1]}</small><code>${k}</code>${icon("next")}</button>`).join("")}</div>`;
    edit={copyId,resume};
    showDialog(copyId?L("复制模型","Duplicate model"):L("添加模型","Add model"),wizardSteps(1)+
      (copyId?`<p>${L("复制自","Based on")} ${esc(nameOf(copyId))} · ${L("不会复制地址、密钥或工具权限。","Endpoints, credentials and tool permissions are not copied.")}</p>`:"")+
      `<h3>${L("文字接口","Text interfaces")}</h3><small>${L("可以讨论和写文本，不能直接修改项目。","Discuss and write text without changing project files.")}</small>
      ${choices(["openai-api","anthropic-api","magpie"])}
      ${copyId?"":button("mpOpen",L("从 magpie 中转站选择具体型号","Choose models via the local magpie gateway"),"btn mpOpen","","search")}
      ${copyId?"":button("ollamaOpen",L("从本机 Ollama 选择型号（无需密钥）","Choose Ollama models without an API key"),"btn mpOpen","","search")}
      <h3>${L("本机命令行","Local CLIs")}</h3><small>${L("需要安装并登录相应工具。可读写文件、运行命令，请使用可信项目。","Install and sign in to the tool. It may read and edit files and run commands. Use trusted projects only.")}</small>
      <p>${officialNotice()}</p>
      ${choices(["claude-cli","codex-cli","agy"])}`,gap+button("cancel",no(),"btn"),true);
  }
  // The directory only lists routes. Each checked row becomes one independent, exact-model member.
  const ollamaURL="http://127.0.0.1:11434/v1";
  const ollamaNote=()=>L("只读取这台电脑的 Ollama 型号列表，不下载模型。已排除明确标为云端的条目。请在 Ollama 中确认实际运行位置，本机地址也可能转发到云端。","Reads the local Ollama library without downloading models. Known cloud entries are excluded. Check where each model runs. A local service can still forward requests to the cloud.");
  const catalogMember=(model,ollama)=>({model,display:model,enabled:true,...(ollama?
    {interface:"openai-api",allow_empty_key:true,base_url:ollamaURL}:{interface:"magpie",base_url:providers().magpie[2]})});
  async function openMagpie(ollama=false) {
    const previous=$("#mpList")&&modal.open&&edit?.ollama===ollama?new Map(mpSelection().map(e=>[e.m.model,e.roles])):new Map();
    const view=edit={ollama};
    showDialog(ollama?L("从本机 Ollama 选择型号","Choose Ollama models"):L("从 magpie 中转站选择型号","Choose models via magpie"),
      `<div id="mpForm"><p>${L("每行对应一个具体型号和线路。可选择多个型号，分别指派为大脑、力工或兼任。","Each row is one member. Select Brain, Worker or both for one or more models.")}</p>
      <div class="row"><code>${esc(ollama?ollamaURL:providers().magpie[2])}</code>${gap}${link(ollama?"ollamaOpen":"mpOpen",L("重新读取","Reload"),"")}</div>
      <small>${ollama?ollamaNote():L("只读本机目录，不发送议题或密钥。自定义地址请用手动填写。","Reads the local catalog without topic data or personal keys. Enter custom endpoints manually.")}</small>
      ${ollama?"":`<p>${officialNotice()}</p>`}
      <div id="mpBody" aria-live="polite">${T("loading")}</div></div><div id="mpReview" hidden></div>`,
      (ollama?"":button("mpManual",L("手动填写","Enter manually"),"link"))+gap+button("cancel",no(),"btn")+
      button("mpReview",L("下一步 · 核对","Next · Review"),"primary","disabled"));
    let data;
    try { data=await post(ollama?"models/ollama":"models/magpie",{}); }
    catch(e) {
      if (view!==edit||!modal.open||!$("#mpBody")) return;
      $("#mpBody").replaceChildren();
      if (ollama) {
        $("#mpBody").textContent=L("请先启动 Ollama，在本机准备好文字模型，再点「重新读取」。也可以返回上手指南看免费演示。","Start Ollama, install a text model and reload. You can also try the free demo.");
        return;
      }
      throw e;
    }
    if (view!==edit||!modal.open||!$("#mpBody")) return;
    view.url=data.base_url;
    view.rows=data.entries;
    const existing=new Set(Object.values(draft.models).filter(m=>m.interface===(ollama?"openai-api":"magpie")&&
      (m.base_url||view.url).replace(/\/+$/,"")===view.url).map(m=>m.model));
    $("#mpBody").innerHTML=`<div class="mpSearch">${icon("search")}<input type="search" id="mpSearch"
      aria-label="${L("搜索型号或线路","Search models or routes")}" placeholder="${L("搜索型号或线路","Search models or routes")}"></div>
      <div class="mpLine mpHeader"><b id="mpCount"></b><b>${L("大脑","Brain")}</b><b>${L("力工","Worker")}</b></div>
      <div id="mpList">${view.rows.map(({model,blocked,risks},i)=>{
        const known=existing.has(model);
        const mark=blocked?L("本机禁止","Blocked"):known?L("已登记","Registered"):risks.length?L("风险提示","Warning"):"";
        const boxes=["brains","workers"].map(k=>`<label><input type="checkbox" data-role="${k}"
          aria-label="${esc(model+" · "+roleLabel(k))}" ${blocked||known?"disabled":previous.get(model)?.includes(k)?"checked":""}></label>`).join("");
        return `<div class="mpLine" data-index="${i}"><div><code>${esc(model)}</code> ${mark?`<span class="tag ${blocked?"bad":known?"":"warn"}">${mark}</span>`:""}</div>${boxes}</div>`;
      }).join("")}</div><p id="mpEmpty">${L("没有匹配的型号。可更换关键词或手动填写。","No matches. Change the search or enter a model manually.")}</p>
      <small>${L("按完整型号固定线路。网页新增成员只处理文字。建议先用 2～3 位讨论成员，助手按需添加。","Uses exact route IDs. New members are text-only. Start with 2–3 brains and add workers as needed.")}</small>`;
    view.footer=$("footer",modal).innerHTML;
    if (ollama&&!view.rows.length) $("#mpEmpty").textContent=L("未发现本机型号，请在 Ollama 中准备文字模型后重新读取。","No local models found. Install a text model in Ollama and reload.");
    filterMagpie();
    $("#mpSearch").focus();
  }
  function filterMagpie() {
    const query=val("mpSearch").toLowerCase();
    let visible=0, selected=0;
    for (const row of $$("#mpList .mpLine")) {
      row.hidden=!edit.rows[row.dataset.index].model.toLowerCase().includes(query);
      if (!row.hidden) visible++;
      if ($("input:checked",row)) selected++;
    }
    $("#mpEmpty").hidden=!!visible;
    $("#mpCount").textContent=L(`显示 ${visible} 个型号 · 已选 ${selected}`,`${visible} shown · ${selected} selected`);
    $('[data-act="mpReview"]').disabled=!selected;
  }
  function mpSelection() {
    const used=new Set([...Object.keys(draft.models),...Object.keys(saved.settings.models)].map(k=>k.toLowerCase()));
    let n=1;
    return $$("#mpList .mpLine").flatMap(row=>{
      const roles=$$("input:checked:enabled",row).map(el=>el.dataset.role);
      if (!roles.length) return [];
      const prefix=edit.ollama?"ollama":"magpie";
      while (used.has(prefix+n)) n++;
      const model=edit.rows[row.dataset.index].model;
      return [{id:prefix+n++,roles,m:catalogMember(model,edit.ollama)}];
    });
  }
  async function reviewMagpie() {
    const view=edit, entries=mpSelection();
    if (!entries.length) return;
    const checks=[];
    for (const {id,m} of entries) {
      checks.push(await post("models/validate",{mid:id,model:m,base_revision:saved.base_revision}));
      if (view!==edit||!modal.open||!$("#mpList")) return;
    }
    if (!same(entries,mpSelection())) throw Error(L("选择已变化，请重新核对。","Selection changed. Review again."));
    view.entries=entries;
    view.checks=checks;
    const blocked=checks.some(c=>c.risk_blocks.length);
    const brains=activeIds("brains").length+entries.filter(e=>e.roles.includes("brains")).length;
    $("#mpForm").hidden=true;
    $("#mpReview").hidden=false;
    $("#mpReview").innerHTML=`<h3>${L("核对型号与分工","Review models and roles")}</h3><code>${esc(view.url)}</code>
      ${table([L("成员 ID","Member ID"),modelLabel(),L("角色","Roles")],entries.map(({id,m,roles})=>
        [id,esc(m.model),roles.map(roleLabel).join(" · ")]))}
      ${checks.map(c=>riskSummary(c)).join("")}
      <p>${L("每个型号单独记账。型号下线时不会自动改用其他线路。加入草稿后可分别修改名称和额度。","Each model has separate accounting. Unavailable routes never switch automatically. Edit names and limits in the draft.")}</p>
      ${brains>3?`<p class="warn">${L(`含已有成员共 ${brains} 位讨论成员，建议先选 2～3 位。`,`${brains} brains including current members. Consider starting with 2–3.`)}</p>`:""}
      ${entries.some(e=>e.roles.includes("workers"))&&!draft.labor.enabled?muted(L("讨论时求助当前关闭。可在“成员与分工”中开启。","Worker assistance is off. Enable it under Roles & chair.")):""}`;
    $("footer",modal).innerHTML=button("mpBack",L("上一步","Back"),"btn")+gap+button("cancel",no(),"btn")+
      button("mpApply",L("加入草稿","Add to draft"),"primary",blocked?"disabled":"");
    $(".dialogBody",modal).scrollTop=0;
  }
  function applyMagpie() {
    if (!edit.entries||edit.checks.some(c=>c.risk_blocks.length)||!same(edit.entries,mpSelection())) return;
    edit.entries.forEach(({id,m,roles},i)=>{
      draft.models[id]=m;
      caps.models[id]={capabilities:edit.checks[i].capabilities};
      roles.forEach(k=>role(k,id,true));
    });
    normalizeRoles(); modal.close(); refreshConfig();
    toast(L("已按型号加入草稿，请预览并保存。","Models added to draft. Review and save to finish."));
  }
  function nextModelId(iface) {
    const used=new Set([...Object.keys(draft.models),...Object.keys(saved.settings.models)].map(k=>k.toLowerCase()));
    const stem=iface.replaceAll("-","_");
    let i=1;
    while (used.has(stem+i)) i++;
    return stem+i;
  }
  function editModel(id,copy=false,iface="") {
    const wizard=!!iface;
    const previous=wizard&&edit?.resume?.state.iface===iface?edit.resume:null;
    if (previous) {
      edit=previous.state;
      $(".dialogBody",modal).replaceChildren(...previous.nodes);
      $("footer",modal).innerHTML=setupFooter(false);
      $(".dialogBody",modal).scrollTop=0;
      $("#display").focus();
      return;
    }
    const originalModel=draft.models[id];
    const source=wizard?{interface:iface,enabled:true,...(copy&&originalModel.interface===iface?
      {model:originalModel.model,effort:originalModel.effort,max_calls:originalModel.max_calls}:{})}:originalModel;
    const original=!!id&&!copy;
    const persisted=original&&Object.hasOwn(saved.settings.models,id);
    const provider=providers()[iface];
    edit={id:original?id:"",savedId:persisted?id:"",model:source.model??"",effort:source.effort??"",
      wizard,copyId:copy?id:"",iface};
    if (iface==="magpie") edit.effort="";
    const title=original?L("编辑模型","Edit model")+" · "+nameOf(id):copy?L("复制模型","Duplicate model"):L("添加模型","Add model");
    const fixed=original?"disabled":"";
    const legacy=id.includes(":")&&!copy;
    const localOllama=source.allow_empty_key&&source.base_url===ollamaURL;
    const locked=creating()||original&&!!(source.api_key_env||source.use_desktop_key||localOllama);
    const native=wizard&&saved.native_keys&&["openai-api","anthropic-api"].includes(iface);
    const body=`${wizard?wizardSteps(2)+`<div class="row"><h3>${provider[0]}</h3>${tag(iface)}</div>`:""}
      <div class="grid">${input("display",L("显示名称","Display name"),source.display,'placeholder="'+L("可选","Optional")+'"')}
      ${input("mid",L("模型 ID","Model ID"),wizard?nextModelId(iface):edit.id,`required maxlength="32" pattern="[a-zA-Z0-9][a-zA-Z0-9_\\-]{0,31}" ${fixed}`)}</div>
      ${wizard?`<input type="hidden" id="interface" value="${iface}"><small>${L("ID 用于区分成员，可保留自动生成的值。下方的型号才是服务商提供的名称。","Keep the generated ID or choose a unique one. The model below is the provider’s model name.")}</small>`:
        select("interface",ifaceLabel(),source.interface,Object.fromEntries(Object.keys(caps.interfaces).map(i=>[i,i])),fixed)+
        muted(L("要更换接口，请在全局设置复制模型。","Duplicate the model in Settings to change interfaces."))}
      <div id="remote" ${remote(source.interface)?"":"hidden"}>
      ${input("url",L("接口地址","Base URL"),wizard?(copy?"":provider[2]):source.base_url,locked&&!copy?"disabled":"")}
      ${wizard&&remote(iface)?`<small>${iface==="openai-api"?L("通常以 /v1 结尾，程序会追加 /chat/completions。","Usually ends in /v1. The client appends /chat/completions."):L("只填基础地址，程序会追加 /v1/messages。","Enter the base URL. The client appends /v1/messages.")}</small>`:""}
      ${native?check("useDesktopKey",L("用 Windows 加密保存密钥（推荐）","Save with Windows encryption (recommended)"),true):""}
      <small id="keyGuide" ${native||source.use_desktop_key?"":"hidden"}>${L("先保存模型，再到“接口与连接”填写密钥。只在弹出的 Windows 窗口粘贴密钥。","Save the model first, then go to Connections. Paste the key only in the Windows prompt.")}</small>
      ${localOllama?muted(ollamaNote()):""}
      <div id="envEntry" ${native||source.use_desktop_key||localOllama?"hidden":""}>
      ${input("env",L("密钥环境变量名","Key environment variable"),wizard?(copy?"":provider[3]):source.api_key_env,`pattern="[A-Za-z_][A-Za-z0-9_]*" autocomplete="off" ${creating()||native||source.use_desktop_key?"disabled":""}`)}
      ${iface==="magpie"?muted(L("本机 magpie 默认可留空。网页新增的 magpie 仅处理文字。","Leave blank for default local magpie. New magpie entries are text-only.")):""}
      <small>${L("只填变量名，请勿输入密钥。已有密钥不能改绑地址。","Enter a variable name only. Existing keys cannot be redirected.")}</small></div></div>
      <datalist id="catalog"></datalist><div id="modelFields">${stageFields("model")}</div>
      ${persisted?row(link("refresh",L("刷新已保存的型号","Refresh saved models"),id)+link("check",L("检查已保存的连接","Check saved connection"),id)):""}
      <small id="catalogStatus" aria-live="polite"></small><small id="modelHint"></small>
      <div id="effortFields" ${iface==="magpie"?"hidden":""}>${stageFields("effort")}</div>
      ${wizard?muted(iface==="magpie"?L("文字接口不发送思考强度。","Text-mode magpie omits effort."):
        L("强度不确定时选默认。切换到按阶段设置后，留空的阶段沿用默认值。","Leave effort at Default if unsure. Blank stages inherit the default.")):""}
      <button type="button" class="link" data-act="match" id="matchModel"></button><div id="probe" aria-live="polite"></div>
      ${number("limit",L("单个议题最多调用（留空不限）","Calls per topic (blank for unlimited)"),source.max_calls,0)}
      ${wizard?`<h3>${L("参与方式","Participation")}</h3>`:""}
      ${row(check("enabled",L("启用","Enabled"),enabled(source))+["brains","workers"].map(k=>check("edit"+k,roleLabel(k),original&&draft[k].includes(id))).join(""))}
      ${wizard?muted(L("讨论成员提案和表决，助手按需查资料或执行任务。可兼任，留空则只保存模型。","Brains deliberate. Workers help on request. Choose both or leave both unchecked to register only.")):""}
      ${input("note",L("备注","Note"),source.note)}
      ${persisted?`<small>${L("已保存的能力","Saved capabilities")} · ${esc(caps.models[id]?.capabilities.map(k=>L(({text:"文本",read:"读取",write:"写入",commands:"运行命令"})[k]||k,k)).join(" · ")||"—")}</small>`:""}
      ${legacy?muted(L("旧版内部 ID 不能直接编辑，请复制为新模型。","Legacy IDs are read-only. Duplicate to create a new model.")):""}
      ${persisted&&!creating()?muted(L("继承或受保护的模型只能停用，删除资格由保存预览校验。","Inherited and protected models can only be disabled. Preview checks deletion eligibility.")):""}`;
    showDialog(title,wizard?`<div id="setupForm">${body}</div><div id="setupReview" hidden></div>`:body,
      wizard?setupFooter(false):(original&&!creating()?button("delete",L("删除模型","Delete model"),"link bad",legacy?"disabled":""):"")+
      gap+button("cancel",no(),"btn")+button("apply",L("应用到草稿","Apply to draft"),"primary",legacy?"disabled":""),true);
    showCatalog(edit.savedId,catalogs.has(cacheKey(edit.savedId))?L("缓存","Cached"):"");
  }
  function setupFooter(review,blocked=false) {
    return button(review?"setupBack":"setupChoose",L("上一步","Back"),"btn")+gap+
      button("cancel",no(),"btn")+(review?button("setupApply",L("加入草稿","Add to draft"),"primary",blocked?"disabled":""):
      button("setupReview",L("下一步 · 核对","Next · Review"),"primary"));
  }
  function showSetupReview(data) {
    const review=!!data;
    $("#setupForm").hidden=review;
    $("#setupReview").hidden=!review;
    $("#error").textContent="";
    $("footer",modal).innerHTML=setupFooter(review,!!data?.risk_blocks.length);
    $(".dialogBody",modal).scrollTop=0;
    if (!review) return;
    const {id,m,roles}=edit.pending;
    const labels={text:L("文字","Text"),read:L("读取文件","Read files"),write:L("写入文件","Write files"),commands:L("运行命令","Run commands")};
    const stages={deliberate:L("协商","Deliberation"),execute:L("执行","Execution"),review:L("审查与收尾","Review & wrap-up"),assist:L("协助","Assistance")};
    const facts=[[L("成员","Member"),m.display?`${m.display} (${id})`:id],[ifaceLabel(),m.interface],
      ...(m.base_url?[[L("接口地址","Base URL"),m.base_url]]:[]),
      ...(m.api_key_env?[[L("密钥变量","Key variable"),m.api_key_env]]:[]),
      ...(m.use_desktop_key?[[L("密钥","Key"),L("保存模型后，在 Windows 窗口填写","Enter in Windows after saving")]]:[]),
      [L("角色","Roles"),!m.enabled?L("停用","Disabled"):roles.map(roleLabel).join(" · ")||L("仅登记","Register only")],
      [quotaLabel(),m.max_calls??L("不设个人上限","No personal limit")]];
    const heads=new Set(activeIds("brains"));
    if (roles.includes("brains")&&m.enabled&&m.max_calls!==0) heads.add(id);
    const count=heads.size;
    $("#setupReview").innerHTML=wizardSteps(3)+riskSummary(data)+`<h3>${L("核对接入信息","Review setup")}</h3>
      <dl>${facts.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
      <div class="row">${data.capabilities.map(k=>tag(labels[k]||k)).join("")}</div>
      <small>${L("能力由接口配置决定。尚未连接服务，未验证登录、密钥或型号可用性。","Capabilities follow configuration. Sign-in, keys and model availability have not been checked.")}</small>
      ${table([L("阶段","Stage"),modelLabel(),effortLabel()],data.stages.map(s=>[stages[s.stage],esc(s.model||L("跟随工具","CLI default")),esc(effort(s.effort))]))}
      ${m.interface==="anthropic-api"&&m.effort&&data.stages.every(s=>!s.effort)?muted(L("此兼容地址默认不发送思考强度。","This compatible endpoint omits effort by default.")):""}
      ${data.stages.some(s=>s.model.startsWith("pick:"))?muted(L("关键词会在实际选型时重新匹配并核对风险。","Keyword selection and risk checks run again at call time.")):""}
      <h3>${L("加入后的开会名单","Brains after adding")}</h3><p>${esc([...heads].map(k=>k===id?m.display||id:nameOf(k)).join(", ")||"—")}</p>
      <small>${L("会保留已有成员。可在“成员与分工”中取消不使用的默认成员。","Existing members stay selected. Deselect unused defaults under Roles & chair.")}</small>
      ${count>3?`<p class="warn">${L("建议先用 2～3 位讨论成员，人数越多，调用通常越多。","Start with 2–3 brains to keep call counts low.")}</p>`:""}
      ${m.max_calls===0?`<p class="warn">${L("个人调用上限为 0，这位成员不会参与。","The call limit is zero. This member cannot participate.")}</p>`:""}
      <p>${data.risk_blocks.length?L("请返回修改型号或接口，当前选择不能加入草稿。","Go back and change the model or interface to continue."):L("加入草稿不会启动模型。最后请点“预览并保存”。","Adding to the draft starts no model. Finish with Review & save.")}</p>`;
  }
  function readModel() {
    const id=val("mid"), iface=val("interface");
    if (!edit.id&&[...Object.keys(draft.models),...Object.keys(saved.settings.models)].some(k=>k.toLowerCase()===id.toLowerCase()))
      throw Error(L("模型 ID 已存在。","Model ID already exists."));
    const m={...(Object.hasOwn(draft.models,id)?draft.models[id]:{}),interface:iface,enabled:$("#enabled").checked};
    const set=(k,v)=>{if (v!==""||Object.hasOwn(m,k)) m[k]=v;};
    set("display",val("display")); set("note",val("note"));
    for (const key of ["model","effort"]) {
      const value=readStage(key);
      if (!edit.wizard||!dict(value)||Object.keys(value).length) set(key,value);
    }
    if (val("limit")||m.max_calls!=null) m.max_calls=val("limit")?Number(val("limit")):null;
    if (remote(iface)&&!creating()) {
      if (val("url")&&val("url")!==m.base_url) {
        let url;
        try {url=new URL(val("url"));} catch {}
        if (!url||url.username||url.password||url.search||url.hash) throw Error(L("请填写不含凭据、查询参数或片段的地址。","Enter an endpoint without credentials, query or fragment."));
        m.base_url=val("url");
      }
      if ($("#useDesktopKey")?.checked) m.use_desktop_key=true;
      else if (val("env")) m.api_key_env=val("env");
      else if (m.api_key_env) throw Error(L("不能清空已绑定的密钥变量。","A bound key variable cannot be cleared."));
    }
    return {id,m,roles:["brains","workers"].filter(k=>$("#edit"+k).checked)};
  }
  async function reviewModel() {
    const view=edit;
    if (!view.wizard||!modal.open) return;
    if (remote(view.iface)) {
      if (!val("url")) throw Error(L("请填写接口的基础地址。","Enter a service base URL."));
      if (!$("#useDesktopKey")?.checked&&(view.iface!=="magpie"||val("env"))&&!/^[A-Za-z_][A-Za-z0-9_]*$/.test(val("env")))
        throw Error(L("只填密钥的环境变量名，例如 MY_API_KEY。请勿粘贴密钥。","Enter a variable name like MY_API_KEY. Never paste a key."));
      const name=readStage("model");
      if (!name||dict(name)&&!Object.keys(name).length) throw Error(L("请填写服务商提供的型号 ID。","Enter the model ID supplied by your provider."));
    }
    if (!validate($("#setupForm"))) return;
    const entry=readModel();
    if (entry.m.api_key_env) {
      const conflicts=Object.entries(draft.models).some(([id,m])=>!Object.hasOwn(saved.settings.models,id)&&
        m.api_key_env?.toLowerCase()===entry.m.api_key_env.toLowerCase()&&
        m.base_url?.replace(/\/+$/,"")!==entry.m.base_url?.replace(/\/+$/,""));
      if (conflicts) throw Error(L("不同接口地址请分别使用独立的密钥变量。","Use a separate key variable for each endpoint."));
    }
    const data=await post("models/validate",{base_revision:saved.base_revision,mid:entry.id,model:entry.m});
    if (edit!==view||!modal.open||!$("#setupForm")) return;
    if (!same(entry,readModel())) throw Error(L("内容已变化，请重新核对。","Values changed. Review again."));
    view.pending=entry;
    view.capabilities=data.capabilities;
    view.blocked=!!data.risk_blocks.length;
    showSetupReview(data);
  }
  function applyModel() {
    if (edit.wizard) {
      if (!edit.pending||edit.blocked||$("#setupReview").hidden) return;
    } else if (!validate(modal)) return;
    const {id,m,roles}=edit.wizard?edit.pending:readModel();
    draft.models[id]=m;
    for (const k of ["brains","workers"]) role(k,id,roles.includes(k));
    if (edit.wizard) caps.models[id]={capabilities:edit.capabilities};
    normalizeRoles();
    modal.close(); refreshConfig();
    if (edit.wizard) toast(L("已加入草稿。可继续添加，或预览并保存。","Added to draft. Add another or review and save."));
  }
  function validate(node) {
    for (const el of $$("input,select,textarea",node)) if (!el.validity.valid && el.willValidate) {
      for (let panel=el.closest("details");panel;panel=panel.parentElement?.closest("details")) panel.open=true;
      el.reportValidity(); return false;
    }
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
    $("#modelHint").textContent=agy?L("运行 agy models 查看账号可用的型号。可填完整标签，或填基名并选择强度。通过 agy 选 Claude 时，使用的是 Antigravity 里的 Claude 模型。预览只核对参数。","Run agy models to list available models. Keep the full label or set a base model and effort. Choosing Claude here uses Claude within Antigravity. Preview checks arguments only."):
      proxy?L("建议填完整型号（含线路）。pick:deepseek,kimi 只会动态匹配一个型号。多人请从本机目录多选。","Prefer a full route ID. pick:deepseek,kimi dynamically chooses one model. Use the local catalog to add multiple members."):
      remote(iface)?L("填服务商提供的型号 ID。保存后，可重新编辑并刷新型号目录。","Enter a provider model ID. After saving, reopen the editor to refresh the catalog."):
      L("型号可留空，由已登录的命令行工具选择。","Leave blank to use the CLI default.");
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
  function connectionsPage() {
    const labels={
      stored:L("Windows 已加密保存","Saved with Windows"),
      missing:L("待填写密钥","Key needed"),
      inaccessible:L("密钥文件不可用","Key file unavailable"),
      environment:L("环境变量","Environment variable"),
      external:L("外部加密文件","External protected file"),
      none:L("无需填写","No entry needed")
    };
    const rows=Object.entries(saved.settings.models).map(([id,m])=>{
      const api=["openai-api","anthropic-api"].includes(m.interface);
      const state=saved.key_states?.[id];
      const actions=[button("check",api?L("本机检查","Check locally"):L("检查连接","Check connection"),"btn",attr(id))];
      if (api) {
        if (saved.native_keys&&m.use_desktop_key) {
          if (state==="missing") actions.unshift(button("keySave",L("填写密钥","Enter key"),"primary",attr(id)));
          if (state==="stored") actions.push(link("keyReplace",L("替换密钥","Replace key"),id),link("keyRemove",L("删除密钥","Remove key"),id));
        } else if (state==="environment"&&saved.native_keys) {
          actions.push(link("keySwitch",L("改用 Windows 加密","Switch to Windows storage"),id));
        }
        if (!m.use_desktop_key||state==="stored") actions.push(button("verify",L("向服务商查型号","Check catalog"),"btn",attr(id)));
      }
      const label=m.allow_empty_key&&!m.api_key_env&&!m.use_desktop_key&&state!=="external"?L("无需密钥","No key needed"):
        m.use_desktop_key?(labels[state]||L("请在桌面版管理","Manage on desktop")):m.api_key_env||labels[state]||"—";
      return [esc(memberName(id,m)),esc(m.interface==="magpie"?viaMagpie():m.interface)+(api?`<small>${esc(m.base_url)}</small>`:""),esc(label),`<div class="row connectionActions">${actions.join("")}</div>`];
    });
    return `<p>${L("本机检查只看配置和密钥来源。查型号会向已保存的服务地址发送认证请求，不发送问题，也不生成回答。","Local checks inspect configuration and key availability. A catalog check authenticates with the saved provider without sending a question or generating an answer.")}</p>`+
      (Object.values(saved.settings.models).some(m=>["agy","claude-cli","magpie"].includes(m.interface))?`<p>${officialNotice()}</p>`:"")+
      table([modelLabel(),ifaceLabel(),L("密钥来源","Key source"),L("操作","Actions")],rows)+
      `<small>${L("无法从型号名单判断余额、剩余额度或实际调用费用，请到服务商账户查看。","A catalog cannot establish remaining quota or cost. Check your provider account.")}</small>`;
  }
  async function switchKey(mid) {
    if (Object.keys(patch()).length) throw Error(L("请先保存或放弃草稿。","Save or discard your draft first."));
    const changes={models:{[mid]:{use_desktop_key:true}}};
    const page=saved;
    const data=await post("settings/preview",{base_revision:page.base_revision,changes});
    if (saved!==page||S.tab!=="connections") return;
    preview=data;
    showDialog(L("改用 Windows 加密","Switch to Windows storage"),
      `<p>${esc(nameOf(mid))} · ${esc(page.settings.models[mid].base_url)}</p><p>${L("确认后，这位成员不再从环境变量读取密钥。原变量不会被删除。请接着点“填写密钥”，在 Windows 窗口重新输入。历史议题仍用原有设置。","This member will stop reading the environment variable. The variable is untouched. Next, choose Enter key in the Windows prompt. Existing topics keep their prior settings.")}</p>${riskSummary(data,true)}`,
      button("cancel",no(),"btn")+gap+button("save",L("确认切换","Confirm switch"),"primary",data.risk_blocks.length?"disabled":""));
  }
  async function manageKey(mid,action) {
    if (Object.keys(patch()).length) throw Error(L("请先保存或放弃草稿。","Save or discard your draft first."));
    if (writing) return;
    const page=saved;
    writing=true;
    showDialog(L("Windows 密钥管理","Windows key storage"),`<p>${L("请在单独的 Windows 窗口核对服务地址并完成操作。此页不会接收或显示密钥。","Check the endpoint and complete the action in the separate Windows dialog. This page never receives or displays the key.")}</p>`);
    const dialog=$(".dialogBody",modal);
    try {
      const result=await post("credentials/manage",{mid,action,base_revision:page.base_revision});
      if (dialog.isConnected) modal.close();
      if (result.status==="cancelled") return;
      catalogs.clear();
      if (saved===page&&S.page==="settings"&&S.tab==="connections") await route(true);
      toast(result.status==="removed"?L("已删除本机密钥","Local key removed"):L("Windows 已加密保存。可点击“向服务商查型号”检查连接。","Stored with Windows. Use Check catalog to test the connection."));
    } finally {writing=false;}
  }
  function connectionText(res) {
    const results={
      listed:L("已收到型号名单，包含你选的型号。","The catalog includes your selected models."),
      unlisted:L("服务商返回了名单，但未列出全部所选型号。请核对型号 ID 和账户权限。","The catalog omits some selected IDs. Check model names and account access."),
      unauthorized:L("服务商拒绝了密钥。请核对密钥与服务地址。","The provider rejected the key. Check the key and endpoint."),
      forbidden:L("服务商拒绝访问。请核对账号权限和地址。","Access denied. Check permissions and the endpoint."),
      rate_limit:L("请求受到限制。请稍后重试并查看服务商账户。","Request limited. Retry later and check your account."),
      no_directory:L("该地址没有型号目录。请检查基础地址，部分服务不提供目录。","No catalog at this address. Check the base URL. Some providers omit it."),
      unreachable:L("没能读到型号名单。请检查网络、地址和服务状态。","Could not read the catalog. Check network, address and service status."),
      credential:L("无法读取密钥。请检查密钥来源，或在当前 Windows 账户重新保存。","Cannot read the key. Check the source or save again with this Windows account.")
    };
    if (Object.hasOwn(results,res.status)) return results[res.status];
    const facts={
      local:res.ok?L("已找到密钥来源或允许空密钥。还没有联系服务商。","Key source present or optional. Provider not contacted."):L("本机检查未通过。请确认密钥来源、服务地址和所需工具。","Check the key source, base URL and required tools."),
      auth:res.ok?L("Claude Code 报告已登录。","Claude Code reports a signed-in session."):L("未能确认 Claude Code 登录状态。请检查安装和登录。","Claude Code sign-in not confirmed. Check installation and sign-in."),
      codex_auth:res.ok?L("Codex 报告已登录。","Codex reports a signed-in session."):L("未能确认 Codex 登录状态。请在 Codex 中登录后重试。","Codex sign-in not confirmed. Sign in to Codex and try again."),
      tool:res.ok?L("Codex 可执行。尚未验证登录。","Codex runs. Sign-in not verified."):L("未能运行 Codex，请检查安装和路径。","Cannot run Codex. Check installation and path."),
      script:res.ok?L("已找到 Codex 和派活脚本。尚未验证登录。","Codex and task script found. Sign-in not verified."):L("请检查 Codex 与派活脚本路径。","Check Codex and task script paths."),
      signature_unavailable:L("Windows 未能完成签名检查，已停止调用。请检查 Windows PowerShell 后重试。","Windows could not verify the signature. The tool was not run. Check Windows PowerShell and retry."),
      signature:res.ok?L("Antigravity 签名和版本检查通过。尚未验证登录。","Antigravity signature and version verified. Sign-in not verified."):L("请检查 Antigravity 安装、签名和版本。","Check the Antigravity installation, signature and version."),
      catalog:res.ok?L("magpie 返回了目录，默认型号匹配成功。","magpie returned a catalog and matched the default model."):L("请检查 magpie 服务、型号及本机限制。","Check magpie, selected model and local rules.")
    };
    return facts[res.evidence]||L("检查未完成","Check incomplete");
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
      const html=`<p>${esc(connectionText(res))}</p><small>${L("未请求生成回答，未验证实际可用额度。","No generation request. Available credits remain unverified.")}</small>`+riskSummary(res);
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
        throw Error(L("无法预览删除。继承或受保护的模型只能停用，请检查角色和主持人。","Deletion unavailable. Inherited or protected models can only be disabled. Check roles and chair."));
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
    const keys=Object.values(patch().models||{}).some(m=>m?.use_desktop_key);
    await commit("settings/save",{base_revision:preview.base_revision,preview_id:preview.preview_id});
    modal.close(); toast(L("设置已保存","Settings saved"));
    if (keys) history.replaceState(null,"","#settings/connections");
    await route(true);
  }
  const formats=()=>[
    ["quick",L("快速讨论","Quick"),L("跳过互评，保留表决","Skip critiques, keep voting")],
    ["standard",L("标准讨论","Standard"),L("根据人数分配评审任务","Choose reviewers by team size")],
    ["full",L("全面互评","Full review"),L("每人评审其余所有提案","Review every other proposal")]
  ];
  function formatPicker() {
    const n=activeIds("brains").length;
    return `<div class="formatChoices" role="group" aria-label="${L("讨论方式","Discussion format")}">${formats().map(([id,title,description])=>{
      const on=draft.mode==="discuss"&&(id==="quick"?!draft.critique:draft.critique&&
        (id==="full"?draft.critique_peers==="all":draft.critique_peers==null));
      return `<button type="button" data-act="format" ${attr(id)} aria-pressed="${on}"><b>${title}</b><small>${description}</small>${n>=2?`<i>${L(`约 ${(id==="quick"?2:3)*n+1} 次`,`~${(id==="quick"?2:3)*n+1} calls`)}</i>`:""}</button>`;
    }).join("")}</div>`;
  }
  function chooseFormat(id) {
    if (!creating()||!formats().some(x=>x[0]===id)) return;
    draft.mode="discuss";
    draft.critique=id!=="quick";
    draft.critique_peers=id==="full"?"all":null;
    form.start=false;
    $("#launch").checked=false;
    refreshConfig();
    $(`[data-act=format][data-value="${id}"]`)?.focus({preventScroll:true});
  }
  // 预演：阵容或讨论方式一改，光轨跟着变。
  function rehearse() {
    const host=$("#rehearsal");
    if (!host) return;
    const ids=activeIds("brains");
    if (stage?.host!==host) {
      stage?.destroy();
      stage=mountStage(host,m=>{
        const x=draft.models[m.id]||{};
        const requested=v=>dict(v)?v.deliberate??v.default:v;
        return `<b title="${esc(nameOf(m.id))}">${esc(nameOf(m.id))}</b>${m.id===draft.chair?`<em>${T("chair")}</em>`:""}<small>${esc([x.interface==="magpie"?viaMagpie():requested(x.model),requested(x.effort)].filter(Boolean).join(" · "))}</small>`;
      },false);
    }
    assignColors(ids);
    stage.set(Beam.sketch(ids.map(id=>({id,slot:seatSlot(id),note:[nameOf(id),id===draft.chair,draft.models[id].model,draft.models[id].effort,lang]})),
      {critique:draft.critique,peers:draft.critique_peers,chair:draft.chair,work:draft.mode==="work"}));
    $("#castNote").innerHTML=ids.length<2?`<span class="warn">${L("至少需要两位成员","Select at least two participants")}</span>`:
      L(`预计 <b>${roundCalls()}</b> 次调用，重试和修订另计`,`About <b>${roundCalls()}</b> calls before retries and revisions`);
  }
  function newConfig() {
    const workers=activeIds("workers");
    return `<div class="rosterActions"><div class="row">${link("pickParticipants",L("选择大脑和力工","Choose brains & workers"),"")}
      ${saved.read_only?"":`<a href="#settings/models/add">${L("添加其他模型","Add other models")}</a>`}</div>
      <small>${L("御三家可选。可直接接入 CLI、API 或 Ollama，也可通过 magpie 中转站选择具体型号。","Mix CLIs, APIs and Ollama, or select specific models via the magpie gateway. The trio is optional.")}</small>
      ${workers.length?`<small>${esc(L("力工","Workers")+" · "+workers.map(rosterName).join(", "))} · ${draft.labor.enabled?L("已允许讨论求助","Assistance on"):L("讨论求助已关闭","Assistance off")}</small>`:""}</div>
      <div id="formatPicker">${formatPicker()}</div>
      <div class="topicOptions">${details(sections().roles,rolesForm(),"roles")}
      ${details(sections().models,modelsTable(),"models")}
      ${details(L("模式、预算与重试","Mode, budget and retries"),defaultsForm(),"limits")}
      ${saved.read_only?"":details(teamLabel(),teamBar(),"teams")}</div>`;
  }
  function newPage() {
    disposeBeams();
    $("#view").innerHTML=`<div class="compose">
      <section class="writing">
        <input id="title" aria-label="${L("讨论主题","Topic")}" value="${esc(form.title)}" required maxlength="200" placeholder="${L("给这场讨论起个题目","Name this discussion")}">
        <textarea id="brief_text" aria-label="${L("问题与背景","Brief and context")}" rows="9" required maxlength="120000" placeholder="${L("把问题和背景写在这里。比如：下个版本只能做两项改进，请比较各个方案的收益和开发成本，给出推荐顺序。","Write the question and its context. For example: we can only build two features. Compare their impact and effort and recommend what to do first.")}">${esc(form.brief_text)}</textarea>
        <div class="row"><label class="upload">${L("导入 Markdown 或文本","Import Markdown or text")}<input id="import" type="file" accept=".md,.txt"></label>
          ${link("discardDraft",L("清空草稿","Clear draft"),"")}</div>
        <div class="projectField">
          <label for="project_dir">${L("在哪个文件夹里讨论","Project folder")}</label>
          <div><input id="project_dir" value="${esc(form.project_dir)}" required list="projects" autocomplete="off" placeholder="${L("粘贴完整路径，或从用过的文件夹里选","Paste the full path or pick a recent folder")}">${button("validate",L("检查","Check"),"btn")}</div>
          <datalist id="projects">${projects.map(p=>option(p,p)).join("")}</datalist>
          <small>${L("请只选可信目录。第一次试用，可以新建一个空文件夹。","Use a trusted folder. An empty folder works for a first try.")}</small>
        </div>
      </section>
      <section class="cast"><div class="row"><h2>${L("预演","Rehearsal")}</h2>${gap}<span id="castNote"></span></div>
        <div class="beam" id="rehearsal"></div><div id="config">${newConfig()}</div></section>
      <div class="saveBar">${check("launch",L("确认后立即开始，可能产生费用","Start after confirmation. Charges may apply."),form.start)}${gap}
      <span class="modeNotice"></span>${button("preview",L("预览讨论","Review discussion"),"primary")}</div></div>`;
    showCurrentMode();
  }
  function showCurrentMode() {
    rehearse();
    const node=$(".modeNotice");
    if (node) node.textContent=draft.mode==="discuss"?L("仅讨论","Discuss only"):draft.policy==="auto"?L("自动执行，可能修改文件","Auto-execute · may edit files"):L("批准后可修改文件","May edit files after approval");
  }
  async function reviewTopic() {
    if (!validate($("#view"))) return;
    checkRoles();
    if (!form.title.trim()||!form.brief_text.trim()) throw Error(L("请填写讨论主题和问题背景。","Enter a title and brief."));
    const seq=S.route, request={...form,overrides:patch(),settings_revision:saved.base_revision};
    const p=await post("topics/preview",request);
    if (seq!==S.route) return;
    if (!same(request,{...form,overrides:patch(),settings_revision:saved.base_revision})) throw Error(L("草稿已变化，请重新预览。","Draft changed. Preview again."));
    preview=p;
    const summary=[[T("project"),p.project_dir],[L("运行模式","Mode"),TM("mode",p.mode)+(p.mode==="work"?" · "+TM("policy",p.policy):"")],
      [T("budget"),p.max_calls],[L("一轮协商含收尾","Discussion and wrap-up"),L(`预计 ${p.discussion_calls} 次调用`,`About ${p.discussion_calls} calls`)],
      [L("每次请求","Per request"),L(`最多重试 ${p.call_retries} 次，格式补交 ${p.invalid_json_retries} 次`,`Up to ${p.call_retries} retries and ${p.invalid_json_retries} format repairs`)],
      [T("step_critique"),!p.critique?L("关闭","Off"):p.critique_peers==="all"?L("全面互评","Full review"):
        p.critique_peers?L(`每人评 ${p.critique_peers} 份`,`${p.critique_peers} per reviewer`):L("自动","Automatic")],
      [roleLabel("workers"),p.workers.map(rosterName).join(", ")||"—"],
      ...(p.mode==="work"?[[roleLabel("executors"),p.executors.map(rosterName).join(", ")||"—"],
        [L("任务审查人","Task reviewers"),p.reviewers.map(nameOf).join(", ")||"—"]]:[]),
      [L("最终核验人","Final verifier"),nameOf(p.finalizer)]];
    showDialog(L("预览议题","Preview topic"),`<h2>${esc(p.title)}</h2>
      <dl>${summary.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
      <small>${L("按可用讨论成员全员参与估算。修订、重试、助手求助和任务执行另计。","Assumes all available brains participate. Revisions, retries, worker assistance and execution add calls.")}</small>
      ${p.discussion_calls>p.max_calls?`<p class="warn">${L("预计调用量超过本次上限，议题可能中途暂停。","The estimate exceeds your call limit. The topic may pause partway through.")}</p>`:""}
      <h3>${L("提案型号与思考强度","Proposal models and reasoning effort")}</h3>
      <div class="proposalModels">${p.proposals.map(info=>`<div class="proposalRow"><b>${esc(nameOf(info.member))}${info.member===p.chair?" · "+T("chair"):""}</b>
        <span class="proposalSpec">${esc(modelLine(info,true,draft.models[info.member]?.interface))}</span></div>`).join("")}</div>
      <small>${L("未指定的项目由工具决定。动态线路可能变化，开会后可在发言中核对工具记录。","Unspecified values follow tool defaults. Routes may change. Check tool records after launch.")}</small>
      <h3>${L("每位成员预计调用次数","Expected calls per brain")}</h3>
      ${p.call_plan.map(item=>`<div class="row">${esc(rosterName(item.member))}${gap}${item.limit!=null&&item.expected>item.limit?
        `<span class="warn">${L("个人上限不足","Below estimate")}</span>`:""}
        <b>${item.expected} / ${item.limit??L("不限","unlimited")}</b></div>`).join("")}
      ${details(L("本次调整","Topic overrides"),pretty(request.overrides))}${details(L("问题与背景","Brief"),md(request.brief_text))}
      <h3>${L("等价命令 · PowerShell","Equivalent PowerShell command")}</h3>
      ${cmdRow(["",p.cli_command])}<small>${L("使用这条命令前，请把同一份问题和背景保存到 议题.md。","Save the same brief in 议题.md before using this command.")}</small>
      ${matchSummary(p)}${p.start&&p.matches?.some(m=>!m.model)?`<p class="bad">${L("选模不可用，请返回修改或仅创建。","No match. Edit the selection or create without starting.")}</p>`:""}
      ${riskSummary(p,true)}${p.requires_new_dir_confirmation?check("acceptDir",L("确认使用新目录","Confirm new directory")+" · "+p.project_dir,false):""}
      <p class="warn">${p.start?(p.mode==="discuss"?L("启动会消耗调用额度，不执行任务。","Starting uses calls. No tasks will run."):resumeImpact()):L("仅创建，不调用模型。","Create only. No models will be called.")}</p>`,
      button("cancel",back(),"btn")+gap+button("create",p.start?L("确认创建并启动","Create and start"):L("仅创建","Create only"),"primary",p.risk_blocks.length||p.start&&p.matches?.some(m=>!m.model)?"disabled":""));
  }
  async function createTopic() {
    acknowledge();
    const r=await commit("topics",{preview_id:preview.preview_id,confirm_new_dir:!!$("#acceptDir")?.checked,start:preview.start});
    modal.close(); noticeResult(r); form=null; unsent=null;
    location.hash="topic="+enc(r.name);
  }

  // 路由和轮询。跨页、跨版本的迟到响应不能替换当前内容。
  function dismiss() {
    app.classList.remove("show-left","show-right");
    for (const el of [$("#bar"),$("#sidebar"),$("main"),$("#rail"),$("#detail")]) el.inert=false;
    if (!$("#veil").hidden) S.sideOpener?.focus({preventScroll:true});
    $("#veil").hidden=true;
  }
  function showSide(side) {
    if (S.ref) closeDetail();
    const open=app.classList.contains("show-"+side);
    dismiss();
    if (!open) {
      S.sideOpener=document.activeElement;
      const pane=$(side==="left"?"#sidebar":"#rail");
      for (const el of [$("#bar"),$("#sidebar"),$("main"),$("#rail"),$("#detail")]) el.inert=el!==pane;
      app.classList.add("show-"+side);
      $("#veil").hidden=false;
      (side==="left"?$("#q"):$("button",pane))?.focus();
    }
  }
  function tick() {
    $$("[data-since]").forEach(el=>{
      const since=parseTime(el.dataset.since);
      el.textContent=Number.isFinite(since)?fmtClock(Math.max(0,(Date.now()-since)/1000)):"—";
    });
  }
  function latest() {
    const el=$("#latest");
    el.hidden=!S.view||(!S.view.running&&!S.unread)||S.tab!=="talk"||scroll.scrollHeight-scroll.scrollTop-scroll.clientHeight<120;
    el.textContent=S.unread?L("↓ 新发言 "+S.unread,"↓ "+count(S.unread,"","new message")):L("↓ 回到最新","↓ Latest");
    if (el.hidden) S.unread=0;
  }
  // 大图滚出视野后由小光轨接替，播放头标出正在读的发言。
  function track() {
    if (S.page!=="topic"||!strip) return;
    const top=$("#strip").getBoundingClientRect().bottom;
    app.classList.toggle("reading",($("#beam")?.getBoundingClientRect().bottom??0)<scroll.getBoundingClientRect().top+30);
    if (S.tab!=="talk") return strip.play("");
    let current="";
    for (const e of $$(".event")) { if (!e.getClientRects().length) continue; if (e.getBoundingClientRect().top>top+170) break; current=e.dataset.key; }
    strip.play(current);
  }
  scroll.onscroll=()=>{ latest(); track(); };
  let switched=false;
  async function renderTopic(v,keep=false) {
    const seq=++S.render;
    const active=document.activeElement;
    const focused=(keep||switched)&&(scroll.contains(active)||$("#rail").contains(active));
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
        active.id?x.id===active.id:active.dataset.act&&active.hasAttribute("data-value")?
          x.dataset.act===active.dataset.act&&x.dataset.value===active.dataset.value&&x.dataset.field===active.dataset.field:
          active.matches("a[href]")?x.getAttribute("href")===active.getAttribute("href"):
          active.tagName===x.tagName&&x.outerHTML===active.outerHTML&&x.closest(".event")?.dataset.key===active.closest(".event")?.dataset.key);
      (next||scroll).focus({preventScroll:true});
    }
    // 切换标签时停在标签行，不把光轨再推回眼前。
    scroll.scrollTop=follow?scroll.scrollHeight:keep?y:switched?Math.min(y,$("#head").offsetHeight):0;
    switched=false;
    latest(); track();
  }
  function unfold(event) {
    const body=$(".proposal",event);
    body.hidden=!body.hidden;
    event.classList.toggle("unfolded",!body.hidden);
    $('[data-act="unfold"]',event).innerHTML=icon(body.hidden?"down":"up")+(body.hidden?L("展开方案","Show proposal"):L("收起方案","Hide proposal"));
  }
  function unavailableTopic(status) {
    // 记录可能正在移动或写入。撤下旧操作，但保留地址和对话框里的未提交文字。
    const message=status===404?
      L("找不到这场讨论。请检查记录目录，或从左侧选择其他议题。","Discussion not found. Check the records folder or choose another topic."):
      L("暂时读不到这场讨论，请检查记录文件。","This discussion could not be read. Check the saved files.");
    if (S.topicError===status) return;
    S.topicError=status;
    S.view=null; S.unread=0; S.render++; S.planPath="";
    if (app.classList.contains("show-right")) dismiss();
    if (S.ref) closeDetail();
    disposeBeams();
    delete $("#head").dataset.name;
    app.classList.remove("reading");
    for (const id of ["#head","#strip","#banner","#rail"]) $(id).replaceChildren();
    $("#latest").hidden=true;
    document.title=T("app_name");
    $("#view").innerHTML=empty(message+L(" 文件恢复后会自动重试。"," The view will refresh automatically."));
    const submit=modal.open&&$('[data-act="send"],[data-act="reportSave"]',modal);
    if (submit) {
      submit.disabled=true;
      $("#error").textContent=message+L(" 请保留输入，恢复后重新确认。"," Keep your input and confirm again after recovery.");
    }
  }
  async function loadTopic(name,keep) {
    const seq=++S.fetchNo;
    const old=keep?S.view:null;
    const stale=()=>seq!==S.fetchNo||S.page!=="topic"||name!==S.current;
    let v;
    try {
      v=await api(`/api/topic?name=${enc(name)}&stamp=${enc(old?.stamp||"")}`);
    } catch (e) {
      if (stale()) return;
      if (e.http===404||e.http===500) return unavailableTopic(e.http);
      throw e;
    }
    if (stale()||v.unchanged) return;
    S.topicError=0;
    if (old) S.unread+=Math.max(0,v.results.length-old.results.length);
    const finished=old&&old.phase!=="done"&&v.phase==="done"&&S.tab==="talk";
    const following=scroll.scrollHeight-scroll.scrollTop-scroll.clientHeight<80;
    S.view=v;
    await renderTopic(v,!!old);
    if (finished&&following&&S.view===v&&S.tab==="talk") scroll.scrollTop=0;
  }
  async function loadTopics() {
    const data=await api(S.topicsStamp?"/api/topics?stamp="+enc(S.topicsStamp):"/api/topics");
    if (data.unchanged) return false;
    S.topicsStamp=data.stamp||"";
    if (!S.topicsStamp&&same(data.topics,S.topics)) return false;
    S.topics=data.topics;
    return true;
  }
  async function poll() {
    if (S.polling) return;
    S.polling=true;
    try {
      const wasEmpty=!S.topics.length;
      const changed=await loadTopics();
      if (!S.page) await route();
      else if (changed) {
        const first=wasEmpty&&S.topics.length&&S.page==="welcome"&&!location.hash&&!modal.open;
        if (first||(!S.topics.length&&S.page==="home")) await route(); else topics();
      }
      if (S.page==="home") await refreshRecent();
      if (S.page==="topic") {
        await loadTopic(S.current,true);
      }
      connection(true);
    } catch { connection(false); }
    finally {S.polling=false;}
  }
  let firstUse, starterPreview;
  const trio=["claude","codex","antigravity"];
  function showDemoBeam() {
    const host=$("#demoBeam"), names={claude:"Claude",codex:"Codex",antigravity:"Antigravity"};
    if (!host) return;
    const b=stage=mountStage(host,m=>`<b>${esc(names[m.id])}</b>`,false);
    b.set(Beam.sketch(trio.map(id=>({id,slot:seatSlot(id)})),{chair:"antigravity"}));
    return b;
  }
  function welcomePage(w) {
    firstUse=w;
    starterPreview=null;
    const found=L("已找到","Found"),missing=L("未找到","Not found");
    const names={"claude-cli":"Claude Code","codex-cli":"Codex","agy":"Antigravity"};
    const tools=Object.entries(w.tools).filter(([,ok])=>ok).map(([id])=>({id,label:names[w.tool_types[id]]||id}));
    const additions=tools.filter(t=>!w.brains.includes(t.id));
    const installed=tools.map(t=>t.label).join(L("、",", "));
    const checks=[
      ["Python",w.python,true],
      [L("保存讨论记录","Save discussions"),w.records_writable?L("可以保存","Ready"):L("请检查文件夹权限","Check folder permissions"),w.records_writable],
      ["PowerShell",w.powershell?found:missing,w.powershell],
      [L("Git（可选）","Git (optional)"),w.git?found:missing,w.git],
      ...Object.entries(w.tools).map(([id,ok])=>[names[w.tool_types[id]]||id,ok?found:missing,ok])
    ];
    const fresh=!w.read_only&&!w.configured;
    const localLink=`<a class="btn" href="#settings/roles">${L("选择大脑和力工","Choose brains & workers")} ${icon("next")}</a>`;
    const glossary=[
      [L("议题","Topic"),L("你想交给 AI 讨论的一个具体问题或方案评估任务。","A specific question or decision you ask the AIs to evaluate.")],
      [L("讨论成员与主持人","Participants & chair"),L("讨论成员独立提案、相互评审并投票。主持人也会提案，最后负责汇总。两位成员就能开始。","Brains propose, critique and vote; the chair synthesizes and wraps up. Two brains are enough to start.")],
      [L("助手","Assistants"),L("按需协助查资料或执行具体子任务的成员，可留空不配。","Optional helpers for research or concrete subtasks.")],
      [L("讨论和执行有什么区别？","Discuss vs work mode"),L("仅讨论时，AI 只给建议。选「讨论并执行」前，请确认审批方式和文件权限。","Discussion mode returns a conclusion only. Enable work mode in Settings after checking permissions if you want file edits.")]
    ];
    $("#view").innerHTML=`<div class="welcome">
      <section class="hero"><h1>${L("让几个模型争一争，<br>再听它们的共同结论","Let several models argue,<br>then hear what they agree on")}</h1>
        <p>${L("每位成员先独自作答，再互相挑错。主持人汇总，其余成员投票。同意就合成一束，反对会留在外面让你看见。","Each member answers alone, then critiques the others. The chair synthesizes and the rest vote. Agreement merges. Dissent stays visible.")}</p>
        <div class="row">
          ${w.configured?`<a class="primary" href="#new">${newLabel()}</a>`:fresh?button("starterTeam",L("选择大脑和力工","Choose brains & workers"),"primary",attr("local")):""}
          ${button("welcomeDemo",L("看一次离线演示","Try the offline demo"),w.configured||fresh?"btn":"primary")}
          ${muted(L("演示不需要账号，不花额度","No account or credits needed"))}</div>
        <div class="demoCaption">${L("御三家示例 · 可换成你接入的任意模型","Example trio · Choose any models you connect")}</div>
        <div class="beam" id="demoBeam"></div></section>
      <div class="guide">
      <div class="row"><h2>${w.configured?L("现在的成员","Current team"):L("接上你的模型","Connect your models")}</h2>${gap}
        ${button("welcomeRefresh",L("重新检测","Check again"),"link")}</div>
      ${w.configured?`<section class="welcomeReady">
        <div class="row">${w.brains.length?w.brains.map(id=>`<span class="readyChip">${avatar(id)}${esc(w.member_names[id]||id)}</span>`).join(""):muted("—")}${gap}${localLink}</div>
        ${!w.read_only&&additions.length?`<div class="row">${additions.map(t=>
          button("addInstalled",L(`把 ${t.label} 加入讨论`,`Add ${t.label} to discussions`),"btn",attr(t.id),"add")).join("")}</div>`:""}</section>`:""}
      <div class="roleIntro row"><span>${L("御三家只是推荐。每个接入的模型都能当大脑、力工或兼任。","The trio is optional. Each connected model can be a brain, a worker, or both.")}</span>
        ${w.read_only?"":`<a href="#settings/models/add">${L("添加其他模型","Add other models")}</a> <a href="#settings/roles">${L("分配大脑和力工","Assign roles")}</a>`}</div>
      <div class="connectPaths">
        <section>
          <div><h3>${L("已安装的工具","Installed tools")}</h3>
          <p>${esc(installed?L("已找到 "+installed+"。"+(tools.length===1?"再添加一个模型即可讨论。":"请先确认已登录。"),"Found "+installed+(tools.length===1?". Add a second model to start.":". Check that you’re signed in.")):L("未检测到常用工具。可以使用本地模型或 API。","No tools detected. Try a local model or an API."))}</p></div>
          ${w.read_only?muted(L("只读模式","Read only")):fresh&&tools.length>=1?button("starterTeam",L("选择成员","Choose members"),"pathLink",attr("local"),"next"):tools.length<2&&!w.configured?`<a href="#settings/models/add" class="pathLink">${L("添加模型","Add model")} ${icon("next")}</a>`:localLink}
        </section>
        <section>
          <div><h3>${L("本地模型与中转站","Local models and gateways")}</h3>
          <p>${w.magpie_listener?L("检测到 magpie 中转站。请按完整线路名选择具体型号。","The magpie gateway is available. Select models by their full route IDs."):L("选择本机 Ollama 型号，或通过 magpie 中转站选择具体型号。","Choose local Ollama models or specific models via the magpie gateway.")}</p></div>
          ${w.read_only?"":`<div class="row">${["ollama","magpie"].map(id=>{
            const label=id==="ollama"?"Ollama":L("magpie 中转站","magpie gateway");
            return fresh?button("starterTeam",label,"pathLink",attr(id),"next"):`<a href="#settings/models/${id}" class="pathLink">${label} ${icon("next")}</a>`;
          }).join("")}</div>`}
        </section>
        <section>
          <div><h3>${L("API 密钥","API keys")}</h3>
          <p>${L("支持 OpenAI、Anthropic 和兼容接口，也可以混用。","Combine OpenAI, Anthropic and compatible providers.")}</p></div>
          ${w.read_only?"":`<a href="#settings/models/add" class="pathLink">${L("添加模型","Add model")} ${icon("next")}</a>`}
        </section>
      </div>
      <div class="welcomeNotes">
        <p>${icon("shield")}<span>${officialNotice()} ${L("请勿把密钥写进问题。","Keep keys out of your questions.")}</span></p>
        <p>${icon("info")}<span>${L("检测和组队免费。开始讨论后，问题会发给所选服务，可能收费。建议先选 2～3 位。","Checks and setup are free. Starting a discussion sends your question to the selected services and may incur charges. Start with 2–3 participants.")}</span></p>
      </div>

      <details class="welcomeHelp"><summary>${L("第一次用？一分钟看懂几个词","New here? Key terms at a glance")}</summary>
        <div class="welcomeGlossary">${glossary.map(([k,desc])=>`<div class="glossaryItem"><b>${esc(k)}</b><span>${esc(desc)}</span></div>`).join("")}</div>
        <a href="#settings/roles">${L("前往「成员与分工」查看配置","View roles and members")} ${icon("next")}</a></details>

      <details class="welcomeHelp"><summary>${L("查看本机检测结果","View local checks")}</summary>
        <div class="welcomeChecks">${checks.map(([label,value,ok])=>`<div class="checkItem"><small>${esc(label)}</small><b class="${ok?"ok":"warn"}"><i class="checkDot"></i>${esc(value)}</b></div>`).join("")}</div>
        <small>${L("此处仅检查程序路径、商店安装记录与本机端口。如需核对登录或接口认证，请前往「设置 → 接口与连接」。","Checks local paths, Store registrations and ports only. Verify sign-in or provider auth under Settings → Connections.")}</small></details>
    </div></div>`;
    showDemoBeam();
  }
  async function starterTeam(source) {
    const seq=S.route, info=firstUse;
    if (S.page!=="welcome"||info.configured||info.read_only) return;
    const ollama=source==="ollama", gateway=source==="magpie"||ollama;
    showDialog(L("选择参会成员","Choose participants"),`<p id="teamLoading" role="status">${T("loading")}</p>`);
    const loading=$("#teamLoading");
    const active=()=>seq===S.route&&modal.open&&loading.isConnected;
    let data, catalog;
    try {
      data=await api("/api/v1/settings");
      if (!active()) return;
      if (gateway) catalog=await post(ollama?"models/ollama":"models/magpie",{});
    } catch(e) {
      if (!active()) return;
      loading.textContent=ollama?L("未读到本机 Ollama。请先启动 Ollama，或返回看免费演示。","Start Ollama or return to the free demo."):
        gateway?L("没有读到 magpie 的型号。请先打开本机的 magpie，或返回试用离线演示。","No magpie models found. Open magpie, or go back to try the offline demo."):e.message;
      return;
    }
    if (!active()) return;
    if (data.read_only||info.base_revision!==data.base_revision) {
      loading.textContent=L("设置刚刚变了，请返回并重新检查。","Settings changed. Go back and check again.");
      return;
    }
    const local=Object.entries(data.settings.models).filter(([id,m])=>enabled(m)&&m.max_calls!==0&&
      (!Object.hasOwn(info.tools,id)||info.tools[id])).map(([id,m])=>{
        const tool=providers()[m.interface]?.[0]||m.interface;
        const model=dict(m.model)?m.model.deliberate??m.model.default:m.model;
        const label=trio.includes(id)&&["claude-cli","codex-cli","agy"].includes(m.interface)?tool:memberName(id,m);
        return {id,label,source:[tool!==label&&tool,model!==label&&model].filter(Boolean).join(" · ")};
      });
    const choices=gateway?[...starterCatalog(catalog,ollama),...local]:local;
    const preferred=["workbuddy/deepseek-v4.1-flash","workbuddy/kimi-k3.1-pro"];
    const hasTrio=trio.every((id,i)=>choices.some(c=>c.id===id)&&info.tool_types[id]===["claude-cli","codex-cli","agy"][i]);
    const ordered=[...new Set([...preferred.map(m=>choices.findIndex(c=>c.label===m)),...choices.keys()])].filter(i=>i>=0);
    const picks=!gateway&&hasTrio?trio.map(id=>choices.findIndex(c=>c.id===id)):
      ordered.filter(i=>!gateway||!choices[i].id).slice(0,2);
    const leader=choices.findIndex(c=>c.id===data.settings.chair);
    firstUse.selection={choices,revision:data.base_revision,models:data.settings.models,hasTrio,
      catalogs:new Set(gateway?[source]:[]),workers:choices.flatMap((c,i)=>c.id&&data.settings.workers.includes(c.id)?[i]:[]),
      critique:data.settings.critique!==false,picks,chair:picks.includes(leader)?leader:picks[0]};
    showStarter();
  }
  function starterCatalog(catalog,ollama) {
    return catalog.entries.filter(x=>!x.blocked&&!x.risks.length&&
      (ollama||!/^(auto|openai)\/|gemini|google|antigravity|vertex/i.test(x.model)))
      .map(x=>({label:x.model,ollama,source:ollama?"Ollama":viaMagpie()}));
  }
  async function addStarterCatalog(source) {
    const state=firstUse.selection, el=$("#starterChoices"), ollama=source==="ollama";
    if (!el||state.catalogs.has(source)) return;
    const catalog=await post(ollama?"models/ollama":"models/magpie",{});
    if (!el.isConnected||!modal.open||state!==firstUse.selection) return;
    const rows=starterCatalog(catalog,ollama);
    if (!rows.length) throw Error(L("没有可加入的型号，请在设置中核对目录。","No eligible models. Check the catalog in Settings."));
    state.chair=Number(val("starterChair"));
    state.choices.push(...rows); state.catalogs.add(source); state.query="";
    showStarter();
  }
  const starterName=c=>[c.label,c.source].filter(Boolean).join(" · ");
  function showStarter() {
    const {choices,picks,workers,chair,catalogs,hasTrio}=firstUse.selection;
    starterPreview=null;
    showDialog(L("选择参会成员","Choose participants"),
      `<p>${L("至少选 2 位，建议先用 2～3 位。主持人也参与讨论，负责整理结论。","Pick at least two. We recommend 2–3. The chair also participates and summarizes the discussion.")}</p>
      <small>${officialNotice()}</small>
      ${hasTrio?`<div class="row">${button("starterTrio",L("选中御三家","Select the trio"),"btn")}${muted("Claude Code · Codex · Antigravity")}</div>`:""}
      <div class="row">${["ollama","magpie"].filter(s=>!catalogs.has(s)).map(s=>button("starterCatalog","+ "+(s==="ollama"?"Ollama":L("magpie 中转站","magpie gateway")),"btn",attr(s))).join("")}
        <a href="#settings/models/add">${L("添加 API 或其他模型","Add API or other models")}</a></div>
      ${choices.length>6?input("starterSearch",L("搜索型号","Search models"),firstUse.selection.query||"",'type="search"')+
        `<div class="row" id="starterFilter" hidden><small id="starterHits" role="status"></small>${gap}${link("showAllModels",L("显示全部","Show all"),"")}</div>`:""}
      ${catalogs.has("magpie")?`<small>${L("magpie 负责转发。请按完整线路名选择模型。快速组队仅列出未触发风险提示的线路，其余可在设置中核对。","magpie routes requests. Choose a full route ID. Review flagged routes separately in Settings.")}</small>`:""}
      <div class="starterRow starterHeader"><span>${modelLabel()}</span><span>${L("大脑","Brain")}</span><span>${L("力工","Worker")}</span></div>
      <div id="starterChoices">${!choices.length?muted(L("未检测到可用成员。请从上方选择目录，或添加 API 型号。","No members detected. Choose a catalog above or add an API model.")):""}${choices.map((c,i)=>`<div class="starterRow"><div><b>${esc(c.label)}</b><small>${esc(c.source)}</small></div>
        ${["brain","worker"].map((role,j)=>check((j?"worker":"starter")+i,"",(j?workers:picks).includes(i),
          `data-index="${i}" data-side="${role}" aria-label="${esc(c.label+" · "+roleLabel(j?"workers":"brains"))}"`)).join("")}</div>`).join("")}</div>
      <div class="row" id="starterCount" aria-live="polite"></div>
      <label>${L("主持人","Chair")}<select id="starterChair"></select></label>
      ${catalogs.has("ollama")?`<small>${ollamaNote()}</small>`:""}
      <small>${L("大脑参与讨论和投票，力工按需协助。可兼任，求助会额外消耗额度。仅选已登录的工具，目录中的型号需自行确认额度。","Brains discuss and vote. Workers assist on request. Both roles can be selected. Assistance uses extra calls. Check sign-in and available credit.")}</small>`,
      button("cancel",back(),"btn")+gap+button("teamReview",L("确认成员","Review team"),"primary"));
    syncStarter(chair);
  }
  const selectedIndices=(side="brain")=>$$(`#starterChoices input[data-side="${side}"]:checked`).map(el=>Number(el.dataset.index));
  function filterStarter() {
    const search=$("#starterSearch");
    if (!search) return;
    firstUse.selection.query=search.value;
    const query=search.value.trim().toLowerCase();
    let hits=0, hidden=0;
    $$("#starterChoices .starterRow").forEach(row=>{
      row.hidden=!row.textContent.toLowerCase().includes(query);
      if (!row.hidden) hits++;
      else if ($("input:checked",row)) hidden++;
    });
    $("#starterFilter").hidden=!query;
    $("#starterHits").textContent=[hits?L(hits+" 个匹配",hits+" matches"):L("没有匹配的型号","No matches"),
      hidden&&L("另有 "+hidden+" 位已选成员被隐藏",hidden+" selected outside this search")].filter(Boolean).join(" · ");
  }
  function syncStarter(preferred) {
    filterStarter();
    const state=firstUse.selection, picks=selectedIndices(), n=picks.length;
    const leader=preferred??Number($("#starterChair").value);
    const chair=picks.includes(leader)?leader:picks[0];
    state.picks=picks; state.chair=chair; state.workers=selectedIndices("worker");
    $("#starterChair").innerHTML=picks.map(i=>option(i,starterName(state.choices[i]),chair)).join("");
    $("#starterChair").disabled=!n;
    const calls=n*(state.critique?3:2)+1;
    $("#starterCount").textContent=n<2?L("至少选择两位成员","Choose at least two members"):
      L(`已选 ${n} 位 · 整场预计 ${calls} 次调用`,`${n} selected · about ${calls} calls including wrap-up`);
    if (state.workers.length) $("#starterCount").textContent+=L(` · 力工 ${state.workers.length} 位，求助另计`,` · ${state.workers.length} workers, assistance extra`);
    $("#starterCount").classList.toggle("warn",n<2||n>3||state.workers.length>3);
    $('[data-act="teamReview"]').disabled=n<2;
  }
  async function reviewStarter() {
    const state=firstUse.selection, picks=selectedIndices(), chair=Number(val("starterChair"));
    if (picks.length<2||!picks.includes(chair)) throw Error(L("请至少选择两位成员并指定主持人。","Choose at least two members and a chair."));
    const workers=selectedIndices("worker");
    const selected=picks.map(i=>state.choices[i]);
    const models={}, used=new Set(Object.keys(state.models).map(k=>k.toLowerCase()));
    let n=1;
    const assignments=new Map();
    function member(i) {
      const c=state.choices[i];
      if (c.id) return c.id;
      if (assignments.has(i)) return assignments.get(i);
      const prefix=c.ollama?"ollama":"magpie";
      while (used.has(prefix+n)) n++;
      const id=prefix+n++;
      models[id]=catalogMember(c.label,c.ollama);
      assignments.set(i,id);
      return id;
    }
    const ids=picks.map(member), leader=member(chair);
    const changes={brains:ids,workers:workers.map(member),mode:"discuss",chair:leader,chair_fallback:ids.filter(id=>id!==leader),finalizer:"",labor:{enabled:!!workers.length}};
    if (Object.keys(models).length) changes.models=models;
    const form=$("#starterChair");
    const result=await post("settings/preview",{base_revision:state.revision,changes});
    if (!modal.open||!form.isConnected||Number(form.value)!==chair||!same(picks,selectedIndices())||!same(workers,selectedIndices("worker"))) return;
    state.chair=chair;
    starterPreview={base_revision:result.base_revision,preview_id:result.preview_id};

    showDialog(L("确认参会成员","Confirm team"),`<p>${L("大脑","Brains")} · ${esc(selected.map(starterName).join(" + "))}</p>
      ${workers.length?`<p>${L("力工","Workers")} · ${esc(workers.map(i=>starterName(state.choices[i])).join(" + "))}</p>
        <small>${L("将开启讨论求助，实际求助时会额外调用力工。","Assistance will be enabled. Each worker request uses extra calls.")}</small>`:""}
      <b>${L("主持人","Chair")} · ${esc(starterName(state.choices[chair]))}</b>
      <p>${L("保存为默认讨论组，只讨论，不派任务。其他模型仍在清单中。保存不会启动 AI。","Save these participants for discussion only. Other models stay registered. Saving makes no model calls.")}</p>
      ${riskSummary(result,true)}${details(L("查看设置变化","View settings changes"),diffTable(result.changes))}`,
      button("starterBack",back(),"btn")+gap+button("teamSave",L("保存并提问","Save and write a question"),"primary",result.risk_blocks.length?"disabled":""));
  }
  async function addInstalled(id) {
    const info=firstUse, seq=S.route;
    if (!info.configured||info.read_only||!info.tools[id]||info.brains.includes(id)) return;
    const data=await api("/api/v1/settings");
    if (seq!==S.route) return;
    const d=data.settings;
    if (info.base_revision!==data.base_revision||!Object.hasOwn(d.models,id)||d.brains.includes(id))
      throw Error(L("设置刚刚变了，请刷新。","Settings changed. Please refresh."));
    const brains=[...d.brains,id], label=mid=>d.models[mid]?.display||mid;
    const result=await post("settings/preview",{base_revision:data.base_revision,changes:{brains}});
    if (seq!==S.route) return;
    starterPreview={base_revision:result.base_revision,preview_id:result.preview_id};
    showDialog(L("确认加入讨论","Confirm new participant"),
      `<h3>${esc(brains.map(label).join(" + "))}</h3>
      <p>${L("只给今后的讨论增加一位成员，保留已有主持人、助手和运行模式。保存不会启动 AI，旧议题不受影响。","Adds a participant for future discussions. The chair, workers and mode stay unchanged. No calls are started and existing topics are unaffected.")}</p>
      ${d.mode==="work"?`<p class="warn">${L("当前为工作模式，请核对执行者和审查人权限。","Work mode is active. Review executor and reviewer permissions.")}</p>`:""}
      ${riskSummary(result,true)}${details(L("查看设置变化","View changes"),diffTable(result.changes))}`,
      button("cancel",back(),"btn")+gap+button("teamSave",L("保存阵容","Save team"),"primary",result.risk_blocks.length?"disabled":""));
  }
  async function saveStarter() {
    if (!starterPreview||S.page!=="welcome"||!modal.open) return;
    acknowledge();
    await commit("settings/save",starterPreview);
    starterPreview=null;
    modal.close();
    if (firstUse.configured) return route(true);
    location.hash="new";
  }

  async function welcomeDemo() {
    const seq=S.route;
    showDialog(L("离线演示","Offline demo"),`<p role="status">${L("正在用模拟成员运行讨论…","Running a simulated discussion…")}</p>`);
    const dialog=$(".dialogBody",modal);
    const result=await post("demo",{});
    if (seq!==S.route||!modal.open||!dialog.isConnected) return;
    showDialog(L("离线演示完成","Offline demo complete"),`<pre class="welcomeReport">${esc(result.report.split("\n").slice(0,-1).join("\n"))}</pre>`,
      button("sampleReport",L("查看示例报告","View sample report"),"btn")+gap+button("cancel",L("返回上手指南","Back to getting started"),"primary"));
    $("#modal [data-act=sampleReport]").onclick=()=>showDialog(L("示例报告","Sample report"),
      `<pre id="reportBody" class="welcomeReport">${esc(result.markdown)}</pre>`,
      button("copyReport",L("复制全文","Copy text"),"btn")+gap+button("cancel",T("close"),"primary"));
  }
  S.fetchNo=0;
  async function route(force=false) {
    const seq=++S.route, hash=location.hash.slice(1);
    const args=new URLSearchParams(hash);
    const previous=S.page;
    if (previous==="new"&&(hash!=="new"||force)) rememberDraft();
    pendingImport=null; importRequest++;
    const carry=hash==="new"&&["topic","home"].includes(previous)?nextQuestion:null;
    nextQuestion=null;
    const tab=hash.split("/")[1];
    const name=args.get("topic")||"";
    const next=hash.startsWith("settings/")||hash==="settings"?"settings":hash==="new"?"new":
      name?"topic":hash==="welcome"||!S.topics.length?"welcome":"home";
    dismiss(); closeDetail(); modal.close(); S.render++; S.fetchNo++;
    const sameTopic=next==="topic"&&name===S.current&&S.view;
    S.page=next;
    S.tab=next==="settings"?(Object.hasOwn(sections(),tab)?tab:"models"):tabs.includes(args.get("tab"))?args.get("tab"):"talk";
    S.current=name;
    S.planPath=""; S.unread=0; S.topicError=0;
    app.dataset.page=next; here();
    $("#latest").hidden=true;
    if (!sameTopic) {
      disposeBeams(); delete $("#head").dataset.name; app.classList.remove("reading");
      $("#banner").innerHTML=""; $("#head").innerHTML=""; $("#strip").innerHTML="";
      $("#view").innerHTML=empty(T("loading")); scroll.scrollTop=0;
    }
    topics(); document.title=T("app_name");
    if (next==="home") { S.view=null; return homePage(); }
    if (next==="welcome") {
      S.view=null;
      const info=await post("welcome",{});
      if (seq===S.route) welcomePage(info);
      return;
    }
    if (next!=="topic") {
      S.view=null;
      if (previous!==next||!saved||saved.page!==next||force) {
        const data=await Promise.all([api("/api/v1/settings"),api("/api/v1/capabilities"),creating()?api("/api/v1/projects"):null]);
        if (seq!==S.route) return;
        [saved,caps]=data; saved.page=next; draft=structuredClone(saved.settings);
        teams=null; undoTeam=null;
        if (!saved.read_only) reloadTeams();
        draft.chair_fallback??=[]; projects=data[2]?.projects||[];
        if (creating()) {
          const previousDraft=unsent;
          resetComposer();
          if (carry) {
            const {home,...fields}=carry;
            Object.assign(form,fields);
            if (home) homeText="";
            else draft.mode="discuss";
          } else if (previousDraft) {
            form=previousDraft.fields;
            if (previousDraft.revision===saved.base_revision) draft=previousDraft.settings;
            else toast(L("已恢复问题和目录。设置有变化，请核对新阵容和运行模式。","Question and folder restored. Settings changed. Check the team and mode."));
          }
        }
      }
      if (creating()) newPage(); else settingsPage();
      if (hash==="settings/models/add") {
        history.replaceState(null,"","#settings/models");
        chooseProvider();
      }
      if (["settings/models/magpie","settings/models/ollama"].includes(hash)&&!saved.read_only) {
        history.replaceState(null,"","#settings/models");
        await openMagpie(hash.endsWith("/ollama"));
      }
      return;
    }
    if (!sameTopic) { filters={}; folded.clear(); S.view=null; $("#rail").innerHTML=""; }
    if (sameTopic) { switched=true; await renderTopic(S.view); }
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
    if (k==="laborEnabled") {
      draft.labor.enabled=el.checked;
      if (creating()) refreshConfig();
    } else if (k==="allReviewers") {
      draft.reviewers=el.checked?"brains":[...activeIds("brains")];
      refreshConfig();
    } else if (k==="allExecutors") {
      draft.executors=el.checked?null:participants();
      refreshConfig();
    } else if (el.dataset.role) {
      if (el.dataset.role==="executors") draft.executors??=participants();
      role(el.dataset.role,el.dataset.value,el.checked);
      normalizeRoles(); refreshConfig();
    } else if (k==="critique_peers") {
      draft[k]=el.value===""?null:el.value==="all"?"all":Number(el.value);
      if (creating()) { $("#formatPicker").innerHTML=formatPicker(); rehearse(); }
    } else if (["call_retries","invalid_json_retries"].includes(k)) {
      draft[k]=Number(el.value);
    } else if (["mode","policy","chair","finalizer","team_name","critique","max_calls","max_parallel"].includes(k)) {
      draft[k]=el.type==="checkbox"?el.checked:el.type==="number"?(el.value===""?null:Number(el.value)):el.value;
      if (k==="max_calls") $("#budgetHint").innerHTML=budgetHint();
      if (["mode","policy","chair"].includes(k)) normalizeRoles();
      if (["mode","policy","chair","finalizer","critique"].includes(k)) refreshConfig();
    }
    dirty();
  }
  document.addEventListener("input",e=>{
    const el=e.target;
    if (el.closest("#starterChoices")) return syncStarter();
    if (el.id==="starterSearch") return filterStarter();
    if (el.id==="useDesktopKey") {
      $("#envEntry").hidden=$("#env").disabled=el.checked;
      $("#keyGuide").hidden=!el.checked;
    }
    if (el.closest("#mpBody")) return filterMagpie();
    if (el.id==="url"&&edit?.wizard&&remote(edit.iface)) {
      const [, ,defaultURL,defaultEnv]=providers()[edit.iface];
      if (val("url").replace(/\/+$/,"")!==defaultURL&&defaultEnv&&val("env")===defaultEnv) {
        $("#env").value="";
        $("#env").placeholder=L("请为自定义地址指定变量名","Choose a variable for this endpoint");
      }
    }
    if (modal.open&&$("#decisionCommand")&&modal.contains(el)) refreshCommand();
    if (el.dataset.filter) {
      const value=el.type==="checkbox"?el.checked:el.value;
      if (value) filters[el.dataset.filter]=value; else delete filters[el.dataset.filter];
      return filterTimeline(el.id);
    }
    if (modal.open&&el.closest("#modelFields,#effortFields,#remote,#interface")) {
      $("#probe").replaceChildren(); $("#error").textContent="";
    }
    if (el.id==="ask") homeText=el.value;
    if (el.id==="q") { S.filter=el.value; topics(true); }
    if (el.closest("#config")) changeConfig(el);
    if (creating()&&["title","brief_text","project_dir","launch"].includes(el.id)) {
      if (el.id==="launch") form.start=el.checked;
      else form[el.id]=el.value;
    }
  });
  function setBrief(text) {
    const target=$("#brief_text");
    if (text.length>target.maxLength) throw Error(L("合计超过 120000 字符，请先精简正文或文件。","Combined text exceeds 120,000 characters. Shorten the brief or the file."));
    target.value=form.brief_text=text;
  }
  async function importBrief(el) {
    const file=el.files[0], request=++importRequest;
    el.value=""; pendingImport=null;
    if (file.size>256*1024) throw Error(L("文件超过 256 KiB","File exceeds 256 KiB"));
    const bytes=await file.arrayBuffer();
    if (request!==importRequest||!el.isConnected||modal.open) return;
    let text;
    try { text=new TextDecoder("utf-8",{fatal:true}).decode(bytes).replace(/\r\n?/g,"\n"); }
    catch { throw Error(L("无法读取，请另存为 UTF-8 文本。","Save the file as UTF-8 text and try again.")); }
    if (!text.trim()||text.includes("\0")) throw Error(L("请选择有内容的 UTF-8 文本文件。","Choose a non-empty UTF-8 text file."));
    const max=$("#brief_text").maxLength;
    if (text.length>max) throw Error(L("文件内容超过 120000 字符，请先精简。","File text exceeds 120,000 characters. Shorten it first."));
    if (!form.brief_text) return setBrief(text);
    pendingImport={el,text};
    const tooLong=form.brief_text.length+2+text.length>max;
    showDialog(L("如何导入文件？","Import text"),
      `<p>${esc(file.name)} · ${text.length.toLocaleString()} ${L("字符","characters")}</p>
       <p>${L("追加会保留已有正文，替换会删除原文。","Append keeps the existing brief. Replace removes it.")}</p>
       ${tooLong?`<p class="warn">${L("追加后超过 120000 字符，请先精简正文。","Appending would exceed 120,000 characters. Shorten the brief first.")}</p>`:""}`,
      button("cancel",no(),"btn")+gap+button("importReplace",L("替换正文","Replace"),"btn bad")+
      button("importAppend",L("追加到末尾","Append"),"primary",tooLong?"disabled":""));
  }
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
      if (el.id==="import"&&el.files[0]) await importBrief(el);
    } catch(err) {report(err);}
  });
  // 从光轨跳转前，先回到没有筛选的完整讨论。
  async function wholeTalk(v) {
    if (S.tab==="talk"&&!Object.keys(filters).length) return;
    filters={}; S.tab="talk";
    history.replaceState(null,"",tabLink(v,"talk"));
    await renderTopic(v,true);
    stage?.repaint();
  }
  async function action(el) {
    const act=el.dataset.act, value=el.dataset.value, v=S.view;
    switch (act) {
      case "discardDraft":
        return showDialog(L("清空这份草稿？","Clear this draft?"),
          L("将清空问题和目录，恢复默认阵容和预算。此操作无法撤销。","This clears the question and folder and resets the team and budget. This cannot be undone."),
          button("cancel",no(),"btn")+gap+button("clearDraft",L("确认清空","Clear draft"),"btn bad"));
      case "clearDraft":
        modal.close(); resetComposer(); newPage(); return $("#title").focus();
      case "importAppend": case "importReplace": {
        if (!pendingImport || !pendingImport.el.isConnected) return;
        const {text}=pendingImport;
        setBrief(act==="importAppend"?form.brief_text+"\n\n"+text:text);
        pendingImport=null; modal.close(); return $("#brief_text").focus();
      }
      case "pickParticipants": {
        const panel=$('#config details[data-fold="roles"]');
        if (panel) { panel.open=true; panel.querySelector("summary").focus(); panel.scrollIntoView({block:"start"}); }
        return;
      }
      case "format": return chooseFormat(value);
      case "roundLimit":
        $("#max_calls").value=roundCalls()*Number(value);
        return changeConfig($("#max_calls"));
      case "reportPreview": return previewReport(v);
      case "followUp": return followUp(v);
      case "followDraft": return followDraft(value);
      case "performance": dismiss(); return performanceDialog(v);
      case "reportSave": return saveReport(v,value);
      case "expandSummary": {
        const expanded=el.getAttribute("aria-expanded")!=="true";
        $(".takeaway").textContent=expanded?v.conclusion.summary:shortSummary(v.conclusion.summary);
        el.setAttribute("aria-expanded",String(expanded));
        el.textContent=expanded?L("收起摘要","Collapse summary"):L("展开摘要","Expand summary");
        return;
      }
      case "copySummary":
        try { await navigator.clipboard.writeText(v.conclusion.summary); toast(L("已复制摘要","Summary copied")); }
        catch { showDialog(L("请手动复制摘要","Copy the summary manually"),`<textarea readonly rows="8">${esc(v.conclusion.summary)}</textarea>`); $("textarea",modal).select(); }
        return;
      case "copyReport":
        await navigator.clipboard.writeText($("#reportBody").textContent);
        el.textContent=L("已复制","Copied"); return;
      case "welcomeDemo": return welcomeDemo();
      case "starterTeam": return starterTeam(value);
      case "starterCatalog": return addStarterCatalog(value);
      case "starterTrio":
        $$('#starterChoices input[data-side="brain"]').forEach(el=>el.checked=trio.includes(firstUse.selection.choices[el.dataset.index].id));
        return syncStarter();
      case "showAllModels":
        $("#starterSearch").value=""; filterStarter(); return $("#starterSearch").focus();
      case "starterBack": return showStarter();
      case "addInstalled": return addInstalled(value);
      case "teamReview": return reviewStarter();
      case "teamSave": return saveStarter();
      case "updateAction": return refreshUpdates(value);
      case "welcomeRefresh": return route(true);
      case "sidebar": return showSide("left");
      case "overview": closeDetail(); return showSide("right");
      case "planStep": location.hash=tabLink(v,"plan"); return;
      case "goto": await wholeTalk(v); return goTo(value);
      case "lane":
        if (S.tab!=="talk") await wholeTalk(v);
        if (filters.model===value) delete filters.model; else filters.model=value;
        filterTimeline();
        return $$(".laneName button").find(b=>b.dataset.value===value)?.focus({preventScroll:true});
      case "dismiss": return dismiss();
      case "theme": {
        const inConfig=!!el.closest("#config");
        localStorage.setItem("gs.theme",theme()==="dark"?"light":"dark");
        setTheme(); chrome();
        if (S.page==="settings"&&S.tab==="appearance") refreshConfig();
        repaintBeams();
        (inConfig?$("#config [data-act=theme]"):$("#bar [data-act=theme]"))?.focus();
        return;
      }
      case "lang": lang=L("en","zh"); localStorage.setItem("gs.lang",lang); chrome();
        refreshUpdates().catch(()=>{});
        if (creating()) { dismiss(); newPage(); return $("#title").focus(); }
        return route();
      case "foldAct": return foldAct(el.closest(".act"),!folded.has(value));
      case "phase": {
        await wholeTalk(v);
        const target=$$(".act").find(e=>e.dataset.stage===value);
        if (target) { foldAct(target,false); $(".actToggle",target).focus({preventScroll:true}); glide(topOf(target)-72); }
        return;
      }
      case "latest": return glide(scroll.scrollHeight);
      case "unfold": return unfold(el.closest("article"));
      case "field":
        await inspect({type:"result",key:value});
        $$("#detailBody .kv-item").find(x=>x.dataset.field===el.dataset.field)?.scrollIntoView({block:"start"});
        return;
      case "absence": dismiss(); return inspect({type:"absence",id:value});
      case "resetFilters":
        filters={}; filterTimeline();
        return $(".actToggle")?.focus({preventScroll:true});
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
      case "full":
        $("#bar").inert=$("main").inert=app.classList.toggle("full");
        return;
      case "copy": await navigator.clipboard.writeText(el.dataset.copy); el.textContent=L("已复制","Copied"); return;
      case "snapshot": return snapshot();
      case "revive": return confirmDecision("revive",value);
      case "decide": return confirmDecision(value);
      case "start": return confirmDecision("start");
      case "send": return sendDecision();
      case "cancel": return modal.close();
      case "discard": return route(true);
      case "newTeam": return editTeam("");
      case "reloadTeams": return reloadTeams();
      case "useTeam": return useTeam(teams.teams[value]);
      case "undoTeam": return useTeam(null);
      case "manageTeam": return editTeam(value);
      case "deleteTeam": return confirmTeamDelete(value);
      case "renameTeam": case "saveTeam": case "confirmTeamDelete": return writeTeam(value,act);
      case "add": return chooseProvider();
      case "mpOpen": return openMagpie();
      case "ollamaOpen": return openMagpie(true);
      case "mpManual": return editModel("",false,"magpie");
      case "mpReview": return reviewMagpie();
      case "mpBack":
        $("#mpForm").hidden=false; $("#mpReview").hidden=true;
        $("footer",modal).innerHTML=edit.footer; filterMagpie(); return;
      case "mpApply": return applyMagpie();
      case "clone": return chooseProvider(value);
      case "provider": return editModel(edit.copyId,!!edit.copyId,value);
      case "setupChoose":
        $("#error").textContent="";
        return chooseProvider(edit.copyId,{state:edit,nodes:[...$(".dialogBody",modal).children]});
      case "setupReview": return reviewModel();
      case "setupBack": return showSetupReview(null);
      case "setupApply": return applyModel();
      case "onlyNewBrains": return onlyNewBrains(false);
      case "confirmBrains": return onlyNewBrains(true);
      case "edit": return editModel(value);
      case "apply": return applyModel();
      case "delete":
        delete draft.models[edit.id];
        for (const k of ["brains","workers","executors","reviewers"]) if (Array.isArray(draft[k])) role(k,edit.id,false);
        normalizeRoles(); modal.close(); return refreshConfig();
      case "match": return modelPreview();
      case "restore": return reviewBackup(value);
      case "keySave": case "keyReplace": case "keyRemove": return manageKey(value,act.slice(3).toLowerCase());
      case "keySwitch": return switchKey(value);
      case "verify": case "check": case "refresh": return probe(value,act);
      case "stages": {
        const old=readStage(value);
        edit[value]=dict(old)?old.default??old.deliberate??"":edit.wizard?{default:old}:Object.fromEntries(caps.kinds.map(k=>[k,old]));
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
    if (e.target.closest("a")&&!$("#veil").hidden) dismiss();
    const el=e.target.closest("[data-act]");
    if (!el||el.disabled||writing) return;
    const lock=["reportPreview","reportSave","verify","keySwitch","keySave","keyRemove","keyReplace","starterTeam","starterCatalog","teamReview","teamSave","addInstalled","updateAction","mpReview","setupReview","reloadTeams","renameTeam","saveTeam","confirmTeamDelete","restore","match","preview","previewSave","create","save","send","check","refresh","validate"].includes(el.dataset.act);
    if (lock) {
      el.disabled=true;
      if (modal.open) $("#error").textContent="";
    }
    try {await action(el);} catch(err) {report(err);}
    finally {if (lock) el.disabled=false;}
  });
  modal.oncancel=e=>{if (writing) e.preventDefault();};
  document.addEventListener("keydown",e=>{
    if (e.key==="Tab"&&!modal.open&&(!$("#veil").hidden||app.classList.contains("full"))) {
      const pane=$(app.classList.contains("full")?"#detail":app.classList.contains("show-left")?"#sidebar":"#rail");
      const controls=$$("button:enabled,a[href],summary,input:enabled,select:enabled,textarea:enabled,[tabindex]",pane).filter(x=>x.tabIndex>=0&&x.getClientRects().length);
      if (document.activeElement===(e.shiftKey?controls[0]:controls.at(-1))) {
        e.preventDefault(); (e.shiftKey?controls.at(-1):controls[0])?.focus();
      }
    }
    if ((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&!modal.open) {
      e.preventDefault();
      if (!app.classList.contains("show-left")) showSide("left");
      else $("#q").focus();
    }
    if (e.target.id==="ask"&&e.key==="Enter"&&!e.shiftKey&&!e.isComposing) { e.preventDefault(); submitAsk(); }
    if (e.target.id==="q"&&e.key==="Enter"&&!e.isComposing) {
      // 关闭搜索会把焦点还给原输入框，不能把同一次回车也交给草稿。
      e.preventDefault();
      $("#topics a")?.click();
    }
    if (e.key==="Escape"&&!modal.open) { if (!$("#veil").hidden) dismiss(); else closeDetail(); }
  });
  addEventListener("resize",()=>{ if (!$("#veil").hidden) dismiss(); });
  $("#strip").addEventListener("click",e=>{
    if (!e.target.closest("#mini")||!strip) return;
    const key=strip.near(e.clientX-$("#mini").getBoundingClientRect().left);
    if (key) action({dataset:{act:"goto",value:key}}).catch(report);
  });
  addEventListener("hashchange",()=>route().catch(routeError));
  chrome();
  refreshUpdates().catch(()=>{});
  (async()=>{
    try {await loadTopics(); await route();}
    catch(e) {connection(false);routeError(e);}
    // 只暂停页面自己的定时刷新。讨论调度、提交后的主动检查不依赖页面可见性。
    const refresh=()=>!document.hidden&&poll();
    const clock=()=>!document.hidden&&tick();
    setInterval(refresh,2500);
    setInterval(clock,1000);
    document.addEventListener("visibilitychange",()=>{clock();refresh();});
  })();
})();
