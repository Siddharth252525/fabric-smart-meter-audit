import subprocess
import time
import csv
import json
import hashlib
import statistics
import math
import uuid
import re
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

WORKERS = [16]
TRANSACTION_COUNTS = [100, 200, 400, 600, 800, 1000]
REPETITIONS = int(os.environ.get("BENCH_REPS", "1"))

RUN_ID = uuid.uuid4().hex[:10]

OUT = Path("benchmark_results") / ("transaction_count_" + RUN_ID)
OUT.mkdir(parents=True, exist_ok=False)

def hash_data(*parts):
    return hashlib.sha256(
        json.dumps(
            list(parts),
            separators=(",", ":")
        ).encode()
    ).hexdigest()

result = subprocess.run(
    ["bash", "-c",
     "source scripts/envVar.sh; setGlobals 3 >&2; env -0"],
    capture_output=True,
    check=True
)

ENV = {}

for item in result.stdout.split(b"\0"):
    if b"=" in item:
        k, v = item.split(b"=", 1)
        ENV[k.decode()] = v.decode()

BASE = [
    "peer", "chaincode", "invoke",
    "-o", "localhost:7050",
    "--ordererTLSHostnameOverride",
    "orderer.example.com",
    "--tls",
    "--cafile", ENV["ORDERER_CA"],
    "-C", "mychannel",
    "-n", "smartmeter"
]

for org, port in [(1, 7051), (2, 9051), (3, 11051)]:
    BASE += [
        "--peerAddresses", f"localhost:{port}",
        "--tlsRootCertFiles", ENV[f"PEER0_ORG{org}_CA"]
    ]

def invoke(args):
    command = BASE + [
        "-c", json.dumps({"Args": args}),
        "--waitForEvent"
    ]

    start = time.perf_counter_ns()

    try:
        result = subprocess.run(
            command,
            env=ENV,
            capture_output=True,
            text=True,
            timeout=90
        )

        latency = (
            time.perf_counter_ns() - start
        ) / 1e6

        output = result.stdout + result.stderr

        success = (
            result.returncode == 0
            and output.count(
                "committed with status (VALID)"
            ) >= 3
            and "status:200" in output
        )

        match = re.search(
            r"txid \[([a-f0-9]+)\]", output
        )

        txid = match.group(1) if match else ""

        return latency, success, txid, output

    except subprocess.TimeoutExpired:
        latency = (
            time.perf_counter_ns() - start
        ) / 1e6

        return latency, False, "", "TIMEOUT"

def submit_receipt(bid, i):

    u = f"U_{bid}_{i:04d}"
    v = f"V_{bid}_{i:04d}"

    digest = hash_data("ITEM", u, v)

    latency, success, txid, output = invoke([
        "RecordAcceptanceReceipt",
        bid, u, v, digest
    ])

    return {
        "trial": i,
        "digest": digest,
        "latency_ms": latency,
        "success": success,
        "txid": txid,
        "output": output
    }

summaries = []

print("=" * 70)
print("CONCURRENT TRANSACTION THROUGHPUT BENCHMARK")
print("Run ID:", RUN_ID)
print("=" * 70)

