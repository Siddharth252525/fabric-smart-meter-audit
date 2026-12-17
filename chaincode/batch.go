package main

import (
	"encoding/json"
	"fmt"
	"sort"
	"strconv"
	"time"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

type BatchRecord struct {
	BID        string `json:"bid"`
	FSID       string `json:"fs_id"`
	Status     string `json:"status"`
	Count      int    `json:"count"`
	Commitment string `json:"commitment"`
	Timestamp  string `json:"timestamp"`
}

type Receipt struct {
	BID       string `json:"bid"`
	U         string `json:"u"`
	V         string `json:"v"`
	Digest    string `json:"digest"`
	Status    string `json:"status"`
	FSID      string `json:"fs_id"`
	Timestamp string `json:"timestamp"`
}

type AuditRecord struct {
	BID        string `json:"bid"`
	Commitment string `json:"commitment"`
	Count      int    `json:"count"`
	Result     string `json:"result"`
	Timestamp  string `json:"timestamp"`
}

func txTime(ctx contractapi.TransactionContextInterface) (string, error) {
	ts, err := ctx.GetStub().GetTxTimestamp()
	if err != nil {
		return "", err
	}
	return time.Unix(ts.Seconds, int64(ts.Nanos)).
		UTC().Format(time.RFC3339Nano), nil
}

func getBatch(ctx contractapi.TransactionContextInterface,
	bid string) (*BatchRecord, error) {

	raw, err := ctx.GetStub().GetState("BATCH_" + bid)
	if err != nil {
		return nil, err
	}
	if raw == nil {
		return nil, fmt.Errorf("batch not found")
	}

	var batch BatchRecord
	if err := json.Unmarshal(raw, &batch); err != nil {
		return nil, err
	}
	return &batch, nil
}

func saveBatch(ctx contractapi.TransactionContextInterface,
	batch *BatchRecord) error {

	data, err := json.Marshal(batch)
	if err != nil {
		return err
	}
	return ctx.GetStub().PutState("BATCH_"+batch.BID, data)
}

func ownedOpenBatch(ctx contractapi.TransactionContextInterface,
	bid string) (*BatchRecord, error) {

	if err := requireRole(ctx, "FS"); err != nil {
		return nil, err
	}

	caller, err := ctx.GetClientIdentity().GetID()
	if err != nil {
		return nil, err
	}

	batch, err := getBatch(ctx, bid)
	if err != nil {
		return nil, err
	}

	if batch.Status != "OPEN" || batch.FSID != caller {
		return nil, fmt.Errorf("unauthorised or closed batch")
	}

	return batch, nil
}

func (s *SmartContract) OpenBatch(
	ctx contractapi.TransactionContextInterface,
	bid string) error {

	if err := requireRole(ctx, "FS"); err != nil {
		return err
	}

	if bid == "" {
		return fmt.Errorf("empty batch ID")
	}

	stub := ctx.GetStub()
	old, err := stub.GetState("BATCH_" + bid)
	if err != nil {
		return err
	}
	if old != nil {
		return fmt.Errorf("duplicate batch")
	}

	caller, err := ctx.GetClientIdentity().GetID()
	if err != nil {
		return err
	}

	timestamp, err := txTime(ctx)
	if err != nil {
		return err
	}

	batch := &BatchRecord{
		BID:       bid,
		FSID:      caller,
		Status:    "OPEN",
		Timestamp: timestamp,
	}

	return saveBatch(ctx, batch)
}

func (s *SmartContract) RecordAcceptanceReceipt(
	ctx contractapi.TransactionContextInterface,
	bid, u, v, digest string) error {

	batch, err := ownedOpenBatch(ctx, bid)
	if err != nil {
		return err
	}

	if digest != hashData("ITEM", u, v) {
		return fmt.Errorf("invalid digest")
	}

	stub := ctx.GetStub()

	key, err := stub.CreateCompositeKey(
		"RECEIPT", []string{bid, digest})
	if err != nil {
		return err
	}

	old, err := stub.GetState(key)
	if err != nil {
		return err
	}
	if old != nil {
		return fmt.Errorf("duplicate submission")
	}

	timestamp, err := txTime(ctx)
	if err != nil {
		return err
	}

	receipt := Receipt{
		BID:       bid,
		U:         u,
		V:         v,
		Digest:    digest,
		Status:    "ACCEPTED",
		FSID:      batch.FSID,
		Timestamp: timestamp,
	}

	data, err := json.Marshal(receipt)
	if err != nil {
		return err
	}

	return stub.PutState(key, data)
}

func readReceipts(ctx contractapi.TransactionContextInterface,
	bid string) ([]Receipt, error) {

	iter, err := ctx.GetStub().
		GetStateByPartialCompositeKey(
			"RECEIPT", []string{bid})

	if err != nil {
		return nil, err
	}
	defer iter.Close()

	receipts := []Receipt{}

	for iter.HasNext() {
		item, err := iter.Next()
		if err != nil {
			return nil, err
		}

		var receipt Receipt
		if err := json.Unmarshal(item.Value, &receipt); err != nil {
			return nil, err
		}

		receipts = append(receipts, receipt)
	}

	return receipts, nil
}

func (s *SmartContract) CloseBatch(
	ctx contractapi.TransactionContextInterface,
	bid string, j int, commitment string) error {

	batch, err := ownedOpenBatch(ctx, bid)
	if err != nil {
		return err
	}

	receipts, err := readReceipts(ctx, bid)
	if err != nil {
		return err
	}

	digests := []string{}
	seen := map[string]bool{}

	for _, receipt := range receipts {
		if !seen[receipt.Digest] {
			digests = append(digests, receipt.Digest)
			seen[receipt.Digest] = true
		}
	}

	sort.Strings(digests)

	if len(digests) != j {
		return fmt.Errorf("invalid batch count")
	}

	encoded, err := json.Marshal(digests)
	if err != nil {
		return err
	}

	expected := hashData(
		"BATCH",
		bid,
		strconv.Itoa(j),
		string(encoded),
	)

	if expected != commitment {
		return fmt.Errorf("invalid batch commitment")
	}

	batch.Status = "CLOSED"
	batch.Count = j
	batch.Commitment = commitment

	return saveBatch(ctx, batch)
}

func (s *SmartContract) GetBatchReceipts(
	ctx contractapi.TransactionContextInterface,
	bid string) ([]Receipt, error) {

	if err := requireRole(ctx, "DC"); err != nil {
		return nil, err
	}

	batch, err := getBatch(ctx, bid)
	if err != nil {
		return nil, err
	}

	if batch.Status != "CLOSED" {
		return nil, fmt.Errorf("batch not closed")
	}

	return readReceipts(ctx, bid)
}

func (s *SmartContract) RecordBatchAudit(
	ctx contractapi.TransactionContextInterface,
	bid, commitment string,
	j int, result string) error {

	if err := requireRole(ctx, "DC"); err != nil {
		return err
	}

	batch, err := getBatch(ctx, bid)
	if err != nil {
		return err
	}

	if batch.Status != "CLOSED" {
		return fmt.Errorf("batch not closed")
	}

	if batch.Commitment != commitment || batch.Count != j {
		return fmt.Errorf("audit does not match closed batch")
	}

	if result != "PASS" && result != "FAIL" {
		return fmt.Errorf("invalid audit result")
	}

	stub := ctx.GetStub()
	key := "AUDIT_" + bid

	old, err := stub.GetState(key)
	if err != nil {
		return err
	}

	if old != nil {
		return fmt.Errorf("duplicate audit")
	}

	timestamp, err := txTime(ctx)
	if err != nil {
		return err
	}

	audit := AuditRecord{
		BID:        bid,
		Commitment: commitment,
		Count:      j,
		Result:     result,
		Timestamp:  timestamp,
	}

	data, err := json.Marshal(audit)
	if err != nil {
		return err
	}

	return stub.PutState(key, data)
}
