"""读取 ComfyUI WebSocket 事件，按远端任务编号分离本机执行进度。"""

import json
import threading
import uuid
from contextlib import closing

import websocket

from bridge import URL

CLIENT = uuid.uuid4().hex
STEPS = {}


def listen():
    """订阅广播文本，不保存预览帧；网络断开时等待下一次连接。"""
    while True:
        try:
            with closing(
                websocket.create_connection(
                    URL.replace("http:", "ws:") + "/ws?clientId=" + CLIENT, timeout=90
                )
            ) as sock:
                while True:
                    raw = sock.recv()
                    if not raw:
                        break
                    if not isinstance(raw, str):
                        continue
                    event = json.loads(raw)
                    data = event.get("data", {})
                    if not isinstance(data, dict):
                        continue
                    remote = data.get("prompt_id")
                    if remote and event["type"] in ("executing", "progress"):
                        STEPS[remote] = {k: data.get(k) for k in ("node", "value", "max")}
                    if remote and event["type"] in (
                        "execution_success",
                        "execution_error",
                        "execution_interrupted",
                    ):
                        STEPS.pop(remote, None)
        except (OSError, websocket.WebSocketException):
            threading.Event().wait(5)
