import subprocess
import time
import csv
import json
import statistics
import math
import uuid
import re
from pathlib import Path

RUNS = 30
WARMUP = 3
RUN_ID = uuid.uuid4().hex[:10]

OUT = Path("benchmark_results") / ("endorsement_" + RUN_ID)
OUT.mkdir(parents=True, exist_ok=False)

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

PORTS = {1: 7051, 2: 9051, 3: 11051}

CONFIGS = {
    2: [2, 3],
    3: [1, 2, 3]
}

def invoke(peers, bid):

    command = [
        "peer", "chaincode", "invoke",
        "-o", "localhost:7050",
        "--ordererTLSHostnameOverride",
        "orderer.example.com",
        "--tls",
        "--cafile", ENV["ORDERER_CA"],
        "-C", "mychannel",
        "-n", "smartmeter"
    ]

    for org in CONFIGS[peers]:

        command += [
            "--peerAddresses",
            f"localhost:{PORTS[org]}",
            "--tlsRootCertFiles",
            ENV[f"PEER0_ORG{org}_CA"]
        ]

    command += [
        "-c", json.dumps({
            "Args": ["OpenBatch", bid]
        }),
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
            ) >= peers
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

records = []

print("=" * 70)
print("ENDORSEMENT PERFORMANCE BENCHMARK")
print("Run ID:", RUN_ID)
print("=" * 70)

with open(OUT / "latency.csv", "w", newline="") as f:

    writer = csv.writer(f)

    writer.writerow([
        "run_id", "phase", "trial",
        "endorsing_peers", "batch_id",
        "latency_ms", "success", "txid", "error"
    ])

    for phase, count in [
        ("warmup", WARMUP),
        ("measured", RUNS)
    ]:

        for i in range(1, count + 1):

            order = [2, 3] if i % 2 else [3, 2]

            for peers in order:

                bid = (
                    f"ENDORSE_{RUN_ID}_"
                    f"{phase}_{i}_{peers}"
                )

                latency, success, txid, output = (
                    invoke(peers, bid)
                )

                writer.writerow([
                    RUN_ID, phase, i,
                    peers, bid, latency,
                    success, txid,
                    "" if success else output
                ])

                f.flush()

                with open(
                    OUT / "transactions.log", "a"
                ) as log:
                    log.write(
                        f"\n{bid}\n{output}\n"
                    )

                if phase == "measured":

                    records.append({
                        "peers": peers,
                        "latency_ms": latency,
                        "success": success
                    })

                print(
                    f"{phase:8s} | {i:02d} | "
                    f"{peers} peers | "
                    f"{latency:9.3f} ms | "
                    f"{'PASS' if success else 'FAIL'}",
                    flush=True
                )

summaries = []

print("\n" + "=" * 70)
print("FINAL ENDORSEMENT BENCHMARK RESULTS")
print("=" * 70)

for peers in [2, 3]:

    group = [
        r for r in records
        if r["peers"] == peers
    ]

    values = sorted([
        r["latency_ms"]
        for r in group if r["success"]
    ])

    summary = {
        "endorsing_peers": peers,
        "organizations": CONFIGS[peers],
        "planned_trials": RUNS,
        "attempted_trials": len(group),
        "successful_trials": len(values),
        "failed_trials": len(group) - len(values),
        "success_rate_percent":
            100 * len(values) / RUNS
    }

    if values:

        summary.update({
            "mean_ms": statistics.mean(values),
            "median_ms": statistics.median(values),
            "std_ms": statistics.stdev(values)
                if len(values) > 1 else 0,
            "min_ms": min(values),
            "max_ms": max(values),
            "p95_ms": values[
                math.ceil(0.95 * len(values)) - 1
            ]
        })

    summaries.append(summary)

    print(f"\nEndorsing peers: {peers}")

    for k, v in summary.items():
        if isinstance(v, float):
            print(f"{k:25s}: {v:.4f}")
        else:
            print(f"{k:25s}: {v}")

with open(OUT / "summary.json", "w") as f:
    json.dump(summaries, f, indent=4)

fields = list(dict.fromkeys(
    k for row in summaries for k in row
))

with open(OUT / "summary.csv", "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(summaries)

if all("mean_ms" in s for s in summaries):

    two = summaries[0]["mean_ms"]
    three = summaries[1]["mean_ms"]

    print(
        "\nThree-peer relative latency difference:",
        f"{100 * (three - two) / two:.4f}%"
    )

print("\nResults saved in:", OUT)
