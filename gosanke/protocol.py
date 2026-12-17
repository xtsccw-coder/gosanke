"""协议：阶段定义、提示组装、从发言里取出 JSON、按阶段规范化和校验。"""
from __future__ import annotations

import json
import re
import string

from .config import MEMBER_IDS, PROMPTS, normalize_member_id

PHASE_INFO = {
    "propose": {"name": "各自出方案", "kind": "deliberate"},
    "critique": {"name": "交叉评审", "kind": "deliberate"},
    "synthesize": {"name": "主席综合", "kind": "deliberate"},
    "vote": {"name": "表决", "kind": "deliberate"},
    "execute": {"name": "执行任务", "kind": "execute"},
    "review": {"name": "审查任务", "kind": "review"},
    "finalize": {"name": "收尾总结", "kind": "review"},
}

VOTE_MAP = {
    "agree": "agree", "同意": "agree", "approve": "agree", "approved": "agree", "yes": "agree", "accept": "agree",
    "lgtm": "agree", "赞成": "agree",
    "amend": "amend", "修改": "amend", "agree_with_changes": "amend", "conditional": "amend", "修改后同意": "amend",
    "有条件同意": "amend", "changes": "amend",
    "dissent": "dissent", "反对": "dissent", "reject": "dissent", "disagree": "dissent", "no": "dissent",
    "object": "dissent", "objection": "dissent",
}
VERDICT_MAP = {
    "pass": "pass", "通过": "pass", "approve": "pass", "approved": "pass", "ok": "pass", "lgtm": "pass",
    "fail": "fail", "不通过": "fail", "reject": "fail", "rejected": "fail", "needs_changes": "fail",
    "changes_requested": "fail", "返工": "fail", "failed": "fail",
}
BLOCKING_SEVERITIES = frozenset({"high", "medium", "critical", "blocker", "severe", "高", "中", "严重", "致命", "一般"})
TASK_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")
STATUS_MAP = {
    "done": "done", "完成": "done", "success": "done", "completed": "done",
    "partial": "partial", "部分完成": "partial",
    "blocked": "blocked", "卡住": "blocked", "需要主人": "blocked", "needs_human": "blocked",
}
OUTCOME_MAP = {
    "success": "success", "成功": "success", "完成": "success", "done": "success",
    "partial": "partial", "部分完成": "partial",
    "failed": "failed", "失败": "failed", "fail": "failed",
}


# ---------------------------------------------------------------- 提示
def template(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def render(name: str, **values) -> str:
    vals = {k: ("" if v is None else str(v)) for k, v in values.items()}
    return string.Template(template(name)).safe_substitute(vals).strip() + "\n"


def bullet(items, empty: str = "（无）") -> str:
    items = [i for i in (items or []) if str(i).strip()]
    return "\n".join(f"- {i}" for i in items) if items else empty


# ---------------------------------------------------------------- 取 JSON
_FENCE = re.compile(r"^[ \t]*(`{3,})([^`\r\n]*)\r?$", re.M)
_TRAILING_COMMA = re.compile(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])')


def _loads(s: str):
    # 先整段匹配字符串，原样保留其中的逗号和转义字符。
    try:
        return json.loads(_TRAILING_COMMA.sub(lambda m: "" if m[0] == "," else m[0], s))
    except (ValueError, RecursionError):
        return None


def _top_level_objects(text: str) -> list[dict]:
    dec = json.JSONDecoder()
    out, i, n = [], 0, len(text)
    while i < n:
        j = text.find("{", i)
        if j < 0:
            break
        try:
            obj, end = dec.raw_decode(text, j)
        except json.JSONDecodeError:
            i = j + 1
            continue
        if isinstance(obj, dict):
            out.append(obj)
        i = end
    return out


