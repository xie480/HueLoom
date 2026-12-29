"""Source-of-truth LoRA list regressions for saved and generated records."""
import unittest
from unittest.mock import patch
import server


class LoraDisplayTests(unittest.TestCase):
    def test_frozen_loras_exclude_unused_and_resolve_old_node(self):
        plan={"config":{"name":"Anima","values":{
            "a/enabled":True,"a/lora_name":"old.safetensors","a/strength":0.5,
            "b/enabled":False,"b/lora_name":"unused.safetensors","b/strength":0.8}},
            "summary":{"loras":[{"file":"old.safetensors","strength":0.5}]}}
        self.assertEqual(server.frozen_preview_loras(plan),[{"id":"a","file":"old.safetensors","strength":0.5}])
        self.assertEqual(plan["summary"]["loras"],[{"file":"old.safetensors","strength":0.5}])
        plan["config"]["values"].update({"c/enabled":True,"c/lora_name":"old.safetensors","c/strength":0.5})
        self.assertIsNone(server.frozen_preview_loras(plan)[0]["id"])
        plan["summary"]["loras"][0]["id"]="c"
        self.assertEqual(server.frozen_preview_loras(plan)[0]["id"],"c")
        self.assertIsNone(server.frozen_preview_loras({"summary":{}}))
        self.assertEqual(server.frozen_preview_loras({"summary":{"loras":[]}}),[])

    def test_legacy_combo_uses_only_unambiguous_source_card(self):
        data={"cards":[{"file":"a.safetensors"},{"file":"b.safetensors"},{"id":"saved-13","file":"changed.safetensors"}]}
        spec={"cards":[{"id":"1"},{"id":"2"},{"id":"3"}],"values":{
            "1/lora_name":"a.safetensors","2/lora_name":"b.safetensors","3/lora_name":"b.safetensors"}}
        cache={}
        with patch.object(server,"catalog",return_value=spec) as catalog:
            output=server.combo_preview_members(data,cache)
            self.assertEqual([m["id"] for m in output],["1",None,"saved-13"])
            self.assertEqual(server.combo_preview_members(data,cache),output)
            catalog.assert_called_once_with("Anima")
        self.assertNotIn("id",data["cards"][0])


if __name__=="__main__":unittest.main()
