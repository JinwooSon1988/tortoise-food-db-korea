import argparse
import json
from pathlib import Path
from collect_tortoise_literature_epmc import collect

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--matrix", type=Path, default=Path("data/reptile_literature_query_matrix_v1.json"))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    args = p.parse_args()
    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    if matrix["feeding_verdict_use"] is not False:
        raise ValueError("Research-only matrix required")
    queries = tuple(row["query"] for row in matrix["queries"])
    print(json.dumps(collect(args.output, args.report, workers=12, page_size=100, max_pages=2, queries=queries)))
