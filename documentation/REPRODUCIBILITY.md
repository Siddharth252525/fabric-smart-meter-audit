# Reproducibility Guide

## Tested Environment

- Ubuntu 24.04.3 LTS
- Hyperledger Fabric 2.5.16
- Go 1.27.5
- Python 3.12.3
- Docker 29.1.2
- Four virtual CPUs
- 7.6 GiB RAM
- 4 GiB swap for final large-scale benchmarks

## Fabric Samples

The experiments used Fabric Samples commit:

5789681b4f4d24e58fa40f19a69f5496892374b6

The network consists of three peer organizations,
one Raft orderer, and LevelDB state databases.

Channel: mychannel
Chaincode: smartmeter
Chaincode version: 1.0
Chaincode sequence: 1

## Deployment

Install the required Fabric binaries, Docker images,
Go dependencies and Fabric Samples.

Start the Fabric test network and add Org3.

The custom deployment script is provided in:

deployment/deployCC3.sh

The script must be executed from the Fabric Samples
test-network directory with its original helper scripts.

The collection configuration is provided in:

chaincode/collections_config.json

## Benchmark Execution

Benchmark scripts are designed to execute from the
Fabric Samples test-network directory.

Copy the benchmark Python scripts into that directory.

Configure the Fabric CLI environment before execution.

The scripts assume an operational three-organization
network and the deployed smartmeter chaincode.

Some benchmarks require an existing active epoch record.
The record identifier and expected values must match
the newly deployed ledger.

## Comparative Benchmark

Pilot execution:

BENCH_MODE=pilot python3 -u benchmark_comparative.py

Full execution:

BENCH_MODE=full python3 -u benchmark_comparative.py

The full comparative benchmark uses 16 workers and
five repetitions per configuration.

Completed benchmark cases can be resumed automatically.

## Figure Regeneration

The figure-generation scripts use the original
benchmark result directory names.

The archived summaries preserve these names.

Copy results/benchmark_results into the working
directory as benchmark_results.

Additional raw measurement files may be required
by some figure-generation scripts.

Run:

python3 generate_research_figures.py
python3 generate_final_four_graphs.py
python3 generate_comparative_graphs.py

## Data Integrity

The final comparative benchmark contains:

- 220 benchmark cases across four operations
- 162,000 successful measured operations
- 161,000 available raw measurement records
- Five repetitions per configuration

One Insert raw CSV containing 1,000 expected records
is unavailable. Its completed summary is retained.

## Limitations

A fresh deployment must generate new cryptographic
identities and ledger state.

The original experimental credentials and private
keys are not distributed.

The repository provides the implementation and
experimental artifacts. Independent clean-environment
reproduction has not yet been verified.

