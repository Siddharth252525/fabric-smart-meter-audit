# Blockchain-Based Smart Meter Registration and Batch Auditing

A Hyperledger Fabric implementation of smart-meter
registration, epoch management, logical revocation,
acceptance receipt recording, batch commitment and auditing.

## Architecture

The implementation uses three organizations:

- Org1MSP: System Authority (SA)
- Org2MSP: Data Center (DC)
- Org3MSP: Fog Server (FS)

Private data collections:

- DCReg: Org1 and Org2
- DCVerify: Org2 and Org3

## Implemented Operations

### Algorithm 1

- RegisterMeter
- RegisterEpoch
- ReadEpochRecord
- RevokeMeter

### Algorithm 2

- OpenBatch
- RecordAcceptanceReceipt
- CloseBatch
- GetBatchReceipts
- RecordBatchAudit

## Experimental Results

The final comparative evaluation contains 220 benchmark
cases and 162,000 successful measured operations.

| Operation | Measured | Successful |
|---|---:|---:|
| Insert | 40,500 | 40,500 |
| Query | 40,500 | 40,500 |
| Update | 40,500 | 40,500 |
| Revocation | 40,500 | 40,500 |
| Total | 162,000 | 162,000 |

Each configuration was evaluated using five repetitions
and 16 concurrent CLI workers.

Transaction counts:

100, 200, 400, 600, 800, 1000

Target send rates:

50, 100, 200, 300, 400 requests/second

The additional comparative benchmark contains 121,500
verified raw measurement records and 162,220 prerequisite
writes, excluding measured operations and warm-ups.

## Comparative Performance

![Comparative performance](figures/comparative_four_graphs/Combined_Comparative_Four_Graphs.png)

## Individual Performance

![Individual performance](figures/final_four_graphs/Combined_Four_Graphs.png)

## Repository Structure

- chaincode/: Go smart contracts and collection policies
- deployment/: Custom three-organization deployment script
- benchmarks/: Benchmark and figure-generation scripts
- results/: Experimental summaries
- figures/: Performance graphs and associated CSV data
- documentation/: Experimental methodology and limitations

## Experimental Environment

- Ubuntu 24.04.3 LTS
- Hyperledger Fabric 2.5.16
- Go 1.27.5
- Python 3.12.3
- Docker 29.1.2
- Oracle VirtualBox
- Intel Core Ultra 7 155H
- 4 virtual CPUs
- 7.6 GiB RAM
- LevelDB state database
- Three peer organizations
- Single Raft orderer

The final large-scale benchmarks used an additional
4 GiB swap allocation.

## Data Integrity

All 121,500 comparative raw measurement records passed
the implemented integrity checks.

For the Insert benchmark, 39,500 of 40,500 raw records
are available. One completed run's raw CSV is missing,
but its summary is retained.

No missing measurements have been artificially recreated.

## Limitations

The evaluation uses synthetic smart-meter data.

Target send rate represents scheduled client-side offered
load rather than achieved blockchain submission throughput.

Transaction-count latency measures CLI execution time.
Send-rate latency includes client-side queueing.

Query is read-only. Insert, Update and Revocation use
different ledger operations and endorsement paths.

Prerequisite preparation is excluded from measured
operation latency and throughput.

Revocation is logical revocation, not physical deletion.

The results do not establish formal cryptographic security,
maximum network capacity or multi-orderer fault tolerance.

## Citation and Archival

Release version: v1.0.0

The permanent archival DOI will be added after publication
through Zenodo.

