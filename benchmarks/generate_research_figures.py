import json
from pathlib import Path
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path("benchmark_results")
OUT = Path("publication_results")
OUT.mkdir(exist_ok=True)

plt.rcParams.update({
    "font.family": "DejaVu Serif",
    "font.size": 11,
    "axes.labelsize": 12,
    "axes.titlesize": 12,
    "legend.fontsize": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "svg.fonttype": "none",
    "figure.dpi": 150
})

BLUE = "#2166AC"
ORANGE = "#D6604D"
GREEN = "#238B45"

def load(folder, filename):
    with open(ROOT / folder / filename) as f:
        return json.load(f)

def save(fig, name):
    fig.tight_layout()

    for ext in ["png", "pdf", "svg"]:
        fig.savefig(
            OUT / f"{name}.{ext}",
            dpi=300,
            bbox_inches="tight"
        )

    plt.close(fig)
    print("Generated:", name)

def bar_chart(name, labels, values, ylabel,
              errors=None, color=BLUE):

    fig, ax = plt.subplots(figsize=(7, 4.5))

    ax.bar(
        labels, values,
        yerr=errors,
        capsize=4,
        color=color,
        edgecolor="black",
        linewidth=0.6
    )

    ax.set_ylabel(ylabel)
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)

    if len(labels) > 3:
        plt.setp(
            ax.get_xticklabels(),
            rotation=20,
            ha="right"
        )

    save(fig, name)

def line_chart(name, x, y, xlabel, ylabel,
               errors=None, color=BLUE):

    fig, ax = plt.subplots(figsize=(7, 4.5))

    ax.errorbar(
        x, y,
        yerr=errors,
        marker="o",
        linewidth=1.8,
        capsize=4,
        color=color
    )

    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_xticks(x)
    ax.grid(alpha=0.25)

    save(fig, name)

# Figure 1: Algorithm 1

bar_chart(
    "Fig01_Algorithm1_Latency",
    ["RegisterMeter", "RegisterEpoch", "RevokeMeter"],
    [2473.5807, 2437.5024, 2427.2488],
    "Mean latency (ms)",
    [331.2961, 262.4344, 247.3657]
)

# Figure 2: Epoch read latency

read = pd.read_csv(ROOT / "epoch_read_latency.csv")

if "latency_ms" not in read.columns:
    raise ValueError(
        f"Unexpected read CSV columns: {list(read.columns)}"
    )

if "phase" in read.columns:
    read = read[
        read["phase"].astype(str).str.lower() == "measured"
    ]

if len(read) != 100:
    raise ValueError(
        f"Expected 100 measured reads, found {len(read)}"
    )

values = read["latency_ms"].astype(float)

fig, ax = plt.subplots(figsize=(7, 4.5))

ax.hist(
    values,
    bins=15,
    color=BLUE,
    edgecolor="black",
    alpha=0.85
)

ax.axvline(
    values.mean(),
    color=ORANGE,
    linestyle="--",
    label=f"Mean: {values.mean():.2f} ms"
)

ax.axvline(
    values.median(),
    color=GREEN,
    linestyle=":",
    label=f"Median: {values.median():.2f} ms"
)

ax.set_xlabel("Epoch read latency (ms)")
ax.set_ylabel("Frequency")
ax.legend()
save(fig, "Fig02_Epoch_Read_Distribution")

# Figure 3: Algorithm 2

bar_chart(
    "Fig03_Algorithm2_Latency",
    ["OpenBatch", "RecordReceipt", "CloseBatch",
     "GetReceipts", "RecordAudit"],
    [2701.4199, 2703.8315, 2753.2461,
     417.3431, 2748.9255],
    "Mean latency (ms)",
    [248.7838, 246.4720, 271.6099,
     152.4362, 300.0358]
)

# Figures 4 and 5: Repeated throughput benchmark

tps = load(
    "throughput_0e4e6e853e",
    "aggregate_summary.json"
)

workers = [r["workers"] for r in tps]

line_chart(
    "Fig04_Concurrent_Throughput",
    workers,
    [r["mean_tps"] for r in tps],
    "Concurrent workers",
    "Throughput (transactions/s)",
    [r["std_tps"] for r in tps]
)

line_chart(
    "Fig05_Concurrent_Latency",
    workers,
    [r["mean_latency_ms"] for r in tps],
    "Concurrent workers",
    "Mean latency (ms)",
    color=ORANGE
)

# Figures 6-9: Batch scalability

scale = load(
    "scalability_5b1438da4d",
    "aggregate_summary.json"
)

sizes = [r["batch_size"] for r in scale]

line_chart(
    "Fig06_Batch_Throughput",
    sizes,
    [r["mean_population_tps"] for r in scale],
    "Batch size (receipts)",
    "Throughput (transactions/s)",
    [r["std_population_tps"] for r in scale]
)