def extract_json(text: str | None) -> dict | None:
    """最后的协议块优先。未闭合时不能退回旧票或挑出其中的局部对象。"""
    if not text:
        return None
    tagged, plain, prose = [], [], []
    start, label, pos, marker = None, "", 0, ""
    for fence in _FENCE.finditer(text):
        tag = fence[2].strip().lower()
        if start is None:
            prose.append(text[pos:fence.start()])
            start, label, marker = fence.end(), tag, fence[1]
        elif not tag and len(fence[1]) >= len(marker):
            if label in ("json", "jsonc"):
                tagged.append(text[start:fence.start()])
            elif not label:
                plain.append(text[start:fence.start()])
            start, pos = None, fence.end()
        elif label in ("json", "jsonc") and tag in ("json", "jsonc"):
            # 补交可能紧跟在未闭合的旧块后面。
            start, label, marker = fence.end(), tag, fence[1]
    if start is not None and label in ("json", "jsonc"):
        return None
    for block in reversed(tagged):
        value = _loads(block)
        if isinstance(value, dict):
            return value
        if value is None and block.strip() != "null":
            return None  # 有标签但内容损坏，不能悄悄采用之前的决定
    if start is not None and not label:
        return None
    for block in reversed(plain):
        value = _loads(block)
        if isinstance(value, dict):
            return value
    if start is None:
        prose.append(text[pos:])
    # 无围栏时只接受完整的最外层对象，失败后不从内部的左花括号重试。
    body = "\n".join(prose)
    last = None
    depth = 0
    quoted = escape = False
    for i, ch in enumerate(body):
        if not depth:
            if ch == "{":
                begin, depth = i, 1
            continue
        if escape:
            escape = False
        elif quoted and ch == "\\":
            escape = True
        elif ch == '"':
            quoted = not quoted
        elif not quoted and ch == "{":
            depth += 1
        elif not quoted and ch == "}":
            depth -= 1
            if not depth:
                obj = _loads(body[begin:i + 1])
                if isinstance(obj, dict):
                    last = obj
    return last if not depth and isinstance(last, dict) else None


# ---------------------------------------------------------------- 规范化
def _canon(value, mapping: dict) -> str | None:
    if not isinstance(value, str):
        return None
    v = value.strip()
    return mapping.get(v.lower(), mapping.get(v))


def _str_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, str):
                if x.strip():
                    out.append(x.strip())
            elif x is not None:
                out.append(json.dumps(x, ensure_ascii=False))
        return out
    return [str(v)]


def _string_field(d: dict, key: str, errors: list) -> None:
    value = d.get(key, [])
    if not isinstance(value, str) and (not isinstance(value, list) or any(not isinstance(x, str) for x in value)):
        errors.append(f"{key} 必须是字符串或字符串数组")
        value = []
    d[key] = _str_list(value)


def norm_labor_requests(reqs) -> list[dict]:
    out = []
    for r in reqs or []:
        if isinstance(r, str):
            r = {"prompt": r}
        if not isinstance(r, dict):
            continue
        prompt = str(r.get("prompt") or r.get("task") or r.get("question") or "").strip()
        if not prompt:
            continue
        kind = str(r.get("kind") or "text").strip().lower()
        kind = "read" if kind in ("read", "agent", "project", "只读") else "text"
        out.append({"worker": str(r.get("worker") or "").strip(), "kind": kind, "prompt": prompt,
                    "why": str(r.get("why") or r.get("reason") or "").strip()})
    return out


def _has_cycle(deps: dict[str, list[str]]) -> list[str] | None:
    color: dict[str, int] = {}
    stack: list[str] = []

    def dfs(u: str) -> list[str] | None:
        color[u] = 1
        stack.append(u)
        for v in deps.get(u, []):
            if color.get(v) == 1:
                return stack[stack.index(v):] + [v]
            if color.get(v) is None:
                c = dfs(v)
                if c:
                    return c
        stack.pop()
        color[u] = 2
        return None

    for node in deps:
        if color.get(node) is None:
            c = dfs(node)
            if c:
                return c
    return None


