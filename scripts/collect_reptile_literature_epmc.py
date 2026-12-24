"""Resumable, bounded Europe PMC discovery. All hits remain research-only."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import tempfile
from functools import partial
from pathlib import Path

if __package__:
    from .collect_tortoise_literature_epmc import collect, fetch_pages, request_json_with_retry
    from .audit_reptile_literature_metadata import audit
else:
    from collect_tortoise_literature_epmc import collect, fetch_pages, request_json_with_retry
    from audit_reptile_literature_metadata import audit

CHECKPOINT_VERSION = 1


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
            stream.write("\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def load_queries(matrix_path):
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    if matrix.get("scope") != "research_only_literature_discovery" or matrix.get("feeding_verdict_use") is not False:
        raise ValueError("Research-only matrix required")
    queries = tuple(row["query"] for row in matrix["queries"])
    if not queries or any(not isinstance(q, str) or not q.strip() for q in queries) or len(queries) != len(set(queries)):
        raise ValueError("Invalid query matrix")
    return queries


def live_fetch(query, page_size, max_pages):
    # Shorter retry budget than the original tortoise collector. Retain other
    # completed queries when an upstream server fails repeatedly.
    return fetch_pages(query, page_size, max_pages=max_pages,
                       requester=partial(request_json_with_retry, attempts=3, timeout=20))


def query_checkpoint(directory, query, page_size, max_pages, fetcher):
    identity = {"version": CHECKPOINT_VERSION, "source": "Europe PMC",
                "query": query, "page_size": page_size, "max_pages": max_pages}
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    path = directory / (digest + ".json")
    reused = path.exists()
    if reused:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("identity") != identity:
            raise ValueError("Checkpoint identity mismatch")
        rows = payload["rows"]
    else:
        rows = fetcher(query, page_size, max_pages)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Invalid search result records")
    if len(rows) > page_size * max_pages:
        raise ValueError("Search exceeded configured retrieval limit")
    if not reused:
        atomic_json(path, {"identity": identity, "rows": rows})
    return rows, reused


def usable(row):
    return all(isinstance(row.get(key), str) and row[key].strip() for key in ("source", "id", "title"))


def run(queries, output, report, checkpoint_dir, workers=3, page_size=100, max_pages=2, fetcher=live_fetch):
    if not 1 <= workers <= 3 or not 1 <= page_size <= 1000 or not 1 <= max_pages <= 10:
        raise ValueError("Invalid bounded collection settings")
    queries = tuple(queries)
    if not queries or any(not isinstance(q, str) or not q.strip() for q in queries) or len(set(queries)) != len(queries):
        raise ValueError("Invalid query set")
    if output.resolve() == report.resolve() or output.exists() or report.exists():
        raise ValueError("Distinct new output and report paths required")
    output.parent.mkdir(parents=True, exist_ok=True)
    completed, states = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(query_checkpoint, checkpoint_dir, q, page_size, max_pages, fetcher): q for q in queries}
        for future in concurrent.futures.as_completed(futures):
            query = futures[future]
            try:
                rows, reused = future.result()
                valid = [row for row in rows if usable(row)]
                completed[query] = valid
                states[query] = {"status": "retrieved", "raw_hits": len(rows), "usable_hits": len(valid),
                                 "unusable_hits": len(rows) - len(valid), "checkpoint_reused": reused,
                                 "possibly_page_capped": len(rows) >= page_size * max_pages}
            except Exception as exc:
                states[query] = {"status": "failed", "error_type": type(exc).__name__, "error": str(exc)[:500]}
            print(f"Europe PMC {len(states)}/{len(queries)}: {states[query]['status']} {query}", flush=True)

    summary = {"scope": "research_only_literature_discovery", "feeding_verdict_use": False,
               "requested_queries": len(queries), "completed_queries": len(completed),
               "failed_queries": len(queries) - len(completed),
               "zero_hit_queries": sum(states[q].get("raw_hits") == 0 for q in completed),
               "possibly_page_capped_queries": sum(states[q]["possibly_page_capped"] for q in completed),
               "raw_hits": sum(states[q]["raw_hits"] for q in completed),
               "unusable_hits": sum(states[q]["unusable_hits"] for q in completed),
               "page_size": page_size, "max_pages": max_pages,
               "query_results": [{"query": q, **states[q]} for q in queries],
               "note": "Bounded search, not exhaustive; source records are not confirmed feeding evidence."}
    if any(completed.values()):
        try:
            # Stage and audit before emitting any normalized file. Even on an
            # identity conflict, successful raw checkpoints are retained.
            with tempfile.TemporaryDirectory(dir=output.parent) as folder:
                stage = Path(folder)
                counts = collect(stage / "leads.jsonl", stage / "counts.json",
                                 workers=workers, page_size=page_size, max_pages=max_pages,
                                 fetcher=lambda q, _: completed[q],
                                 queries=tuple(q for q in queries if q in completed))
                with (stage / "leads.jsonl").open(encoding="utf-8") as stream:
                    summary["metadata_audit"] = audit(json.loads(line) for line in stream)
                summary["unique_source_records"] = counts["unique_publications"]
                summary["with_abstract"] = counts["with_abstract"]
                os.replace(stage / "leads.jsonl", output)
        except Exception as exc:
            summary["normalization_error"] = {"type": type(exc).__name__, "message": str(exc)[:500]}
    else:
        summary["normalization_error"] = {"type": "NoUsableRecords", "message": "No usable source records returned"}

    ok = summary["failed_queries"] == 0 and "normalization_error" not in summary
    summary["status"] = "bounded_batch_complete" if ok else "incomplete_research_batch"
    atomic_json(report, summary)
    return summary, ok


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--matrix", type=Path, default=Path("data/reptile_literature_query_matrix_v1.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--checkpoints", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=2)
    args = parser.parse_args()
    result, ok = run(load_queries(args.matrix), args.output, args.report, args.checkpoints,
                     workers=args.workers, page_size=args.page_size, max_pages=args.max_pages)
    print(json.dumps({key: value for key, value in result.items()
                      if key not in ("query_results", "metadata_audit")}, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
