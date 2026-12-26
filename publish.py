"""抖音视频只通过现有 sau CLI 发布，图集缺少原生声明时交给创作中心。"""

import argparse
import json
import re
import subprocess

from bridge import HOME, digest
from delivery import account_args, sau
from studio import db, record, save


def video_args(data):
    """将确认的抖音视频版本映射为 CLI 参数，限制到专用收件箱。"""
    if data["platform"] != "douyin" or not data["rights"] or data["state"] != "草稿":
        raise ValueError("请选择授权完备的抖音草稿")
    if not re.search("AI|人工智能", data["declaration"], re.I):
        raise ValueError("请核对平台原生 AI 声明选项")
    path = (HOME / "videos" / data["video"]).resolve()
    if path.parent != (HOME / "videos").resolve() or path.suffix.lower() != ".mp4" or not path.is_file():
        raise ValueError("仅支持本机视频收件箱中的 MP4")
    if digest(path) != data["videoHash"]:
        raise ValueError("视频已变更，需重新确认")
    args = account_args(data["platform"], data["account"])
    args.extend(
        [
            "upload-video",
            "--account",
            data["account"],
            "--file",
            str(path),
            "--title",
            data["name"],
            "--desc",
            data["description"],
            "--declaration",
            data["declaration"],
            "--headed",
        ]
    )
    for key in ("tags", "collection", "schedule"):
        if data.get(key):
            args.extend(["--" + key, data[key]])
    return args


def submit(key, rev):
    """要求交互式逐次确认，提交前先落库占用该版本，超时不重发。"""
    with db() as c:
        item = record(c, key, rev)
        if item["kind"] != "release":
            raise ValueError("无效发布记录")
        data = item["data"]
    args = video_args(data)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    phrase = "确认发布 " + data["account"] + " " + key + "@" + str(rev)
    if input("核对账号、视频、原生声明和作品授权后输入 " + phrase + "\n") != phrase:
        raise ValueError("未确认")
    if sau(args[:2] + ["check", "--account", data["account"]]) != 0:
        raise ValueError("请亲自完成登录后重新确认")
    with db() as c:
        data["state"] = "待平台确认"
        save(c, "release", data, key, rev)
    try:
        exit_code = sau(video_args(dict(data, state="草稿")))
    except subprocess.TimeoutExpired:
        raise RuntimeError("投稿回执未知，请先核对平台作品列表，禁止重复发送") from None
    if exit_code:
        raise RuntimeError("发布器未确认成功，请先核对平台记录")
    print("CLI 已提交，请核实平台审核状态和实际链接。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("key")
    parser.add_argument("rev", type=int)
    args = parser.parse_args()
    submit(args.key, args.rev)
