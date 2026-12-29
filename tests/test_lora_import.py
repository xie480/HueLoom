import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import lora_import

class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp")
        self.base = Path(self.temp.name)
        self.root = self.base / "ComfyUI"
        self.target = self.root / "models" / "loras"
        self.target.mkdir(parents=True)
        self.download = self.base / "Downloads"
        self.download.mkdir()
    def tearDown(self):
        self.temp.cleanup()
    def file(self, name="new.safetensors", value=b"synthetic fixture", root=None):
        p = (root or self.download) / name
        p.write_bytes(value)
        return p
    def prepare(self, *files):
        with patch.object(lora_import, "native_pick", return_value=list(map(str, files))):
            return lora_import.prepare(self.root)
    def test_real_multi_move_and_single_use(self):
        a,b = self.file(),self.file("other.sft")
        p=self.prepare(a,b)
        self.assertTrue(a.is_file() and b.is_file())
        result=lora_import.confirm(self.root,p["token"],True)
        self.assertEqual(result,{"moved":[a.name,b.name],"failed":[]})
        self.assertFalse(a.exists() or b.exists())
        self.assertEqual((self.target/a.name).read_bytes(),b"synthetic fixture")
        with self.assertRaises(ValueError):
            lora_import.confirm(self.root,p["token"],True)
    def test_cancel_does_not_move(self):
        a=self.file(); p=self.prepare(a)
        self.assertEqual(lora_import.confirm(self.root,p["token"],False),{"cancelled":True})
        self.assertTrue(a.exists())
        self.assertFalse((self.target/a.name).exists())
    def test_collision_after_selection(self):
        a=self.file(); p=self.prepare(a)
        dest=self.file(a.name,b"existing",self.target)
        with self.assertRaises(ValueError):
            lora_import.confirm(self.root,p["token"],True)
        self.assertEqual(dest.read_bytes(),b"existing")
        self.assertTrue(a.exists())
    def test_modified_source(self):
        a=self.file(); p=self.prepare(a); a.write_bytes(b"new data")
        with self.assertRaises(ValueError):
            lora_import.confirm(self.root,p["token"],True)
        self.assertTrue(a.exists())
        self.assertFalse((self.target/a.name).exists())
    def test_invalid_type_existing_library_and_token(self):
        a=self.file("bad.exe")
        with self.assertRaises(ValueError): self.prepare(a)
        a=self.file(root=self.target)
        with self.assertRaises(ValueError): self.prepare(a)
        a=self.file("valid.safetensors"); p=self.prepare(a)
        with self.assertRaises(ValueError): lora_import.confirm(self.root,"fake",True)
        self.assertTrue(a.exists())
        lora_import.confirm(self.root,p["token"],False)
    def test_duplicate_name(self):
        a=self.file(); other=self.base/"other";other.mkdir()
        b=self.file(root=other)
        with self.assertRaises(ValueError):self.prepare(a,b)
        self.assertTrue(a.exists() and b.exists())
    def test_picker_cancel(self):
        self.assertEqual(self.prepare(),{"cancelled":True})

if __name__ == "__main__":
    unittest.main()
