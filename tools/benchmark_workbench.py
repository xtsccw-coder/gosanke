"""用临时议题测试工作台列表和详情的 HTTP 轮询，不读取本机配置或调用模型。"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gosanke.config import load_config
from gosanke.webui import ObserverServer


def benchmark(folder: Path, count: int, rounds: int) -> None:
    cfg = load_config(include_local=False)
    cfg.update(record_root=str(folder), index_file="", runtime_dir=str(folder.parent / "runtime"))
    projects = [folder.parent / f"project-{i}" for i in range(min(5, count))]
    for project in projects:
        project.mkdir()
    for i in range(count):
        path = folder / f"sample-{i:04d}"
        path.mkdir(parents=True)
        state = dict(title=f"讨论记录 {i:04d}", created="2026-01-01 12:00:00", phase="propose",
                     mode="discuss", counters={"total": i % 40, "members": {}}, max_calls=40,
                     project_dir=str(projects[i % len(projects)]))
        (path / "state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    with ObserverServer(("127.0.0.1", 0), cfg, include_local=False) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def get(route, **params):
            conn = http.client.HTTPConnection(*server.server_address, timeout=30)
            try:
                conn.request("GET", route + ("?" + urlencode(params) if params else ""))
                response = conn.getresponse()
                data = response.read()
                assert response.status == 200, response.status
                return json.loads(data), len(data)
            finally:
                conn.close()

        try:
            listing, size = get("/api/topics")
            assert len(listing["topics"]) == count
            name = listing["topics"][0]["name"]
            view, _ = get("/api/topic", name=name)
            recents = []
            for _ in range(rounds):
                start = time.perf_counter()
                choices, _ = get("/api/v1/projects")
                recents.append((time.perf_counter() - start) * 1000)
                assert set(choices["projects"]) == set(map(str, projects))
            print(f"{len(projects)} 个项目，读取近期目录 {rounds} 次中位数 {statistics.median(recents):.2f} ms")
            for broken in (0, 3):
                for i in range(broken):
                    bad = folder / f"broken-{i}"
                    bad.mkdir()
                    (bad / "state.json").write_text("{", encoding="utf-8")
                durations = []
                for _ in range(rounds):
                    start = time.perf_counter()
                    data, hot_size = get("/api/topics", stamp=listing.get("stamp", ""))
                    assert data.get("unchanged") or data.get("topics") == listing["topics"]
                    detail, _ = get("/api/topic", name=name, stamp=view["stamp"])
                    assert detail.get("unchanged")
                    durations.append((time.perf_counter() - start) * 1000)
                print(f"{count} 个正常议题 + {broken} 份损坏记录，列表与详情 {rounds} 次中位数 "
                      f"{statistics.median(durations):.2f} ms，首次列表 {size} 字节，轮询列表 {hot_size} 字节")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=int, default=500)
    parser.add_argument("--rounds", type=int, default=9)
    args = parser.parse_args()
    if min(args.records, args.rounds) < 1:
        parser.error("议题数量和重复次数必须为正数")
    os.environ["GOSANKE_NO_LOCAL_CONFIG"] = "1"
    with tempfile.TemporaryDirectory() as root:
        benchmark(Path(root).resolve() / "topics", args.records, args.rounds)
