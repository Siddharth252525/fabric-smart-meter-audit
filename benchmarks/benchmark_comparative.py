import os
import csv
import json
import time
import uuid
import re
import base64
import hashlib
import statistics as st
import subprocess

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

MODE = os.getenv("BENCH_MODE", "pilot")
assert MODE in ("pilot", "full")

WORKERS = 16
REPS = 1 if MODE == "pilot" else 5

COUNTS = [100] if MODE == "pilot" else [
    100, 200, 400, 600, 800, 1000
]

RATES = [100] if MODE == "pilot" else [
    50, 100, 200, 300, 400
]

RATE_TX = 100 if MODE == "pilot" else 1000

OPERATIONS = [
    "Query",
    "Update",
    "Revocation"
]

OUT = Path("benchmark_results") / (
    "comparative_" + MODE
)

OUT.mkdir(parents=True, exist_ok=True)

INDEX = (
    "0e2d6c5d51999a025d12cd7bd2d59b1430"
    "f2af0221e6b32184e4dec26864d3b7"
)

EXPECTED = {
    "m": "M_PRIV001",
    "n": "N_PRIV001",
    "phi": "PHI_PRIV001",
    "epoch": "1",
    "status": "ACTIVE"
}

PORTS = {1: 7051, 2: 9051, 3: 11051}


def hash_data(*parts):
    return hashlib.sha256(
        json.dumps(
            list(parts),
            separators=(",", ":")
        ).encode()
    ).hexdigest()


def encode(data):
    if not isinstance(data, str):
        data = json.dumps(
            data, separators=(",", ":")
        )
    return base64.b64encode(
        data.encode()
    ).decode()


def get_env(org):
    result = subprocess.run(
        [
            "bash", "-c",
            f"source scripts/envVar.sh; "
            f"setGlobals {org} >&2; env -0"
        ],
        capture_output=True,
        check=True
    )

    return {
        k.decode(): v.decode()
        for item in result.stdout.split(b"\0")
        if b"=" in item
        for k, v in [item.split(b"=", 1)]
    }


ENVS = {
    org: get_env(org)
    for org in [1, 2, 3]
}


def execute(org, args, peers=None,
            transient=None, query=False):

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
        for p in peers:
            command += [
                "--peerAddresses",
                f"localhost:{PORTS[p]}",
                "--tlsRootCertFiles",
                env[f"PEER0_ORG{p}_CA"]
            ]

    command += [
        "-c", json.dumps({"Args": args})
    ]

    if transient is not None:
        command += [
            "--transient",
            json.dumps(transient)
        ]

    if not query:
        command += ["--waitForEvent"]

    start = time.perf_counter()

    try:
        result = subprocess.run(
            command,
            env=env,
            capture_output=True,
            text=True,
            timeout=90
        )

        end = time.perf_counter()

        output = result.stdout + result.stderr

        if query:
            try:
                success = (
                    result.returncode == 0
                    and json.loads(result.stdout)
                    == EXPECTED
                )
            except ValueError:
                success = False
        else:
            success = (
                result.returncode == 0
                and output.count(
                    "committed with status (VALID)"
                ) >= len(peers)
                and "status:200" in output
            )

        match = re.search(
            r"txid \[([a-f0-9]+)\]",
            output
        )

        txid = match.group(1) if match else ""

    except subprocess.TimeoutExpired:
        end = time.perf_counter()
        success = False
        txid = ""
        output = "TIMEOUT"

    return {
        "function": args[0],
        "success": success,
        "latency_ms": (end-start)*1000,
        "txid": txid,
        "output": output
    }


def save_json(path, data):
    tmp = path.with_suffix(".tmp")

    with tmp.open("w") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())

    os.replace(tmp, path)

    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_csv(path, rows):
    if not rows:
        return

    tmp = path.with_suffix(".tmp")

    with tmp.open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)
        f.flush()
        os.fsync(f.fileno())

    os.replace(tmp, path)

    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def prepare(operation, tag):

    records = []

    def checked(result):
        records.append(result)
        return result["success"]

    if operation == "Query":
        task = {
            "org": 2,
            "args": ["ReadEpochRecord", INDEX],
            "query": True
        }

        return task, records

    if operation == "Update":

        bid = "CMP_" + tag
        u = "U_" + bid
        v = "V_" + bid

        digest = hash_data("ITEM", u, v)

        commitment = hash_data(
            "BATCH", bid, "1",
            json.dumps(
                [digest],
                separators=(",", ":")
            )
        )

        if not checked(execute(
            3, ["OpenBatch", bid],
            peers=[1, 2, 3]
        )):
            return None, records

        if not checked(execute(
            3,
            ["RecordAcceptanceReceipt",
             bid, u, v, digest],
            peers=[1, 2, 3]
        )):
            return None, records

        task = {
            "org": 3,
            "args": [
                "CloseBatch", bid,
                "1", commitment
            ],
            "peers": [1, 2, 3]
        }

        return task, records

    if operation == "Revocation":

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

        if not checked(execute(
            1, ["RegisterMeter"],
            peers=[1],
            transient={"meter": encode(meter)}
        )):
            return None, records

        if not checked(execute(
            2, ["RegisterEpoch"],
            peers=[2],
            transient={"epoch": encode(epoch)}
        )):
            return None, records

        task = {
            "org": 2,
            "args": ["RevokeMeter"],
            "peers": [2],
            "transient": {
                "reg_key": encode(reg_key)
            }
        }

        return task, records

    raise ValueError(operation)


