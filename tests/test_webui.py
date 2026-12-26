"""御三家观察台（gosanke.webui）离线测试，以及反重力首次调用时间记录测试。"""
from __future__ import annotations

import http.client
import io
import json
import math
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
import uuid
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("GOSANKE_NO_LOCAL_CONFIG", "1")

from gosanke import webui
from gosanke.agents import AntigravityMember, CallResult
from gosanke.config import load_config
from gosanke.topic import Topic

_DEFAULT_HOST = object()


class TestWorkbenchBrowser(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "需要 Node.js 运行工作台脚本")
    def test_hidden_polling_and_search_key(self) -> None:
        result = subprocess.run(
            [shutil.which("node"), str(Path(__file__).with_name("workbench_polling.cjs"))],
            capture_output=True, text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("WORKBENCH_OK", result.stdout)


class TestWebUiHttp(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory(prefix="gosanke_webui_test_")
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
        self.records = self.tmp / "records"
        self.records.mkdir()
        self.project = self.tmp / "project"
        self.project.mkdir()

        self.cfg = load_config()
        self.cfg["record_root"] = str(self.records)
        self.cfg["index_file"] = str(self.tmp / "索引.md")
        self.cfg["runtime_dir"] = str(self.tmp / "runtime")

        self.srv = webui.ObserverServer(("127.0.0.1", 0), self.cfg, local_path=self.tmp / "config.local.json")
        self.port = self.srv.server_address[1]
        self._thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self._thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self._thread.join(timeout=5)

    def _request(self, method: str, path: str, host=_DEFAULT_HOST) -> tuple[int, dict[str, str], bytes]:
        if host is _DEFAULT_HOST:
            host = f"127.0.0.1:{self.port}"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest(method, path, skip_host=True)
            if host is not None:
                conn.putheader("Host", host)
            conn.endheaders()
            resp = conn.getresponse()
            body = resp.read()
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, headers, body
        finally:
            conn.close()

    def _get_json(self, path: str, host=_DEFAULT_HOST) -> tuple[int, dict[str, str], dict]:
        status, headers, body = self._request("GET", path, host=host)
        return status, headers, json.loads(body.decode("utf-8"))

    def _make_topic(self, title: str, *, state_updates: dict | None = None) -> Topic:
        over = {"record_root": str(self.records), "index_file": str(self.tmp / "索引.md")}
        t = Topic.create(
            self.cfg,
            title=title,
            project_dir=str(self.project),
            brief_text=f"关于「{title}」的离线测试议题说明。",
            mode="work",
            policy="plan",
            chair="antigravity",
            overrides=over,
        )
        if state_updates:
            st = t.load_state()
            st.update(state_updates)
            t.save_state(st)
        return t

    def test_host_validation(self) -> None:
        status, _, data = self._get_json("/api/ping", host=f"127.0.0.1:{self.port}")
        self.assertEqual(status, 200)
        self.assertEqual(data.get("app"), webui.APP_ID)

        for bad_host in (
            f"localhost:{self.port}",
            f"[::1]:{self.port}",
            f"LOCALHOST:{self.port}",
            "127.0.0.1",
            f"evil.example:{self.port}",
            "127.0.0.1:1",
            "localhost",
            f"127.0.0.1.evil.example:{self.port}",
            "",
            None,
        ):
            with self.subTest(bad_host=bad_host):
                status, _, _ = self._request("GET", "/api/ping", host=bad_host)
                self.assertEqual(status, 403)
                status_root, _, _ = self._request("GET", "/", host=bad_host)
                self.assertEqual(status_root, 403)

    def test_read_only_methods_return_405(self) -> None:
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            for path in ("/", "/api/ping", "/api/topics"):
                with self.subTest(method=method, path=path):
                    status, _, body = self._request(method, path)
                    self.assertEqual(status, 405)
                    self.assertEqual(body, b"read-only")

    def test_api_topics_lists_valid_and_skips_corrupt_json(self) -> None:
        t1 = self._make_topic(
            "议题甲",
            state_updates={
                "phase": "vote",
                "counters": {"total": 3, "members": {"claude": 2, "codex": 1}},
                "max_calls": 30,
            },
        )
        t2 = self._make_topic(
            "议题乙",
            state_updates={
                "phase": "done",
                "counters": {"total": 7, "members": {"antigravity": 7}},
                "max_calls": 45,
            },
        )
        # 放入一个 state.json 损坏的目录和一个不含 state.json 的普通目录
        bad_dir = self.records / "2026-12-16_235959_坏议题"
        bad_dir.mkdir()
        (bad_dir / "state.json").write_text("{corrupt json!!!", encoding="utf-8")
        (self.records / "not_a_topic").mkdir()

        status, _, data = self._get_json("/api/topics")
        self.assertEqual(status, 200)
        self.assertEqual(data["app"], webui.APP_ID)
        topics = data["topics"]
        self.assertEqual(len(topics), 2)

        by_name = {item["name"]: item for item in topics}
        self.assertEqual(set(by_name.keys()), {t1.dir.name, t2.dir.name})

        required_fields = {"name", "title", "phase", "running", "calls", "max_calls"}
        for item in topics:
            self.assertTrue(required_fields.issubset(item.keys()))
            self.assertIs(item["running"], False)

        self.assertEqual(by_name[t1.dir.name]["title"], "议题甲")
        self.assertEqual(by_name[t1.dir.name]["phase"], "vote")
        self.assertEqual(by_name[t1.dir.name]["calls"], 3)
        self.assertEqual(by_name[t1.dir.name]["max_calls"], 30)

        self.assertEqual(by_name[t2.dir.name]["title"], "议题乙")
        self.assertEqual(by_name[t2.dir.name]["phase"], "done")
        self.assertEqual(by_name[t2.dir.name]["calls"], 7)
        self.assertEqual(by_name[t2.dir.name]["max_calls"], 45)

    def test_same_second_results_preserve_scheduler_order(self) -> None:
        keys = ["propose:claude", "critique:codex", "synthesize:r0", "vote:r0:codex", "finalize"]
        results = {k: dict(time="2026-12-16 10:00:00", phase=k.split(":")[0]) for k in keys}
        topic = self._make_topic("快速演示", state_updates={"results": results})
        self.assertEqual([r["key"] for r in webui.topic_view(topic)["results"]], keys)

    def test_api_topic_view_stamp_and_not_found(self) -> None:
        t = self._make_topic("详情测试议题")

        # 1) file、raw、prompt 都存在（用绝对路径写入 state.json，验证转成相对路径）
        f_claude = t.dir / "发言" / "01_方案_claude.md"
        raw_claude = t.dir / "发言" / "01_方案_claude.claude.try1.raw.txt"
        prompt_claude = t.dir / "发言" / "01_方案_claude.claude.try1.prompt.md"
        f_claude.write_text("# Claude 方案\n", encoding="utf-8")
        raw_claude.write_text("raw stdout", encoding="utf-8")
        prompt_claude.write_text("prompt body", encoding="utf-8")

        # 2) file 和对应 .prompt.md 存在，raw 指向不存在的文件 -> raw 为 None
        f_codex = t.dir / "发言" / "01_方案_codex.md"
        prompt_codex = t.dir / "发言" / "01_方案_codex.prompt.md"
        f_codex.write_text("# Codex 方案\n", encoding="utf-8")
        prompt_codex.write_text("codex prompt", encoding="utf-8")

        # 3) file 不存在，raw 指向议题目录外真实文件 -> 三者全为 None
        outside_raw = self.tmp / "outside.raw.txt"
        outside_raw.write_text("outside", encoding="utf-8")

        st = t.load_state()
        # 故意乱序写入 results，验证返回按时间排序
        st["results"] = {
            "propose:antigravity": {
                "member": "antigravity",
                "phase": "propose",
                "ok": False,
                "time": "2026-12-16 10:02:00",
                "elapsed": 5,
                "file": "发言/不存在.md",
                "raw": str(outside_raw),
                "error": "调用失败",
            },
            "propose:claude": {
                "member": "claude",
                "phase": "propose",
                "ok": True,
                "time": "2026-12-16 10:00:00",
                "elapsed": 12,
                "summary": "方案 A",
                "file": str(f_claude),
                "raw": str(raw_claude),
            },
            "propose:codex": {
                "member": "codex",
                "phase": "propose",
                "ok": True,
                "time": "2026-12-16 10:01:00",
                "elapsed": 15,
                "summary": "方案 B",
                "file": "发言/01_方案_codex.md",
                "raw": "发言/missing.raw.txt",
            },
        }
        t.save_state(st)

        q_base = urllib.parse.urlencode({"name": t.dir.name})
        status, _, view = self._get_json(f"/api/topic?{q_base}")
        self.assertEqual(status, 200)
        self.assertEqual(view["name"], t.dir.name)
        self.assertTrue(view["stamp"])

        results = view["results"]
        self.assertEqual([r["key"] for r in results], ["propose:claude", "propose:codex", "propose:antigravity"])

        r_claude, r_codex, r_agy = results
        self.assertEqual(r_claude["file"], "发言/01_方案_claude.md")
        self.assertEqual(r_claude["raw"], "发言/01_方案_claude.claude.try1.raw.txt")
        self.assertEqual(r_claude["prompt"], "发言/01_方案_claude.claude.try1.prompt.md")
        for rel in (r_claude["file"], r_claude["raw"], r_claude["prompt"]):
            self.assertFalse(Path(rel).is_absolute())
            self.assertNotIn("\\", rel)

        self.assertEqual(r_codex["file"], "发言/01_方案_codex.md")
        self.assertIsNone(r_codex["raw"])
        self.assertEqual(r_codex["prompt"], "发言/01_方案_codex.prompt.md")

        self.assertIsNone(r_agy["file"])
        self.assertIsNone(r_agy["raw"])
        self.assertIsNone(r_agy["prompt"])

        # 相同 stamp 再请求 -> unchanged
        old_stamp = view["stamp"]
        q_same = urllib.parse.urlencode({"name": t.dir.name, "stamp": old_stamp})
        status_same, _, same_data = self._get_json(f"/api/topic?{q_same}")
        self.assertEqual(status_same, 200)
        self.assertEqual(same_data, {"unchanged": True})

        # 改动 state.json（改变内容和长度，保证 stamp 必定变化）
        st = t.load_state()
        st["phase"] = "critique"
        st["title"] = "详情测试议题（已推进到交叉评审）"
        t.save_state(st)

        status_changed, _, changed = self._get_json(f"/api/topic?{q_same}")
        self.assertEqual(status_changed, 200)
        self.assertNotIn("unchanged", changed)
        self.assertNotEqual(changed["stamp"], old_stamp)
        self.assertEqual(changed["phase"], "critique")

        # 不存在与非法议题名 -> 404
        for bad_name in ("does-not-exist", r"..\x", "../x", str(t.dir), r"C:\Windows"):
            with self.subTest(bad_name=bad_name):
                q_bad = urllib.parse.urlencode({"name": bad_name})
                st_bad, _, _ = self._get_json(f"/api/topic?{q_bad}")
                self.assertEqual(st_bad, 404)

    def test_api_file_read_security_tail_and_truncation(self) -> None:
        t = self._make_topic("文件读取测试")

        md_file = t.dir / "发言" / "demo.md"
        md_content = "# 标题\n这是一段正文。\n"
        md_file.write_text(md_content, encoding="utf-8", newline="\n")

        log_file = t.dir / "run.log"
        log_content = "0123456789abcdef" * 4  # 64 字节
        log_file.write_text(log_content, encoding="utf-8", newline="\n")

        big_file = t.dir / "big.log"
        big_bytes = (b"A" * webui.MAX_FILE) + (b"Z" * 2048)
        big_file.write_bytes(big_bytes)

        # 议题目录外真实存在的合法后缀文件，用于验证路径穿越/越界拦截
        outside_parent = self.records / "outside.md"
        outside_parent.write_text("secret parent", encoding="utf-8")
        outside_abs = self.tmp / "outside_abs.md"
        outside_abs.write_text("secret abs", encoding="utf-8")

        # 议题目录内真实存在但不允许的后缀
        (t.dir / "code.py").write_text("print(1)\n", encoding="utf-8")
        (t.dir / "test.lock").write_text("locked", encoding="utf-8")
        (t.dir / ".run.lock").write_text('{"pid": 0}', encoding="utf-8")
        (t.dir / "NOEXT").write_text("plain", encoding="utf-8")

        # 1) 正常读取 .md
        q_md = urllib.parse.urlencode({"name": t.dir.name, "path": "发言/demo.md"})
        status, _, doc = self._get_json(f"/api/file?{q_md}")
        self.assertEqual(status, 200)
        self.assertEqual(doc["path"], "发言/demo.md")
        self.assertEqual(doc["text"], md_content)
        self.assertEqual(doc["size"], len(md_content.encode("utf-8")))
        self.assertFalse(doc["truncated"])
        self.assertFalse(doc["from_end"])

        # 2) ../ 穿越、绝对路径、指向议题目录外的路径 -> 404
        for bad_path in (
            "../outside.md",
            r"..\outside.md",
            "发言/../../outside.md",
            str(outside_abs),
            str(outside_parent),
        ):
            with self.subTest(bad_path=bad_path):
                q = urllib.parse.urlencode({"name": t.dir.name, "path": bad_path})
                st_code, _, _ = self._get_json(f"/api/file?{q}")
                self.assertEqual(st_code, 404)

        # 3) 不允许的后缀 -> 404
        for bad_ext in ("code.py", "test.lock", ".run.lock", "NOEXT"):
            with self.subTest(bad_ext=bad_ext):
                q = urllib.parse.urlencode({"name": t.dir.name, "path": bad_ext})
                st_code, _, _ = self._get_json(f"/api/file?{q}")
                self.assertEqual(st_code, 404)

        # 4) 带 tail 返回文件尾部，from_end 为真
        q_tail = urllib.parse.urlencode({"name": t.dir.name, "path": "run.log", "tail": "16"})
        st_tail, _, doc_tail = self._get_json(f"/api/file?{q_tail}")
        self.assertEqual(st_tail, 200)
        self.assertTrue(doc_tail["from_end"])
        self.assertTrue(doc_tail["truncated"])
        self.assertEqual(doc_tail["size"], 64)
        self.assertEqual(doc_tail["text"], "0123456789abcdef")

        q_tail_large = urllib.parse.urlencode({"name": t.dir.name, "path": "run.log", "tail": "200"})
        st_tl, _, doc_tl = self._get_json(f"/api/file?{q_tail_large}")
        self.assertEqual(st_tl, 200)
        self.assertTrue(doc_tl["from_end"])
        self.assertFalse(doc_tl["truncated"])
        self.assertEqual(doc_tl["text"], log_content)

        # 5) 超过 1 MB 时 truncated 为真
        q_big = urllib.parse.urlencode({"name": t.dir.name, "path": "big.log"})
        st_big, _, doc_big = self._get_json(f"/api/file?{q_big}")
        self.assertEqual(st_big, 200)
        self.assertTrue(doc_big["truncated"])
        self.assertFalse(doc_big["from_end"])
        self.assertEqual(doc_big["size"], len(big_bytes))
        self.assertEqual(len(doc_big["text"]), webui.MAX_FILE)
        self.assertEqual(doc_big["text"], "A" * webui.MAX_FILE)

        q_big_tail = urllib.parse.urlencode({"name": t.dir.name, "path": "big.log", "tail": "2048"})
        st_bt, _, doc_bt = self._get_json(f"/api/file?{q_big_tail}")
        self.assertEqual(st_bt, 200)
        self.assertTrue(doc_bt["truncated"])
        self.assertTrue(doc_bt["from_end"])
        self.assertEqual(doc_bt["text"], "Z" * 2048)

    def test_static_files_and_favicon(self) -> None:
        status, headers, body = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["content-type"].startswith("text/html"))
        self.assertIn(b"<html", body.lower())

        st_js, h_js, body_js = self._request("GET", "/static/app.js")
        self.assertEqual(st_js, 200)
        self.assertTrue(h_js["content-type"].startswith("text/javascript"))
        self.assertGreater(len(body_js), 0)

        st_stage, h_stage, body_stage = self._request("GET", "/static/stage.js")
        self.assertEqual(st_stage, 200)
        self.assertTrue(h_stage["content-type"].startswith("text/javascript"))
        self.assertIn(b"window.Beam", body_stage)

        st_css, h_css, body_css = self._request("GET", "/static/style.css")
        self.assertEqual(st_css, 200)
        self.assertTrue(h_css["content-type"].startswith("text/css"))
        self.assertGreater(len(body_css), 0)

        for bad_static in ("/static/../webui.py", "/static/..%2Fwebui.py", "/static/xxx.py"):
            with self.subTest(bad_static=bad_static):
                st_bad, _, _ = self._request("GET", bad_static)
                self.assertEqual(st_bad, 404)

        st_ico, h_ico, body_ico = self._request("GET", "/favicon.ico")
        self.assertEqual(st_ico, 200)
        self.assertEqual(h_ico["content-type"], "image/x-icon")
        self.assertEqual(body_ico[:4], b"\x00\x00\x01\x00")

    def test_security_headers(self) -> None:
        cases = [
            ("GET", "/", _DEFAULT_HOST, 200),
            ("GET", "/static/app.js", _DEFAULT_HOST, 200),
            ("GET", "/api/ping", _DEFAULT_HOST, 200),
            ("GET", "/api/topics", _DEFAULT_HOST, 200),
            ("GET", "/static/xxx.py", _DEFAULT_HOST, 404),
            ("GET", "/api/ping", f"evil.example:{self.port}", 403),
            ("POST", "/api/ping", _DEFAULT_HOST, 405),
        ]
        for method, path, host, expected_status in cases:
            with self.subTest(method=method, path=path, expected=expected_status):
                status, headers, _ = self._request(method, path, host=host)
                self.assertEqual(status, expected_status)
                self.assertIn("content-security-policy", headers)
                self.assertIn("script-src 'self'", headers["content-security-policy"])
                self.assertEqual(headers.get("x-content-type-options"), "nosniff")
                self.assertEqual(headers.get("cache-control"), "no-store")

    def test_ping_running_and_closed_port(self) -> None:
        self.assertTrue(webui.ping(self.port))
        local = self.srv.api.local_path
        self.assertTrue(webui.ping(self.port, webui._instance(self.cfg, local)))
        self.assertFalse(webui.ping(self.port, webui._instance(self.cfg, None)))
        self.assertFalse(webui.ping(self.port, webui._instance(self.cfg, self.tmp / "other.json")))
        with patch.object(webui, "ROOT", self.tmp / "another-copy"):
            other = webui._instance(self.cfg, local)
        self.assertFalse(webui.ping(self.port, other))

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            unused_port = sock.getsockname()[1]
        self.assertFalse(webui.ping(unused_port))


class TestInFlight(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory(prefix="gosanke_inflight_test_")
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
        self.cfg = load_config()
        self.cfg["record_root"] = str(self.tmp / "records")
        self.cfg["index_file"] = str(self.tmp / "索引.md")
        self.members = webui.members_of(self.cfg)

    def _make_topic(self, name: str = "2026-12-16_230000_logtest") -> Topic:
        d = self.tmp / "records" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "state.json").write_text(
            json.dumps({"title": "日志解析测试", "phase": "propose", "counters": {"total": 0, "members": {}}},
                       ensure_ascii=False),
            encoding="utf-8",
        )
        return Topic(d)

    def test_in_flight_parses_latest_run_and_maps_members(self) -> None:
        t = self._make_topic()
        log_lines = [
            # 第一段推进：有一个“开始”没有结束，应当被第二段分隔行忽略
            "===== 2026-12-16 22:00:00 后台启动 =====",
            "[2026-12-16 22:00:01] 开始推进议题：日志解析测试（阶段 propose）",
            "[2026-12-16 22:00:02] Codex · 主席综合：开始（新会话，第 1 次）",
            # 第二段（最后一段）推进
            "[2026-12-16 23:30:00] 开始推进议题：日志解析测试（阶段 propose）",
            # 1) 已完成
            "[2026-12-16 23:30:10] Codex · 各自出方案：开始（新会话，第 1 次）",
            "[2026-12-16 23:30:40] Codex · 各自出方案：完成（30s）给出了完整方案",
            # 2) 失败
            "[2026-12-16 23:31:00] Codex · 交叉评审：开始（续接会话，第 1 次）",
            "[2026-12-16 23:31:20] Codex · 交叉评审：失败（超时）",
            # 3) 开始后还没结束 -> 应保留，member=claude，fixing=False
            "[2026-12-16 23:31:51] Claude · 各自出方案：开始（新会话，第 1 次）",
            # 4) JSON 不合格后还没结束 -> 应保留，member=antigravity，fixing=True
            "[2026-12-16 23:32:00] 反重力 · 各自出方案：开始（新会话，第 1 次）",
            "[2026-12-16 23:32:30] 反重力 · 各自出方案：JSON 不合格，要求补交（缺少 summary）",
            # 5) 力工开始后又完成 -> 不应保留
            "[2026-12-16 23:33:00] 力工 A · 执行：开始",
            "[2026-12-16 23:33:12] 力工 A · 执行：完成（12s）",
            # 6) 力工 X 开始后未结束 -> 应保留，member=labor:X
            "[2026-12-16 23:33:20] 力工 X · 执行：开始",
            # 7) 复用已有发言 -> 不应保留
            "[2026-12-16 23:34:00] Claude · 交叉评审：开始（新会话，第 1 次）",
            "[2026-12-16 23:34:01] Claude · 交叉评审：复用已有发言 02_评审_claude.md",
            "[2026-12-16 23:34:02] Codex · 表决：复用已有发言 04_表决_codex.md",
        ]
        (t.dir / "run.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

        live = webui.in_flight(t, self.members)
        self.assertEqual(len(live), 3)

        by_key = {(item["member"], item["phase"]): item for item in live}
        self.assertEqual(
            set(by_key.keys()),
            {("claude", "propose"), ("antigravity", "propose"), ("labor:X", "execute")},
        )

        self.assertEqual(by_key[("claude", "propose")]["who"], "Claude")
        self.assertEqual(by_key[("claude", "propose")]["phase_name"], "各自出方案")
        self.assertEqual(by_key[("claude", "propose")]["since"], "2026-12-16 23:31:51")
        self.assertFalse(by_key[("claude", "propose")]["fixing"])

        self.assertEqual(by_key[("antigravity", "propose")]["who"], "反重力")
        self.assertEqual(by_key[("antigravity", "propose")]["phase_name"], "各自出方案")
        self.assertEqual(by_key[("antigravity", "propose")]["since"], "2026-12-16 23:32:00")
        self.assertTrue(by_key[("antigravity", "propose")]["fixing"])

        self.assertEqual(by_key[("labor:X", "execute")]["who"], "力工 X")
        self.assertEqual(by_key[("labor:X", "execute")]["phase_name"], "执行")
        self.assertEqual(by_key[("labor:X", "execute")]["since"], "2026-12-16 23:33:20")
        self.assertFalse(by_key[("labor:X", "execute")]["fixing"])

    def test_in_flight_cuts_at_background_launch_and_handles_missing_log(self) -> None:
        t = self._make_topic("2026-12-16_230100_bgcut")
        self.assertEqual(webui.in_flight(t, self.members), [])

        (t.dir / "run.log").write_text(
            "\n".join([
                "[2026-12-16 23:00:00] 开始推进议题：日志解析测试（阶段 propose）",
                "[2026-12-16 23:00:05] Claude · 各自出方案：开始（新会话，第 1 次）",
                "===== 2026-12-16 23:10:00 后台启动 =====",
                "[2026-12-16 23:10:02] 力工 X · 执行：开始",
            ]) + "\n",
            encoding="utf-8",
        )
        live = webui.in_flight(t, self.members)
        self.assertEqual(len(live), 1)
        self.assertEqual(live[0]["member"], "labor:X")
        self.assertEqual(live[0]["phase"], "execute")

    def test_topic_view_only_includes_in_flight_when_running(self) -> None:
        t = self._make_topic("2026-12-16_230200_running")
        (t.dir / "run.log").write_text(
            "[2026-12-16 23:02:00] 开始推进议题：日志解析测试（阶段 propose）\n"
            "[2026-12-16 23:02:05] Claude · 各自出方案：开始（新会话，第 1 次）\n",
            encoding="utf-8",
        )
        self.assertEqual(webui.topic_view(t)["in_flight"], [])
        with patch.object(t, "running_pid", return_value=12345):
            view = webui.topic_view(t)
        self.assertEqual(len(view["in_flight"]), 1)
        self.assertEqual(view["in_flight"][0]["member"], "claude")


class TestAntigravityFirstCallInterval(unittest.TestCase):
    def test_first_call_missing_last_file_does_not_wait_or_warn(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gosanke_agy_first_") as td:
            runtime_dir = Path(td) / "runtime"
            last_file = runtime_dir / "antigravity-last-call.txt"
            self.assertFalse(last_file.exists())

            m = AntigravityMember("antigravity", {"runtime_dir": str(runtime_dir), "min_interval_sec": 10})
            with patch.object(m, "signature_ok", return_value=(True, "ok")), \
                    patch("gosanke.agents.NamedMutex"), \
                    patch.object(m, "_call", return_value=CallResult(True)) as call, \
                    patch("gosanke.agents.time.sleep") as wait, \
                    redirect_stdout(io.StringIO()) as out:
                res = m.call(None)

            self.assertTrue(res.ok)
            call.assert_called_once()
            wait.assert_not_called()
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(last_file.is_file())
            saved = float(last_file.read_text(encoding="utf-8").strip())
            self.assertTrue(math.isfinite(saved) and saved > 0)

    def test_runtime_dir_creation_error_still_waits_and_warns(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gosanke_agy_direrr_") as td:
            runtime_dir = Path(td) / "runtime"
            runtime_dir.mkdir()
            last_file = runtime_dir / "antigravity-last-call.txt"
            m = AntigravityMember("antigravity", {"runtime_dir": str(runtime_dir), "min_interval_sec": 10})
            with patch.object(m, "signature_ok", return_value=(True, "ok")), \
                    patch("gosanke.agents.NamedMutex"), \
                    patch.object(m, "_last_file", side_effect=[FileNotFoundError("目录不可用"), last_file]), \
                    patch.object(m, "_call", return_value=CallResult(True)), \
                    patch("gosanke.agents.time.sleep") as wait, \
                    redirect_stdout(io.StringIO()) as out:
                res = m.call(None)

            self.assertTrue(res.ok)
            wait.assert_called_once_with(10)
            self.assertIn("⚠", out.getvalue())

    def test_empty_last_file_still_waits_and_warns(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gosanke_agy_empty_") as td:
            m = AntigravityMember("antigravity", {"runtime_dir": td, "min_interval_sec": 10})
            m._last_file().write_text("", encoding="utf-8")
            with patch.object(m, "signature_ok", return_value=(True, "ok")), \
                    patch("gosanke.agents.NamedMutex"), \
                    patch.object(m, "_call", return_value=CallResult(True)), \
                    patch("gosanke.agents.time.sleep") as wait, \
                    redirect_stdout(io.StringIO()) as out:
                res = m.call(None)

            self.assertTrue(res.ok)
            wait.assert_called_once_with(10)
            self.assertIn("⚠", out.getvalue())



class TestWebUiReviewFixes(TestWebUiHttp):
    """独立审查报告的 4 个问题回归测试。"""

    def test_topics_skip_non_object_state(self) -> None:
        self._make_topic("正常议题")
        for i, body in enumerate(("[]", "null", "42")):
            d = self.records / f"2026-12-17_00000{i}_坏状态"
            d.mkdir()
            (d / "state.json").write_text(body, encoding="utf-8")
        status, _, data = self._get_json("/api/topics")
        self.assertEqual(status, 200)
        self.assertEqual([t["title"] for t in data["topics"]], ["正常议题"])

    def test_file_rejects_absolute_and_rooted_paths(self) -> None:
        t = self._make_topic("绝对路径")
        name = urllib.parse.quote(t.dir.name)
        for rel in (str(t.dir / "议题.md"), "/议题.md", "\\议题.md", t.dir.drive + "议题.md"):
            status, _, _ = self._get_json(f"/api/file?name={name}&path={urllib.parse.quote(rel)}")
            self.assertEqual(status, 404, rel)
        status, _, data = self._get_json(f"/api/file?name={name}&path={urllib.parse.quote('议题.md')}")
        self.assertEqual(status, 200)

    def test_in_flight_absent_fix_resume_and_recorded_results(self) -> None:
        t = self._make_topic("进行中修正")
        (t.dir / "run.log").write_text(
            "[2026-12-17 01:00:00] 开始推进议题：进行中修正（阶段 propose）\n"
            "[2026-12-17 01:00:01] Codex · 各自出方案：开始（新会话，第 1 次）\n"
            "[2026-12-17 01:00:01] Claude · 各自出方案：开始（新会话，第 1 次）\n"
            "[2026-12-17 01:00:01] 反重力 · 各自出方案：开始（新会话，第 1 次）\n"
            "[2026-12-17 01:00:09] Codex 缺席：额度用完\n"
            "[2026-12-17 01:00:10] Claude · 交叉评审：JSON 不合格，要求补交（缺 reviews）\n",
            encoding="utf-8",
        )
        st = t.load_state()
        st["results"] = {"propose:antigravity": {"member": "antigravity", "phase": "propose", "ok": True,
                                                 "time": "2026-12-17 01:00:30", "summary": "补交用尽后记下的结果"}}
        t.save_state(st)
        with patch.object(Topic, "running_pid", return_value=4321):
            flight = webui.topic_view(t)["in_flight"]
        got = {(x["member"], x["phase"], x["fixing"]) for x in flight}
        # Codex 缺席后移除；反重力已有结果，不算进行中；Claude 从补交续跑，没有“开始”行也要显示。
        self.assertEqual(got, {("claude", "propose", False), ("claude", "critique", True)})

    def test_ping_ignores_non_object_reply(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class Odd(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                body = b"[]"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        odd = ThreadingHTTPServer(("127.0.0.1", 0), Odd)
        th = threading.Thread(target=odd.serve_forever, daemon=True)
        th.start()
        try:
            self.assertFalse(webui.ping(odd.server_address[1]))
        finally:
            odd.shutdown()
            odd.server_close()
            th.join(timeout=5)


# 子类只为复用服务器夹具，不重复跑父类的测试。
for _name in [n for n in vars(TestWebUiHttp) if n.startswith("test_")]:
    setattr(TestWebUiReviewFixes, _name, None)


class TestWebUiAstraFixes(TestWebUiHttp):
    """Astra 审查后观察台服务端修复回归测试（力工第 2 单）。"""

    def test_s1_stamp_computed_before_data_and_tracks_changes(self) -> None:
        import os
        import time

        t = self._make_topic("S1戳记测试")
        orig_load_state = Topic.load_state
        mutated = False

        def load_and_mutate(topic_self: Topic) -> dict:
            nonlocal mutated
            st = orig_load_state(topic_self)
            if topic_self.dir == t.dir and not mutated:
                mutated = True
                # 模拟读取期间 state.json 被并发修改（phase 变为 await_human）
                updated = dict(st)
                updated["phase"] = "await_human"
                topic_self.save_state(updated)
            return st

        with patch.object(Topic, "load_state", autospec=True, side_effect=load_and_mutate):
            view = webui.topic_view(t)

        self.assertTrue(mutated)
        self.assertEqual(view["phase"], "propose")
        stamp_after = webui.topic_stamp(t)
        self.assertNotEqual(view["stamp"], stamp_after)

        # 用旧 stamp 再次轮询 /api/topic 时，必须重新拉到新数据而不是 unchanged
        q = urllib.parse.urlencode({"name": t.dir.name, "stamp": view["stamp"]})
        status, _, polled = self._get_json(f"/api/topic?{q}")
        self.assertEqual(status, 200)
        self.assertNotIn("unchanged", polled)
        self.assertEqual(polled["phase"], "await_human")
        self.assertEqual(polled["stamp"], stamp_after)

        # 1) 运行状态变化：running_pid 返回值变化
        base_stamp = webui.topic_stamp(t)
        with patch.object(t, "running_pid", return_value=24680):
            running_stamp = webui.topic_stamp(t)
        self.assertNotEqual(running_stamp, base_stamp)

        # 2) 议题.md 被改
        s_before_brief = webui.topic_stamp(t)
        t.brief_file.write_text(t.brief_file.read_text(encoding="utf-8") + "\n补充需求细节。\n", encoding="utf-8")
        s_after_brief = webui.topic_stamp(t)
        self.assertNotEqual(s_after_brief, s_before_brief)

        # 3) config.json 被改
        cfg_file = t.dir / "config.json"
        s_before_cfg = webui.topic_stamp(t)
        cfg_data = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
        cfg_data["critique"] = False
        cfg_file.write_text(json.dumps(cfg_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        s_after_cfg = webui.topic_stamp(t)
        self.assertNotEqual(s_after_cfg, s_before_cfg)

        # 4) 计划/ 目录新增文件（先将目录时间拨早 2 秒，避免同时间刻度抖动）
        plan_dir = t.dir / "计划"
        past = time.time() - 2.0
        os.utime(plan_dir, (past, past))
        s_before_plan = webui.topic_stamp(t)
        (plan_dir / "plan_v1.json").write_text('{"goal": "测试"}\n', encoding="utf-8")
        s_after_plan = webui.topic_stamp(t)
        self.assertNotEqual(s_after_plan, s_before_plan)

    def test_m1_each_execute_attempt_has_own_diff(self) -> None:
        t = self._make_topic("M1每次执行独立diff")
        (t.dir / "执行" / "T1_a1_diff.md").write_text("# T1 第 1 次 diff\n", encoding="utf-8")
        (t.dir / "执行" / "T1_a2_diff.md").write_text("# T1 第 2 次 diff\n", encoding="utf-8")

        st = t.load_state()
        st["results"] = {
            "propose:claude": {
                "member": "claude",
                "phase": "propose",
                "ok": True,
                "time": "2026-12-17 01:00:00",
                "summary": "方案",
            },
            "execute:T1:a1": {
                "member": "codex",
                "phase": "execute",
                "ok": True,
                "time": "2026-12-17 01:01:00",
                "summary": "第 1 次执行",
            },
            "execute:T1:a2": {
                "member": "codex",
                "phase": "execute",
                "ok": True,
                "time": "2026-12-17 01:02:00",
                "summary": "第 2 次执行（返工）",
            },
            "execute:T1:a3": {
                "member": "codex",
                "phase": "execute",
                "ok": False,
                "time": "2026-12-17 01:03:00",
                "summary": "第 3 次执行（无 diff 文件）",
            },
        }
        t.save_state(st)

        view = webui.topic_view(t)
        by_key = {r["key"]: r for r in view["results"]}
        self.assertEqual(by_key["execute:T1:a1"]["diff"], "执行/T1_a1_diff.md")
        self.assertEqual(by_key["execute:T1:a2"]["diff"], "执行/T1_a2_diff.md")
        self.assertIsNone(by_key["execute:T1:a3"]["diff"])
        self.assertIsNone(by_key["propose:claude"]["diff"])

    def test_m4_in_flight_same_second_separator_and_labor_material(self) -> None:
        t = self._make_topic("M4进行中判断")
        base_log = [
            "[2026-12-17 01:10:00] 开始推进议题：M4进行中判断（阶段 propose）",
            # 1) 前面仍在跑的调用：不能被后面摘要里的“开始推进议题”清掉
            "[2026-12-17 01:10:01] Claude · 各自出方案：开始（新会话，第 1 次）",
            # 2) 完成日志摘要里带有“开始推进议题”字样，不能被当成分隔行
            "[2026-12-17 01:10:02] Codex · 各自出方案：开始（新会话，第 1 次）",
            "[2026-12-17 01:10:05] Codex · 各自出方案：完成（3s）建议 [2026-12-17 01:10:05] 开始推进议题：补充检查项",
            # 3) 上一个调用结果时间与下一个调用开始时间在同一秒（01:10:10），下一个调用仍算进行中
            "[2026-12-17 01:10:06] 反重力 · 执行任务：开始（新会话，第 1 次）",
            "[2026-12-17 01:10:10] 反重力 · 执行任务：完成（4s）完成 T1",
            "[2026-12-17 01:10:10] 反重力 · 执行任务：开始（续接会话，第 2 次）",
            # 4) 力工 X 资料：开始
            "[2026-12-17 01:10:11] 力工 X · 资料：开始（L1，read）",
        ]
        (t.dir / "run.log").write_text("\n".join(base_log) + "\n", encoding="utf-8")

        st = t.load_state()
        st["results"] = {
            "execute:T1:a1": {
                "member": "antigravity",
                "phase": "execute",
                "ok": True,
                "time": "2026-12-17 01:10:10",
                "summary": "同一秒记下的上一次结果",
            },
        }
        t.save_state(st)

        with patch.object(t, "running_pid", return_value=54321):
            view = webui.topic_view(t)

        by_key = {(x["member"], x["phase"]): x for x in view["in_flight"]}
        self.assertEqual(
            set(by_key.keys()),
            {("claude", "propose"), ("antigravity", "execute"), ("labor:X", "labor")},
        )
        self.assertEqual(by_key[("antigravity", "execute")]["since"], "2026-12-17 01:10:10")
        self.assertEqual(by_key[("labor:X", "labor")]["who"], "力工 X")
        self.assertEqual(by_key[("labor:X", "labor")]["phase_name"], "资料")

        # 追加对应的“资料：完成”后，力工 X 不再算进行中
        with (t.dir / "run.log").open("a", encoding="utf-8") as f:
            f.write("[2026-12-17 01:10:15] 力工 X · 资料：完成（L1）\n")

        with patch.object(t, "running_pid", return_value=54321):
            view_after = webui.topic_view(t)

        keys_after = {(x["member"], x["phase"]) for x in view_after["in_flight"]}
        self.assertEqual(keys_after, {("claude", "propose"), ("antigravity", "execute")})

    def test_m6_ping_non_http_occupant_returns_false(self) -> None:
        cases = [
            ("garbage", b"\xff\xfenot-http-garbage-payload\r\n"),
            ("partial_http_headers", b"HTTP/1.1 200 OK\r\nContent-Type: application/js"),
            ("immediate_eof", b""),
        ]
        for label, payload in cases:
            with self.subTest(case=label):
                srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv_sock.bind(("127.0.0.1", 0))
                srv_sock.listen(1)
                port = srv_sock.getsockname()[1]

                def handle_one(sock: socket.socket = srv_sock, data: bytes = payload) -> None:
                    try:
                        sock.settimeout(3)
                        conn, _ = sock.accept()
                        with conn:
                            conn.settimeout(2)
                            try:
                                conn.recv(4096)
                            except OSError:
                                pass
                            if data:
                                conn.sendall(data)
                            try:
                                conn.shutdown(socket.SHUT_WR)
                            except OSError:
                                pass
                    except OSError:
                        pass

                th = threading.Thread(target=handle_one, daemon=True)
                th.start()
                try:
                    self.assertFalse(webui.ping(port))
                finally:
                    th.join(timeout=5)
                    srv_sock.close()

    def test_m7_serve_window_exit_idle_decision(self) -> None:
        self.enterContext(patch.object(webui.winutil, "WORKBENCH_EVENT", "Local\\gosanke-test-" + uuid.uuid4().hex))
        # Astra 复审 N3 后，窗口退出判断拆成 _after_window 和 _idle_exit，这里用假时钟测时间边界（Claude 改写）
        from types import SimpleNamespace

        class Clock:
            def __init__(self) -> None:
                self.t = 1000.0

            def __call__(self) -> float:
                return self.t

            def sleep(self, sec: float) -> None:
                self.t += sec

        with self.subTest("宽限期内没人来：等满宽限期后判定窗口已关"):
            clk = Clock()
            srv = SimpleNamespace(last_hit=clk.t)
            self.assertFalse(webui._after_window(srv, clk.t, clock=clk, sleep=clk.sleep))
            self.assertGreaterEqual(clk.t - 1000.0, webui.HANDOFF_GRACE)

        with self.subTest("交接出去的窗口第 8 秒才发首个请求：继续服务"):
            clk = Clock()
            srv = SimpleNamespace(last_hit=clk.t - 5)
            closed = clk.t

            def sleep_hit(sec: float) -> None:
                clk.sleep(sec)
                if clk.t - closed >= 8:
                    srv.last_hit = clk.t

            self.assertTrue(webui._after_window(srv, closed, clock=clk, sleep=sleep_hit))
            self.assertLess(clk.t - closed, webui.HANDOFF_GRACE)

        with self.subTest("持续没人访问：满 180 秒退出"):
            clk = Clock()
            srv = SimpleNamespace(last_hit=clk.t)
            webui._idle_exit(srv, 180, clock=clk, wall=clk, sleep=clk.sleep)
            self.assertGreaterEqual(clk.t - 1000.0, 180)
            self.assertLess(clk.t - 1000.0, 185)

        with self.subTest("时钟跳了 600 秒（休眠恢复）：不立刻退出，留出恢复时间"):
            clk = Clock()
            srv = SimpleNamespace(last_hit=clk.t)
            woke: dict[str, float] = {}

            def sleep_jump(sec: float) -> None:
                clk.sleep(sec if woke else 600)
                woke.setdefault("at", clk.t)

            webui._idle_exit(srv, 180, clock=clk, wall=clk, sleep=sleep_jump)
            self.assertGreaterEqual(clk.t - woke["at"], webui.WAKE_GRACE - 2)

        for handoff in (False, True):
            with self.subTest(f"serve：交接={handoff}"):
                fake_proc = SimpleNamespace(wait=lambda: 0)
                with patch.object(webui, "ping", return_value=False), \
                        patch.object(webui, "open_window", return_value=fake_proc), \
                        patch.object(webui, "_after_window", return_value=handoff), \
                        patch.object(webui, "_idle_exit") as idle, \
                        redirect_stdout(io.StringIO()):
                    self.assertEqual(webui.serve(self.cfg, port=0, open_mode="window"), 0)
                self.assertEqual(idle.called, handoff)
                if handoff:
                    self.assertEqual(idle.call_args.args[1], webui.IDLE_EXIT)

    def test_m8_bad_records_do_not_break_topic_view_and_api(self) -> None:
        t = self._make_topic("M8坏记录容错")
        review_file = t.dir / "审查" / "T1_r1.md"
        review_file.write_text("# 审查意见\n", encoding="utf-8")

        st = t.load_state()
        st["results"] = {
            "propose:claude": {
                "member": "claude",
                "phase": "propose",
                "ok": True,
                "time": "2026-12-17 01:00:00",
                "summary": "正常方案",
            },
            "propose:codex": None,
            "propose:antigravity": "corrupt-result-string",
        }
        st["task_order"] = ["T1", "T2", "T3"]
        st["tasks"] = {
            "T1": {
                "id": "T1",
                "title": "正常任务",
                "status": "done",
                "reviews": [
                    {"reviewer": "codex", "verdict": "pass", "file": "审查/T1_r1.md"},
                    None,
                    "bad-review",
                    123,
                ],
            },
            "T2": "not-a-task-dict",
            "T3": None,
        }
        st["human_inputs"] = "not-a-list"
        st["warnings"] = {"not": "a-list"}
        # 磁盘上放空字典（非列表）验证 topic_view 与 /api/topic；
        # 注：非空字符串/None/整数/非空字典的 labor 会在 Topic.load_state() 先抛异常（已在汇报中记录）。
        st["labor"] = {}
        st["counters"] = "not-a-dict"
        t.save_state(st)

        view = webui.topic_view(t)
        self.assertEqual(view["bad_records"], 4)  # 2 个坏 results + 2 个坏 tasks
        self.assertEqual([r["key"] for r in view["results"]], ["propose:claude"])
        self.assertEqual([task["id"] for task in view["tasks"]], ["T1"])
        self.assertEqual(len(view["tasks"][0]["reviews"]), 1)
        self.assertEqual(view["tasks"][0]["reviews"][0]["file"], "审查/T1_r1.md")
        self.assertEqual(view["human_inputs"], [])
        self.assertEqual(view["warnings"], [])
        self.assertEqual(view["labor"], [])
        self.assertEqual(view["counters"], {"total": 0, "members": {}})

        q = urllib.parse.urlencode({"name": t.dir.name})
        status, _, api_view = self._get_json(f"/api/topic?{q}")
        self.assertEqual(status, 200)
        self.assertEqual(api_view["bad_records"], 4)
        self.assertEqual([r["key"] for r in api_view["results"]], ["propose:claude"])
        self.assertEqual([task["id"] for task in api_view["tasks"]], ["T1"])
        self.assertEqual(api_view["labor"], [])
        self.assertEqual(api_view["counters"], {"total": 0, "members": {}})

        # 进一步验证 topic_view 自身对各种非列表 labor 值的兜底（绕开 Topic.load_state 的已知问题）
        for bad_labor in ("not-a-list", None, 123, {"a": 1}):
            with self.subTest(bad_labor=bad_labor):
                mocked_st = dict(st, labor=bad_labor)
                with patch.object(t, "load_state", return_value=mocked_st):
                    v = webui.topic_view(t)
                self.assertEqual(v["labor"], [])
                self.assertEqual(v["bad_records"], 4)

    def test_l2_writable_labor_raw_and_prompt_from_attempt_file(self) -> None:
        t = self._make_topic("L2可写力工原始输出与提示词")
        exec_dir = t.dir / "执行"
        (exec_dir / "T1_a1.md").write_text("# 正式汇报\n", encoding="utf-8")
        att_rel = "执行/T1_a1.labor-x.try1.md"
        (t.dir / att_rel).write_text("# 尝试 1\n", encoding="utf-8")
        (exec_dir / "T1_a1.labor-x.try1.raw.txt").write_text("raw labor output\n", encoding="utf-8")
        (exec_dir / "T1_a1.labor-x.try1.prompt.md").write_text("labor prompt\n", encoding="utf-8")

        for mode, att_value in (("relative", att_rel), ("absolute", str(t.dir / att_rel))):
            with self.subTest(attempt_path_mode=mode):
                st = t.load_state()
                st["results"] = {
                    "execute:T1:a1": {
                        "member": "labor:x",
                        "phase": "execute",
                        "ok": True,
                        "time": "2026-12-17 01:20:00",
                        "summary": "力工执行完成",
                        "file": "执行/T1_a1.md",
                        "attempt_file": att_value,
                    },
                }
                t.save_state(st)

                view = webui.topic_view(t)
                r = view["results"][0]
                self.assertEqual(r["raw"], "执行/T1_a1.labor-x.try1.raw.txt")
                self.assertEqual(r["prompt"], "执行/T1_a1.labor-x.try1.prompt.md")

    def test_topics_list_cache_invalidates_on_change_and_skips_corrupt_json(self) -> None:
        t = self._make_topic("缓存初始标题")
        bad_dir = self.records / "2026-12-17_012500_损坏JSON议题"
        bad_dir.mkdir()
        (bad_dir / "state.json").write_text("{not valid json", encoding="utf-8")

        status1, _, data1 = self._get_json("/api/topics")
        self.assertEqual(status1, 200)
        self.assertEqual(len(data1["topics"]), 1)
        self.assertEqual(data1["topics"][0]["name"], t.dir.name)
        self.assertEqual(data1["topics"][0]["title"], "缓存初始标题")

        # 修改正常议题的 state.json（标题变长，保证 size/mtime 均更新）
        st = t.load_state()
        st["title"] = "缓存刷新后的新标题"
        t.save_state(st)

        status2, _, data2 = self._get_json("/api/topics")
        self.assertEqual(status2, 200)
        self.assertEqual(len(data2["topics"]), 1)
        self.assertEqual(data2["topics"][0]["name"], t.dir.name)
        self.assertEqual(data2["topics"][0]["title"], "缓存刷新后的新标题")

    def test_labor_material_logs_begin_and_finish_or_fail(self) -> None:
        from gosanke.labor import LaborAnswer, LaborPool
        from gosanke.orchestrator import Orchestrator

        class StubLaborPool(LaborPool):
            def __init__(self) -> None:
                super().__init__({
                    "labor": {
                        "enabled": True,
                        "max_per_phase": 5,
                        "max_total": 10,
                        "workers": [{"id": "x", "kind": "magpie", "model": "fake"}],
                    },
                })
                self._answers = iter([
                    LaborAnswer(True, "查到的文本资料", "fake-model"),
                    LaborAnswer(False, "", "fake-model", "模拟文本失败"),
                ])

            def ask(self, prompt: str, worker_id: str = "", model: str = "") -> LaborAnswer:
                return next(self._answers)

            def supports_agent(self, worker: dict) -> bool:
                return worker.get("kind") == "magpie"

            def run_agent(self, spec, worker_id: str, mode: str) -> CallResult:
                return CallResult(True, text="只读核对结果", usage={"model": "fake-read"})

        t = self._make_topic("力工资料日志测试")
        logs: list[str] = []
        orch = Orchestrator(t, members={}, labor=StubLaborPool(), log=logs.append)
        reqs = {
            "claude": {
                "labor_requests": [
                    {"prompt": "查询资料一", "kind": "text", "worker": "x", "why": "核实事实"},
                    {"prompt": "查询资料二", "kind": "text", "worker": "x", "why": "验证失败日志"},
                    {"prompt": "只读查看项目文件", "kind": "read", "worker": "x", "why": "核实代码"},
                ],
            },
        }
        orch.run_labor_requests("propose", reqs)

        i1_start = logs.index("力工 x · 资料：开始（L1，text）")
        i1_done = logs.index("力工 x · 资料：完成（L1）")
        i2_start = logs.index("力工 x · 资料：开始（L2，text）")
        i2_fail = logs.index("力工 x · 资料：失败（L2）")
        i3_start = logs.index("力工 x · 资料：开始（L3，read）")
        i3_done = logs.index("力工 x · 资料：完成（L3）")
        self.assertLess(i1_start, i1_done)
        self.assertLess(i1_done, i2_start)
        self.assertLess(i2_start, i2_fail)
        self.assertLess(i2_fail, i3_start)
        self.assertLess(i3_start, i3_done)


# 同样只复用服务器夹具，不重复跑父类 TestWebUiHttp 的测试。
for _name in [n for n in vars(TestWebUiHttp) if n.startswith("test_")]:
    setattr(TestWebUiAstraFixes, _name, None)



class TestWebUiCorruptStateFixes(TestWebUiHttp):
    """坏掉的力工记录、不可哈希的任务编号和待办类型回归测试。"""

    def _write_state(self, t: Topic, **updates) -> None:
        st = json.loads(t.state_file.read_text(encoding="utf-8"))
        st.update(updates)
        t.state_file.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")

    def test_load_state_tolerates_bad_labor_and_counters(self) -> None:
        t = self._make_topic("坏力工记录")
        for labor, counters in (("not-a-list", None), (None, None), (123, None), (["bad", {"ran": True}], "bad"),
                                ([{"ran": True, "worker": "w"}], {"total": 0, "members": None})):
            with self.subTest(labor=labor, counters=counters):
                self._write_state(t, labor=labor, **({"counters": counters} if counters is not None else {}))
                st = t.load_state()
                self.assertEqual(st["labor"], labor)
                status, _, view = self._get_json(f"/api/topic?name={urllib.parse.quote(t.dir.name)}")
                self.assertEqual(status, 200, view)
        # 正常旧记录照常补算
        self._write_state(t, labor=[{"ran": True, "worker": "w"}], counters={"total": 2, "members": {}})
        st = t.load_state()
        self.assertEqual(st["counters"], {"total": 3, "members": {"labor:w": 1}})
        self.assertTrue(st["labor"][0]["counted"])

    def test_load_state_rejects_non_object_state(self) -> None:
        t = self._make_topic("顶层不是对象")
        t.state_file.write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            t.load_state()
        status, _, data = self._get_json(f"/api/topic?name={urllib.parse.quote(t.dir.name)}")
        self.assertEqual(status, 500)
        self.assertIn("不是对象", data["error"])

    def test_load_state_missing_total_does_not_undercount(self) -> None:
        # Astra 复审 N1：总次数丢了不能从 0 补算，否则调度器会低估已用预算、超额派活
        from gosanke.orchestrator import Orchestrator

        t = self._make_topic("缺总次数")
        self._write_state(t, max_calls=5, counters={"members": {"codex": 5}}, labor=[{"worker": "x", "ran": True}])
        st = t.load_state()
        self.assertNotIn("total", st["counters"])
        self.assertNotIn("counted", st["labor"][0])
        o = Orchestrator(t, members={}, labor=object(), log=lambda s: None)
        with self.assertRaises(KeyError):  # 调度器在扣次时停下，和改动前一致
            o.count_call("codex")
        status, _, _ = self._get_json(f"/api/topic?name={urllib.parse.quote(t.dir.name)}")
        self.assertEqual(status, 200)  # 观察台照样能看

    def test_unchanged_topic_list_checks_running_state_and_membership(self) -> None:
        def listing(stamp=""):
            status, _, data = self._get_json("/api/topics?" + urllib.parse.urlencode({"stamp": stamp}))
            self.assertEqual(status, 200)
            return data

        empty = listing()
        self.assertEqual(empty["topics"], [])
        self.assertEqual(listing(empty["stamp"]), {"unchanged": True})
        t = self._make_topic("正在看的议题")
        initial = listing(empty["stamp"])
        self.assertEqual(initial["topics"][0]["title"], "正在看的议题")
        self.assertEqual(listing(initial["stamp"]), {"unchanged": True})
        t.lock_file.write_text('{"pid": 123}', encoding="utf-8")
        with patch("gosanke.topic.pid_alive", return_value=True):
            running = listing(initial["stamp"])
            self.assertTrue(running["topics"][0]["running"])
            self.assertEqual(listing(running["stamp"]), {"unchanged": True})
        t.lock_file.unlink()
        self.assertFalse(listing(running["stamp"])["topics"][0]["running"])
        t.state_file.unlink()
        self.assertEqual(listing(initial["stamp"])["topics"], [])

    def test_topic_list_and_detail_detect_same_size_atomic_replacement(self) -> None:
        t = self._make_topic("题目甲")
        self.assertEqual(self.srv.topic_list()[0]["title"], "题目甲")
        q = urllib.parse.urlencode({"name": t.dir.name, "stamp": webui.topic_stamp(t)})
        original = t.state_file.stat()
        t.save_state(dict(t.load_state(), title="题目乙"))
        os.utime(t.state_file, ns=(original.st_atime_ns, original.st_mtime_ns))
        updated = t.state_file.stat()
        self.assertEqual((updated.st_size, updated.st_mtime_ns), (original.st_size, original.st_mtime_ns))
        self.assertEqual(self.srv.topic_list()[0]["title"], "题目乙")
        status, _, detail = self._get_json(f"/api/topic?{q}")
        self.assertEqual(status, 200)
        self.assertNotIn("unchanged", detail)
        self.assertEqual(detail["title"], "题目乙")

    def test_topic_list_reuses_summaries_but_checks_live_processes(self) -> None:
        t = self._make_topic("历史议题")
        initial, = self.srv.topic_list()
        self.assertFalse(initial["running"])
        with patch.object(webui, "Topic", wraps=Topic) as constructor:
            self.assertEqual(self.srv.topic_list(), [initial])
            t.lock_file.write_text('{"pid": 123}', encoding="utf-8")
            with patch("gosanke.topic.pid_alive", side_effect=[True, False]):
                self.assertTrue(self.srv.topic_list()[0]["running"])
                self.assertFalse(self.srv.topic_list()[0]["running"])
            constructor.assert_not_called()
        self.assertFalse(initial["running"])

        state = t.load_state()
        state["phase"] = "await_human"
        t.save_state(state)
        self.assertEqual(self.srv.topic_list()[0]["phase"], "await_human")
        t.state_file.unlink()
        self.assertEqual(self.srv.topic_list(), [])
        self.assertNotIn(t.dir.name, self.srv._summaries)

    def test_topic_list_skips_corrupt_state_without_delaying_other_topics(self) -> None:
        self._make_topic("正常议题")
        bad = self._make_topic("待恢复")
        saved = bad.load_state()
        bad.state_file.write_text("{", encoding="utf-8")
        with patch("gosanke.topic.time.sleep") as sleep:
            self.assertEqual([row["title"] for row in self.srv.topic_list()], ["正常议题"])
            sleep.assert_not_called()
        bad.save_state(saved)
        self.assertCountEqual([row["title"] for row in self.srv.topic_list()], ["正常议题", "待恢复"])

    def test_single_topic_checks_only_named_record_and_rechecks_links(self) -> None:
        t = self._make_topic("正在查看")
        other = self._make_topic("其他记录")
        self.srv.topic_list()
        q = urllib.parse.urlencode({"name": t.dir.name, "stamp": webui.topic_stamp(t)})
        with patch.object(webui.materials, "plain_stat", wraps=webui.materials.plain_stat) as checked:
            self.assertEqual(self._get_json(f"/api/topic?{q}")[2], {"unchanged": True})
            self.assertEqual(self.srv.api.topic(t.dir.name).dir, t.dir)
        paths = [call.args[0].resolve() for call in checked.call_args_list]
        self.assertIn(t.state_file, paths)
        self.assertNotIn(other.state_file, paths)
        (self.tmp / "linked.json").hardlink_to(t.state_file)
        self.assertEqual(self._get_json(f"/api/topic?{q}")[0], 404)
        name = urllib.parse.quote(t.dir.name)
        self.assertEqual(self._get_json(f"/api/v1/topics/{name}/actions")[0], 404)

    def test_topic_list_does_not_cache_transient_failure(self) -> None:
        # Astra 复审 N7①：一次读失败（被占用）不能被缓存，文件没变也要在下一轮重读
        t = self._make_topic("暂时读不了")
        orig = Topic.load_state
        calls: list[int] = []

        def flaky(self_: Topic, **kwargs) -> dict:
            calls.append(1)
            if len(calls) == 1:
                raise PermissionError("被占用")
            return orig(self_, **kwargs)

        with patch.object(Topic, "load_state", autospec=True, side_effect=flaky):
            _, _, first = self._get_json("/api/topics")
            _, _, second = self._get_json("/api/topics")
        self.assertNotIn(t.dir.name, [x["name"] for x in first["topics"]])
        self.assertIn(t.dir.name, [x["name"] for x in second["topics"]])

    def test_unhashable_task_id_and_pending_kind(self) -> None:
        t = self._make_topic("不可哈希")
        self._write_state(t, task_order=[["T1"], "T2"], tasks={"T2": {"id": "T2", "title": "ok"}},
                          phase="await_human", pending_human={"kind": ["bad"], "text": "x"})
        view = webui.topic_view(t)
        self.assertEqual([x["id"] for x in view["tasks"]], ["T2"])
        self.assertEqual(view["bad_records"], 1)
        self.assertEqual(view["pending_human"]["kind"], "")

    def test_cli_cmd_quotes_spaces_and_scope_violation_ui(self) -> None:
        # L3：源码路径含空格时用 PowerShell 调用符包裹 .cmd；前端包含 scope_violation 文案和回复按钮
        t = self._make_topic("路径空格与越界按钮")
        spaced = Path(self.tmp) / "dir with space"
        spaced.mkdir()
        (spaced / "gosanke.cmd").write_text("@echo off\r\n", encoding="utf-8")
        with patch.object(webui, "ROOT", spaced), patch("gosanke.webui.shutil.which", return_value=None):
            view = webui.topic_view(t)
        self.assertTrue(view["cli"].startswith('& "'))
        self.assertTrue(view["cli"].endswith('gosanke.cmd"'))
        app_js = (webui.STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn('case "scope_violation":', app_js)
        self.assertIn("scope_violation:", app_js)

    def test_topic_view_honors_include_local_false(self) -> None:
        # M9：Topic(include_local=False) 在观察台视图中不会重新读入本机覆盖
        from gosanke import config as gcfg
        base = Path(self.tmp) / "cfg.json"
        local = Path(self.tmp) / "config.local.json"
        root_cfg = gcfg.read_json(gcfg.ROOT / "config.json")
        base.write_text(json.dumps(root_cfg, ensure_ascii=False), encoding="utf-8")
        local.write_text(json.dumps({"members": {"codex": {"display": "LOCAL_OVERRIDE"}}}, ensure_ascii=False),
                         encoding="utf-8")
        t = Topic(self._make_topic("观察台隔离").dir, include_local=False)
        (t.dir / "config.snapshot.json").unlink(missing_ok=True)
        with patch.object(gcfg, "DEFAULT_CONFIG", base), patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOSANKE_NO_LOCAL_CONFIG", None)
            view = webui.topic_view(t)
        codex_disp = next(m["display"] for m in view["members"] if m["id"] == "codex")
        self.assertNotEqual(codex_disp, "LOCAL_OVERRIDE")


# 只跑本类新增的测试，不重复跑继承来的 HTTP 测试
for _name in [n for n in vars(TestWebUiHttp) if n.startswith("test_")]:
    setattr(TestWebUiCorruptStateFixes, _name, None)


if __name__ == "__main__":
    unittest.main()
