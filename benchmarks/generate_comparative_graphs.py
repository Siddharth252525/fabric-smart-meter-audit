import json
import csv
import statistics as st
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path("benchmark_results")

OUT = Path("comparative_four_graphs")
OUT.mkdir(exist_ok=True)

COUNTS = [100, 200, 400, 600, 800, 1000]
RATES = [50, 100, 200, 300, 400]

OPERATIONS = [
    "Insert",
    "Query",
    "Update",
    "Revocation"
]

STYLES = {
    "Insert": {
        "color": "#843a91",
        "marker": "s"
    },
    "Query": {
        "color": "#d34b56",
        "marker": "o"
    },
    "Update": {
        "color": "#40864d",
        "marker": "^"
    },
    "Revocation": {
        "color": "#346bb4",
        "marker": "D"
    }
}

plt.rcParams.update({
    "font.family": "DejaVu Serif",
    "font.size": 10,
    "axes.labelsize": 11,
    "axes.titlesize": 11,
    "legend.fontsize": 8,
    "axes.linewidth": 0.8,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "svg.fonttype": "none"
})


def load(folder):
    path = BASE / folder / "summary.json"
    return json.loads(path.read_text())


insert_count = load(
    "transaction_count_e04282817e"
)

insert_rate = (
    load("send_rate_36a1644b69")
    + load("send_rate_95173dcdec")
)

comparative = load("comparative_full")

assert len(insert_count) == 30
assert len(insert_rate) == 25
assert len(comparative) == 165

records = []

for r in insert_count:
    assert r["failed"] == 0
    assert r["batch_closed"]

    records.append({
        "operation": "Insert",
        "experiment": "transaction_count",
        "repetition": r["repetition"],
        "x": r["transaction_count"],
        "transactions": r["transaction_count"],
        "successful": r["successful"],
        "latency_seconds":
            r["mean_latency_ms"] / 1000,
        "throughput": r["throughput_tps"]
    })

for r in insert_rate:
    assert r["failed"] == 0
    assert r["batch_closed"]

    records.append({
        "operation": "Insert",
        "experiment": "send_rate",
        "repetition": r["repetition"],
        "x": r["target_rate_tps"],
        "transactions": r["transactions"],
        "successful": r["successful"],
        "latency_seconds":
            r["mean_end_to_end_ms"] / 1000,
        "throughput": r["throughput_tps"]
    })

for r in comparative:
    assert r["failed"] == 0

    exp = r["experiment"]

    latency = (
        r["mean_cli_latency_ms"]
        if exp == "transaction_count"
        else r["mean_end_to_end_ms"]
    )

    records.append({
        "operation": r["operation"],
        "experiment": exp,
        "repetition": r["repetition"],
        "x": (
            r["transactions"]
            if exp == "transaction_count"
            else r["target_rate_tps"]
        ),
        "transactions": r["transactions"],
        "successful": r["successful"],
        "latency_seconds": latency / 1000,
        "throughput": r["throughput_tps"]
    })

expected = {
    (op, exp, rep, x)
    for op in OPERATIONS
    for rep in range(1, 6)
    for exp, xs in [
        ("transaction_count", COUNTS),
        ("send_rate", RATES)
    ]
    for x in xs
}

actual = {
    (
        r["operation"],
        r["experiment"],
        r["repetition"],
        r["x"]
    )
    for r in records
}

assert len(records) == 220
assert actual == expected
assert sum(
    r["transactions"] for r in records
) == 162000

assert sum(
    r["successful"] for r in records
) == 162000

aggregate = []

for op in OPERATIONS:
    for exp, xs in [
        ("transaction_count", COUNTS),
        ("send_rate", RATES)
    ]:
        for x in xs:

            group = [
                r for r in records
                if r["operation"] == op
                and r["experiment"] == exp
                and r["x"] == x
            ]

            assert len(group) == 5

            latency = [
                r["latency_seconds"]
                for r in group
            ]

            throughput = [
                r["throughput"]
                for r in group
            ]

            aggregate.append({
                "operation": op,
                "experiment": exp,
                "x": x,
                "repetitions": len(group),
                "latency_mean_seconds":
                    st.mean(latency),
                "latency_std_seconds":
                    st.stdev(latency),
                "throughput_mean":
                    st.mean(throughput),
                "throughput_std":
                    st.stdev(throughput)
            })


def save_csv(filename, rows):
    with (OUT / filename).open(
        "w", newline=""
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)


save_csv(
    "All_220_Benchmark_Cases.csv",
    records
)

save_csv(
    "Comparative_Aggregate_Results.csv",
    aggregate
)

(OUT / "Comparative_Aggregate_Results.json").write_text(
    json.dumps(aggregate, indent=2)
)

SPECS = [
    (
        "A",
        "transaction_count",
        "latency",
        "Number of operations",
        "Mean CLI latency (s)",
        "Latency vs Transactions"
    ),
    (
        "B",
        "transaction_count",
        "throughput",
        "Number of operations",
        "Throughput (operations/s)",
        "Throughput vs Transactions"
    ),
    (
        "C",
        "send_rate",
        "latency",
        "Target send rate (requests/s)",
        "Mean end-to-end latency (s)",
        "Latency vs Send Rate"
    ),
    (
        "D",
        "send_rate",
        "throughput",
        "Target send rate (requests/s)",
        "Throughput (operations/s)",
        "Throughput vs Send Rate"
    )
]