fig, ax = plt.subplots(figsize=(7, 4.5))

for key, label, color in [
    ("close_batch_ms", "Batch closure", BLUE),
    ("record_audit_ms", "Audit recording", ORANGE)
]:
    ax.errorbar(
        sizes,
        [r["mean_" + key] for r in scale],
        yerr=[r["std_" + key] for r in scale],
        marker="o",
        capsize=4,
        label=label,
        color=color
    )

ax.set_xlabel("Batch size (receipts)")
ax.set_ylabel("Mean latency (ms)")
ax.set_xticks(sizes)
ax.grid(alpha=0.25)
ax.legend()

save(fig, "Fig07_Batch_Commitment_Audit")

line_chart(
    "Fig08_Offchain_Verification",
    sizes,
    [r["mean_offchain_verification_ms"] for r in scale],
    "Batch size (receipts)",
    "Verification time (ms)",
    [r["std_offchain_verification_ms"] for r in scale],
    GREEN
)

line_chart(
    "Fig09_Retrieval_Payload",
    sizes,
    [r["mean_response_bytes"] / 1024 for r in scale],
    "Batch size (receipts)",
    "Response payload (KiB)",
    [r["std_response_bytes"] / 1024 for r in scale]
)

# Figure 10: Endorsement comparison

endorsement = load(
    "endorsement_ca45b6b6c3",
    "summary.json"
)

bar_chart(
    "Fig10_Endorsement_Comparison",
    ["Two peers", "Three peers"],
    [r["mean_ms"] for r in endorsement],
    "Mean latency (ms)",
    [r["std_ms"] for r in endorsement]
)

# Figures 11 and 12: Resource utilization

resources = load(
    "resources_746fdad2a8",
    "total_summary.json"
)

phases = ["Idle", "Workload", "Post-workload"]

for metric, unit, name in [
    ("cpu_percent", "Docker CPU utilization (%)",
     "Fig11_CPU_Utilization"),
    ("memory_mib", "Container memory (MiB)",
     "Fig12_RAM_Utilization")
]:

    fig, ax = plt.subplots(figsize=(7, 4.5))

    x = np.arange(len(phases))
    width = 0.34

    ax.bar(
        x - width/2,
        [r["mean_total_" + metric] for r in resources],
        width,
        label="Mean",
        color=BLUE,
        edgecolor="black",
        linewidth=0.5
    )

    ax.bar(
        x + width/2,
        [r["peak_total_" + metric] for r in resources],
        width,
        label="Sampled peak",
        color=ORANGE,
        edgecolor="black",
        linewidth=0.5
    )

    ax.set_xticks(x, phases)
    ax.set_ylabel(unit)
    ax.legend()
    ax.grid(axis="y", alpha=0.25)

    save(fig, name)

# Export experimental tables

pd.DataFrame(tps).to_csv(
    OUT / "Table_Throughput.csv", index=False
)

pd.DataFrame(scale).to_csv(
    OUT / "Table_Scalability.csv", index=False
)

pd.DataFrame(endorsement).to_csv(
    OUT / "Table_Endorsement.csv", index=False
)

pd.DataFrame(resources).to_csv(
    OUT / "Table_Resources.csv", index=False
)

pd.DataFrame({
    "operation": [
        "RegisterMeter", "RegisterEpoch",
        "RevokeMeter", "ReadEpochRecord"
    ],
    "measured_trials": [30, 30, 30, 100],
    "successful_trials": [30, 30, 30, 100],
    "mean_ms": [
        2473.5807, 2437.5024,
        2427.2488, 165.1051
    ],
    "std_ms": [
        331.2961, 262.4344,
        247.3657, 46.8487
    ]
}).to_csv(
    OUT / "Table_Algorithm1.csv", index=False
)

pd.DataFrame({
    "operation": [
        "OpenBatch", "RecordAcceptanceReceipt",
        "CloseBatch", "GetBatchReceipts",
        "RecordBatchAudit"
    ],
    "measured_trials": [30] * 5,
    "successful_trials": [30] * 5,
    "mean_ms": [
        2701.4199, 2703.8315, 2753.2461,
        417.3431, 2748.9255
    ],
    "std_ms": [
        248.7838, 246.4720, 271.6099,
        152.4362, 300.0358
    ]
}).to_csv(
    OUT / "Table_Algorithm2.csv", index=False
)

print("\n" + "=" * 65)
print("PUBLICATION FIGURES AND TABLES GENERATED")
print("=" * 65)

for ext in ["png", "pdf", "svg", "csv"]:
    print(
        ext.upper(),
        "files:",
        len(list(OUT.glob("*." + ext)))
    )

print("Output directory:", OUT.resolve())
