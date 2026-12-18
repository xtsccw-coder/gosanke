"""用用户指定的 HTTP 模型生成 v2 本机配置。这里不读取密钥，也不探测服务。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import config, magpie, transports
from .registry import ModelRegistry

_DEFAULTS = {
    "openai-api": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "anthropic-api": (transports.ANTHROPIC, "ANTHROPIC_API_KEY"),
}


def _model(args: list[str]) -> dict:
    if len(args) not in (2, 4) or args[0] not in _DEFAULTS:
        raise ValueError("每个模型请写 openai-api 或 anthropic-api、型号，可再加接口地址和密钥环境变量名。")
    interface, name = args[:2]
    url, env = args[2:] or _DEFAULTS[interface]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", env):
        raise ValueError("请填写密钥的环境变量名，不要填写密钥本身。")
    if not magpie._valid_id(name):
        raise ValueError("请填写服务提供的模型 ID。")
    url = magpie.base_url({"base_url": url})
    return dict(interface=interface, model=name, base_url=url, api_key_env=env, share_files=[])


def api_config(brains: list[list[str]], workers: list[list[str]]) -> dict:
    if len(brains) < 2:
        raise ValueError("协商至少需要两位大脑。请为每位大脑各写一次 --api。")
    models = {}
    layer = dict(schema_version=2, mode="discuss", models=models, labor={"enabled": bool(workers)})
    for role, rows in (("brain", brains), ("worker", workers)):
        ids = layer[role + "s"] = []
        for index, spec in enumerate(rows, 1):
            mid = f"{role}{index}"
            ids.append(mid)
            models[mid] = _model(spec)
    layer.update(chair=layer["brains"][0], chair_fallback=layer["brains"][1:])
    return layer


def initialize(brains, workers, output: str | None) -> tuple[Path, dict]:
    """默认写入用户目录。任一生效层已有本机配置时，只允许显式另存。"""
    layer = api_config(brains, workers)
    cfg = config._merge_layer(config._load_global(include_local=False), layer)
    if output is None:
        if os.environ.get("GOSANKE_NO_LOCAL_CONFIG"):
            raise ValueError("已隔离本机配置，请取消 GOSANKE_NO_LOCAL_CONFIG 或用 --output 另存示例。")
        paths = config._local_config_paths(config.DEFAULT_CONFIG)
        for path in paths:
            if os.path.lexists(path):
                raise ValueError(f"已有本机配置 {path}。请用 --output 另存到新文件，再按需合并。")
        target = paths[0]
        target.parent.mkdir(parents=True, exist_ok=True)
    else:
        target = Path(output).expanduser().absolute()
    # 排他创建，避免并发运行时覆盖另一份刚写好的配置。
    try:
        with target.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(layer, ensure_ascii=False, indent=2) + "\n")
    except FileExistsError:
        raise ValueError(f"文件已存在，未覆盖：{target}") from None
    return target, cfg


def team_summary(cfg: dict) -> str:
    reg = ModelRegistry.from_config(cfg)
    n = reg.brain_count
    workers = len(reg.workers)
    calls = reg.discussion_calls(cfg.get("critique", True))
    text = f"按本地配置，可用大脑 {n} 位（含主席），力工 {workers} 位。"
    if n < 2:
        return text + "至少两位有额度的大脑才能协商。"
    text += f"一轮协商含收尾预计 {calls} 次调用，修订、重试、求助和执行另计。"
    if calls > int(cfg.get("max_calls", 40)):
        text += "预计调用量超过议题上限，请核对 max_calls。"
    if n > 3 or workers > 3:
        text += "建议先用 2～3 位大脑，力工按需添加。"
    return text
