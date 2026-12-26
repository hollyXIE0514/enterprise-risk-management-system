"""State machine tests: no database, network or inference."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from . import tasks


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.t=dict(tasks.create({},False),status="waiting",phase="risk",rev=4,
                    risk={"facts":{}},events=[])

    def act(self, action, **args):
        payload=dict(action=action,note="按意见调整",actor="复核",rev=4)
        return tasks.decide(deepcopy(self.t),dict(payload,**args))

    def test_recent_only_fetches_three_non_test_summaries(self):
        with patch.object(tasks, "collection") as db:
            rows = db.return_value.find.return_value
            rows.sort.return_value.limit.return_value = [{"id": "recent"}]
            self.assertEqual(tasks.recent(), [{"id": "recent"}])
            query, fields = db.return_value.find.call_args.args
            self.assertEqual(query, {"test": {"$ne": True}})
            self.assertFalse(set(fields) & {"risk", "settings", "events", "draft", "run", "book"})
            rows.sort.assert_called_once_with("updated", -1)
            rows.sort.return_value.limit.assert_called_once_with(3)

    def test_gates(self):
        for action in ("compare","select","edit","skip","returnPlan","retry"):
            with self.assertRaises(ValueError):
                self.act(action)
        for override in (dict(rev=3),dict(actor="")):
            with self.assertRaises(ValueError):
                self.act("approve",**override)
        self.assertEqual(self.act("approve")["op"],"plan")
        self.t.update(status="running")
        with self.assertRaises(ValueError):
            self.act("approve")

    def test_invalidation(self):
        self.t.update(phase="report",draft={},selected="A",archive="old",run="ABC",book={})
        with self.assertRaises(ValueError):
            self.act("returnRisk",note=" ")
        back=self.act("returnRisk",settings={"premium":1234})
        self.assertEqual(back["settings"]["premium"],1234)
        self.assertFalse(set(back)&{"risk","draft","selected","archive","run","book"})
        self.assertEqual(back["before"]["archive"],"old")
        with patch.object(tasks,"result",return_value={"advice":None}):
            previous=self.act("returnPlan")
        self.assertEqual(previous["run"],"ABC")
        self.assertEqual(previous["phase"],"plan")
        self.assertNotIn("archive",previous)

    def test_idempotence(self):
        self.t.update(phase="plan")
        with patch.object(tasks,"result",return_value={"options":[{"id":"A"}]}):
            with self.assertRaises(ValueError):
                self.act("select",selected="other")
            chosen=self.act("select",selected="A")
        self.assertEqual(chosen["op"],"draft")
        self.assertIsNone(self.act("compare")["selected"])
        self.t=dict(chosen,status="failed")
        self.assertEqual(self.act("retry")["job"],chosen["job"])
        self.assertEqual(self.act("cancel")["phase"],"plan")
        self.t.update(status="waiting",readonly=True)
        with self.assertRaises(ValueError):
            self.act("compare")

    def test_book(self):
        self.t.update(phase="designation")
        self.assertEqual(self.act("approve")["op"],"account")
        self.assertEqual(self.act("skip")["phase"],"done")
        self.t.update(phase="entries",book={"job":"a"})
        self.assertNotIn("book",self.act("returnBook"))
        self.assertEqual(self.act("approve")["op"],"entries")
