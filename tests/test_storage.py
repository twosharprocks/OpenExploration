"""Storage profile tests using only synthetic, temporary directories."""
import argparse
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

from caveflow import __main__ as cli
from caveflow.storage import Storage, parse_paths


class ProfileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.config = self.home / "test profile.toml"
        self.config.write_text("""[storage]
source = 'raw data'
working = 'workspace'
cache = 'cache'
output = 'exports'
""", encoding="utf8")
        self.layout = Storage.load(self.config)
        self.layout.source.mkdir()
        self.flag = ["--config", str(self.config)]

    def call(self, *args):
        output = io.StringIO()
        with patch.object(sys, "argv", ["caveflow", *args]), contextlib.redirect_stdout(output):
            result = cli.main()
        self.assertEqual(result, 0)
        return output.getvalue()

    def test_preview_and_check_are_read_only(self):
        paths = self.layout
        with patch.dict(os.environ, CAVEFLOW_CONFIG=str(self.config)):
            report = json.loads(self.call("paths", "--check"))
        self.assertTrue(report["source"]["exists"])
        for role in ("working", "cache", "output"):
            self.assertFalse(report[role]["exists"])
            self.assertGreaterEqual(report[role]["free_gib"], 0)
            self.assertFalse(getattr(paths, role).exists())
        with patch.dict(os.environ, CAVEFLOW_CONFIG="missing.toml"):
            self.assertEqual(json.loads(self.call(*self.flag, "paths")), paths.describe())

    def test_offline(self):
        self.config.write_text(self.config.read_text().replace("raw data", "missing"))
        self.assertIn("missing", self.call(*self.flag, "paths"))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.call(*self.flag, "inventory", ".", "new.json")
        self.assertFalse(self.layout.output.exists())

    def test_no_profile(self):
        with patch.dict(os.environ):
            os.environ.pop("CAVEFLOW_CONFIG", None)
            p = argparse.ArgumentParser()
            p.add_argument("out", type=Path)
            with patch.object(sys, "argv", ["trial", "subdir"]):
                self.assertEqual(vars(parse_paths(p)), {"out": Path("subdir")})

    def test_demo_uses_output_and_leaves_inputs_unchanged(self):
        s = self.layout
        folder = s.output/"trial with spaces"
        with patch.dict(os.environ, CAVEFLOW_CONFIG="missing.toml"):
            message = self.call(*self.flag, "demo", folder.name)
        self.assertIn("3.27 cm", message)
        for sample in ("loop", "relief"):
            receipt = json.loads((folder/sample/"run.json").read_bytes())
            self.assertEqual(receipt["storage"], s.describe())
            for name in ("map.pdf", "model.glb"):
                self.assertEqual(cli.sha(folder/sample/name), receipt["outputs"][name])
        self.assertEqual(list(s.source.iterdir()), [])
        self.assertFalse(s.working.exists() or s.cache.exists())
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.call(*self.flag, "demo", folder.name)

    def test_demo_cannot_write_to_archive(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.call(*self.flag, "demo", "@source/new")
        self.assertEqual(list(self.layout.source.iterdir()), [])

    def test_resolved_escape_without_os_link_permission(self):
        s = self.layout.checked()
        resolve = Path.resolve
        def alias(p, *args, **kwargs):
            if p == s.output/"alias"/"data":
                return s.source/"data"
            return resolve(p, *args, **kwargs)
        with patch.object(Path, "resolve", alias), self.assertRaises(ValueError):
            s.write("alias/data")

    @unittest.skipUnless(os.name == "nt", "UNC shares on Windows")
    def test_no_network_destination(self):
        from caveflow.storage import _local
        with self.assertRaises(ValueError):
            _local(Path("//server/share/output"))

    @unittest.skipUnless(importlib.util.find_spec("scipy"), "Needs surfaces dependencies")
    def test_nested_dry_run(self):
        from caveflow import reconstruct
        s = self.layout
        (s.source/"transform.json").write_text('{"scale":1,"offset":[0,0,0],"rotation":[]}')
        argv = ["reconstruct", *self.flag, "run", "transform.json", "--prepare", "model", "images",
                "--reserve-gib", "50"]
        with patch.object(sys, "argv", argv), patch.object(reconstruct.shutil, "which", return_value="colmap"), \
             patch.dict(os.environ, CAVEFLOW_CONFIG="unavailable.toml"), contextlib.redirect_stdout(io.StringIO()), \
             patch.object(reconstruct.subprocess, "run") as child:
            reconstruct.main()
        command = child.call_args.args[0]
        self.assertEqual(command[4:7], [str(s.working/"model"), str(s.source/"images"),
                                        str(s.working/"run"/"bank")])
        self.assertEqual(command[command.index("--config")+1], str(self.config))
        self.assertNotIn("--run", command)
        self.assertFalse(s.working.exists() or s.cache.exists() or s.output.exists())

    def test_invalid_profile(self):
        text = self.config.read_text()
        for invalid in (text.replace("workspace", "raw data/work"),
                        text.replace("exports", "cache"), text.replace("cache =", "other ="),
                        text.replace("exports", " ")):
            self.config.write_text(invalid)
            with self.assertRaises(ValueError):
                Storage.load(self.config)

    def test_output_confinement(self):
        s = self.layout.checked()
        self.assertEqual(s.read("@cache/x"), s.cache/"x")
        self.assertEqual(s.read("@output/x"), s.output/"x")
        self.assertEqual(s.read("@working/x"), s.working/"x")
        self.assertEqual(s.read("@source/x", "working"), s.source/"x")
        self.assertEqual(s.write("x", "working"), s.working/"x")
        self.assertEqual(s.write(s.output/"run"), s.output/"run")
        for bad in ("../escape", "@bogus/x", "@source/data", s.source/"x", ".", "@working/a"):
            with self.assertRaises(ValueError):
                s.write(bad)
        with self.assertRaises(ValueError):
            s.write("x", "source")

    def test_link_escape(self):
        s = self.layout.checked()
        s.output.mkdir()
        try:
            (s.output/"link").symlink_to(s.source, target_is_directory=True)
        except OSError:
            self.skipTest("No symlink permission")
        with self.assertRaises(ValueError):
            s.write("link/oops")
        s.working.symlink_to(s.source, target_is_directory=True)
        with self.assertRaises(ValueError):
            s.checked()

    def test_unavailable_work_volume(self):
        s = self.layout
        real = Path.is_dir
        with patch.object(Path, "is_dir", autospec=True, side_effect=[True,True,False]):
            with self.assertRaisesRegex(ValueError, "volume is unavailable"):
                s.checked()
        self.assertFalse(real(s.working))

    def test_archive_inventory_and_survey(self):
        s = self.layout
        data = (Path(__file__).resolve().parents[1]/"examples"/"shots.csv").read_bytes()
        (s.source/"loop.csv").write_bytes(data)
        self.call(*self.flag, "inventory", ".", "reports/files.json")
        self.call(*self.flag, "survey", "loop.csv", "review", "--limit", "0.10")
        self.call(*self.flag, "verify", ".", "reports/files.json")
        record = json.loads((s.output/"review"/"run.json").read_bytes())
        self.assertEqual(record["storage"], s.describe())
        self.assertTrue((s.output/"review"/"map.pdf").is_file())
        self.assertTrue((s.output/"review"/"model.glb").is_file())
        self.assertFalse(s.cache.exists() or s.working.exists())
        self.assertEqual(list(s.source.iterdir()), [s.source/"loop.csv"])
        self.assertEqual((s.source/"loop.csv").read_bytes(), data)

    def test_sparse_uses_all_four_roots(self):
        s = self.layout
        for i in range(5):
            Image.new("RGB", (12, 12), (0, i, 2)).save(s.source/f"{i}.png")
        def fake(cmd, **kwargs):
            self.assertEqual(Path(kwargs["env"]["TMPDIR"]), s.cache/"colmap"/"pass")
            if "--database_path" in cmd:
                self.assertEqual(Path(cmd[cmd.index("--database_path")+1]), s.working/"pass"/"features.db")
            if cmd[1] == "mapper":
                (Path(cmd[cmd.index("--output_path")+1])/"0").mkdir()
            if cmd[1] == "model_converter":
                Path(cmd[cmd.index("--output_path")+1]).write_bytes(b"dummy")
            return cli.subprocess.CompletedProcess(cmd, 0, stdout="")
        with patch.object(cli.shutil, "which", return_value="colmap"), \
             patch.object(cli.subprocess, "run", side_effect=fake):
            self.call(*self.flag, "sparse", ".", "pass")
        self.assertTrue((s.cache/"colmap"/"pass").is_dir())
        self.assertTrue((s.working/"pass"/"colmap.log").exists())
        self.assertEqual((s.output/"pass"/"0.ply").read_bytes(), b"dummy")
        self.assertEqual(len(list(s.source.iterdir())), 5)

    def test_nested_paths(self):
        p = argparse.ArgumentParser()
        p.add_argument("work", type=Path)
        p.add_argument("--prepare", nargs=2)
        p.add_argument("--assess", nargs=2, type=Path)
        p.add_argument("--exclude", type=Path, action="append")
        argv = ["trial", *self.flag, "step", "--prepare", "model", "images",
                "--assess", "checks", "result", "--exclude", "@cache/skip"]
        with patch.object(sys, "argv", argv):
            args = parse_paths(p, writes="work")
        s = self.layout
        self.assertEqual(args.work, s.working/"step")
        self.assertEqual(args.prepare, [str(s.working/"model"), str(s.source/"images")])
        self.assertEqual(args.assess, [s.working/"checks", s.working/"result"])
        self.assertEqual(args.exclude, [s.cache/"skip"])
        self.assertFalse(s.working.exists())

    @unittest.skipUnless(importlib.util.find_spec("scipy") and importlib.util.find_spec("lz4"),
                         "Needs Raven dependencies")
    def test_review(self):
        import numpy as np
        from caveflow import raven_review as review
        s = self.layout.checked()
        bag = s.source/"one.bag"
        bag.write_bytes(b"test")
        with patch.object(review, "decode", return_value={"sha256":"test"}) as dec, \
             patch.object(review, "track") as track, patch.object(review, "audit", return_value={"source":"test"}), \
             patch.object(review, "local_cloud", return_value=np.zeros((50, 3))):
            review.review(bag, s.output/"one", storage=s)
        dec.assert_called_once_with(bag, s.cache/"one"/"decoded", None)
        self.assertEqual(track.call_args_list[0].args[1], s.working/"one"/"forward")
        self.assertTrue((s.output/"one"/"local.ply").exists())
        self.assertTrue((s.output/"one"/"review.json").exists())
