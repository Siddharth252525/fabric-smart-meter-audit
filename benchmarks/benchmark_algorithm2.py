import subprocess
import time
import csv
import json
import hashlib
import statistics
import math
import uuid
import re
from pathlib import Path

RUNS = 30
WARMUP = 3
RUN_ID = uuid.uuid4().hex[:10]

OUT = Path("benchmark_results") / ("algorithm2_" + RUN_ID)
OUT.mkdir(parents=True, exist_ok=False)

def hash_data(*parts):
    return hashlib.sha256(
        json.dumps(list(parts), separators=(",", ":")).encode()
    ).hexdigest()

def get_env(org):
    result = subprocess.run(
        ["bash", "-c",
         f"source scripts/envVar.sh; setGlobals {org} >&2; env -0"],
        capture_output=True,
        check=True
    )

    env = {}

    for item in result.stdout.split(b"\0"):
        if b"=" in item:
            k, v = item.split(b"=", 1)
            env[k.decode()] = v.decode()

    return env

ENVS = {2: get_env(2), 3: get_env(3)}
PORTS = {1: 7051, 2: 9051, 3: 11051}

OPERATIONS = [
    "OpenBatch",
    "RecordAcceptanceReceipt",
    "CloseBatch",
    "GetBatchReceipts",
    "RecordBatchAudit"
]

records = []

def execute(writer, phase, trial, org, args,
            query=False, validator=None):

    env = ENVS[org]

    command = [
        "peer", "chaincode",
        "query" if query else "invoke"
    ]

    if not query:
        command += [
            "-o", "localhost:7050",
            "--ordererTLSHostnameOverride",
            "orderer.example.com",
            "--tls",
            "--cafile", env["ORDERER_CA"]
        ]

    command += [
        "-C", "mychannel",
        "-n", "smartmeter"
    ]

    if not query:
        for peer_org in [1, 2, 3]:
            command += [
                "--peerAddresses",
                f"localhost:{PORTS[peer_org]}",
                "--tlsRootCertFiles",
                env[f"PEER0_ORG{peer_org}_CA"]
            ]

    command += ["-c", json.dumps({"Args": args})]

    if not query:
        command += ["--waitForEvent"]

    start = time.perf_counter_ns()
    txid = ""
    payload = None

    try:
        result = subprocess.run(
            command,
            env=env,
            capture_output=True,
            text=True,
            timeout=60
        )

        latency = (time.perf_counter_ns() - start) / 1e6
        output = result.stdout + result.stderr

        if query:
            try:
                payload = json.loads(result.stdout)
                success = (
                    result.returncode == 0
                    and validator(payload)
                )
            except (ValueError, TypeError, KeyError):
                success = False
        else:
            success = (
                result.returncode == 0
                and output.count(
                    "committed with status (VALID)"
                ) >= 3
                and "status:200" in output
            )

        match = re.search(r"txid \[([a-f0-9]+)\]", output)

        if match:
            txid = match.group(1)

    except subprocess.TimeoutExpired:
        latency = (time.perf_counter_ns() - start) / 1e6
        success = False
        output = "TIMEOUT"

    writer.writerow([
        RUN_ID, phase, trial, args[0], args[1],
        org, round(latency, 6), success, txid,
        "" if success else output.strip()
    ])

    with open(OUT / "transactions.log", "a") as log:
        log.write(
            f"\n{phase} {trial} {args[0]}\n"
            + output + "\n"
        )

    if phase == "measured":
        records.append({
            "operation": args[0],
            "latency_ms": latency,
            "success": success
        })

    print(
        f"{phase:8s} | {trial:02d} | "
        f"{args[0]:25s} | "
        f"{latency:9.3f} ms | "
        f"{'PASS' if success else 'FAIL'}",
        flush=True
    )

    return success, payload

print("=" * 70)
print("ALGORITHM 2 LATENCY BENCHMARK")
print("Run ID:", RUN_ID)
print("=" * 70)

with open(OUT / "latency.csv", "w", newline="") as f:

    writer = csv.writer(f)

    writer.writerow([
        "run_id", "phase", "trial", "operation",
        "batch_id", "organization", "latency_ms",
        "success", "txid", "error"
    ])

    for phase, count in [
        ("warmup", WARMUP),
        ("measured", RUNS)
    ]:

        for i in range(1, count + 1):

            bid = f"BENCH_{RUN_ID}_{phase}_{i:03d}"
            u = "U_" + bid
            v = "V_" + bid

            digest = hash_data("ITEM", u, v)

            encoded = json.dumps(
                [digest], separators=(",", ":")
            )

            commitment = hash_data(
                "BATCH", bid, "1", encoded
            )

            operations = [
                ["OpenBatch", bid],
                ["RecordAcceptanceReceipt",
                 bid, u, v, digest],
                ["CloseBatch", bid, "1", commitment]
            ]

            completed = True

            for args in operations:
                ok, _ = execute(
                    writer, phase, i, 3, args
                )
                f.flush()

                if not ok:
                    completed = False
                    break

            if not completed:
                print("Skipping dependent operations.")
                continue

            def verify_receipts(receipts):

                if not isinstance(receipts, list):
                    return False

                if len(receipts) != 1:
                    return False

                r = receipts[0]

                if not isinstance(r, dict):
                    return False

                computed_digest = hash_data(
                    "ITEM", r["u"], r["v"]
                )

                computed_commitment = hash_data(
                    "BATCH", bid, "1",
                    json.dumps(
                        [computed_digest],
                        separators=(",", ":")
                    )
                )

                return (
                    r["bid"] == bid
                    and r["status"] == "ACCEPTED"
                    and r["u"] == u
                    and r["v"] == v
                    and r["digest"] == computed_digest
                    and computed_commitment == commitment
                )

            ok, receipts = execute(
                writer, phase, i, 2,
                ["GetBatchReceipts", bid],
                query=True,
                validator=verify_receipts
            )

            f.flush()

            if not ok:
                print("Skipping audit submission.")
                continue

            execute(
                writer, phase, i, 2,
                ["RecordBatchAudit", bid,
                 commitment, "1", "PASS"]
            )

            f.flush()

summaries = []

for operation in OPERATIONS:

    rows = [
        r for r in records
        if r["operation"] == operation
    ]

    values = sorted([
        r["latency_ms"]
        for r in rows if r["success"]
    ])

    summary = {
        "operation": operation,
        "planned_trials": RUNS,
        "attempted_trials": len(rows),
        "successful_trials": len(values),
        "failed_trials": len(rows) - len(values),
        "skipped_trials": RUNS - len(rows),
        "completion_rate_percent":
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

with open(OUT / "summary.json", "w") as f:
    json.dump(summaries, f, indent=4)

print("\n" + "=" * 70)
print("FINAL ALGORITHM 2 BENCHMARK RESULTS")
print("=" * 70)

for summary in summaries:
    print("\n" + summary["operation"])

    for key, value in summary.items():
        if isinstance(value, float):
            print(f"{key:27s}: {value:.4f}")
        else:
            print(f"{key:27s}: {value}")

print("\nResults saved in:", OUT)
