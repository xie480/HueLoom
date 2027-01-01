import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import delivery,server,studio


class FolderFocusTest(unittest.TestCase):
    def test_folder_action_only_managed_directory(self):
        with tempfile.TemporaryDirectory(dir=os.environ["HUE_TEST_ROOT"]) as tmp:
            root=Path(tmp);works=root/"works";works.mkdir()
            path=works/"sample.png";path.write_bytes(b"synthetic")
            with patch.multiple(studio,HOME=root,DATABASE=root/"db",WORKS=works), patch.object(delivery,"WORKS",works), patch.object(server.folder_focus,"open_folder",return_value=1) as focus:
                studio.init(False)
                with studio.db() as c:
                    c.execute("insert into art values(?,?,?,?,?,?,?,?)",("sample","job",str(path),"保留",path.stat().st_size,"{}",studio.digest(path),studio.now()))
                    c.execute("insert into art values(?,?,?,?,?,?,?,?)",("escape","job",str(root/"escape.png"),"保留",0,"{}","",studio.now()))
                client=TestClient(server.app,base_url="http://"+server.HOST)
                headers={"X-HueLoom":"local"}
                response=client.post("/api/folder",json={"id":"sample"},headers=headers)
                self.assertEqual(response.status_code,200,response.text)
                focus.assert_called_once_with(works.resolve())
                response=client.post("/api/folder",json={"id":"escape"},headers=headers)
                self.assertEqual(response.status_code,400)
                self.assertEqual(focus.call_count,1)
                focus.side_effect=OSError("foreground denied")
                response=client.post("/api/folder",json={"id":"sample"},headers=headers)
                self.assertEqual(response.status_code,400)
                self.assertIn("foreground denied",response.json()["error"])
