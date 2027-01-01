import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import anima_picker

class NativePickerTests(unittest.TestCase):
    def request(self, headers=None, query=""):
        return SimpleNamespace(headers=headers or {}, url=SimpleNamespace(query=query))

    def test_modules_restricted_and_missing(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(anima_picker,"ROOT",Path(folder)):
            self.assertEqual(anima_picker.module("data.js").status_code,404)
            self.assertEqual(anima_picker.module("../nodes.py").status_code,404)
            self.assertEqual(anima_picker.module("i18n.js").status_code,404)
            base=Path(folder)/"custom_nodes"/"Comfyui-Anima-Tools"/"js"
            base.mkdir(parents=True)
            (base/"i18n.js").write_text("export const a=1",encoding="utf8")
            self.assertEqual(anima_picker.module("i18n.js").status_code,200)

    def test_reject_unknown_and_cross_site_before_any_request(self):
        with patch.object(anima_picker.requests,"Session") as session:
            self.assertEqual(anima_picker.local_library(self.request(),"my-tags").status_code,403)
            headers={"sec-fetch-site":"same-origin","x-hueloom-selector":"read"}
            for name in ("character/official","character/preview","my-tags/cover/../secret","favorites/other"):
                self.assertEqual(anima_picker.local_library(self.request(headers),name).status_code,404)
            self.assertEqual(anima_picker.local_library(self.request(headers,"name=test"),"my-tags").status_code,400)
            session.assert_not_called()

    def test_proxy_is_bounded_get_no_redirects_filters_private_fields(self):
        headers={"sec-fetch-site":"same-origin","x-hueloom-selector":"read"}
        with patch.object(anima_picker.requests,"Session") as factory:
            session=factory.return_value.__enter__.return_value
            upstream=session.get.return_value.__enter__.return_value
            upstream.status_code=200
            upstream.headers={"Content-Type":"application/json"}
            upstream.iter_content.return_value=[b'{"path":"private","categories":[],"items":[]}']
            response=anima_picker.local_library(self.request(headers),"my-tags")
            self.assertEqual(response.status_code,200)
            self.assertNotIn(b'private',response.body)
            self.assertFalse(session.trust_env)
            session.get.assert_called_once_with(anima_picker.URL+"/anima-tools/my-tags",timeout=(2,5),stream=True,allow_redirects=False)
            session.get.reset_mock()
            upstream.iter_content.return_value=[b'{"artist":{},"lora":{},"pose":{"items":[]}}']
            response=anima_picker.local_library(self.request(headers),"favorites")
            self.assertNotIn(b'"artist"',response.body)
            self.assertNotIn(b'"lora"',response.body)
            self.assertIn(b'"pose"',response.body)
            upstream.status_code=302
            self.assertEqual(anima_picker.local_library(self.request(headers),"favorites").status_code,503)

if __name__=="__main__":
    unittest.main()
