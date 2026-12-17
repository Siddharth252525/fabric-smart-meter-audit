import subprocess
import time
import csv
import json
import statistics
import math
from pathlib import Path

INDEX = "0e2d6c5d51999a025d12cd7bd2d59b1430f2af0221e6b32184e4dec26864d3b7"

WARMUP = 5
RUNS = 100

OUT = Path("benchmark_results")
OUT.mkdir(exist_ok=True)

command = [
    "peer", "chaincode", "query",
    "-C", "mychannel",
    "-n", "smartmeter",
    "-c", json.dumps({
        "Args": ["ReadEpochRecord", INDEX]
    })
]

expected = {
    "m": "M_PRIV001",
    "n": "N_PRIV001",
    "phi": "PHI_PRIV001",
    "epoch": "1",
    "status": "ACTIVE"
}

def execute():
    start = time.perf_counter_ns()

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30
        )

        latency = (
            time.perf_counter_ns() - start
        ) / 1e6

        try:
            record = json.loads(result.stdout)
            valid = (
                result.returncode == 0
                and record == expected
            )
        except json.JSONDecodeError:
            valid = False

        error = "" if valid else (
            result.stderr or result.stdout
        ).strip()

        return latency, valid, error

    except subprocess.TimeoutExpired:
        latency = (
            time.perf_counter_ns() - start
        ) / 1e6
        return latency, False, "TIMEOUT"

print("=" * 60)
print("EPOCH READ LATENCY BENCHMARK")
print("=" * 60)

print("Running warm-up queries...")

for i in range(WARMUP):
    latency, valid, error = execute()

    if not valid:
        raise RuntimeError(error)

    print(f"Warm-up {i+1}: {latency:.3f} ms")

latencies = []
failures = 0

with open(
    OUT / "epoch_read_latency.csv",
    "w",
    newline=""
) as f:

    writer = csv.writer(f)

    writer.writerow([
        "trial",
        "operation",
        "latency_ms",
        "success",
        "error"
    ])

    for i in range(1, RUNS + 1):

        latency, valid, error = execute()

        writer.writerow([
            i,
            "ReadEpochRecord",
            round(latency, 6),
            valid,
            error
        ])

        f.flush()

        if valid:
            latencies.append(latency)
        else:
            failures += 1

        print(
            f"[{i:03d}/{RUNS}] "
            f"{latency:.3f} ms | "
            f"{'PASS' if valid else 'FAIL'}"
        )

summary = {
    "operation": "ReadEpochRecord",
    "warmup_queries": WARMUP,
    "total_queries": RUNS,
    "successful_queries": len(latencies),
    "failed_queries": failures,
    "success_rate_percent":
        100 * len(latencies) / RUNS
}

if latencies:
    ordered = sorted(latencies)

    summary.update({
        "mean_ms": statistics.mean(latencies),
        "median_ms": statistics.median(latencies),
        "std_ms": statistics.stdev(latencies)
            if len(latencies) > 1 else 0,
        "min_ms": min(latencies),
        "max_ms": max(latencies),
        "p95_ms": ordered[
            math.ceil(0.95 * len(ordered)) - 1
        ]
    })

with open(
    OUT / "epoch_read_summary.json",
    "w"
) as f:
    json.dump(summary, f, indent=4)

print("\n" + "=" * 60)
print("FINAL BENCHMARK RESULTS")
print("=" * 60)

for key, value in summary.items():
    if isinstance(value, float):
        print(f"{key:25s}: {value:.4f}")
    else:
        print(f"{key:25s}: {value}")

print("\nResults saved in benchmark_results/")
