"""Rank a small, local vocabulary and its evidence links for agent inspection."""

import re
import unicodedata
from collections import defaultdict


CONCEPTS = {
    "asset": "asset structure component model bim ifc",
    "representation": "representation mesh visual geometry gltf",
    "frame": "reference coordinate datum crs epsg",
    "position": "location position coordinate easting northing survey",
    "workspace": "workspace workface footprint staging area pad zone spatial",
    "schedule": "schedule plan baseline timetable programme",
    "calendar": "calendar shift working time timezone",
    "activity": "task activity installation work delivery",
    "precedence": "dependency predecessor successor sequencing lag delay",
    "work-package": "package workface staging installation sequence",
    "constraint": "constraint restriction blocker conflict access safety",
    "proposal": "proposal change reschedule alternative",
    "decision": "decision approved rejected review",
    "authorization": "authorization authority permission release approval",
    "state-assertion": "state plan actual inferred claim progress status",
    "resource": "resource equipment labor material crane hoist lift crew stock",
    "resource-assignment": "assignment allocation demand requirement crew machinery",
    "availability": "availability capacity supply quantity resources",
    "observation": "observation evidence measurement sensor field progress inspection",
    "scenario": "scenario simulation alternative assumptions input",
    "simulation-result": "simulation result forecast predicted metric",
}


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", text).casefold()))


def search(snapshot, query, limit=8):
    terms = tokens(query)
    if not terms:
        raise ValueError("Enter a query with at least one searchable term.")
    rows = {row["id"]:row for row in snapshot["entities"]}
    evidence = defaultdict(set)
    score = {}
    for ident, row in rows.items():
        values = [row["kind"], row["provenance"]["nativeId"]]
        values += [value for key, value in row.items() if key in {"name","title","category","assertionKind","relation","lagBasis","property","constraintType","metric","crs"} and isinstance(value,str)]
        direct = terms & tokens(" ".join(values))
        concept = terms & tokens(CONCEPTS.get(row["kind"], ""))
        score[ident] = 4 * len(direct) + 2 * len(concept - direct)
        evidence[ident].update(direct | concept)
    neighbors = defaultdict(set)
    for edge in snapshot["relationships"]:
        neighbors[edge["source"]].add(edge["target"])
        neighbors[edge["target"]].add(edge["source"])
    for ident, row in rows.items():
        for key in ("target", "subject", "workspace", "resource", "schedule", "frame", "scenario"):
            linked = row.get(key)
            if linked in rows:
                neighbors[ident].add(linked)
                neighbors[linked].add(ident)
    hits = []
    for ident, row in rows.items():
        matched_neighbors = sorted(linked for linked in neighbors[ident] if score[linked])
        rank = score[ident] + min(2, len(matched_neighbors))
        if rank:
            hits.append({"id":ident,"kind":row["kind"],"score":rank,"matchedTerms":sorted(evidence[ident]),
                         "relatedMatches":matched_neighbors,"source":row["provenance"]["source"]})
    hits.sort(key=lambda row: (-row["score"], row["id"]))
    return {"revision":snapshot["revision"],"query":query,"matches":hits[:limit]}
