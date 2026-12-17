import time
import json
import csv
import statistics
import uuid
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

# Reuse existing benchmark functions without running
# its original experimental loop.
source = Path("benchmark_throughput.py").read_text()
prefix = source.split("summaries = []", 1)[0]

if "summaries = []" not in source:
    raise RuntimeError("Unexpected benchmark source")

# Avoid creating an unused throughput results folder.
prefix = prefix.replace(
    "OUT.mkdir(parents=True, exist_ok=False)", ""
)
exec(compile(prefix, "benchmark_helpers", "exec"))

RUN_ID = uuid.uuid4().hex[:10]
OUT = Path("benchmark_results") / ("send_rate_" + RUN_ID)
OUT.mkdir(parents=True, exist_ok=False)

RATES = [50, 100, 200, 300, 400]
TRANSACTIONS = int(os.getenv("BENCH_TX", "100"))
REPETITIONS = int(os.getenv("BENCH_REPS", "1"))
MAX_WORKERS = int(os.getenv("BENCH_WORKERS", "32"))

summaries = []

def measured_receipt(bid, i, scheduled, queued):
    started = time.perf_counter()
    r = submit_receipt(bid, i)
    finished = time.perf_counter()

    r.update({
        "scheduled": scheduled,
        "queued": queued,
        "started": started,
        "finished": finished,
        "queue_delay_ms": (started - queued) * 1000,
        "end_to_end_ms": (finished - scheduled) * 1000
    })
    return r

print("CONTROLLED OFFERED-LOAD BENCHMARK")
print("Run ID:", RUN_ID)
print("Transactions:", TRANSACTIONS)
print("Maximum workers:", MAX_WORKERS)

for rep in range(1, REPETITIONS + 1):
    for rate in RATES:
        if (rep, rate) in {(1, 50), (2, 200), (1, 400), (2, 100), (1, 300), (1, 200), (1, 100), (2, 50), (2, 400), (3, 50), (2, 300)}:
            print(f"Skipping completed Rep {rep} | {rate} TPS", flush=True)
            continue
        bid = f"RATE_{RUN_ID}_{rep}_{rate}"

        print(f"\nRep {rep} | Target {rate} TPS", flush=True)

        _, ok, _, output = invoke(["OpenBatch", bid])
        if not ok:
            raise RuntimeError(output)

        warmup = submit_receipt(bid, 0)
        if not warmup["success"]:
            raise RuntimeError(warmup["output"])

        futures = []

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            start = time.perf_counter()

            for i in range(1, TRANSACTIONS + 1):
                scheduled = start + (i - 1) / rate
                remaining = scheduled - time.perf_counter()

                if remaining > 0:
                    time.sleep(remaining)

                queued = time.perf_counter()

                futures.append(pool.submit(
                    measured_receipt,
                    bid, i, scheduled, queued
                ))

            dispatch_end = time.perf_counter()
            results = [f.result() for f in futures]

        end = max(r["finished"] for r in results)
        elapsed = end - start

        good = [r for r in results if r["success"]]

        starts = [r["started"] for r in results]
        start_span = max(starts) - min(starts)

        summary = {
            "repetition": rep,
            "target_rate_tps": rate,
            "transactions": TRANSACTIONS,
            "workers": MAX_WORKERS,
            "successful": len(good),
            "failed": TRANSACTIONS - len(good),
            "elapsed_seconds": elapsed,
            "queue_dispatch_tps":
                TRANSACTIONS / (dispatch_end - start),
            "cli_start_rate_tps":
                (TRANSACTIONS - 1) / start_span
                if start_span > 0 else None,
            "throughput_tps": len(good) / elapsed,
            "mean_cli_latency_ms":
                statistics.mean(r["latency_ms"] for r in good)
                if good else None,
            "mean_end_to_end_ms":
                statistics.mean(r["end_to_end_ms"] for r in good)
                if good else None,
            "mean_queue_delay_ms":
                statistics.mean(r["queue_delay_ms"] for r in results)
        }

        fields = [
            k for k in results[0] if k != "output"
        ]

        with open(OUT / f"{bid}.csv", "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for r in results:
                writer.writerow({
                    k: r[k] for k in fields
                })

        with open(OUT / "transactions.log", "a") as f:
            for r in results:
                f.write(f"\n{bid} trial {r['trial']}\n")
                f.write(r["output"] + "\n")

        summary["batch_closed"] = False

        if len(good) == TRANSACTIONS:
            digests = sorted(
                [warmup["digest"]] +
                [r["digest"] for r in good]
            )
            count = str(len(digests))
            commitment = hash_data(
                "BATCH", bid, count,
                json.dumps(digests, separators=(",", ":"))
            )

            _, closed, _, close_output = invoke([
                "CloseBatch", bid, count, commitment
            ])
            summary["batch_closed"] = closed

            if not closed:
                print(close_output)

        summaries.append(summary)

        with open(OUT / "summary.json", "w") as f:
            json.dump(summaries, f, indent=4)

        with open(OUT / "summary.csv", "w", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=list(summaries[0])
            )
            writer.writeheader()
            writer.writerows(summaries)

        print(json.dumps(summary, indent=2), flush=True)
        time.sleep(3)

print("\nResults saved in:", OUT)
