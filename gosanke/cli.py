"""命令行：gosanke new / run / start / status / list / approve / answer / reject / skip / revive / cancel / doctor / labor / web"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from .agents import make_members
from .config import (
    MEMBER_IDS,
    ROOT,
    _normalize_legacy_overlay,
    _reject_nonfinite,
    _tighten,
    config_changes,
    config_summary,
    deep_merge,
    load_config,
    normalize_member_id,
)
from .labor import LaborPool
from .orchestrator import KIND_TEXT, OUTCOME_TEXT, TASK_STATUS_TEXT, Orchestrator, reply_hint, restore_member_wait
from .topic import MODE_TEXT, POLICY_TEXT, Topic, TopicLocked, append_index, list_topics, resolve_topic, stamp
from .winutil import expand, pid_alive, start_detached

PHASE_TEXT = {"propose": "各自出方案", "critique": "交叉评审", "synthesize": "主席综合", "vote": "表决",
              "await_human": "等待主人", "execute": "执行中", "finalize": "收尾", "done": "完结", "cancelled": "已取消"}


def _set_path(d: dict, dotted: str, value) -> None:
    keys = dotted.split(".")
    if not all(keys):
        raise ValueError(f"配置项路径不完整：{dotted}")
    for k in keys[:-1]:
        d = d.setdefault(k, {})
        if not isinstance(d, dict):
            raise ValueError(f"配置层级冲突：{dotted} 的上级已设为单值")
    if keys[-1] in d and isinstance(d[keys[-1]], dict) != isinstance(value, dict):
        raise ValueError(f"配置层级冲突：{dotted} 不能同时设为单值和分项")
    d[keys[-1]] = value


def _parse_value(s: str):
    if s.strip().lower() in ("nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"):
        raise ValueError(f"不允许非有限数值：{s}")
    try:
        return json.loads(s, parse_constant=_reject_nonfinite)
    except json.JSONDecodeError:
        # PowerShell 5.1 传参会吃掉内层双引号：["codex","claude"] 到这里变成 [codex,claude]
        if s.startswith("[") and s.endswith("]"):
            return [x.strip().strip("'\"") for x in s[1:-1].split(",") if x.strip()]
        return s


def cmd_new(a, cfg) -> int:
    project = Path(expand(a.dir))
    if not project.is_dir():
        print(f"项目目录不存在：{project}")
        return 2
    brief = Path(a.brief).read_text(encoding="utf-8-sig") if a.brief else a.text
    preset = getattr(a, "preset", None)
    if getattr(a, "fast", False):
        if preset not in (None, "fast"):
            print("--fast 与 --preset standard/strict 冲突。")
            return 2
        preset = "fast"
    if preset == "strict" and a.policy not in (None, "strict"):
        print("--preset strict 与非 strict 的 --policy 冲突。")
        return 2
    overrides: dict = {}
    if a.members is not None:
        keep = {x.strip() for x in a.members.split(",") if x.strip()}
        bad = keep - set(MEMBER_IDS)
        if bad:
            print(f"不认识的成员：{', '.join(bad)}（只能是 {', '.join(MEMBER_IDS)}）")
            return 2
    if a.no_critique:
        overrides["critique"] = False
    if a.no_labor:
        _set_path(overrides, "labor.enabled", False)
    for item in a.set or []:
        if "=" not in item:
            print(f"--set 要写成 键=值：{item}")
            return 2
        k, v = item.split("=", 1)
        try:
            _set_path(overrides, k.strip(), _parse_value(v.strip()))
        except ValueError as e:
            print(f"--set {e}")
            return 2
    for key in ("mode", "policy", "chair", "max_calls"):
        if getattr(a, key):
            overrides[key] = getattr(a, key)
    if getattr(a, "finalizer", None):
        overrides["finalizer"] = a.finalizer
    if preset == "strict":
        overrides["policy"] = "strict"
    if preset == "fast":
        overrides["critique"] = False
    eff = deep_merge(cfg, _normalize_legacy_overlay(overrides))
    if (not isinstance(eff.get("members"), dict) or not isinstance(eff.get("labor", {}), dict)
            or any(not isinstance(value, dict) for value in eff["members"].values())):
        print("--set 配置层级冲突：members、成员配置和 labor 必须是对象。禁用请设置对应的 enabled=false。")
        return 2
    _tighten(eff, cfg)
    chair = eff.get("chair", "antigravity")
    enabled = [m for m in MEMBER_IDS if eff["members"].get(m) and eff["members"][m].get("enabled", True)]
    if a.members is not None:
        enabled = [m for m in enabled if m in keep]
    elif preset == "fast":
        order = [chair, eff.get("reviewer_of", {}).get(chair), *eff.get("chair_fallback", []),
                 *eff.get("executor_order", []), *MEMBER_IDS]
        enabled = [m for m in dict.fromkeys(order) if m in enabled][:2]
    if len(enabled) < 2:
        print("至少需要两家成员才能协商，不做单家模式。")
        return 2
    if a.members is not None or preset == "fast":
        for m in MEMBER_IDS:
            if m not in enabled:
                _set_path(overrides, f"members.{m}.enabled", False)
                eff["members"].setdefault(m, {})["enabled"] = False
    if eff.get("finalizer"):
        finalizer = normalize_member_id(eff["finalizer"])
        if finalizer not in enabled:
            print(f"收尾核验人 {eff['finalizer']} 未启用或无效，请检查 --finalizer 和成员配置。")
            return 2
    if chair not in enabled:
        chair = next(m for m in [*eff.get("chair_fallback", []), *MEMBER_IDS] if m in enabled)
        eff["chair"] = overrides["chair"] = chair
    t = Topic.create(eff, title=a.title, project_dir=str(project), brief_text=brief, mode=a.mode or eff.get("mode", "work"),
                     policy=a.policy or eff.get("policy", "plan"), chair=chair, overrides=overrides or None)
    # Topic.create 已按生效配置写入预算。
    print(f"已立项：{t.dir}")
    if a.start:
        return _start(t)
    if a.run:
        return _run(t)
    print(f"开跑：gosanke start \"{t.dir.name}\"（后台）或 gosanke run \"{t.dir.name}\"（前台）")
    return 0


def _foreground_log(path: Path):
    """前台推进时 stdout 是终端，日志另抄一份进 run.log，观察台才看得到谁在干活。
    后台进程的 stdout 本来就是 run.log，不重复写。"""
    try:
        if os.path.samestat(os.fstat(sys.stdout.fileno()), os.stat(path)):
            return None
    except (AttributeError, OSError, ValueError):
        pass
    lock = threading.Lock()

    def log(s: str) -> None:
        line = f"[{stamp()}] {s}"
        try:
            print(line, flush=True)
        except (AttributeError, OSError, ValueError):
            pass
        with lock:
            try:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass
    return log


def _run(t: Topic) -> int:
    try:
        phase = Orchestrator(t, log=_foreground_log(t.path("run.log"))).run()
    except TopicLocked as e:
        print(e)
        return 5
    return {"done": 0, "await_human": 3, "cancelled": 4}.get(phase, 1)


def _start(t: Topic) -> int:
    # 启动前只检查，子进程在 run 中重新取锁。残留的 PID 文件不影响启动。
    try:
        t.acquire()
    except TopicLocked as e:
        print(e)
        return 5
    try:
        st = t.load_state()
    finally:
        t.release()
    if st["phase"] in ("done", "cancelled"):
        print(f"议题已经{PHASE_TEXT[st['phase']]}，不用再跑。")
        return 0
    if st["phase"] == "await_human":
        print("议题在等主人回复，先用 approve / answer / reject / skip 回复。")
        return 3
    log = t.path("run.log")
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n===== {stamp()} 后台启动 =====\n")
    offset = log.stat().st_size
    try:
        run_cwd = str(ROOT) if (ROOT / "gosanke" / "__init__.py").is_file() else str(t.dir)
        pid, detached = start_detached([sys.executable, "-B", "-X", "utf8", "-m", "gosanke", "run", str(t.dir)],
                                       cwd=run_cwd, log_path=log)
    except OSError as e:
        print(f"后台启动失败：{e}")
        return 1
    deadline = time.monotonic() + 3
    while True:
        alive = pid_alive(pid)
        if alive and t.running_pid() == pid:
            alive = pid_alive(pid)
            if alive:
                break
        if not alive:
            # 子进程可能在两次检查之间就已正常暂停或完结，先核对它落盘的状态。
            try:
                cur = t.load_state()
            except (OSError, ValueError) as e:
                print(f"读取子进程状态失败：{e}")
                cur = {}
            if cur.get("phase") == "await_human":
                pending = cur.get("pending_human") or {}
                kind = pending.get("kind", "")
                print(f"等待主人：{KIND_TEXT.get(kind, kind)}\n{pending.get('text', '')}")
                for option in pending.get("options") or []:
                    print(f"  {option}")
                print(reply_hint(kind, t.dir.name))
                return 3
            if cur.get("phase") == "done":
                print(f"议题已完结。结论：{t.path('结论.md')}")
                return 0
            try:
                with log.open("rb") as f:
                    f.seek(max(offset, log.stat().st_size - 4096))
                    tail = f.read().decode("utf-8", "replace").strip().splitlines()[-8:]
            except OSError as e:
                tail = [f"日志暂时无法读取：{e}"]
            print("后台启动失败，子进程已退出。\n" + ("\n".join(tail) or f"没有新的日志，请查看 {log}"))
            return 1
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            print(f"3 秒内未确认子进程取得议题锁，请用 status 查看进度。日志：{log}")
            return 1
        time.sleep(min(0.1, remaining))
    print(f"已在后台启动（PID {pid}）{'，已脱离 Claude 应用的作业对象' if detached else '；⚠ 没能脱离作业对象，Claude 应用重启会结束它（从 PowerShell 而不是 Bash 启动可以脱离）'}")
    print(f"日志：{log}")
    print(f"账本：{t.ledger_file}")
    return 0


def _status(t: Topic, cfg: dict, tail: int = 15) -> None:
    st = t.load_state()
    members = {m: cfg["members"].get(m, {}) for m in MEMBER_IDS}
    print(f"议题：{st['title']}")
    print(f"目录：{t.dir}")
    print(f"项目：{st['project_dir']}")
    changes = config_changes(t.dir, include_local=t.include_local)
    if changes:
        print(config_summary(changes))
    chair = members.get(st["chair"], {}).get("display", st["chair"])
    finalizer = normalize_member_id(st.get("finalizer") or cfg.get("finalizer"))
    role = ""
    if finalizer and finalizer != st["chair"]:
        role = f" | 收尾核验：{members.get(finalizer, {}).get('display', finalizer)}"
    print(f"模式：{MODE_TEXT.get(st['mode'])} | 策略：{POLICY_TEXT.get(st['policy'])} | 主席：{chair}{role}")
    extra = ""
    if st.get("plan_version"):
        extra = f" | 计划第 {st['plan_version']} 版"
    if st["phase"] == "done":
        extra += f" | 结局：{OUTCOME_TEXT.get(st.get('outcome'), st.get('outcome'))}"
    pid = t.running_pid()
    print(f"阶段：{PHASE_TEXT.get(st['phase'], st['phase'])}{extra} | {'后台运行中 PID ' + str(pid) if pid else '没在运行'}")
    c = st["counters"]
    parts = []
    for m in MEMBER_IDS:
        mc = members.get(m) or {}
        if not mc.get("enabled", True):
            continue
        s = f"{mc.get('display', m)} {c['members'].get(m, 0)} 次"
        if m in st["absent"]:
            s += f"（缺席：{st['absent'][m][:60]}）"
        parts.append(s)
    labor_n = sum(v for k, v in c["members"].items() if k.startswith("labor:"))
    print(f"调用：共 {c['total']} / 上限 {st.get('max_calls')} —— 成员 {c['total'] - labor_n} 次，力工 {labor_n} 次")
    print("成员明细：" + "，".join(parts))
    if st.get("tasks"):
        print("任务：")
        for tid in st["task_order"]:
            tk = st["tasks"][tid]
            print(f"  {tid} {tk['title']}：{TASK_STATUS_TEXT.get(tk['status'], tk['status'])}"
                  f"（{tk.get('executor') or tk['owner']} 做，第 {tk['attempt']} 次）")
    p = st.get("pending_human")
    if p:
        print(f"\n⏸ 等待主人：{KIND_TEXT.get(p['kind'], p['kind'])}（{p['since']} 起）\n{p['text']}")
        for o in p.get("options") or []:
            print(f"  {o}")
        print("\n回复方式：\n" + reply_hint(p["kind"], t.dir.name))
    if tail:
        lines = t.ledger_file.read_text(encoding="utf-8").splitlines()
        print(f"\n—— 账本最后 {tail} 行 ——")
        print("\n".join(lines[-tail:]))


def cmd_write(t: Topic, a) -> int:
    """释放议题锁后再续跑，原样返回启动结果（0 已启动或完结，3 等待主人，1 失败，5 锁忙）。"""
    try:
        t.acquire()
    except TopicLocked as e:
        print(e)
        return 5
    try:
        if a.cmd in ("revive", "cancel"):
            st = t.load_state()
            if a.cmd == "revive":
                gone = [a.member] if a.member else list(st["absent"])
                for m in gone:
                    st["absent"].pop(m, None)
                pending = st.get("pending_human") or {}
                if st["phase"] == "await_human" and pending.get("kind") == "members":
                    cfg = t.config()
                    ready = []
                    for m in MEMBER_IDS:
                        mc = cfg.get("members", {}).get(m)
                        if not mc or m in st["absent"] or not mc.get("enabled", True):
                            continue
                        limit = mc.get("max_calls")
                        if limit is None or st["counters"]["members"].get(m, 0) < int(limit):
                            ready.append(m)
                    if len(ready) >= 2:
                        st["phase"], st["pending_human"] = restore_member_wait(st, pending), None
                        print("已解除成员等待，可用 start 继续推进。")
                    else:
                        print("可用成员仍不足两家，保留等待状态。")
                t.save_state(st)
                t.note(f"- 主人恢复了成员：{'、'.join(gone) or '（本来就没有缺席）'}")
                print(f"已恢复：{'、'.join(gone) or '无'}")
            else:
                st["phase"], st["pending_human"] = "cancelled", None
                t.save_state(st)
                t.note("主人取消了议题。", heading="已取消")
                append_index(t.config(), t, "取消", st["mode"], "已取消", st["project_dir"])
                print("已取消。")
            return 0
        o = Orchestrator(t)
        print(o.resolve(a.cmd, a.text))
    finally:
        t.release()
    if not a.no_start and o.st["phase"] not in ("await_human", "done", "cancelled"):
        return _start(t)
    return 0


def cmd_doctor(cfg) -> int:
    ok_all = True
    print(f"Python：{sys.version.split()[0]}（{sys.executable}）")
    root = Path(expand(cfg["record_root"]))
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, prefix=".gosanke-probe-") as probe:
            probe.write(b"ok")
        print(f"记录目录：{root}（可写）")
    except OSError as e:
        ok_all = False
        print(f"记录目录：{root} 不可写：{e}")
    for mid, m in make_members(cfg).items():
        ok, info = m.check()
        ok_all &= ok
        print(f"{'✓' if ok else '✗'} {m.display}：{info}")
    pool = LaborPool(cfg)
    if not pool.enabled or not pool.ids():
        print("力工：未启用（可选）")
    for wid in pool.ids():
        w = pool.workers[wid]
        if w.get("kind") == "magpie":
            models = pool.magpie_models(w)
            mid, err = pool.resolve_model(w, models=models)
            ok_all &= bool(mid)
            print(f"{'✓' if mid else '✗'} 力工 {wid}：{len(models)} 个模型" + (f"，默认挑 {mid}" if mid else f"（{err}）"))
        else:
            has_key = bool(w.get("api_key_env") and os.environ.get(w["api_key_env"])) or \
                bool(w.get("api_key_dpapi") and os.path.exists(expand(w["api_key_dpapi"])))
            mid, err = pool.resolve_model(w)
            ok = bool(has_key and mid and w.get("base_url"))
            ok_all &= ok
            print(f"{'✓' if ok else '✗'} 力工 {wid}：{w.get('base_url')} {w.get('model')}"
                  f"{'' if ok else err or '（缺少密钥或地址）'}")
    print("全部正常" if ok_all else "有问题，见上面打 ✗ 的项")
    return 0 if ok_all else 1


def cmd_labor(cfg) -> int:
    pool = LaborPool(cfg)
    print(pool.describe())
    if not pool.enabled:
        return 0
    for wid in pool.ids():
        w = pool.workers[wid]
        if w.get("kind") == "magpie":
            print(f"\nmagpie 当前模型（{w.get('base_url')}）：")
            models = pool.magpie_models(w)
            for i, m in enumerate(models, 1):
                bad = pool.excluded(m)
                print(f"  {i:>2}. {m}" + (f"    ✗ 不用（安全规则：{bad}）" if bad else ""))
            mid, err = pool.resolve_model(w, models=models)
            print(f"默认力工模型：{mid or '无'}" + (f"（{err}）" if err else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    p = argparse.ArgumentParser(prog="gosanke", description="御三家协商：Claude、Codex、反重力平等协商、分工执行、交叉审查")
    sub = p.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new", help="立项")
    n.add_argument("--title", required=True, help="议题标题")
    n.add_argument("--dir", required=True, help="项目目录（各家的工作目录）")
    g = n.add_mutually_exclusive_group(required=True)
    g.add_argument("--brief", help="议题文件（Markdown）")
    g.add_argument("--text", help="直接写议题内容")
    n.add_argument("--mode", choices=["work", "discuss"], help="work=协商加执行（默认），discuss=只协商出结论")
    n.add_argument("--policy", choices=["plan", "auto", "strict"], help="plan=计划需批准（默认），auto=全程自主，strict=每个任务也要批准")
    n.add_argument("--chair", choices=list(MEMBER_IDS), help="主席（默认看 config.json 的 chair，现在是反重力）")
    n.add_argument("--finalizer", choices=list(MEMBER_IDS), help="单独指定收尾核验人（默认由主席收尾）")
    n.add_argument("--preset", choices=["fast", "standard", "strict"], help="流程预设（默认 standard）")
    n.add_argument("--fast", action="store_true", help="等同于 --preset fast，默认两家，跳过交叉评审")
    n.add_argument("--members", help="只用这几家，逗号分隔，如 claude,antigravity")
    n.add_argument("--no-critique", action="store_true", help="跳过交叉评审（小议题提速）")
    n.add_argument("--no-labor", action="store_true", help="本议题不用力工")
    n.add_argument("--max-calls", type=int, help="本议题总调用上限")
    n.add_argument("--set", action="append", default=[], help="覆盖配置，如 members.codex.effort=xhigh")
    n.add_argument("--start", action="store_true", help="立项后立刻后台开跑")
    n.add_argument("--run", action="store_true", help="立项后在前台跑")

    for name, h in (("run", "前台推进到需要主人或完结"), ("start", "后台推进（脱离 Claude 应用的作业对象）"),
                    ("status", "看进度")):
        sp = sub.add_parser(name, help=h)
        sp.add_argument("topic", nargs="?", help="议题目录或目录名里的一段；不写就是最新的议题")
        if name == "status":
            sp.add_argument("--tail", type=int, default=15, help="显示账本最后几行")
    sub.add_parser("list", help="列出所有议题")
    for name, h, need_text in (("approve", "批准（计划、任务开工、主人任务完成）", False),
                               ("answer", "回答问题、裁决分歧、给卡住的任务指示", True),
                               ("reject", "打回计划，附意见", True),
                               ("skip", "跳过当前卡住、待批准或分给主人的任务，不接受附言", False)):
        sp = sub.add_parser(name, help=h)
        sp.add_argument("topic", help="议题目录或目录名里的一段")
        if name == "skip":
            sp.set_defaults(text="")
        else:
            sp.add_argument("text", nargs="?" if not need_text else None, default="", help="附言 / 回答 / 意见")
        sp.add_argument("--no-start", action="store_true", help="只记下回复，不自动后台续跑")
    rv = sub.add_parser("revive", help="清除成员的缺席标记")
    rv.add_argument("topic")
    rv.add_argument("member", nargs="?", choices=list(MEMBER_IDS))
    cc = sub.add_parser("cancel", help="取消议题")
    cc.add_argument("topic")
    sub.add_parser("doctor", help="检查三家和力工能不能用（不花额度）")
    sub.add_parser("labor", help="列出力工和 magpie 当前模型")
    wb = sub.add_parser("web", help="打开御三家观察台（独立窗口，只读，实时看讨论过程）")
    wb.add_argument("--port", type=int, default=8770, help="本地端口，默认 8770，被占用时自动换一个")
    wb.add_argument("--browser", action="store_true", help="用默认浏览器打开，不开独立窗口")
    wb.add_argument("--no-open", action="store_true", help="只启动服务，不打开窗口")

    a = p.parse_args(argv)
    if os.name != "nt":
        print("gosanke 当前仅支持 Windows（依赖命名互斥量、作业对象、Authenticode 签名校验与 PowerShell）。")
        return 2
    cfg = load_config()
    if a.cmd == "new":
        return cmd_new(a, cfg)
    if a.cmd == "list":
        for d in list_topics(cfg):
            st = Topic(d).load_state()
            end = f"（{OUTCOME_TEXT.get(st.get('outcome'), st.get('outcome'))}）" if st["phase"] == "done" else ""
            print(f"{d.name}  {PHASE_TEXT.get(st['phase'], st['phase'])}{end}")
        return 0
    if a.cmd == "doctor":
        return cmd_doctor(cfg)
    if a.cmd == "labor":
        return cmd_labor(cfg)
    if a.cmd == "web":
        from .webui import serve
        return serve(cfg, a.port, "none" if a.no_open else "browser" if a.browser else "window")
    t = resolve_topic(getattr(a, "topic", None), cfg)
    if a.cmd == "run":
        return _run(t)
    if a.cmd == "start":
        return _start(t)
    if a.cmd == "status":
        _status(t, t.config(), a.tail)
        return 0
    if a.cmd in ("approve", "answer", "reject", "skip", "revive", "cancel"):
        return cmd_write(t, a)
    return 1


def main_web() -> int:
    return main(["web"])
