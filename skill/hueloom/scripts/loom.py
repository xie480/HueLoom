"""绘序命令行入口，只调用本机服务，不建立平行数据源。"""

import argparse
import json
import sys
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

BASE = "http://127.0.0.1:8177"


def call(op, data):
    """向固定回环地址发送 JSON，保留服务端错误。"""
    req = urllib.request.Request(
        BASE + "/api/" + op,
        json.dumps(data).encode(),
        {"Content-Type": "application/json", "X-HueLoom": "local"},
    )
    with urllib.request.urlopen(req, timeout=180) as response:
        return json.load(response)


def main():
    """从文件或命令行取得参数，输出 UTF-8 JSON 或打开工作台。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "op",
        choices="open sync candidate-import candidate-list candidate-action state progress assets catalog scan record save plan task job upscale decide folder backup edited handoff check".split(),
    )
    parser.add_argument("data", nargs="?", default="{}")
    parser.add_argument("--file", type=Path)
    args = parser.parse_args()
    if args.op == "open":
        webbrowser.open(BASE)
        return
    payload = json.loads(args.file.read_text(encoding="utf-8-sig") if args.file else args.data)
    try:
        result = call(args.op, payload)
    except urllib.error.HTTPError as exc:
        sys.exit(exc.read().decode())
    except urllib.error.URLError as exc:
        sys.exit(f"本机服务不可达，保留原计划并检查启动状态：{exc.reason}")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
