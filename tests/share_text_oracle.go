//go:build ignore

// Reads a protobuf share proof in hex from each line, and prints the JSON text
// that celestia-core gives for it. Run it in a module that has the go.mod of
// celestia-app. The unit test of src/share_json.rt has the answer.
package main

import (
	"bufio"
	"encoding/hex"
	"fmt"
	"os"

	cmtjson "github.com/cometbft/cometbft/libs/json"
	cmtproto "github.com/cometbft/cometbft/proto/tendermint/types"
	"github.com/cometbft/cometbft/types"
)

func must(err error) {
	if err != nil {
		panic(err)
	}
}

func main() {
	lines := bufio.NewScanner(os.Stdin)
	lines.Buffer(nil, 1<<20)
	for lines.Scan() {
		raw, err := hex.DecodeString(lines.Text())
		must(err)
		var message cmtproto.ShareProof
		must(message.Unmarshal(raw))
		proof, err := types.ShareProofFromProto(message)
		must(err)
		text, err := cmtjson.Marshal(proof)
		must(err)
		fmt.Println(string(text))
	}
}
