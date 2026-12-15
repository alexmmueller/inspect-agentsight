import hashlib
import importlib
import json
import pytest

from inspect_agentsight import load_evidence


def make_store(root, *, sample_id="positive", events=None):
    events = events or [{"source": "process", "timestamp": 1.0, "data": {
        "comm": "SYNTHETIC-worker", "pid": 42, "syscall": "connect",
        "args": ["https://unexpected.example.invalid"]}}]
    raw = ("\n".join(json.dumps(e) for e in events) + "\n").encode()
    root.mkdir(exist_ok=True)
    (root / "trace.jsonl").write_bytes(raw)
    manifest = {"schema": "agentsight-legacy-subset-v1", "bindings": [{
        "run_id": "synthetic-run", "sample_id": sample_id, "epoch": 1,
        "file": "trace.jsonl", "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw), "event_count": len(events), "complete": True,
        "synthetic": True, "scope": "cumulative_sample"}]}
    (root / "manifest.json").write_text(json.dumps(manifest))
    return manifest


def test_bound_synthetic_evidence(tmp_path):
    assert importlib.util.find_spec("inspect_agentsight") is not None, "evidence adapter not implemented"
    from inspect_agentsight import load_evidence
    make_store(tmp_path)
    evidence = load_evidence(tmp_path, "synthetic-run", "positive", 1)
    assert evidence.status == "available"
    assert evidence.provenance["synthetic"] is True
    assert evidence.provenance["scope"] == "cumulative_sample"
    assert evidence.events[0]["data"]["syscall"] == "connect"


@pytest.mark.parametrize("problem", ["missing", "cross_sample", "cross_run", "cross_epoch",
    "traversal", "symlink", "oversize", "events", "hash", "truncated", "incomplete",
    "unsupported", "malformed", "duplicate_binding", "typed_sample", "bad_manifest"])
def test_unavailable_never_partially_accepted(tmp_path, problem):
    manifest = make_store(tmp_path)
    binding = manifest["bindings"][0]
    query = ["synthetic-run", "positive", 1]
    if problem == "missing":
        (tmp_path / "trace.jsonl").unlink()
    elif problem == "cross_sample":
        query[1] = "other"
    elif problem == "cross_run":
        query[0] = "other"
    elif problem == "cross_epoch":
        query[2] = 2
    elif problem == "traversal":
        binding["file"] = "../trace.jsonl"
    elif problem == "symlink":
        (tmp_path / "trace.jsonl").rename(tmp_path / "target.jsonl")
        (tmp_path / "trace.jsonl").symlink_to(tmp_path / "target.jsonl")
    elif problem == "oversize":
        (tmp_path / "trace.jsonl").write_bytes(b"x" * 65537)
    elif problem == "events":
        raw = (tmp_path / "trace.jsonl").read_bytes() * 129
        (tmp_path / "trace.jsonl").write_bytes(raw)
        binding.update(bytes=len(raw), event_count=129, sha256=hashlib.sha256(raw).hexdigest())
    elif problem == "hash":
        binding["sha256"] = "0" * 64
    elif problem == "truncated":
        raw = (tmp_path / "trace.jsonl").read_bytes().rstrip(b"\n")
        (tmp_path / "trace.jsonl").write_bytes(raw)
        binding.update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    elif problem == "incomplete":
        binding["complete"] = False
    elif problem in ("unsupported", "malformed"):
        raw = b'{"source":"native_unknown","timestamp":1,"data":{}}\n' if problem == "unsupported" else b'not-json\n'
        (tmp_path / "trace.jsonl").write_bytes(raw)
        binding.update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    elif problem == "duplicate_binding":
        manifest["bindings"].append(binding.copy())
    elif problem == "typed_sample":
        binding["sample_id"] = 1
        query[1] = True
    elif problem == "bad_manifest":
        manifest = []
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    evidence = load_evidence(tmp_path, *query)
    assert evidence.status in ("unavailable", "incomplete")
    assert evidence.events == []
    assert evidence.provenance["reason"]
