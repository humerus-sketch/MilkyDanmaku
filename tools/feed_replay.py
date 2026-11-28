"""拿留档的原始帧离线复跑字段映射。

对端给了字段对照表之后，先别急着开直播：用这个工具把真实帧过一遍，
看有多少帧能映射出消息、多少帧对不上，对不上的帧会连原文一起打出来。

    python tools/feed_replay.py                       # 用默认留档 + userdata/feed_schema.json
    python tools/feed_replay.py --raw path.jsonl --schema path.json --limit 50
    python tools/feed_replay.py --no-schema           # 只看宽容解析的效果

默认留档位置：<程序目录>/userdata/logs/feed_raw.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import user_data_dir  # noqa: E402
from app.feeds.external_feed import parse_event  # noqa: E402
from app.feeds.schema import SchemaError, load_schema  # noqa: E402


def iter_frames(path: Path, direction: str):
    with path.open(encoding="utf-8") as fh:
        for index, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("dir") != direction:
                continue
            yield index, str(record.get("raw") or "")


def main() -> int:
    parser = argparse.ArgumentParser(description="离线复跑外部事件流的字段映射")
    parser.add_argument("--raw", default="", help="原始帧 JSONL 路径")
    parser.add_argument("--schema", default="", help="字段对照表 JSON 路径")
    parser.add_argument("--direction", default="in", choices=("in", "out"))
    parser.add_argument("--limit", type=int, default=20, help="最多打印多少个失败样本")
    parser.add_argument("--no-schema", action="store_true", help="忽略对照表，只用宽容解析")
    args = parser.parse_args()

    raw_path = Path(args.raw) if args.raw else user_data_dir() / "logs" / "feed_raw.jsonl"
    if not raw_path.is_file():
        print(f"找不到留档：{raw_path}")
        print("先让程序连上外部流跑一会儿，帧会自动记在这里。")
        return 2

    schema = None
    if not args.no_schema:
        schema_path = Path(args.schema) if args.schema else user_data_dir() / "feed_schema.json"
        try:
            schema = load_schema(schema_path)
        except SchemaError as exc:
            print(f"对照表有问题：{exc}")
            return 2
        if schema is None:
            print(f"没有对照表（{schema_path}），按宽容解析跑")
        else:
            print(f"对照表：{schema.name or schema_path.name}（{schema_path}）")

    total = ok = miss = 0
    kinds: Counter[str] = Counter()
    samples: list[tuple[int, str]] = []

    for index, text in iter_frames(raw_path, args.direction):
        total += 1
        payload = text
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            pass  # 纯文本帧
        messages = parse_event(payload, schema)
        if messages:
            ok += 1
            kinds.update(msg.kind for msg in messages)
        else:
            miss += 1
            if len(samples) < args.limit:
                samples.append((index, text[:400]))

    print(f"\n共 {total} 帧：映射成功 {ok}，没出消息 {miss}")
    if kinds:
        print("消息种类：" + "，".join(f"{k} {v}" for k, v in kinds.most_common()))
    if samples:
        print(f"\n没出消息的帧（前 {len(samples)} 个）：")
        for index, text in samples:
            print(f"  [{index}] {text}")
        if schema is None:
            print("\n如果没有对照表，这些帧可能是心跳，也可能是字段名确实不认识。")
        else:
            print("\n对照表模式下，这些帧说明字段路径或 kind_map 还需要对一遍。")
    return 0 if total else 1


if __name__ == "__main__":
    raise SystemExit(main())
