import subprocess
import time
import csv
import json
import hashlib
import base64
import statistics
import math
import re
import uuid
from pathlib import Path

RUNS = 30
WARMUP = 3
RUN_ID = uuid.uuid4().hex[:10]

OUT = Path("benchmark_results") / ("algorithm1_" + RUN_ID)
OUT.mkdir(parents=True, exist_ok=False)

def hash_data(*parts):
    return hashlib.sha256(
        json.dumps(
            list(parts),
            separators=(",", ":")
        ).encode()
    ).hexdigest()

def encode(data):
    if not isinstance(data, str):
        data = json.dumps(data, separators=(",", ":"))
    return base64.b64encode(data.encode()).decode()

def get_env(org):
    command = (
        "source scripts/envVar.sh; "
        f"setGlobals {org} >&2; env -0"
    )

    result = subprocess.run(
        ["bash", "-c", command],
        capture_output=True,
        check=True
    )

    env = {}

    for item in result.stdout.split(b"\0"):
        if b"=" in item:
            key, value = item.split(b"=", 1)
            env[key.decode()] = value.decode()

    return env

ENVS = {
    1: get_env(1),
    2: get_env(2)
}

PORTS = {
    1: 7051,
    2: 9051
}

def invoke(org, operation, transient):
    env = ENVS[org]

    command = [
        "peer", "chaincode", "invoke",
        "-o", "localhost:7050",
        "--ordererTLSHostnameOverride",
        "orderer.example.com",
        "--tls",
        "--cafile", env["ORDERER_CA"],
        "-C", "mychannel",
        "-n", "smartmeter",
        "--peerAddresses",
        f"localhost:{PORTS[org]}",
        "--tlsRootCertFiles",
        env[f"PEER0_ORG{org}_CA"],
        "-c", json.dumps({"Args": [operation]}),
        "--transient", json.dumps(transient),
        "--waitForEvent"
    ]

    start = time.perf_counter_ns()

    try:
        result = subprocess.run(
            command,
            env=env,
            capture_output=True,
            text=True,
            timeout=60
        )

        latency = (
            time.perf_counter_ns() - start
        ) / 1e6

        output = result.stdout + result.stderr

        success = (
            result.returncode == 0
            and "committed with status (VALID)" in output
            and "status:200" in output
        )

        match = re.search(
            r"txid \[([a-f0-9]+)\]",
            output
        )

        txid = match.group(1) if match else ""

        return latency, success, txid, output

    except subprocess.TimeoutExpired:
        latency = (
            time.perf_counter_ns() - start
        ) / 1e6
        return latency, False, "", "TIMEOUT"

records = []

def execute(writer, phase, trial, org, operation, transient):

    latency, success, txid, output = invoke(
        org, operation, transient
    )

    writer.writerow([
        RUN_ID,
        phase,
        trial,
        operation,
        org,
        round(latency, 6),
        success,
        txid,
        "" if success else output.strip()
    ])

    with open(OUT / "transactions.log", "a") as log:
        log.write(
            f"\n{phase} {trial} {operation}\n"
            + output + "\n"
        )

    if phase == "measured":
        records.append({
            "operation": operation,
            "latency_ms": latency,
            "success": success
        })

    print(
        f"{phase:8s} | {trial:02d} | "
        f"{operation:15s} | "
        f"{latency:9.3f} ms | "
        f"{'PASS' if success else 'FAIL'}",
        flush=True
    )

    return success

print("=" * 70)
print("ALGORITHM 1 WRITE LATENCY BENCHMARK")
print("Run ID:", RUN_ID)
print("=" * 70)

with open(OUT / "latency.csv", "w", newline="") as f:

    writer = csv.writer(f)

    writer.writerow([
        "run_id",
        "phase",
        "trial",
        "operation",
        "organization",
        "latency_ms",
        "success",
        "txid",
        "error"
    ])

    for phase, count in [
        ("warmup", WARMUP),
        ("measured", RUNS)
    ]:

        for i in range(1, count + 1):

            tag = f"{RUN_ID}_{phase}_{i:03d}"

            pid = "PID_" + tag

            meter = {
                "mid": "SM_" + tag,
                "tid": "TID_" + tag,
                "w": "W_" + tag,
                "vr": "VR_" + tag,
                "pid_reg": pid,
                "m": "M_" + tag,
                "n": "N_" + tag,
                "phi": "PHI_" + tag
            }

            reg_key = hash_data("REG", pid)

            epoch = {
                "reg_key": reg_key,
                "pid": "EPOCH_" + tag,
                "epoch": "1"
            }

            ok = execute(
                writer, phase, i, 1,
                "RegisterMeter",
                {"meter": encode(meter)}
            )

            f.flush()

            if not ok:
                print("Skipping dependent operations.")
                continue

            ok = execute(
                writer, phase, i, 2,
                "RegisterEpoch",
                {"epoch": encode(epoch)}
            )

            f.flush()

            if not ok:
                print("Skipping dependent revocation.")
                continue

            execute(
                writer, phase, i, 2,
                "RevokeMeter",
                {"reg_key": encode(reg_key)}
            )

            f.flush()

summaries = []

for operation in [
    "RegisterMeter",
    "RegisterEpoch",
    "RevokeMeter"
]:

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
print("FINAL ALGORITHM 1 BENCHMARK RESULTS")
print("=" * 70)

for summary in summaries:
    print("\n" + summary["operation"])

    for key, value in summary.items():
        if isinstance(value, float):
            print(f"{key:27s}: {value:.4f}")
        else:
            print(f"{key:27s}: {value}")

print("\nResults saved in:", OUT)