def validate_plan(data: dict, *, enabled: list[str], labor_ids: list[str], reviewer_of: dict) -> tuple[list, list]:
    errors: list[str] = []
    warnings: list[str] = []
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        return ["计划里没有任务（tasks 为空）"], warnings
    seen: set[str] = set()
    for i, t in enumerate(tasks):
        if not isinstance(t, dict):
            errors.append(f"第 {i + 1} 个任务不是对象")
            continue
        tid = t.get("id")
        if not isinstance(tid, str) or not TASK_ID.fullmatch(tid):
            errors.append(f"第 {i + 1} 个任务 id 必须是 1～32 位英文字母、数字、下划线或短横线")
            tid = t["id"] = f"invalid_{i}"
        if tid.lower() in seen:
            errors.append(f"任务 id 重复：{tid}")
        seen.add(tid.lower())
        owner = normalize_member_id(t.get("owner"))
        if owner is None:
            errors.append(f"{tid} 的 owner「{t.get('owner')}」不认识，只能是 {'/'.join(enabled)}、labor:<力工id> 或 human")
        elif owner.startswith("labor:") and owner[6:] not in labor_ids:
            errors.append(f"{tid} 的力工「{owner[6:]}」不存在或不支持执行任务，可用执行力工：{', '.join(labor_ids) or '无'}")
        elif owner in MEMBER_IDS and owner not in enabled:
            errors.append(f"{tid} 派给了不可用的成员 {owner}，可用成员：{', '.join(enabled)}")
        t["owner"] = owner or t.get("owner")
        if owner == "human":
            t["reviewer"] = None
        else:
            reviewer = normalize_member_id(t.get("reviewer"))
            if reviewer not in enabled or reviewer == owner:
                fix = reviewer_of.get(owner) if owner in MEMBER_IDS else None
                if fix not in enabled or fix == owner:
                    fix = next((m for m in enabled if m != owner), None)
                if t.get("reviewer"):
                    warnings.append(f"{tid} 的审查者「{t.get('reviewer')}」不可用或与执行者相同，已改为 {fix}")
                if not fix and (owner in enabled or (owner or "").startswith("labor:") and owner[6:] in labor_ids):
                    errors.append(f"{tid} 找不到独立审查者")
                t["reviewer"] = fix
            else:
                t["reviewer"] = reviewer
        t["title"] = str(t.get("title") or tid).strip()
        for field in ("files", "depends", "acceptance"):
            values = t.get(field)
            if values is not None and not isinstance(values, str) and (
                    not isinstance(values, list) or any(not isinstance(x, str) for x in values)):
                errors.append(f"{tid} 的 {field} 必须是字符串或字符串数组")
        t["files"] = _str_list(t.get("files"))
        t["depends"] = [str(x).strip() for x in _str_list(t.get("depends"))]
        t["acceptance"] = _str_list(t.get("acceptance"))
        t["instructions"] = t["instructions"].strip() if isinstance(t.get("instructions"), str) else ""
        if not t["instructions"]:
            errors.append(f"{tid} 缺少 instructions（具体做什么）")
        if owner not in ("human", None) and not t["acceptance"]:
            warnings.append(f"{tid} 没写验收标准")
    ids = {t["id"] for t in tasks if isinstance(t, dict)}
    deps = {t["id"]: t["depends"] for t in tasks if isinstance(t, dict)}
    for tid, ds in deps.items():
        for d in ds:
            if d not in ids:
                errors.append(f"{tid} 依赖的任务 {d} 不存在")
    cyc = _has_cycle({k: [d for d in v if d in ids] for k, v in deps.items()})
    if cyc:
        errors.append("任务依赖成环：" + " → ".join(cyc))
    return errors, warnings


def has_blocking_issue(review: dict) -> bool:
    return any(str(i.get("severity", "")).strip().lower() in BLOCKING_SEVERITIES for i in review.get("issues", []))


