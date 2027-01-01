"""Test a private preview profile without touching posting drafts or the live home."""
import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image, PngImagePlugin
import douyin_profile as profile
import studio


class PreviewProfileTests(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(studio,HOME=root,DATABASE=root/"studio.sqlite"))
        studio.init(False)

    def image(self, fmt="PNG", size=(300,180)):
        stream=io.BytesIO()
        args={}
        if fmt=="PNG":
            meta=PngImagePlugin.PngInfo()
            meta.add_text("private","not exported")
            args["pnginfo"]=meta
        Image.new("RGB",size,"red").save(stream,fmt,**args)
        return base64.b64encode(stream.getvalue()).decode()

    def test_identity_and_avatar_preserve_reset(self):
        self.assertEqual(profile.public(),{"nickname":"","avatar":""})
        self.assertIsNone(profile.avatar())
        first=profile.save(dict(nickname=" @Demo ",avatar_action="replace",avatar=self.image()))
        self.assertEqual(first["nickname"],"Demo")
        self.assertTrue(first["avatar"])
        with Image.open(io.BytesIO(profile.avatar())) as image:
            self.assertEqual(image.size,(256,256))
            self.assertEqual(image.format,"PNG")
            self.assertNotIn("private",image.info)
        self.assertEqual(profile.save(dict(nickname="new"))["avatar"],first["avatar"])
        self.assertEqual(profile.public()["nickname"],"new")
        self.assertEqual(profile.save(dict(nickname="",avatar_action="clear")),{"nickname":"","avatar":""})
        self.assertIsNone(profile.avatar())
        with studio.db() as c:
            self.assertEqual(c.execute("select count(*) from records").fetchone()[0],0)

    def test_invalid_changes_leave_saved_profile_intact(self):
        first=profile.save(dict(nickname="demo",avatar_action="replace",avatar=self.image("JPEG")))
        original=profile.path().read_bytes()
        for change in (dict(nickname=3),dict(nickname="x"*65),dict(nickname="x\ny"),
                       dict(nickname="x",avatar_action="bad"),
                       dict(nickname="x",avatar_action="replace",avatar="!!!"),
                       dict(nickname="x",avatar_action="replace",avatar=self.image("GIF")),
                       dict(nickname="x",avatar_action="replace",avatar=self.image(size=(4097,1)))):
            with self.subTest(change=list(change)),self.assertRaises(ValueError):
                profile.save(change)
            self.assertEqual(profile.path().read_bytes(),original)
        with patch.object(profile,"MAX_BYTES",2),self.assertRaises(ValueError):
            profile.save(dict(nickname="x",avatar_action="replace",avatar=self.image()))
        with patch.object(profile.os,"replace",side_effect=OSError("disk")),self.assertRaises(OSError):
            profile.save(dict(nickname="changed"))
        self.assertEqual(profile.public(),first)
        self.assertEqual(profile.path().read_bytes(),original)
        self.assertEqual(list(studio.HOME.glob(".douyin-profile-*")),[])
