package main

import (
	"encoding/json"
	"fmt"
	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

type MeterRecord struct {
	MID            string   `json:"mid"`
	TID            string   `json:"tid"`
	W              string   `json:"w"`
	VR             string   `json:"vr"`
	PIDReg         string   `json:"pid_reg"`
	M              string   `json:"m"`
	N              string   `json:"n"`
	Phi            string   `json:"phi"`
	Status         string   `json:"status"`
	EpochIndexList []string `json:"epoch_index_list"`
}

type EpochRecord struct {
	M      string `json:"m"`
	N      string `json:"n"`
	Phi    string `json:"phi"`
	Epoch  string `json:"epoch"`
	Status string `json:"status"`
}

func (s *SmartContract) RegisterMeter(
	ctx contractapi.TransactionContextInterface,
) (string, error) {

	if err := requireRole(ctx, "SA"); err != nil {
		return "", err
	}

	stub := ctx.GetStub()

	transient, err := stub.GetTransient()
	if err != nil {
		return "", err
	}

	raw, ok := transient["meter"]
	if !ok {
		return "", fmt.Errorf("missing meter data")
	}

	var rec MeterRecord
	if err := json.Unmarshal(raw, &rec); err != nil {
		return "", err
	}

	if rec.MID == "" || rec.PIDReg == "" {
		return "", fmt.Errorf("missing meter identity")
	}

	key := hashData("REG", rec.PIDReg)

	old, err := stub.GetPrivateData("DCReg", key)
	if err != nil {
		return "", err
	}

	if old != nil {
		return "", fmt.Errorf("duplicate registration")
	}

	rec.Status = "ACTIVE"
	rec.EpochIndexList = []string{}

	data, err := json.Marshal(rec)
	if err != nil {
		return "", err
	}

	return key, stub.PutPrivateData("DCReg", key, data)
}

func (s *SmartContract) RegisterEpoch(
	ctx contractapi.TransactionContextInterface,
) (string, error) {

	if err := requireRole(ctx, "DC"); err != nil {
		return "", err
	}

	stub := ctx.GetStub()

	transient, err := stub.GetTransient()
	if err != nil {
		return "", err
	}

	var input struct {
		RegKey string `json:"reg_key"`
		PID    string `json:"pid"`
		Epoch  string `json:"epoch"`
	}

	if err := json.Unmarshal(transient["epoch"], &input); err != nil {
		return "", err
	}

	if input.RegKey == "" || input.PID == "" || input.Epoch == "" {
		return "", fmt.Errorf("missing epoch input")
	}

	raw, err := stub.GetPrivateData("DCReg", input.RegKey)
	if err != nil {
		return "", err
	}

	if raw == nil {
		return "", fmt.Errorf("registration not found")
	}

	var rec MeterRecord
	if err := json.Unmarshal(raw, &rec); err != nil {
		return "", err
	}

	if rec.Status != "ACTIVE" {
		return "", fmt.Errorf("inactive meter")
	}

	index := hashData(input.PID, input.Epoch)

	existing, err := stub.GetPrivateData("DCVerify", index)
	if err != nil {
		return "", err
	}

	if existing != nil {
		return "", fmt.Errorf("duplicate epoch")
	}

	epochRec := EpochRecord{
		M:      rec.M,
		N:      rec.N,
		Phi:    rec.Phi,
		Epoch:  input.Epoch,
		Status: "ACTIVE",
	}

	data, err := json.Marshal(epochRec)
	if err != nil {
		return "", err
	}

	if err := stub.PutPrivateData("DCVerify", index, data); err != nil {
		return "", err
	}

	rec.EpochIndexList = append(rec.EpochIndexList, index)

	updated, err := json.Marshal(rec)
	if err != nil {
		return "", err
	}

	return index, stub.PutPrivateData("DCReg", input.RegKey, updated)
}

func (s *SmartContract) ReadEpochRecord(
	ctx contractapi.TransactionContextInterface,
	index string,
) (*EpochRecord, error) {

	if err := requireRole(ctx, "FS", "DC"); err != nil {
		return nil, err
	}

	raw, err := ctx.GetStub().GetPrivateData("DCVerify", index)
	if err != nil {
		return nil, err
	}

	if raw == nil {
		return nil, fmt.Errorf("epoch not found")
	}

	var rec EpochRecord
	if err := json.Unmarshal(raw, &rec); err != nil {
		return nil, err
	}

	if rec.Status != "ACTIVE" {
		return nil, fmt.Errorf("inactive epoch")
	}

	return &rec, nil
}

func (s *SmartContract) RevokeMeter(
	ctx contractapi.TransactionContextInterface,
) error {

	if err := requireRole(ctx, "DC"); err != nil {
		return err
	}

	stub := ctx.GetStub()

	transient, err := stub.GetTransient()
	if err != nil {
		return err
	}

	key := string(transient["reg_key"])
	if key == "" {
		return fmt.Errorf("missing registration key")
	}

	raw, err := stub.GetPrivateData("DCReg", key)
	if err != nil {
		return err
	}

	if raw == nil {
		return fmt.Errorf("registration not found")
	}

	var rec MeterRecord
	if err := json.Unmarshal(raw, &rec); err != nil {
		return err
	}

	rec.Status = "REVOKED"

	for _, index := range rec.EpochIndexList {

		epochRaw, err := stub.GetPrivateData("DCVerify", index)
		if err != nil {
			return err
		}

		if epochRaw == nil {
			return fmt.Errorf("missing epoch record")
		}

		var epoch EpochRecord

		if err := json.Unmarshal(epochRaw, &epoch); err != nil {
			return err
		}

		epoch.Status = "REVOKED"

		updated, err := json.Marshal(epoch)
		if err != nil {
			return err
		}

		if err := stub.PutPrivateData("DCVerify", index, updated); err != nil {
			return err
		}
	}

	updated, err := json.Marshal(rec)
	if err != nil {
		return err
	}

	return stub.PutPrivateData("DCReg", key, updated)
}
