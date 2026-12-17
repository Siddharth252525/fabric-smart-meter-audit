package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

type SmartContract struct {
	contractapi.Contract
}

func requireRole(
	ctx contractapi.TransactionContextInterface,
	roles ...string,
) error {
	msp, err := ctx.GetClientIdentity().GetMSPID()
	if err != nil {
		return err
	}

	roleMap := map[string]string{
		"Org1MSP": "SA",
		"Org2MSP": "DC",
		"Org3MSP": "FS",
	}

	for _, role := range roles {
		if roleMap[msp] == role {
			return nil
		}
	}

	return fmt.Errorf("access denied")
}

func hashData(parts ...string) string {
	data, _ := json.Marshal(parts)
	h := sha256.Sum256(data)
	return hex.EncodeToString(h[:])
}

func (s *SmartContract) CheckRole(
	ctx contractapi.TransactionContextInterface,
) (string, error) {
	return ctx.GetClientIdentity().GetMSPID()
}

func main() {
	cc, err := contractapi.NewChaincode(
		&SmartContract{},
	)
	if err != nil {
		panic(err)
	}

	if err := cc.Start(); err != nil {
		panic(err)
	}
}
