"""Actual Chrome connections, isolated HueLoom and synthetic Comfy stop boundary."""
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright
import uvicorn
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
import studio


def wait_for(predicate, timeout=10):
    until = time.monotonic()+timeout
    while time.monotonic()<until:
        if predicate():
            return
        time.sleep(.05)
    assert predicate(), "timed out"


def test():
    base=Path(os.environ["HUE_TEST_ROOT"])
    base.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as folder, socket.socket() as sock:
        root=Path(folder)
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        stop=Mock(return_value=False)
        life=server.browser_lifecycle
        with (patch.object(studio,"HOME",root), patch.object(studio,"DATABASE",root/"test.sqlite"),
              patch.object(studio,"WORKS",root/"works"), patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","version":"","can_restart":True}),
              patch.object(server,"catalog",side_effect=ValueError("isolated")),
              patch.object(life,"stop_comfy",stop),patch.object(life,"grace",1.0),patch.object(life,"interval",.1)):
            studio.init(import_combos=False)
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error"))
            life.server=service
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                wait_for(lambda: service.started)
                # No browser connection: don't shut down an API-only service.
                time.sleep(1.3)
                assert not service.should_exit
                with sync_playwright() as p:
                    browser=p.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    context=browser.new_context()
                    a=context.new_page()
                    a.goto(f"http://127.0.0.1:{port}/")
                    wait_for(lambda: life.tabs==1)
                    b=context.new_page()
                    b.goto(f"http://127.0.0.1:{port}/comic.html")
                    wait_for(lambda: life.tabs==2)
                    a.reload()
                    wait_for(lambda: life.tabs==2)
                    time.sleep(1.3)
                    assert not service.should_exit
                    a.close()
                    wait_for(lambda: life.tabs==1)
                    time.sleep(1.3)
                    stop.assert_not_called()
                    # A real local job row blocks even after the last tab closes.
                    with studio.db() as c:
                        c.execute("insert into jobs values(?,?,?,?,?,?,?)",
                                  ("synthetic","排队",'{}',"yes",None,"","test"))
                    b.close()
                    wait_for(lambda: life.tabs==0)
                    time.sleep(1.5)
                    stop.assert_not_called()
                    with studio.db() as c:
                        c.execute("update jobs set state='完成' where id='synthetic'")
                    wait_for(lambda: stop.called)
                    assert not service.should_exit # synthetic remote queue still busy
                    # Reopen while pending, including the grace period.
                    cpage=context.new_page()
                    cpage.goto(f"http://127.0.0.1:{port}/")
                    wait_for(lambda: life.tabs==1)
                    stop.return_value=True
                    time.sleep(1.3)
                    assert not service.should_exit
                    cpage.close()
                    wait_for(lambda: service.should_exit)
                    browser.close()
                thread.join(10)
                assert not thread.is_alive()
                print("actual Chrome: multi-tab, comic tab, reload, local/remote busy, reopen and final HueLoom shutdown passed")
            finally:
                service.should_exit=True
                thread.join(10)
                life.server=None


if __name__=="__main__":
    test()
