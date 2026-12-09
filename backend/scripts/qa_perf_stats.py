import json
import statistics

with open("../docs/qa_results.json", encoding="utf-8") as fh:
    results = json.load(fh)

perf = [x for x in results if x["category"] == "Performance"]
print("PERF CHECKS")
for x in perf:
    print(f"{x['duration_ms']:>8} ms | {x['module']} | {x['feature']} | {x['detail']}")

allms = [x["duration_ms"] for x in results if x["duration_ms"] is not None]
print("n", len(allms), "min", min(allms), "median", statistics.median(allms), "p95", sorted(allms)[int(0.95 * len(allms)) - 1], "max", max(allms))

print("SLOWEST")
for x in sorted([x for x in results if x["duration_ms"] is not None], key=lambda x: -x["duration_ms"])[:15]:
    print(f"{x['duration_ms']:>8} ms | {x['module']} | {x['feature']}")
