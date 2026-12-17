import subprocess
import time
import csv
import json
import statistics
import uuid
import os
from pathlib import Path

RUN_ID = uuid.uuid4().hex[:10]

OUT = Path("benchmark_results") / ("resources_" + RUN_ID)
OUT.mkdir(parents=True, exist_ok=False)

INTERVAL = 2
IDLE_SAMPLES = 10

records = []

def memory_mib(value):

    value = value.strip().replace(" ", "")

    units = {
        "GiB": 1024,
        "MiB": 1,
        "KiB": 1 / 1024,
        "GB": 1000**3 / 1024**2,
        "MB": 1000**2 / 1024**2,
        "kB": 1000 / 1024**2,
        "B": 1 / 1024**2
    }

    for unit, factor in units.items():
        if value.endswith(unit):
            return float(
                value[:-len(unit)]
            ) * factor

    raise ValueError(value)

def sample(phase, writer):

    result = subprocess.run(
        [
            "docker", "stats", "--no-stream",
            "--format", "{{json .}}"
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True
    )

    timestamp = time.time()

    snapshot = []

    for line in result.stdout.splitlines():

        if not line.strip():
            continue

        item = json.loads(line)

        name = item["Name"]

        cpu = float(
            item["CPUPerc"].replace("%", "")
        )

        memory = memory_mib(
            item["MemUsage"].split("/")[0]
        )

        memory_percent = float(
            item["MemPerc"].replace("%", "")
        )

        row = {
            "phase": phase,
            "timestamp": timestamp,
            "container": name,
            "cpu_percent": cpu,
            "memory_mib": memory,
            "memory_percent": memory_percent
        }

        records.append(row)
        snapshot.append(row)

        writer.writerow([
            phase, timestamp, name,
            cpu, memory, memory_percent
        ])

    print(
        f"{phase:8s} | "
        f"Containers: {len(snapshot):2d} | "
        f"CPU: {sum(r['cpu_percent'] for r in snapshot):8.2f}% | "
        f"RAM: {sum(r['memory_mib'] for r in snapshot):8.2f} MiB",
        flush=True
    )

print("=" * 75)
print("RESOURCE UTILIZATION BENCHMARK")
print("Run ID:", RUN_ID)
print("=" * 75)

with open(
    OUT / "resource_samples.csv",
    "w", newline=""
) as f:

    writer = csv.writer(f)

    writer.writerow([
        "phase", "timestamp", "container",
        "cpu_percent", "memory_mib",
        "memory_percent"
    ])

    print("\nPHASE 1: IDLE BASELINE\n")

    for i in range(IDLE_SAMPLES):
        sample("idle", writer)
        f.flush()
        time.sleep(INTERVAL)

    print("\nPHASE 2: TRANSACTION WORKLOAD\n")

    env = os.environ.copy()
    env["BENCH_REPS"] = "1"

    with open(
        OUT / "workload.log", "w"
    ) as workload_log:

        process = subprocess.Popen(
            ["python3", "benchmark_throughput.py"],
            env=env,
            stdout=workload_log,
            stderr=subprocess.STDOUT
        )

        try:

            while process.poll() is None:

                sample("workload", writer)
                f.flush()
                time.sleep(INTERVAL)

        finally:

            if process.poll() is None:
                process.terminate()

            returncode = process.wait()

    print("Workload exit code:", returncode)

    print("\nPHASE 3: POST-WORKLOAD BASELINE\n")

    for i in range(5):
        sample("post", writer)
        f.flush()
        time.sleep(INTERVAL)

summaries = []

print("\n" + "=" * 75)
print("RESOURCE UTILIZATION SUMMARY")
print("=" * 75)

for phase in ["idle", "workload", "post"]:

    group = [
        r for r in records
        if r["phase"] == phase
    ]

    containers = sorted({
        r["container"] for r in group
    })

    for name in containers:

        items = [
            r for r in group
            if r["container"] == name
        ]

        cpu = [
            r["cpu_percent"] for r in items
        ]

        memory = [
            r["memory_mib"] for r in items
        ]

        summaries.append({
            "phase": phase,
            "container": name,
            "samples": len(items),
            "mean_cpu_percent":
                statistics.mean(cpu),
            "peak_cpu_percent": max(cpu),
            "mean_memory_mib":
                statistics.mean(memory),
            "peak_memory_mib": max(memory)
        })

totals = []

for phase in ["idle", "workload", "post"]:

    group = [
        r for r in records
        if r["phase"] == phase
    ]

    timestamps = sorted({
        r["timestamp"] for r in group
    })

    cpu_totals = []
    memory_totals = []

    for ts in timestamps:

        snapshot = [
            r for r in group
            if r["timestamp"] == ts
        ]

        cpu_totals.append(sum(
            r["cpu_percent"] for r in snapshot
        ))

        memory_totals.append(sum(
            r["memory_mib"] for r in snapshot
        ))

    if not timestamps:
        continue

    row = {
        "phase": phase,
        "samples": len(timestamps),
        "mean_total_cpu_percent":
            statistics.mean(cpu_totals),
        "peak_total_cpu_percent":
            max(cpu_totals),
        "mean_total_memory_mib":
            statistics.mean(memory_totals),
        "peak_total_memory_mib":
            max(memory_totals)
    }

    totals.append(row)

    print(f"\nPhase: {phase}")

    for k, v in row.items():
        if isinstance(v, float):
            print(f"{k:30s}: {v:.4f}")
        else:
            print(f"{k:30s}: {v}")

with open(
    OUT / "container_summary.json", "w"
) as f:
    json.dump(summaries, f, indent=4)

with open(
    OUT / "total_summary.json", "w"
) as f:
    json.dump(totals, f, indent=4)

for filename, rows in [
    ("container_summary.csv", summaries),
    ("total_summary.csv", totals)
]:

    if rows:

        with open(
            OUT / filename, "w", newline=""
        ) as f:

            writer = csv.DictWriter(
                f, fieldnames=list(rows[0])
            )

            writer.writeheader()
            writer.writerows(rows)

print("\nResults saved in:", OUT)
print("Workload exit code:", returncode)