def normalize(phase: str, data: dict | None, *, mode: str = "work", enabled: list[str] | None = None,
              labor_ids: list[str] | None = None, reviewer_of: dict | None = None,
              peers: list[str] | None = None) -> tuple[dict | None, list, list]:
    """返回（规范化后的数据, 必须打回的错误, 只记录的警告）。"""
    if not isinstance(data, dict):
        return None, ["没有找到合法的 json 代码块"], []
    errors: list[str] = []
    warnings: list[str] = []
    d = dict(data)
    arrays = {"propose": "tasks", "critique": "reviews", "vote": "amendments", "review": "issues"}
    for key in ("labor_requests", arrays.get(phase)):
        if key and d.get(key) is not None:
            allowed = dict if key in ("tasks", "reviews") else (str, dict)
            if not isinstance(d[key], list) or any(not isinstance(entry, allowed) for entry in d[key]):
                errors.append(f"{key} 必须是符合本阶段格式的数组")
                d[key] = []
    d["summary"] = str(d.get("summary") or "").strip()
    if not d["summary"]:
        warnings.append("缺少 summary")
    for req in d.get("labor_requests") or []:
        if isinstance(req, dict) and any(not isinstance(req[k], str) for k in ("prompt", "worker", "kind")
                                         if req.get(k) is not None):
            errors.append("力工的 prompt、worker 和 kind 必须是字符串")
    d["labor_requests"] = norm_labor_requests(d.get("labor_requests"))
    d["questions_for_user"] = _str_list(d.get("questions_for_user"))

    if phase in ("synthesize", "finalize"):
        for key in ("decided", "to_verify", "verified_by"):
            _string_field(d, key, errors)
    if phase == "propose":
        for key in ("summary", "approach"):
            if not isinstance(data.get(key), str) or not data[key].strip():
                errors.append(f"方案缺少非空的 {key}")
        d["tasks"] = [t for t in (d.get("tasks") or []) if isinstance(t, dict)]
        d["risks"] = _str_list(d.get("risks"))
    elif phase == "critique":
        d["reviews"] = [r for r in (d.get("reviews") or []) if isinstance(r, dict)]
        targets = peers if peers is not None else (enabled if enabled is not None else MEMBER_IDS)
        if not any(normalize_member_id(r.get("of")) in targets for r in d["reviews"]):
            errors.append("reviews 至少要评审一家实际提交方案的其他成员（of 填成员 id）")
    elif phase == "synthesize":
        if mode == "work":
            e, w = validate_plan(d, enabled=enabled if enabled is not None else list(MEMBER_IDS), labor_ids=labor_ids or [],
                                 reviewer_of=reviewer_of or {})
            errors += e
            warnings += w
        else:
            if not str(d.get("conclusion") or "").strip():
                errors.append("结论草案缺少 conclusion")
            d["action_items"] = _str_list(d.get("action_items"))
        d["open_disagreements"] = d.get("open_disagreements") or []
    elif phase == "vote":
        v = _canon(d.get("vote"), VOTE_MAP)
        if v is None:
            errors.append(f"vote 取值「{d.get('vote')}」无效，只能是 agree / amend / dissent")
        d["vote"] = v
        _string_field(d, "checked", errors)
        risk = d.get("residual_risk")
        if risk is not None and not isinstance(risk, str):
            errors.append("residual_risk 必须是字符串")
            risk = ""
        d["residual_risk"] = (risk or "").strip()
        if v == "agree":
            for key in ("checked", "residual_risk"):
                if not d[key]:
                    warnings.append(f"同意票缺少 {key}")
        d["amendments"] = [a if isinstance(a, dict) else {"change": a} for a in (d.get("amendments") or [])]
        if d.get("dissent") not in (None, "", []) and not isinstance(d["dissent"], dict):
            errors.append("dissent 必须是对象")
        dis = d.get("dissent") if isinstance(d.get("dissent"), dict) else {}
        d["dissent"] = dis
        if v == "dissent":
            for key in ("failure_mode", "counter_proposal"):
                if not isinstance(dis.get(key), str) or not dis[key].strip():
                    errors.append(f"反对票缺少 dissent.{key}（须写失败模式和反提案）")
        if v == "amend" and not any(isinstance(a.get("change"), str) and a["change"].strip()
                                    for a in d["amendments"]):
            errors.append("修改票至少要有一条非空的 amendments.change")
    elif phase == "execute":
        s = _canon(d.get("status"), STATUS_MAP)
        if s is None:
            errors.append(f"status 取值「{d.get('status')}」无效，只能是 done / partial / blocked")
        d["status"] = s
        d["changed_files"] = _str_list(d.get("changed_files"))
        d["needs_human"] = str(d.get("needs_human") or "").strip()
    elif phase == "review":
        v = _canon(d.get("verdict"), VERDICT_MAP)
        if v is None:
            errors.append(f"verdict 取值「{d.get('verdict')}」无效，只能是 pass / fail")
        d["verdict"] = v
        d["issues"] = [i if isinstance(i, dict) else {"problem": str(i)} for i in (d.get("issues") or [])]
        if v == "fail" and not d["issues"]:
            errors.append("判了 fail 却没列 issues")
        if v == "pass" and has_blocking_issue(d):
            errors.append("存在中等或更严重的问题，不能判 pass，请核对问题等级和审查结论")
    elif phase == "finalize":
        o = _canon(d.get("outcome"), OUTCOME_MAP)
        if o is None:
            warnings.append(f"outcome 取值「{d.get('outcome')}」无效，按 partial 记")
            o = "partial"
        d["outcome"] = o
        d["followups"] = _str_list(d.get("followups"))
    return d, errors, warnings
