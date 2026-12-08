"""Evaluate only evidence-backed workspace, constraint and resource checks."""

from collections import defaultdict
from datetime import datetime, timezone


def instant(text):
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    result = datetime.fromisoformat(text)
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("Use a timestamp with an explicit UTC offset.")
    return result.astimezone(timezone.utc)


def interval(value):
    start, end = instant(value["start"]), instant(value["end"])
    if start >= end:
        raise ValueError("A window start must precede its exclusive end.")
    return start, end


def wire_span(start, end):
    return {"start":start.isoformat().replace("+00:00", "Z"), "end":end.isoformat().replace("+00:00", "Z")}


def overlap(first, second):
    start, end = max(first[0], second[0]), min(first[1], second[1])
    return (start, end) if start < end else None


def intersects(first, second):
    low_a, high_a = first["lowerEastNorthMetres"], first["upperEastNorthMetres"]
    low_b, high_b = second["lowerEastNorthMetres"], second["upperEastNorthMetres"]
    return all(max(low_a[i], low_b[i]) < min(high_a[i], high_b[i]) for i in (0, 1))


def finding(code, severity, references, span):
    return {"code":code,"severity":severity,"references":sorted(set(references)),"window":wire_span(*span)}


def _check_resources(by_kind, targets, original, candidate):
    assignments = by_kind["resource-assignment"]
    avails = defaultdict(list)
    for row in by_kind["availability"]:
        avails[row["resource"]].append(row)
    time_shift = candidate[0] - original[0]
    requests, others = defaultdict(list), defaultdict(list)
    findings = []
    for row in assignments:
        start, end = interval(row["window"])
        if row["target"] in targets:
            if not original[0] <= start < end <= original[1]:
                findings.append(finding("assignment-outside-package", "unknown", [row["id"]], candidate))
                continue
            requests[row["resource"]].append((row, (start + time_shift, end + time_shift)))
        elif overlap((start, end), candidate):
            others[row["resource"]].append((row, (start, end)))
    if not requests and not findings:
        findings.append(finding("resource-demand-missing", "unknown", list(targets), candidate))
    for resource, requested in sorted(requests.items()):
        competing = others[resource]
        evidence = [(record, interval(record["window"])) for record in avails[resource]]
        possible_spans = [overlap(span, candidate) for _, span in (*requested, *competing, *evidence)]
        boundaries = sorted({*candidate, *(point for span in possible_spans if span for point in span)})
        for start, end in zip(boundaries, boundaries[1:]):
            active = lambda entries: [row for row, span in entries if span[0] <= start < span[1]]
            target_demand = active(requested)
            if not target_demand:
                continue
            demand, capacity = target_demand + active(competing), active(evidence)
            units = {row["unit"] for row in demand}
            compatible = [row for row in capacity if row["status"] == "known" and row["unit"] in units]
            amounts = {row["amount"] for row in compatible}
            ids = [resource, *(row["id"] for row in (*demand, *capacity))]
            if len(units) != 1 or len(compatible) != len(capacity) or len(amounts) != 1:
                findings.append(finding("resource-capacity-unresolved", "unknown", ids, (start, end)))
            elif next(iter(amounts)) < sum(row["amount"] for row in demand):
                findings.append(finding("resource-shortfall", "blocker", ids, (start, end)))
    return findings


def analyze(snapshot, package_id, candidate_window=None):
    records = {row["id"]:row for row in snapshot["entities"]}
    package = records.get(package_id)
    if package is None or package["kind"] != "work-package":
        raise ValueError("Select a work-package ID in the loaded snapshot.")
    actual = interval(package["window"])
    candidate = interval(candidate_window) if candidate_window is not None else actual
    result = {"package":package_id,"revision":snapshot["revision"],"window":wire_span(*candidate),"findings":[]}
    constraints = result["findings"]
    if candidate[1] - candidate[0] != actual[1] - actual[0]:
        constraints.append(finding("changed-work-duration", "unknown", [package_id], candidate))
    by_kind = defaultdict(list)
    for row in records.values():
        by_kind[row["kind"]].append(row)
    workspace = records[package["workspace"]]
    source_crs = records[workspace["frame"]]["crs"]
    for other in by_kind["work-package"]:
        if other["id"] == package_id:
            continue
        shared_time = overlap(candidate, interval(other["window"]))
        if shared_time is None:
            continue
        other_workspace = records[other["workspace"]]
        refs = [package_id,other["id"],workspace["id"],other_workspace["id"]]
        if set(package["activities"]) & set(other["activities"]):
            constraints.append(finding("activity-in-overlapping-packages", "unknown", refs, shared_time))
        if records[other_workspace["frame"]]["crs"] != source_crs:
            constraints.append(finding("cross-crs-workspace-unresolved", "unknown", refs, shared_time))
        elif intersects(workspace, other_workspace):
            constraints.append(finding("workspace-overlap", "blocker", refs, shared_time))
    targets = {package_id, *package["activities"]}
    for rule in by_kind["constraint"]:
        shared_time = overlap(candidate, interval(rule["window"]))
        if shared_time and rule["target"] in targets | {workspace["id"]}:
            constraints.append(finding("active-constraint", "blocker", [rule["id"],rule["target"],*rule["evidence"]], shared_time))
    constraints.extend(_check_resources(by_kind, targets, actual, candidate))
    constraints.sort(key=lambda row: (row["window"]["start"], row["code"], row["references"]))
    levels = {row["severity"] for row in constraints}
    result["status"] = "blocked" if "blocker" in levels else "unresolved" if "unknown" in levels else "within-tested-constraints"
    return result
