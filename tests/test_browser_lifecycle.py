import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from browser_lifecycle import BrowserLifecycle
import comfy_connection as comfy


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_last_closed_tab_arms_shutdown(self):
        local, stop = Mock(return_value=True), Mock(return_value=True)
        life = BrowserLifecycle(local, stop, grace=0)
        life.server = SimpleNamespace(should_exit=False)
        await life.check()
        stop.assert_not_called()
        life.opened()
        life.opened()
        life.closed()
        await life.check()
        stop.assert_not_called()
        life.closed()
        life.opened()  # reload or new tab
        await life.check()
        stop.assert_not_called()
        life.closed()
        life.http_active = 1
        await life.check()
        stop.assert_not_called()
        life.http_active = 0
        await life.check()
        stop.assert_called_once()
        self.assertTrue(life.server.should_exit)
        self.assertFalse(life.opened())

    async def test_wait_for_both_queues_and_recover_from_failed_probe(self):
        local, stop = Mock(return_value=False), Mock(return_value=False)
        life = BrowserLifecycle(local, stop, grace=0)
        life.server = SimpleNamespace(should_exit=False)
        life.opened()
        life.closed()
        await life.check()
        stop.assert_not_called()
        local.return_value = True
        await life.check()
        self.assertFalse(life.stopping)
        self.assertFalse(life.server.should_exit)
        stop.side_effect = OSError("probe failed")
        with self.assertLogs("uvicorn.error", level="ERROR"):
            await life.check()
        self.assertFalse(life.stopping)
        stop.side_effect = None
        stop.return_value = True
        await life.check()
        self.assertTrue(life.server.should_exit)


class ComfyStopTests(unittest.TestCase):
    def test_queue_requires_both_empty_arrays(self):
        with patch.object(comfy.requests, "get") as get:
            reply = get.return_value
            for data, expected in [
                ({"queue_running": [], "queue_pending": []}, True),
                ({"queue_running": [1], "queue_pending": []}, False),
                ({"queue_running": [], "queue_pending": [1]}, False),
                ({}, False), (None, False),
            ]:
                reply.json.return_value = data
                self.assertEqual(comfy.queue_idle(), expected)
            reply.json.side_effect = ValueError()
            self.assertFalse(comfy.queue_idle())

    def test_refuses_busy_or_unrelated_or_changed_process(self):
        with (patch.object(comfy, "processes", return_value=[(42, "start")]) as proc,
              patch.object(comfy, "port_owners", return_value={42}) as owners,
              patch.object(comfy, "queue_idle", return_value=False) as queue,
              patch.object(comfy.os, "kill") as kill):
            self.assertFalse(comfy.stop_when_idle())
            queue.return_value = True
            owners.return_value = {99}
            self.assertFalse(comfy.stop_when_idle())
            owners.return_value = {42}
            proc.side_effect = [[(42, "start")], [(42, "different start")]]
            self.assertFalse(comfy.stop_when_idle())
            kill.assert_not_called()

    def test_stops_only_verified_idle_process(self):
        with (patch.object(comfy, "processes", side_effect=[[(42,"start")],[(42,"start")],[]]),
              patch.object(comfy, "port_owners", return_value={42}),
              patch.object(comfy, "queue_idle", return_value=True) as queue,
              patch.object(comfy, "port_open", return_value=False),
              patch.object(comfy.os, "kill") as kill):
            self.assertTrue(comfy.stop_when_idle())
            kill.assert_called_once_with(42, comfy.signal.SIGTERM)
            self.assertEqual(queue.call_count, 2)
