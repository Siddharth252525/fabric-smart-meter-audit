import subprocess
import time
import csv
import json
import hashlib
import statistics
import uuid
import re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

SIZES = [10, 50, 100, 250, 500]
REPETITIONS = 3
WORKERS = 16

RUN_ID = uuid.uuid4().hex[:10]

OUT = Path("benchmark_results") / ("scalability_" + RUN_ID)
OUT.mkdir(parents=True, exist_ok=False)

def hash_data(*parts):
    return hashlib.sha256(
        json.dumps(
            list(parts),
            separators=(",", ":")
        ).encode()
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

def execute(org, args, query=False):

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
        for peer_org, port in [
            (1, 7051),
            (2, 9051),
            (3, 11051)
        ]:
            command += [
                "--peerAddresses", f"localhost:{port}",
                "--tlsRootCertFiles",
                env[f"PEER0_ORG{peer_org}_CA"]
            ]

    command += [
        "-c", json.dumps({"Args": args})
    ]

    if not query:
        command += ["--waitForEvent"]

    start = time.perf_counter_ns()

    try:
        result = subprocess.run(
            command,
            env=env,
            capture_output=True,
            text=True,
            timeout=120
        )

        latency = (
            time.perf_counter_ns() - start
        ) / 1e6

        output = result.stdout + result.stderr

        if query:
            success = result.returncode == 0
        else:
            success = (
                result.returncode == 0
                and output.count(
                    "committed with status (VALID)"
                ) >= 3
                and "status:200" in output
            )

        return latency, success, result.stdout, output

    except subprocess.TimeoutExpired:
        latency = (
            time.perf_counter_ns() - start
        ) / 1e6

        return latency, False, "", "TIMEOUT"

def submit_receipt(bid, i):

    u = f"U_{bid}_{i:05d}"
    v = f"V_{bid}_{i:05d}"

    digest = hash_data("ITEM", u, v)

    latency, success, _, output = execute(
        3,
        ["RecordAcceptanceReceipt",
         bid, u, v, digest]
    )

    match = re.search(
        r"txid \[([a-f0-9]+)\]", output
    )

    return {
        "trial": i,
        "digest": digest,
        "latency_ms": latency,
        "success": success,
        "txid": match.group(1) if match else "",
        "output": output
    }

def verify_receipts(receipts, bid, size, commitment):

    if not isinstance(receipts, list):
        return False

    if len(receipts) != size:
        return False

    digests = []

    for r in receipts:

        if r["bid"] != bid:
            return False

        if r["status"] != "ACCEPTED":
            return False

        computed = hash_data(
            "ITEM", r["u"], r["v"]
        )

        if computed != r["digest"]:
            return False

        digests.append(computed)

    if len(set(digests)) != size:
        return False

    computed_commitment = hash_data(
        "BATCH", bid, str(size),
        json.dumps(
            sorted(digests),
            separators=(",", ":")
        )
    )

    return computed_commitment == commitment

rows = []

def save_results():

    with open(OUT / "summary.json", "w") as f:
        json.dump(rows, f, indent=4)

    if rows:
        fields = list(dict.fromkeys(
            k for row in rows for k in row
        ))

        with open(
            OUT / "summary.csv", "w", newline=""
        ) as f:
            writer = csv.DictWriter(
                f, fieldnames=fields
            )
            writer.writeheader()
            writer.writerows(rows)

def log_output(label, output):

    with open(OUT / "transactions.log", "a") as f:
        f.write(f"\n{label}\n{output}\n")

print("=" * 75)
print("BATCH SCALABILITY BENCHMARK")
print("Run ID:", RUN_ID)
print("Concurrent workers:", WORKERS)
print("=" * 75)

with open(
    OUT / "receipt_transactions.csv",
    "w", newline=""
) as receipt_file:

    receipt_writer = csv.writer(receipt_file)

    receipt_writer.writerow([
        "batch_size", "repetition", "batch_id",
        "trial", "digest", "latency_ms",
        "success", "txid", "error"
    ])

    for rep in range(1, REPETITIONS + 1):

        for size in SIZES:

            bid = f"SCALE_{RUN_ID}_{rep}_{size}"

            print(
                f"\nRepetition {rep} | Batch size {size}",
                flush=True
            )

            row = {
                "batch_size": size,
                "repetition": rep,
                "batch_id": bid,
                "workers": WORKERS,
                "status": "INCOMPLETE"
            }

            latency, ok, _, output = execute(
                3, ["OpenBatch", bid]
            )

            log_output(bid + " OpenBatch", output)

            row["open_batch_ms"] = latency
            row["open_success"] = ok

            if not ok:
                row["status"] = "OPEN_FAILED"
                rows.append(row)
                save_results()
                print("OpenBatch failed:", output)
                continue

            print("Populating receipts...", flush=True)

            start = time.perf_counter()

            with ThreadPoolExecutor(
                max_workers=WORKERS
            ) as executor:

                futures = [
                    executor.submit(
                        submit_receipt, bid, i
                    )
                    for i in range(1, size + 1)
                ]

                results = [
                    f.result() for f in futures
                ]

            elapsed = time.perf_counter() - start

            for r in results:

                receipt_writer.writerow([
                    size, rep, bid, r["trial"],
                    r["digest"], r["latency_ms"],
                    r["success"], r["txid"],
                    "" if r["success"] else r["output"]
                ])

                log_output(
                    f"{bid} receipt {r['trial']}",
                    r["output"]
                )

            receipt_file.flush()

            successful = sum(
                r["success"] for r in results
            )

            row.update({
                "receipts_submitted": size,
                "receipts_successful": successful,
                "receipts_failed": size - successful,
                "population_seconds": elapsed,
                "population_tps": successful / elapsed
            })

            print(
                f"Receipts: {successful}/{size} | "
                f"Time: {elapsed:.3f} s | "
                f"TPS: {successful / elapsed:.4f}",
                flush=True
            )

            if successful != size:

                row["status"] = "POPULATION_FAILED"
                rows.append(row)
                save_results()

                print("Batch left open for investigation.")
                continue

            digests = sorted(
                r["digest"] for r in results
            )

            commitment = hash_data(
                "BATCH", bid, str(size),
                json.dumps(
                    digests, separators=(",", ":")
                )
            )

            latency, ok, _, output = execute(
                3,
                ["CloseBatch", bid,
                 str(size), commitment]
            )

            log_output(bid + " CloseBatch", output)

            row["close_batch_ms"] = latency
            row["close_success"] = ok

            print(
                f"CloseBatch: {latency:.3f} ms | "
                f"{'PASS' if ok else 'FAIL'}",
                flush=True
            )

            if not ok:
                row["status"] = "CLOSE_FAILED"
                rows.append(row)
                save_results()
                continue

            latency, ok, payload, output = execute(
                2,
                ["GetBatchReceipts", bid],
                query=True
            )

            log_output(bid + " GetBatchReceipts", output)

            row["get_receipts_ms"] = latency
            row["query_success"] = ok

            if not ok:
                row["status"] = "QUERY_FAILED"
                rows.append(row)
                save_results()
                continue

            row["response_bytes"] = len(
                payload.encode()
            )

            print(
                f"GetBatchReceipts: {latency:.3f} ms",
                flush=True
            )

            start = time.perf_counter_ns()

            try:
                receipts = json.loads(payload)

                verified = verify_receipts(
                    receipts, bid, size, commitment
                )

            except (ValueError, TypeError, KeyError):
                verified = False

            verification_ms = (
                time.perf_counter_ns() - start
            ) / 1e6

            row["offchain_verification_ms"] = (
                verification_ms
            )

            row["verification_success"] = verified

            print(
                f"Off-chain verification: "
                f"{verification_ms:.3f} ms | "
                f"{'PASS' if verified else 'FAIL'}",
                flush=True
            )

            if not verified:
                row["status"] = "VERIFICATION_FAILED"
                rows.append(row)
                save_results()
                continue

            with open(
                OUT / f"{bid}_receipts.json", "w"
            ) as f:
                json.dump(receipts, f, indent=2)

            latency, ok, _, output = execute(
                2,
                ["RecordBatchAudit", bid,
                 commitment, str(size), "PASS"]
            )

            log_output(
                bid + " RecordBatchAudit", output
            )

            row["record_audit_ms"] = latency
            row["audit_success"] = ok

            row["status"] = (
                "PASS" if ok else "AUDIT_FAILED"
            )

            print(
                f"RecordBatchAudit: {latency:.3f} ms | "
                f"{'PASS' if ok else 'FAIL'}",
                flush=True
            )

            rows.append(row)
            save_results()

            time.sleep(2)

print("\n" + "=" * 75)
print("AGGREGATE SCALABILITY RESULTS")
print("=" * 75)

aggregate = []

metrics = [
    "open_batch_ms",
    "population_seconds",
    "population_tps",
    "close_batch_ms",
    "get_receipts_ms",
    "offchain_verification_ms",
    "record_audit_ms",
    "response_bytes"
]

for size in SIZES:

    group = [
        r for r in rows
        if r["batch_size"] == size
    ]

    valid = [
        r for r in group
        if r["status"] == "PASS"
    ]

    summary = {
        "batch_size": size,
        "planned_repetitions": REPETITIONS,
        "successful_repetitions": len(valid),
        "receipts_successful": sum(
            r.get("receipts_successful", 0)
            for r in group
        )
    }

    for metric in metrics:

        values = [
            r[metric] for r in valid
            if metric in r
        ]

        if values:
            summary["mean_" + metric] = (
                statistics.mean(values)
            )

            summary["std_" + metric] = (
                statistics.stdev(values)
                if len(values) > 1 else 0
            )

    aggregate.append(summary)

    print(f"\nBatch size: {size}")

    for k, v in summary.items():
        if isinstance(v, float):
            print(f"{k:35s}: {v:.4f}")
        else:
            print(f"{k:35s}: {v}")

with open(
    OUT / "aggregate_summary.json", "w"
) as f:
    json.dump(aggregate, f, indent=4)

fields = list(dict.fromkeys(
    k for row in aggregate for k in row
))

with open(
    OUT / "aggregate_summary.csv",
    "w", newline=""
) as f:
    writer = csv.DictWriter(
        f, fieldnames=fields
    )
    writer.writeheader()
    writer.writerows(aggregate)

print("\nResults saved in:", OUT)
