import json
import unittest
from pathlib import Path

from orbit_planner import Agent, Reviewer


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
DATA = (FIXTURES / "planning-site.json").read_bytes()
INPUT = json.loads((FIXTURES / "candidates.json").read_text())
PACKAGE = INPUT["package"]


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.reader = Agent(DATA)
        self.agent = Agent(DATA, {"read", "propose"})

    def test_semantic_matches_use_a_synonym_and_a_link(self):
        hits = self.reader.dispatch("search_entities", {"query":"hoist", "limit":5})["matches"]
        self.assertEqual(hits[0]["id"], "urn:example:record:crane")
        self.assertEqual(hits[0]["matchedTerms"], ["hoist"])
        self.assertTrue(any(item["kind"] == "resource-assignment" for item in hits[1:]))

    def test_active_constraints_and_shortfalls_have_evidence(self):
        result = self.reader.dispatch("analyze_work_package", {"package":PACKAGE})
        self.assertEqual(result["status"], "blocked")
        self.assertEqual({row["code"] for row in result["findings"]}, {"workspace-overlap", "resource-shortfall", "active-constraint"})
        self.assertTrue(all(row["references"] for row in result["findings"]))

    def test_agent_proposes_first_eligible_slot_without_changing_baseline(self):
        plan = self.agent.dispatch("propose_work_window", INPUT)
        self.assertEqual(plan["window"], {"start":"2026-01-19T11:00:00Z","end":"2026-01-19T13:00:00Z"})
        self.assertEqual([row["status"] for row in plan["assessed"]], ["blocked","within-tested-constraints","unresolved"])
        self.assertEqual(self.agent.dispatch("inspect_entity", {"id":PACKAGE})["entity"]["window"]["start"], "2026-01-19T09:00:00Z")

    def test_reader_cannot_propose_read_files_or_apply(self):
        self.assertNotIn("propose_work_window", {item["name"] for item in self.reader.discover()})
        with self.assertRaises(PermissionError):
            self.reader.dispatch("propose_work_window", INPUT)
        with self.assertRaises(ValueError):
            self.agent.dispatch("inspect_entity", {"id":PACKAGE,"path":"wrong.json"})
        with self.assertRaises(PermissionError):
            self.agent.dispatch("apply_proposal", {})

    def test_separate_human_approval_is_bound_to_baseline_and_expiry(self):
        plan = self.agent.dispatch("propose_work_window", INPUT)
        who = Reviewer("urn:example:human:superintendent", frozenset({"approve-proposals"}))
        decision = {**{key:plan[key] for key in ("proposalSha256","snapshotSha256","action")},"reviewer":who.subject,
                    "decision":"approved","validFrom":"2026-01-19T10:00:00Z","validUntil":"2026-01-19T11:00:00Z"}
        now = "2026-01-19T10:30:00Z"
        ready = self.agent.review(plan, decision, who, now)
        self.assertEqual(ready["status"], "approved-for-simulation")
        self.assertFalse(ready["mutationPerformed"])
        self.assertEqual(self.agent.review(plan, decision, who, decision["validUntil"])["status"], "denied")
        self.assertEqual(self.agent.review({**plan,"window":INPUT["windows"][0]},decision,who,now)["status"], "denied")
        self.assertEqual(Agent(DATA + b"\n").review(plan, decision, who, now)["status"], "denied")
        self.assertEqual(self.agent.review(plan, decision, Reviewer(who.subject, frozenset()), now)["status"], "denied")
