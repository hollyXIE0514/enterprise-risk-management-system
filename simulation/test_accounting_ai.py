"""No-network assistant contract tests, exercised on SQLite in memory."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"accounting"))
from server import assistant, auth, db
from workbench.accounting_ai import explain
from simulation.online import Config


class AccountingAssistantTests(unittest.TestCase):
    def setUp(self):
        self.conn=db.init(":memory:")
        self.addCleanup(self.conn.close)
        self.user=auth.authenticate(self.conn,"chenke","demo1234")
        self.conn.execute("PRAGMA query_only=ON")
        self.body=dict(id="H-2026-031",topic="test",online=False)

    def ask(self,body):
        return assistant.answer(self.conn,self.user,body,explain)

    def test_all_topics_use_read_tools(self):
        with patch("httpx.post",side_effect=AssertionError("unexpected HTTP")):
            start=self.conn.total_changes
            for topic in assistant.TOPICS:
                out=self.ask(dict(self.body,topic=topic))
                self.assertEqual(out["tools"],["get_relation","get_report"])
                self.assertEqual(out["id"],self.body["id"])
                self.assertTrue(out["lines"])
                self.assertNotIn("analysis",out)
            self.assertEqual(start,self.conn.total_changes)

    def test_access_and_payload(self):
        with patch("server.auth.entity_ids",return_value=["unrelated"]):
            with self.assertRaises(PermissionError):
                self.ask(dict(self.body,online=True))
        for bad in [dict(topic="approve"),dict(online="true"),dict(question="hidden"),dict(tool="generate_entries")]:
            with self.assertRaises(ValueError):
                self.ask(dict(self.body,**bad))

    def test_local_evidence_matches_assessment(self):
        from server import service
        for row in service._relation_rows(self.conn):
            relation = service.get_relation(self.conn,row["id"])
            a = relation["assessment"]
            v = relation["valuation"]
            smaller,larger = sorted([abs(a["basis"]),abs(v["hedgedPV"])])
            self.assertAlmostEqual(v["offset"],smaller/larger if larger else 0,delta=0.000051)
            out=assistant.answer(self.conn,{"role":"auditor"},dict(self.body,id=row["id"]))
            self.assertEqual(out["conclusion"],"已终止" if relation["status"]=="terminated" else a["conclusion"])

    def test_redaction_and_rejection(self):
        with patch("simulation.online.configuration",return_value=Config("dummy-local-token")),patch("httpx.post") as http:
            def set_response(text):
                http.return_value.status_code=200
                http.return_value.json.return_value=dict(choices=[dict(finish_reason="stop",
                    message=dict(content=json.dumps(dict(analysis=text))))])
            set_response("请对照指定文件复核套期工具和被套期项目的风险来源，并检查测试所用时点与估值依据是否一致。")
            out=self.ask(dict(self.body,online=True))
            self.assertEqual(out["analysis"]["usage"]["accepted"],1)
            payload=http.call_args.kwargs["json"]["messages"][1]["content"]
            self.assertEqual(set(json.loads(payload)),{"问题","工具","测试","诊断","测试条件"})
            self.assertNotRegex(payload,r"\d|H-2026|账户|附件|凭证号")
            set_response("本期金额合计 12345.67 元，已过账。")
            with self.assertRaises(ValueError):
                self.ask(dict(self.body,online=True))
            self.assertEqual(http.call_count,3)
