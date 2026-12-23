import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from caveflow.ingest import ingest
from caveflow.bag_index import inspect


def block(data):
    return struct.pack("<I",len(data))+data


def fields(**kwargs):
    return block(b"".join(block(k.encode()+b"="+v) for k,v in kwargs.items()))


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src, self.dest, self.log = [self.root/n for n in ["card", "archive", "receipt.json"]]
        (self.src/"empty").mkdir(parents=True)
        (self.src/"sample").write_bytes(b"original")

    def test_plan_and_verify(self):
        ingest(self.src,self.dest,self.log,0)
        self.assertFalse(self.dest.exists())
        ingest(self.src,self.dest,self.log,0,True)
        self.assertTrue((self.dest/"empty").is_dir())
        self.assertEqual((self.dest/"sample").read_bytes(), b"original")
        self.assertEqual(json.loads(self.log.read_bytes())["sha256"]["sample"], hashlib.sha256(b"original").hexdigest())
        with self.assertRaises(ValueError):
            ingest(self.src,self.dest,self.root/"other",0,True)

    def test_refuse_unsafe_paths_and_space(self):
        for dest, log in [(self.src/"copy",self.log),(self.dest,self.src/"log"),(self.dest,self.dest/"log")]:
            with self.assertRaises(ValueError):
                ingest(self.src,dest,log,0,True)
        with patch("caveflow.ingest.shutil.disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaises(ValueError):
                ingest(self.src,self.dest,self.log,0,True)
        self.assertFalse(self.dest.exists())

    def test_bad_readback(self):
        with patch("caveflow.ingest.sha", return_value="wrong"):
            with self.assertRaises(ValueError):
                ingest(self.src,self.dest,self.log,0,True)
        self.assertFalse(self.log.exists())
        self.assertEqual((self.src/"sample").read_bytes(), b"original")

    def test_recording_index(self):
        u = lambda n: struct.pack("<I",n)
        q = lambda n: struct.pack("<Q",n)
        ts = lambda n: struct.pack("<II",n,0)
        header = b"#ROSBAG V2.0\n"+fields(op=b"\x03",index_pos=q(300),conn_count=u(1),chunk_count=u(2))
        data = header.ljust(300,b"\x00")+fields(op=b"\x07",conn=u(0),topic=b"/sensor")+fields(type=b"example")
        for offset,t in [(120,30),(180,34)]:
            data += fields(op=b"\x06",chunk_pos=q(offset),start_time=ts(t),end_time=ts(t+1),count=u(1))
            data += block(u(0)+u(25))
        file = self.root/"sample.bag"
        file.write_bytes(data)
        result=inspect(file)
        self.assertEqual(result["connections"][0]["messages"],50)
        self.assertEqual(result["gaps_over_1s"],[dict(at_s=1.,duration_s=3.)])
        file.write_bytes(data[:-1])
        with self.assertRaises(ValueError):
            inspect(file)