def measured(task, trial, scheduled, queued):

    started = time.perf_counter()
    result = execute(**task)
    finished = time.perf_counter()

    result.update({
        "trial": trial,
        "scheduled": scheduled,
        "queued": queued,
        "started": started,
        "finished": finished,
        "queue_delay_ms":
            (started-queued)*1000,
        "end_to_end_ms":
            (finished-scheduled)*1000
    })

    return result


def run_case(operation, experiment,
             rep, n, rate=None):

    x = n if rate is None else rate

    key = (
        f"{operation}_{experiment}"
        f"_rep{rep}_{x}"
    )

    summary_path = OUT / f"{key}_summary.json"

    if summary_path.exists():

        old = json.loads(
            summary_path.read_text()
        )

        raw = OUT / old["raw_file"]

        if raw.exists() and raw.stat().st_size > 0:
            print("Skipping completed:", key)
            return old

        raise RuntimeError(
            "Summary exists but raw data missing: "
            + key
        )

    attempt = uuid.uuid4().hex[:10]

    prefix = f"{key}_{attempt}"

    print("\n" + "="*65)
    print("CASE:", key)
    print("Attempt:", attempt)
    print("Operations:", n)
    print("Preparing ledger state...", flush=True)

    setup_start = time.perf_counter()

    with ThreadPoolExecutor(
        max_workers=WORKERS
    ) as pool:

        futures = [
            pool.submit(
                prepare,
                operation,
                f"{attempt}_{i:05d}"
            )
            for i in range(n+1)
        ]

        prepared = [
            f.result() for f in futures
        ]

    setup_seconds = (
        time.perf_counter()-setup_start
    )

    setup_rows = [
        dict(trial=i, **record)
        for i, (_, records) in enumerate(prepared)
        for record in records
    ]

    if setup_rows:
        save_csv(
            OUT / f"{prefix}_setup.csv",
            setup_rows
        )

    tasks = [task for task, _ in prepared]

    if any(task is None for task in tasks):
        raise RuntimeError(
            "Prerequisite setup failed. "
            "See setup CSV. "
            "Measured case not started."
        )

    print(
        f"Setup complete: {setup_seconds:.2f}s",
        flush=True
    )

    warmup = execute(**tasks[0])

    save_json(
        OUT / f"{prefix}_warmup.json",
        warmup
    )

    if not warmup["success"]:
        raise RuntimeError("Warm-up failed")

    print("Starting measured workload...", flush=True)

    with ThreadPoolExecutor(
        max_workers=WORKERS
    ) as pool:

        futures = []
        start = time.perf_counter()

        for i, task in enumerate(tasks[1:], 1):

            if rate is None:
                scheduled = time.perf_counter()
            else:
                scheduled = start + (i-1)/rate

                remaining = (
                    scheduled-time.perf_counter()
                )

                if remaining > 0:
                    time.sleep(remaining)

            queued = time.perf_counter()

            futures.append(
                pool.submit(
                    measured, task, i,
                    scheduled, queued
                )
            )

        dispatch_end = time.perf_counter()

        results = [
            f.result() for f in futures
        ]

    elapsed = (
        max(r["finished"] for r in results)
        - start
    )

    good = [
        r for r in results if r["success"]
    ]

    raw_file = f"{prefix}_raw.csv"

    save_csv(OUT / raw_file, results)

    def mean(field):
        return (
            st.mean(r[field] for r in good)
            if good else None
        )

    starts = [r["started"] for r in results]
    span = max(starts)-min(starts)

    summary = {
        "operation": operation,
        "experiment": experiment,
        "repetition": rep,
        "transactions": n,
        "target_rate_tps": rate,
        "workers": WORKERS,
        "successful": len(good),
        "failed": n-len(good),
        "elapsed_seconds": elapsed,
        "throughput_tps": len(good)/elapsed,
        "mean_cli_latency_ms":
            mean("latency_ms"),
        "mean_end_to_end_ms":
            mean("end_to_end_ms"),
        "mean_queue_delay_ms":
            mean("queue_delay_ms"),
        "queue_dispatch_tps":
            n/(dispatch_end-start),
        "cli_start_rate_tps":
            (n-1)/span if span > 0 else None,
        "setup_seconds": setup_seconds,
        "setup_transactions": len(setup_rows),
        "raw_file": raw_file,
        "attempt_id": attempt
    }

    save_json(summary_path, summary)

    print(
        json.dumps(summary, indent=2),
        flush=True
    )

    time.sleep(3)

    return summary


print("="*65)
print("COMPARATIVE OPERATION BENCHMARK")
print("Mode:", MODE)
print("Workers:", WORKERS)
print("Output:", OUT)
print("="*65)

summaries = []

for operation in OPERATIONS:

    for rep in range(1, REPS+1):

        for n in COUNTS:

            summaries.append(
                run_case(
                    operation,
                    "transaction_count",
                    rep, n
                )
            )

            save_json(
                OUT / "summary.json",
                summaries
            )

        for rate in RATES:

            summaries.append(
                run_case(
                    operation,
                    "send_rate",
                    rep, RATE_TX, rate
                )
            )

            save_json(
                OUT / "summary.json",
                summaries
            )

save_csv(
    OUT / "summary.csv",
    summaries
)

print("\n" + "="*65)
print("BENCHMARK COMPLETE")
print("Cases:", len(summaries))
print("Measured:", sum(
    r["transactions"] for r in summaries
))
print("Successful:", sum(
    r["successful"] for r in summaries
))
print("Failed:", sum(
    r["failed"] for r in summaries
))
print("Results:", OUT.resolve())
print("="*65)
