import json
import csv
import statistics as st
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path("benchmark_results")
OUT = Path("final_four_graphs")
OUT.mkdir(exist_ok=True)

def load(folder):
    return json.loads(
        (ROOT / folder / "summary.json").read_text()
    )

rates = (
    load("send_rate_36a1644b69")
    + load("send_rate_95173dcdec")
)

counts = load("transaction_count_e04282817e")

RATE_VALUES = [50, 100, 200, 300, 400]
COUNT_VALUES = [100, 200, 400, 600, 800, 1000]

assert len(rates) == 25
assert len(counts) == 30

assert {
    (r["repetition"], r["target_rate_tps"])
    for r in rates
} == {
    (rep, rate)
    for rep in range(1, 6)
    for rate in RATE_VALUES
}

assert {
    (r["repetition"], r["transaction_count"])
    for r in counts
} == {
    (rep, count)
    for rep in range(1, 6)
    for count in COUNT_VALUES
}

for r in rates:
    assert r["transactions"] == 1000
    assert r["successful"] == 1000
    assert r["failed"] == 0
    assert r["workers"] == 16
    assert r["batch_closed"]

for r in counts:
    assert r["submitted"] == r["transaction_count"]
    assert r["successful"] == r["submitted"]
    assert r["failed"] == 0
    assert r["workers"] == 16
    assert r["batch_closed"]

plt.rcParams.update({
    "font.family": "DejaVu Serif",
    "font.size": 11,
    "axes.labelsize": 12,
    "axes.titlesize": 12,
    "axes.linewidth": 1.0,
    "savefig.dpi": 300,
    "pdf.fonttype": 42,
    "svg.fonttype": "none"
})

def aggregate(rows, group, values, metric, scale=1):
    result = []

    for x in values:
        samples = [
            r[metric] / scale
            for r in rows
            if r[group] == x
        ]

        assert len(samples) == 5

        result.append({
            "x": x,
            "mean": st.mean(samples),
            "std": st.stdev(samples),
            "repetitions": len(samples)
        })

    return result

specs = [
    (
        "Fig_A_Latency_vs_Transactions",
        "(a) Latency vs Transactions",
        "Number of transactions",
        "Mean CLI latency (s)",
        aggregate(
            counts, "transaction_count",
            COUNT_VALUES, "mean_latency_ms", 1000
        ),
        "#2457A7"
    ),
    (
        "Fig_B_Throughput_vs_Transactions",
        "(b) Throughput vs Transactions",
        "Number of transactions",
        "Achieved throughput (TPS)",
        aggregate(
            counts, "transaction_count",
            COUNT_VALUES, "throughput_tps"
        ),
        "#187A58"
    ),
    (
        "Fig_C_Latency_vs_Send_Rate",
        "(c) Latency vs Send Rate",
        "Target offered load (TPS)",
        "Mean end-to-end latency (s)",
        aggregate(
            rates, "target_rate_tps",
            RATE_VALUES, "mean_end_to_end_ms", 1000
        ),
        "#B34B35"
    ),
    (
        "Fig_D_Throughput_vs_Send_Rate",
        "(d) Throughput vs Send Rate",
        "Target offered load (TPS)",
        "Achieved throughput (TPS)",
        aggregate(
            rates, "target_rate_tps",
            RATE_VALUES, "throughput_tps"
        ),
        "#7047A8"
    )
]

def draw(ax, spec):
    name, title, xlabel, ylabel, data, color = spec

    x = [r["x"] for r in data]
    y = [r["mean"] for r in data]
    err = [r["std"] for r in data]

    ax.errorbar(
        x, y, yerr=err,
        color=color,
        marker="o",
        markersize=6,
        linewidth=1.8,
        capsize=4,
        elinewidth=1.2,
        label="Mean +/- SD (n=5)"
    )

    ax.set_title(title, fontweight="bold")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_xticks(x)
    ax.set_ylim(bottom=0)
    ax.grid(True, linestyle="--", alpha=0.25)
    ax.legend(loc="best", fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

for spec in specs:
    name = spec[0]
    data = spec[4]

    fig, ax = plt.subplots(figsize=(7, 4.8))
    draw(ax, spec)
    fig.tight_layout()

    for ext in ["png", "pdf", "svg"]:
        fig.savefig(
            OUT / f"{name}.{ext}",
            bbox_inches="tight",
            dpi=300
        )

    plt.close(fig)

    with (OUT / f"{name}.csv").open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["x", "mean", "std", "repetitions"]
        )
        writer.writeheader()
        writer.writerows(data)

    print("\n" + spec[1])
    for r in data:
        print(
            f'{r["x"]:>5} | '
            f'Mean: {r["mean"]:.4f} | '
            f'SD: {r["std"]:.4f}'
        )

fig, axes = plt.subplots(2, 2, figsize=(14, 10))

for ax, spec in zip(axes.flat, specs):
    draw(ax, spec)

fig.tight_layout(pad=2.5)

for ext in ["png", "pdf", "svg"]:
    fig.savefig(
        OUT / f"Combined_Four_Graphs.{ext}",
        bbox_inches="tight",
        dpi=300
    )

plt.close(fig)

for name, rows in [
    ("Combined_Send_Rate_Summary", rates),
    ("Transaction_Count_Summary", counts)
]:
    (OUT / f"{name}.json").write_text(
        json.dumps(rows, indent=2)
    )

    with (OUT / f"{name}.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

(OUT / "DATA_INTEGRITY_NOTE.txt").write_text(
    "All 55 benchmark summaries are available.\n"
    "40500 measured transactions reported successful.\n"
    "All 55 batches reported closed.\n"
    "39500 individual transaction CSV records available.\n"
    "Missing raw CSV: RATE_36a1644b69_3_50.csv\n"
    "The original aggregate summary is retained.\n"
    "No missing measurements were fabricated.\n"
    "Send-rate experiments span a VM restart.\n"
    "Send rate means target client-side offered load,\n"
    "not achieved blockchain submission rate.\n"
    "Transaction-count latency excludes executor queueing.\n"
    "Send-rate end-to-end latency includes queueing.\n"
    "Error bars represent sample SD across five runs.\n"
)

print("\n" + "=" * 60)
print("ALL FOUR GRAPHS GENERATED SUCCESSFULLY")
print("Output:", OUT.resolve())
print("Files generated:", len(list(OUT.iterdir())))
print("=" * 60)
