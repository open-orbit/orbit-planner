"""Version-bound planning for an explicitly loaded, read-only ORBIT snapshot."""

import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass
from importlib.resources import files

from jsonschema import Draft202012Validator, FormatChecker
from orbit_sdk import Document

from .analysis import analyze, instant, interval
from .search import search


CONTRACTS = files(__package__).joinpath("contracts")


def read_contract(name):
    return json.loads(CONTRACTS.joinpath(name).read_text(encoding="utf-8"))


def fingerprint(value):
    content = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
    return hashlib.sha256(content).hexdigest()


@dataclass(frozen=True)
class Reviewer:
    """The host binds this identity and permission set outside the agent tool call."""

    subject: str
    permissions: frozenset[str]


class Agent:
    def __init__(self, snapshot, permissions=None):
        self._snapshot = Document(snapshot).value
        if self._snapshot.get("format") != "ORBIT-COMPOSED-TWIN":
            raise ValueError("Agent tools require the composed-twin draft.")
        self._digest = hashlib.sha256(snapshot if isinstance(snapshot, bytes) else snapshot.encode("utf-8")).hexdigest()
        self._permissions = frozenset({"read"} if permissions is None else permissions)
        self._records = {row["id"]:row for row in self._snapshot["entities"]}
        self._tools = {tool["name"]:tool for tool in read_contract("tools.json")["tools"]}

    def discover(self):
        return deepcopy([rule for rule in self._tools.values() if rule["permission"] in self._permissions])

    def dispatch(self, tool, arguments):
        contract = self._tools.get(tool)
        if contract is None or contract["permission"] not in self._permissions:
            raise PermissionError("Tool is unavailable for this session.")
        self._schema(contract["inputSchema"], arguments)
        methods = {"search_entities":self._search,"inspect_entity":self._inspect,
                   "analyze_work_package":self._analyze,"propose_work_window":self._propose}
        result = methods[tool](**arguments)
        self._schema(contract["outputSchema"], result)
        return result

    @staticmethod
    def _schema(schema, value):
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        error = next(validator.iter_errors(value), None)
        if error is not None:
            raise ValueError(f"Invalid tool payload at {list(error.absolute_path)}: {error.message}")

    def _search(self, query, limit=8):
        return search(self._snapshot, query, limit)

    def _inspect(self, id):
        row = self._records.get(id)
        if row is None:
            raise ValueError("Entity is not present in this snapshot.")
        source = next(source for source in self._snapshot["sources"] if source["id"] == row["provenance"]["source"])
        return {"revision":self._snapshot["revision"],"entity":deepcopy(row),"source":deepcopy(source)}

    def _analyze(self, package, window=None):
        return analyze(self._snapshot, package, window)

    def _propose(self, package, windows):
        assessed = [analyze(self._snapshot, package, window) for window in sorted(windows, key=interval)]
        viable = [row for row in assessed if row["status"] == "within-tested-constraints"]
        body = {"action":"reschedule-work-package", "package":package, "twinId":self._snapshot["twinId"],
                "baselineRevision":self._snapshot["revision"], "snapshotSha256":self._digest,
                "window":viable[0]["window"] if viable else None, "assessed":assessed,
                "status":"proposal-only" if viable else "no-supported-candidate", "requiresHumanApproval":True}
        return {**body, "proposalSha256":fingerprint(body)}

    def review(self, proposal, decision, reviewer, now):
        """Evaluate a separately supplied human decision for a simulation only."""
        if "approve-proposals" not in reviewer.permissions or not reviewer.subject:
            return {"status":"denied","reason":"reviewer-unauthorized","mutationPerformed":False}
        if not isinstance(proposal, dict) or not isinstance(decision, dict):
            return {"status":"denied","reason":"review-data-invalid","mutationPerformed":False}
        required = {"decision", "reviewer", "proposalSha256", "snapshotSha256", "action", "validFrom", "validUntil"}
        if set(decision) != required or decision["reviewer"] != reviewer.subject or decision["decision"] != "approved":
            return {"status":"denied","reason":"decision-invalid-or-rejected","mutationPerformed":False}
        proposed = {key:value for key,value in proposal.items() if key != "proposalSha256"}
        try:
            computed = fingerprint(proposed)
        except (TypeError, ValueError):
            return {"status":"denied","reason":"review-data-invalid","mutationPerformed":False}
        authorized = (proposal.get("proposalSha256") == computed == decision["proposalSha256"]
                      and proposal.get("snapshotSha256") == self._digest == decision["snapshotSha256"]
                      and proposal.get("baselineRevision") == self._snapshot["revision"] and proposal.get("twinId") == self._snapshot["twinId"]
                      and proposal.get("action") == decision["action"] == "reschedule-work-package"
                      and proposal.get("status") == "proposal-only" and proposal.get("window") is not None)
        if not authorized:
            return {"status":"denied","reason":"proposal-or-baseline-mismatch","mutationPerformed":False}
        try:
            valid_from, valid_until = interval({"start":decision["validFrom"],"end":decision["validUntil"]})
            current = instant(now)
            safe_in_scope = analyze(self._snapshot, proposal["package"], proposal["window"])["status"] == "within-tested-constraints"
        except (TypeError, KeyError, AttributeError, ValueError):
            return {"status":"denied","reason":"review-data-invalid","mutationPerformed":False}
        if not valid_from <= current < valid_until or not safe_in_scope:
            return {"status":"denied","reason":"expired-or-constraint-unresolved","mutationPerformed":False}
        return {"status":"approved-for-simulation","reviewer":reviewer.subject,
                "proposalSha256":proposal["proposalSha256"],"mutationPerformed":False}
