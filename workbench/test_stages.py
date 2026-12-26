"""Local HTTP fixture only. Run with the workbench interpreter from repo root."""
from importlib.metadata import version
import os
from threading import Thread
from http.server import ThreadingHTTPServer
import unittest
from unittest.mock import patch
from uuid import uuid4

from simulation.test_online import Handler
from . import stages as w


class StagesTest(unittest.TestCase):
    def test_stops(self):
        with ThreadingHTTPServer(("127.0.0.1",0), Handler) as server:
            server.calls=0
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                with patch.dict(os.environ,WORKBENCH_TEST_ENDPOINT=f"http://127.0.0.1:{server.server_port}",
                                TYPST_VERSION=version("typst"),TYPST_BIN="python:typst",
                                MPLCONFIGDIR=str(w.HOME/"mpl")):
                    self.exercise(server)
            finally:
                server.shutdown()

    def exercise(self,server):
        w.setup()
        t=dict(id="test-"+uuid4().hex, settings=dict(coverage=1,objective="compare",
            premium=350000,liquidity=850000,short_options=True,path_options=True,garch=False),
            online=True, model="local-fixture", test=True, actor="本机复核员", feedback="")
        def step(op):
            t.update(op=op,job=uuid4().hex)
            t.update(w.execute(t))
            print(op,t["phase"],server.calls,flush=True)
            w.save(w.STORE/t["id"]/"test.json",t)
        step("risk")
        self.assertEqual(server.calls,2)
        step("plan")
        self.assertEqual(server.calls,5)
        from derivative.frontend.serve import load_result
        result=load_result(w.RUNS/t["run"])
        t["selected"]=result["advice"]["candidate"]
        step("draft")
        self.assertEqual(server.calls,26)
        folder=w.validate_draft(t)
        self.assertFalse((folder/"summary.json").exists())
        # Revisions re-use unrelated research paragraphs and keep the old preview.
        old = w.read(folder/"derivative-v3.json")["model_runs"][0]["parameters"]["online_research"]
        t["revise"]=dict(targets=["S06"],edits={},note="核实假设")
        step("draft")
        self.assertEqual(server.calls,36)
        first=next(iter(old["additions"]))
        text=old["additions"][first][0]["text"]+"请核对仿真台账。"
        t["revise"]=dict(targets=[],edits={first+":0":text},note="补充说明")
        step("draft")
        self.assertEqual(server.calls,45)
        self.assertFalse((folder/"summary.json").exists())
        folder=w.validate_draft(t)
        live=w.read(folder/"derivative-v3.json")["model_runs"][0]["parameters"]["online_research"]
        self.assertEqual(live["additions"][first][0]["text"],text)
        step("publish")
        self.assertFalse((folder/"simulation.sqlite").exists())
        step("account")
        data=w.read(w.STORE/t["id"]/t["book"]["job"]/"accounting.json")
        self.assertTrue(all(r["journals"][0]["status"]=="draft" for r in data["relations"]))
        step("entries")
        self.assertEqual(len(w.read(folder/"summary.json")["accounting"]["relations"]),2)
        self.assertEqual(server.calls,45)