def draw(ax, spec, legend=True):

    letter, exp, metric, xlabel, ylabel, title = spec

    xs = (
        COUNTS
        if exp == "transaction_count"
        else RATES
    )

    if metric == "latency":
        mean_key = "latency_mean_seconds"
        std_key = "latency_std_seconds"
    else:
        mean_key = "throughput_mean"
        std_key = "throughput_std"

    for op in OPERATIONS:

        rows = sorted(
            [
                r for r in aggregate
                if r["operation"] == op
                and r["experiment"] == exp
            ],
            key=lambda r: r["x"]
        )

        style = STYLES[op]

        ax.errorbar(
            [r["x"] for r in rows],
            [r[mean_key] for r in rows],
            yerr=[r[std_key] for r in rows],
            color=style["color"],
            marker=style["marker"],
            markersize=4.5,
            linewidth=1.5,
            elinewidth=0.9,
            capsize=2.5,
            label=op
        )

    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_xticks(xs)
    ax.set_ylim(bottom=0)

    ax.grid(
        True,
        linestyle="--",
        linewidth=0.5,
        alpha=0.35
    )

    ax.set_axisbelow(True)

    ax.text(
        0.5, -0.25,
        f"({letter.lower()}) {title}",
        transform=ax.transAxes,
        ha="center",
        va="top",
        fontsize=10
    )

    if legend:
        ax.legend(
            loc="best",
            frameon=True,
            ncol=2
        )


def save_figure(fig, filename):

    for ext in ["png", "pdf", "svg"]:

        fig.savefig(
            OUT / f"{filename}.{ext}",
            dpi=300,
            bbox_inches="tight",
            facecolor="white"
        )


for spec in SPECS:

    letter, exp, metric, _, _, title = spec

    fig, ax = plt.subplots(
        figsize=(6.4, 4.5)
    )

    draw(ax, spec)

    fig.subplots_adjust(bottom=0.25)

    filename = (
        f"Fig_{letter}_Comparative_"
        + title.replace(" ", "_")
    )

    save_figure(fig, filename)

    plt.close(fig)

    rows = [
        r for r in aggregate
        if r["experiment"] == exp
    ]

    save_csv(filename + "_Data.csv", rows)


fig, axes = plt.subplots(
    2, 2,
    figsize=(12, 9)
)

for ax, spec in zip(axes.flat, SPECS):
    draw(ax, spec, legend=False)

handles, labels = axes[0, 0].get_legend_handles_labels()

fig.legend(
    handles,
    labels,
    loc="upper center",
    ncol=4,
    frameon=True,
    bbox_to_anchor=(0.5, 0.98)
)

fig.subplots_adjust(
    left=0.10,
    right=0.97,
    top=0.90,
    bottom=0.15,
    wspace=0.32,
    hspace=0.60
)

fig.text(
    0.5, 0.035,
    "Comparative performance of smart-meter "
    "blockchain operations.\n"
    "Mean +/- sample SD across five repetitions; "
    "16 concurrent CLI workers.",
    ha="center",
    fontsize=10
)

save_figure(
    fig,
    "Combined_Comparative_Four_Graphs"
)

plt.close(fig)

notes = """
COMPARATIVE BENCHMARK METHODOLOGY

Insert: RecordAcceptanceReceipt
Query: ReadEpochRecord
Update: CloseBatch
Revocation: RevokeMeter (logical revocation)

220 benchmark cases.
Five repetitions per configuration.
162,000 successful measured operations
according to benchmark summaries.

Transaction-count latency is CLI latency.
Send-rate latency is end-to-end latency,
including client-side queueing.

Target send rate is the scheduled client-side
offered load, not achieved blockchain TPS.

Query is read-only and uses an existing active
epoch. Update closes prepared one-receipt
batches. Revocation revokes prepared meters
with one epoch each. Insert records receipts
within an open batch.

Prerequisite preparation is excluded from
measured latency and throughput.

Operations use different endorsement and
execution paths. Their comparison represents
operation-specific workloads, not identical
transaction semantics.

Error bars represent sample standard deviation
across five repetition-level means.

All 121,500 comparative raw records verified.
39,500 of 40,500 Insert raw records available.
One Insert send-rate raw CSV containing 1,000
expected records is missing, but its completed
summary is available and retained.

Insert and comparative benchmarks were
performed in separate experimental runs.
No formal security or maximum-capacity
claim is implied by these results.
"""

(OUT / "METHODOLOGY_AND_LIMITATIONS.txt").write_text(
    notes.strip() + "\n"
)

print("=" * 65)
print("COMPARATIVE GRAPH GENERATION COMPLETE")
print("=" * 65)
print("Operations:", len(OPERATIONS))
print("Benchmark cases:", len(records))
print("Measured operations:", sum(
    r["transactions"] for r in records
))
print("Successful operations:", sum(
    r["successful"] for r in records
))
print("Aggregate data points:", len(aggregate))
print("Individual graphs: 4")
print("Combined graph: 1")
print("Formats: PNG, PDF, SVG")
print("Output:", OUT.resolve())

for file in sorted(OUT.iterdir()):
    print(file.name)

print("=" * 65)