with open(OUT / "transactions.csv", "w", newline="") as f:

    writer = csv.writer(f)

    writer.writerow([
        "run_id", "repetition", "workers",
        "batch_id", "trial", "digest",
        "latency_ms", "success", "txid", "error"
    ])

    for rep in range(1, REPETITIONS + 1):

        for TRANSACTIONS in TRANSACTION_COUNTS:
            workers = 16

            bid = f"COUNT_{RUN_ID}_{rep}_{TRANSACTIONS}"

            print(
                f"\nRepetition {rep} | Transactions: {TRANSACTIONS} | Workers: {workers}",
                flush=True
            )

            # Batch creation is outside the timed workload.
            _, ok, _, output = invoke(["OpenBatch", bid])

            if not ok:
                raise RuntimeError(output)

            # One warm-up receipt, excluded from measurement.
            warmup = submit_receipt(bid, 0)

            if not warmup["success"]:
                raise RuntimeError(warmup["output"])

            with ThreadPoolExecutor(
                max_workers=workers
            ) as executor:

                start = time.perf_counter()

                futures = [
                    executor.submit(submit_receipt, bid, i)
                    for i in range(1, TRANSACTIONS + 1)
                ]

                results = [
                    future.result() for future in futures
                ]

                elapsed = time.perf_counter() - start

            for r in results:

                writer.writerow([
                    RUN_ID, rep, workers, bid,
                    r["trial"], r["digest"],
                    round(r["latency_ms"], 6),
                    r["success"], r["txid"],
                    "" if r["success"] else r["output"]
                ])

                with open(
                    OUT / "transactions.log", "a"
                ) as log:
                    log.write(
                        f"\n{bid} trial {r['trial']}\n"
                        + r["output"] + "\n"
                    )

            f.flush()

            values = sorted([
                r["latency_ms"]
                for r in results if r["success"]
            ])

            successful = len(values)

            summary = {
                "repetition": rep,
                "transaction_count": TRANSACTIONS,
                "workers": workers,
                "submitted": TRANSACTIONS,
                "successful": successful,
                "failed": TRANSACTIONS - successful,
                "success_rate_percent":
                    100 * successful / TRANSACTIONS,
                "elapsed_seconds": elapsed,
                "throughput_tps": successful / elapsed
            }

            if values:
                summary.update({
                    "mean_latency_ms":
                        statistics.mean(values),
                    "median_latency_ms":
                        statistics.median(values),
                    "std_latency_ms":
                        statistics.stdev(values)
                        if len(values) > 1 else 0,
                    "min_latency_ms": min(values),
                    "max_latency_ms": max(values),
                    "p95_latency_ms": values[
                        math.ceil(0.95 * len(values)) - 1
                    ]
                })

            summaries.append(summary)

            with open(OUT / "summary.json", "w") as sf:
                json.dump(summaries, sf, indent=4)

            print(
                f"Successful: {successful}/{TRANSACTIONS}"
            )
            print(f"Elapsed: {elapsed:.3f} seconds")
            print(
                f"Throughput: "
                f"{summary['throughput_tps']:.4f} TPS"
            )

            if values:
                print(
                    f"Mean latency: "
                    f"{summary['mean_latency_ms']:.3f} ms"
                )
                print(
                    f"P95 latency: "
                    f"{summary['p95_latency_ms']:.3f} ms"
                )

            # Close the batch outside the timed workload.
            # Only close when all measured receipts succeeded.
            if successful == TRANSACTIONS:

                digests = sorted(
                    [warmup["digest"]] +
                    [r["digest"] for r in results]
                )

                count = str(len(digests))

                commitment = hash_data(
                    "BATCH", bid, count,
                    json.dumps(
                        digests, separators=(",", ":")
                    )
                )

                _, closed, _, close_output = invoke([
                    "CloseBatch",
                    bid, count, commitment
                ])

                summary["batch_closed"] = closed

                if not closed:
                    print("Batch closure failed:", close_output)

            else:
                summary["batch_closed"] = False
                print("Batch left open for investigation.")

            with open(OUT / "summary.json", "w") as sf:
                json.dump(summaries, sf, indent=4)

            time.sleep(3)

print("\n" + "=" * 70)
print("FINAL THROUGHPUT RESULTS")
print("=" * 70)

print(
    f"{'Rep':>4} {'Workers':>8} {'Success':>10} "
    f"{'Time(s)':>10} {'TPS':>10} "
    f"{'Mean(ms)':>12} {'P95(ms)':>12}"
)

for s in summaries:
    print(
        f"{s['repetition']:4d} "
        f"{s['workers']:8d} "
        f"{s['successful']:4d}/{s['submitted']:<5d} "
        f"{s['elapsed_seconds']:10.3f} "
        f"{s['throughput_tps']:10.4f} "
        f"{s.get('mean_latency_ms', float('nan')):12.3f} "
        f"{s.get('p95_latency_ms', float('nan')):12.3f}"
    )

fields = list(dict.fromkeys(
    key for row in summaries for key in row
))

with open(OUT / "summary.csv", "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(summaries)

print("\nResults saved in:", OUT)
