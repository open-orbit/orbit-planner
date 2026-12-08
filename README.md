<p align="center"><img src="https://raw.githubusercontent.com/open-orbit/orbit/main/docs/brand/orbit-logo.png" width="360" alt="Open ORBIT logo"></p>

# ORBIT Planner

Local search, constraint evidence and candidate work-window proposals for
composed-twin `0.2.0-draft.1` snapshots. Install with the matching
[ORBIT Python SDK](https://github.com/open-orbit/orbit-python) built or installed
first, followed by `python -m pip install .`.

```sh
orbit-plan fixtures/planning-site.json discover
orbit-plan fixtures/planning-site.json search_entities '{"query":"hoist"}'
orbit-plan fixtures/planning-site.json analyze_work_package '{"package":"urn:example:record:install-package"}'
orbit-plan fixtures/planning-site.json propose_work_window "$(cat fixtures/candidates.json)" --allow-proposals
python -m unittest discover -s tests -v
```

Search uses an explainable local vocabulary and record links. Time/space
checks use half-open windows and same-CRS rectangle intersection. Resource
checks use evidence and concurrent demand over every relevant subinterval.
Missing or conflicting evidence remains unresolved. Proposals preserve package
duration and choose the first candidate passing these checks. A proposal
keeps its exact baseline, source digest and decision evidence and always
requires review. Working calendars, schedule recalculation, permissions in
production systems and operational action execution are separate scopes.

[Tools and JSON Schemas](src/orbit_planner/contracts/tools.json) ·
[Agent capabilities](planner.json)
