"""命令行：gosanke new / run / start / status / list / approve / answer / reject / skip / revive / cancel / doctor / labor / web"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from pathlib import Path

from . import __version__, magpie, quickstart, services
from .agents import MEMBER_CLASSES, MagpieMember
from .config import ROOT, apply_overrides, config_changes, config_summary, load_config, parse_json, read_json
from .labor import LaborPool
from .registry import ModelRegistry
from .orchestrator import KIND_TEXT, OUTCOME_TEXT, TASK_STATUS_TEXT, Orchestrator, reply_hint
from .topic import MODE_TEXT, POLICY_TEXT, Topic, TopicLocked, list_topics, resolve_topic, stamp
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
        return parse_json(s)
    except json.JSONDecodeError:
        # PowerShell 5.1 传参会吃掉内层双引号：["codex","claude"] 到这里变成 [codex,claude]
        if s.startswith("[") and s.endswith("]"):
            return [x.strip().strip("'\"") for x in s[1:-1].split(",") if x.strip()]
        return s


def cmd_new(a, cfg) -> int:
    try:
        brief = Path(a.brief).read_text(encoding="utf-8-sig") if a.brief else a.text
        preset = getattr(a, "preset", None)
        if getattr(a, "fast", False):
            if preset not in (None, "fast"):
                raise ValueError("--fast 与 --preset standard/strict 冲突。")
            preset = "fast"
        if preset == "strict" and a.policy not in (None, "strict"):
            raise ValueError("--preset strict 与非 strict 的 --policy 冲突。")
        overrides = {}
        for item in a.set or []:
            if "=" not in item:
                raise ValueError(f"要写成 键=值：{item}")
            k, v = item.split("=", 1)
            k = k.strip()
            if k.startswith("members."):
                k = "models." + k[len("members."):]
            _set_path(overrides, k, _parse_value(v.strip()))
        for key in ("brains", "workers"):
            value = getattr(a, key, getattr(a, "members", None) if key == "brains" else None)
            if value is not None:
                overrides[key] = [x.strip() for x in value.split(",") if x.strip()]
        if a.no_critique:
            overrides["critique"] = False
        if a.no_labor:
            overrides["workers"] = []
            _set_path(overrides, "labor.enabled", False)
        for key in ("mode", "policy", "chair", "max_calls", "finalizer"):
            if getattr(a, key, None) is not None:
                overrides[key] = getattr(a, key)
        if preset == "strict":
            overrides["policy"] = "strict"
        t = services.create_topic(cfg, title=a.title, project_dir=expand(a.dir), brief_text=brief,
                                  overrides=overrides, fast=preset == "fast")
    except (ValueError, OSError) as e:
        print(("--set " if a.set else "") + str(e))
        return 2
    print(f"已立项：{t.dir}")
    print(quickstart.team_summary(read_json(t.path("config.snapshot.json"))))
    print("启动后会调用模型，即使只讨论也可能产生费用。")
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
    result = services.start_topic(t, spawn=start_detached, alive=pid_alive)
    print(result.message)
    return result.code


def _status(t: Topic, cfg: dict, tail: int = 15) -> None:
    st = t.load_state()
    members = cfg["members"]
    print(f"议题：{st['title']}")
    print(f"目录：{t.dir}")
    print(f"项目：{st['project_dir']}")
    changes = config_changes(t.dir, include_local=t.include_local)
    if changes:
        print(config_summary(changes))
    chair = members.get(st["chair"], {}).get("display", st["chair"])
    finalizer = st.get("finalizer") or cfg.get("finalizer")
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
    for m in members:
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
    try:
        result = services.decide(t, a.cmd, text=getattr(a, "text", ""), member_id=getattr(a, "member", None),
                                 pending_id=getattr(a, "pending_id", None),
                                 state_revision=getattr(a, "state_revision", None))
    except TopicLocked as e:
        print(e)
        return 5
    except ValueError as e:
        print(e)
        return 2
    print(result["message"])
    if (a.cmd not in ("revive", "cancel") and not a.no_start
            and result["phase"] not in ("await_human", "done", "cancelled")):
        return _start(t)
    return 0


def _doctor_check(mid, mc, pool, offline, *, models=None):
    interface = mc["interface"]
    if interface in ("claude-cli", "codex-cli", "agy"):
        member = MEMBER_CLASSES[interface](mid, mc)
        if not offline:
            return member.check()
        exe = member.find_exe() if interface == "codex-cli" else member.exe()
        if not exe or not Path(exe).is_file():
            return False, "找不到可执行文件"
        if interface == "codex-cli" and member.adapter() == "script" and not Path(member.script()).is_file():
            return False, "找不到派活脚本"
        return True, f"{interface}，可执行文件存在" + ("，调用前强制验签" if interface == "agy" else "")
    model = mc.get("model")
    if interface == "magpie":
        if not model:
            return False, "缺少型号"
        if not offline:
            if mc["adapter"] == "builtin" and mc["access"] == "agent":
                try:
                    MagpieMember(mid, mc, risk=pool.risk)._bare_exe()
                except magpie.GatewayError as e:
                    return False, str(e)
            worker = {**mc, "kind": "magpie"}
            if models is None:
                models = pool.magpie_models(worker)
            default = next((v for v in model.values() if v), "") if isinstance(model, dict) else model
            chosen, error = pool.resolve_model(worker, default, models=models)
            return bool(chosen), error or f"{len(models)} 个模型，默认挑 {chosen}"
        return True, f"magpie，{mc['adapter']} / {mc['access']}，未查询在线列表"
    if mc.get("desktop_key"):
        from . import vault
        try:
            if not offline and not vault.exists(mc):
                return False, "请在桌面版“接口与连接”中填写密钥"
        except (OSError, ValueError):
            return False, "Windows 密钥文件不可用，请检查权限"
    has_key = bool(mc.get("desktop_key") or mc.get("api_key_env") or mc.get("api_key_dpapi") or
                   (interface == "openai-api" and mc.get("allow_empty_key") is True))
    if not offline and (mc.get("api_key_env") or mc.get("api_key_dpapi")):
        has_key = bool(os.environ.get(mc.get("api_key_env") or "") or
                       mc.get("api_key_dpapi") and Path(expand(mc["api_key_dpapi"])).is_file())
    ok = has_key and (interface == "anthropic-api" or bool(mc.get("base_url")))
    if ok and not offline and interface == "anthropic-api" and mc.get("driver") == "claude-code":
        try:
            MEMBER_CLASSES[interface](mid, mc).gateway()._bare_exe()
        except magpie.GatewayError as e:
            return False, str(e)
    if not ok and mc.get("api_key_env") and not has_key:
        return False, "未找到密钥，请检查该成员配置的环境变量（api_key_env）"
    return ok, interface if ok else "缺少密钥来源或地址"


def cmd_doctor(cfg, *, offline=False) -> int:
    """默认检查登录、版本、签名及代理可用性。offline 仅检查配置和文件路径。"""
    if "models" not in cfg:
        cfg = apply_overrides(cfg)
    reg = ModelRegistry.from_config(cfg)
    print(f"Python：{sys.version.split()[0]}（{sys.executable}）")
    root = Path(expand(cfg["record_root"]))
    parent = next((p for p in (root, *root.parents) if p.exists()), root)
    ok_all = parent.is_dir() and os.access(parent, os.W_OK)
    print(f"记录目录：{root}（{'可写或可创建' if ok_all else '不可写'}）")
    pool = LaborPool(cfg)
    statuses = []
    print(quickstart.team_summary(cfg))
    print("可领执行任务：" + ("、".join(reg.executors) or "（无）"))
    for mid in reg.participants:
        mc = cfg["models"][mid]
        models = None
        if not offline and mc["interface"] == "magpie":
            models = pool.magpie_models({**mc, "kind": "magpie"})
        ok, info = _doctor_check(mid, mc, pool, offline, models=models)
        if magpie.is_proxy(mc):
            names = mc.get("model", "")
            for name in dict.fromkeys(names.values() if isinstance(names, dict) else [names]):
                if not name:
                    continue
                if name.startswith("pick:") and models is None:
                    statuses.append(f"{mid} · {name}：待现查，运行前复检")
                    continue
                if models is not None:
                    choice = magpie.resolve_model(mc, name, risk=pool.risk, models=models)
                    if choice.error:
                        statuses.append(f"{mid} · {name}：{choice.error}")
                        ok = False
                        continue
                    name = choice.model
                hits = magpie.assess(mc, name, pool.risk)
                if hits:
                    statuses.extend(f"{mid} · {magpie.describe(hit)}" for hit in hits)
                    ok &= hits[0]["allowed"]
                else:
                    statuses.append(f"{mid} · {name}：安全（未命中规则）")
        ok_all &= ok
        display = mc.get("display", mid) if mid in reg.brains else f"力工 {mid}"
        print(f"{'✓' if ok else '✗'} {display}：{info}")
    if not reg.workers:
        print("力工：未启用（可选）")
    print("\n代理风险策略")
    for action in ("block", "warn"):
        print(f"risk.{action}：{'、'.join(map(magpie.redact, pool.risk[action])) or '（无）'}")
    for status in statuses:
        print(status)
    if any(reg.models[mid].interface in ("openai-api", "anthropic-api") for mid in reg.participants):
        scope = "仅检查 API 配置，未读取密钥" if offline else "仅检查 API 配置和密钥来源是否存在"
        print(f"{scope}。未验证密钥有效性、型号可用性、额度或费用。")
    passed = "离线体检通过（未检查登录或连通性）" if offline else "所列检查通过"
    print(passed if ok_all else "有问题，见上面打 ✗ 的项")
    if not ok_all:
        print("首次体验可运行 gosanke demo。只用 API 时可查看 gosanke init --help。")
    return 0 if ok_all else 1


def cmd_labor(cfg) -> int:
    pool = LaborPool(cfg)
    print(pool.describe())
    if not pool.enabled:
        return 0
    for wid in pool.ids():
        w = pool.workers[wid]
        if w.get("kind") == "magpie":
            print(f"\nmagpie 当前模型（{magpie.route(w)}）：")
            models = pool.magpie_models(w)
            for i, m in enumerate(models, 1):
                hits = magpie.assess(w, m, pool.risk)
                marks = [("⚠ " if h["allowed"] else "✗ 不用 ") + h["message"] for h in hits]
                print(f"  {i:>2}. {m}" + ("    " + "；".join(marks) if marks else ""))
            mid, err = pool.resolve_model(w, models=models)
            print(f"默认力工模型：{mid or '无'}" + (f"（{err}）" if err else ""))
        else:
            names = w.get("model", "")
            for name in names.values() if isinstance(names, dict) else [names]:
                for hit in magpie.assess(w, name, pool.risk):
                    print(("⚠ " if hit["allowed"] else "✗ 不用 ") + magpie.describe(hit))
    return 0


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    p = argparse.ArgumentParser(prog="gosanke", description="自选两位或更多模型协商、分工执行和交叉审查。",
                                epilog="首次体验可运行 gosanke demo。推荐从 2～3 位大脑开始，力工按需添加。")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}", help="显示当前运行的版本")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("demo", help="离线体验一次协商，无需密钥或模型 CLI",
                   description="用两位模拟成员和临时项目演示提案、互评、综合、投票与收尾。")
    init = sub.add_parser("init", help="用自选 API 模型创建讨论配置，不覆盖已有文件",
                          description="每位大脑写一次 --api，至少两位。可重复使用同一种接口。"
                                      "这里填写 API 型号，不填写密钥。使用已登录的 CLI 无需 init。",
                          epilog="示例：gosanke init --api openai-api MODEL_A --api anthropic-api MODEL_B")
    spec = "接口 型号 [地址 密钥变量名]。接口用 openai-api 或 anthropic-api，省略后两项时使用官方地址和标准环境变量。"
    init.add_argument("--api", action="append", nargs="+", required=True, metavar="参数", help="大脑。" + spec)
    init.add_argument("--worker-api", action="append", nargs="+", default=[], metavar="参数",
                      help="可选文字力工，启用临时求助。" + spec)
    init.add_argument("--output", metavar="文件", help="另存为新文件，默认写入 ~/.gosanke/config.local.json")

    n = sub.add_parser("new", help="立项")
    n.add_argument("--title", required=True, help="议题标题")
    n.add_argument("--dir", required=True, help="项目目录（各家的工作目录）")
    g = n.add_mutually_exclusive_group(required=True)
    g.add_argument("--brief", help="议题文件（Markdown）")
    g.add_argument("--text", help="直接写议题内容")
    n.add_argument("--mode", choices=["work", "discuss"], help="work=协商加执行，discuss=只协商，默认按配置")
    n.add_argument("--policy", choices=["plan", "auto", "strict"], help="plan=计划需批准（默认），auto=全程自主，strict=每个任务也要批准")
    n.add_argument("--chair", help="主席的大脑 ID，省略时按配置和可用名单选择")
    n.add_argument("--finalizer", help="单独指定收尾核验人（默认由主席收尾）")
    n.add_argument("--preset", choices=["fast", "standard", "strict"], help="流程预设（默认 standard）")
    n.add_argument("--fast", action="store_true", help="等同于 --preset fast，默认两家，跳过交叉评审")
    n.add_argument("--brains", "--members", help="大脑 ID，逗号分隔，如 brain1,brain2")
    n.add_argument("--workers", help="力工 ID，逗号分隔")
    n.add_argument("--no-critique", action="store_true", help="跳过交叉评审（小议题提速）")
    n.add_argument("--no-labor", action="store_true", help="本议题不用力工")
    n.add_argument("--max-calls", type=int, help="本议题总调用上限")
    n.add_argument("--set", action="append", default=[], help="覆盖配置，如 models.brain1.effort=high")
    n.add_argument("--start", action="store_true", help="立项后立刻后台开跑")
    n.add_argument("--run", action="store_true", help="立项后在前台跑")

    for name, h in (("run", "前台推进到需要用户处理或完结"), ("start", "后台推进议题"),
                    ("status", "看进度")):
        sp = sub.add_parser(name, help=h)
        sp.add_argument("topic", nargs="?", help="议题目录或目录名里的一段；不写就是最新的议题")
        if name == "run":
            sp.add_argument("--no-local-config", action="store_true", help=argparse.SUPPRESS)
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
        sp.add_argument("--pending-id", help="只处理该版本的待办")
        sp.add_argument("--no-start", action="store_true", help="只记下回复，不自动后台续跑")
    rv = sub.add_parser("revive", help="清除成员的缺席标记")
    rv.add_argument("topic")
    rv.add_argument("member", nargs="?")
    cc = sub.add_parser("cancel", help="取消议题")
    cc.add_argument("topic")
    for sp in (rv, cc):
        sp.add_argument("--state-revision", help="只处理此版本的议题")
    doctor = sub.add_parser("doctor", help="检查启用模型的 CLI、登录、签名及代理可用性")
    doctor.add_argument("--offline", action="store_true", help="仅检查配置与文件路径，不检查登录或连通性")
    sub.add_parser("labor", help="列出力工和 magpie 当前模型")
    wb = sub.add_parser("web", help="打开本地工作台（实时观察议题，支持受控写操作）")
    wb.add_argument("--port", type=int, default=8770, help="本地端口，默认 8770，被占用时自动换一个")
    wb.add_argument("--browser", action="store_true", help="用默认浏览器打开，不开独立窗口")
    wb.add_argument("--no-open", action="store_true", help="只启动服务，不打开窗口")

    a = p.parse_args(argv)
    if os.name != "nt":
        print("gosanke 当前仅支持 Windows（依赖命名互斥量、作业对象、Authenticode 签名校验与 PowerShell）。")
        return 2
    if a.cmd == "demo":
        from .demo import run_demo
        try:
            print(run_demo())
        except (OSError, RuntimeError, ValueError) as e:
            print(f"演示失败：{e}")
            return 1
        return 0
    if a.cmd == "init":
        try:
            path, cfg = quickstart.initialize(a.api, a.worker_api, a.output)
        except (OSError, ValueError) as e:
            print(f"未创建配置：{e}")
            return 2
        print(f"已生成讨论配置：{path}")
        print(quickstart.team_summary(cfg))
        print("默认只讨论，启动后仍会调用模型并可能产生费用。")
        if a.worker_api:
            print("已启用文字力工求助，收到求助时会增加调用。")
        print("需要的密钥环境变量：" + "、".join(dict.fromkeys(
            cfg["models"][mid]["api_key_env"] for mid in cfg["brains"] + cfg["workers"])))
        if a.output is not None:
            print("仅默认配置路径会自动加载，其他文件请按需合并。")
        else:
            print("请设置上述环境变量，再运行 gosanke doctor。尚未调用模型。")
        return 0
    isolated = getattr(a, "no_local_config", False)
    try:
        cfg = load_config(include_local=False) if isolated else load_config()
    except ValueError as e:
        print(f"配置错误：{e}")
        return 2
    if a.cmd == "new":
        return cmd_new(a, cfg)
    if a.cmd == "list":
        for d in list_topics(cfg):
            st = Topic(d).load_state()
            end = f"（{OUTCOME_TEXT.get(st.get('outcome'), st.get('outcome'))}）" if st["phase"] == "done" else ""
            print(f"{d.name}  {PHASE_TEXT.get(st['phase'], st['phase'])}{end}")
        return 0
    if a.cmd == "doctor":
        return cmd_doctor(cfg, offline=a.offline)
    if a.cmd == "labor":
        return cmd_labor(cfg)
    if a.cmd == "web":
        from .webui import serve
        return serve(cfg, a.port, "none" if a.no_open else "browser" if a.browser else "window")
    t = resolve_topic(getattr(a, "topic", None), cfg)
    if a.cmd == "run":
        if isolated:
            t.include_local = False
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
