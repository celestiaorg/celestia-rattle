//go:build ignore

// Reads the framed operations of mempool.py, runs them on the CAT pool of
// celestia-core and writes its framed replies. ABCI_APP names the program that
// answers the ABCI requests. Build it in a checkout of celestia-core v0.42.13:
//
//	go build -o go-pool $RATTLE/tests/mempool_oracle.go
//	GO_POOL=./go-pool ABCI_APP="target/mempool_oracle --app" python3 tests/mempool.py
package main

import (
	"bufio"
	"context"
	"encoding/binary"
	"errors"
	"io"
	"os"
	"os/exec"
	"strconv"
	"strings"

	abcicli "github.com/cometbft/cometbft/abci/client"
	abci "github.com/cometbft/cometbft/abci/types"
	"github.com/cometbft/cometbft/config"
	"github.com/cometbft/cometbft/libs/log"
	"github.com/cometbft/cometbft/mempool"
	"github.com/cometbft/cometbft/mempool/cat"
	"github.com/cometbft/cometbft/types"
)

func must(err error) {
	if err != nil {
		panic(err)
	}
}

func get[T any](v T, err error) T {
	must(err)
	return v
}

func read(r *bufio.Reader) ([]byte, error) {
	n, err := binary.ReadUvarint(r)
	if err != nil {
		return nil, err
	}
	b := make([]byte, n)
	_, err = io.ReadFull(r, b)
	return b, err
}

func write(w io.Writer, b []byte) {
	_ = get(w.Write(append(binary.AppendUvarint(nil, uint64(len(b))), b...)))
}

// app is the connection to the ABCI program.
type app struct {
	in  io.Writer
	out *bufio.Reader
}

func (a *app) call(req *abci.Request) *abci.Response {
	write(a.in, get(req.Marshal()))
	res := new(abci.Response)
	must(res.Unmarshal(get(read(a.out))))
	return res
}

func (a *app) CheckTx(_ context.Context, req *abci.RequestCheckTx) (*abci.ResponseCheckTx, error) {
	res := a.call(abci.ToRequestCheckTx(req))
	if e := res.GetException(); e != nil {
		return nil, errors.New(e.Error)
	}
	return res.GetCheckTx(), nil
}
func (a *app) Error() error                         { return nil }
func (a *app) Flush(context.Context) error          { return nil }
func (a *app) SetResponseCallback(abcicli.Callback) {}
func (a *app) CheckTxAsync(context.Context, *abci.RequestCheckTx) (*abcicli.ReqRes, error) {
	panic("the CAT pool does not call this")
}
func (a *app) QuerySequence(context.Context, *abci.RequestQuerySequence) (*abci.ResponseQuerySequence, error) {
	panic("only the reactor calls this")
}

func limits(b []byte) (int64, int64) {
	return int64(binary.BigEndian.Uint64(b)), int64(binary.BigEndian.Uint64(b[8:]))
}

func list(txs []*types.CachedTx) []byte {
	var w strings.Builder
	for _, tx := range txs {
		write(&w, tx.Tx)
	}
	return []byte(w.String())
}

func flag(b bool) byte {
	if b {
		return 1
	}
	return 0
}

func main() {
	args := strings.Fields(os.Getenv("ABCI_APP"))
	program := exec.Command(args[0], args[1:]...)
	program.Stderr = os.Stderr
	a := &app{in: get(program.StdinPipe()), out: bufio.NewReader(get(program.StdoutPipe()))}
	must(program.Start())

	cfg := config.DefaultMempoolConfig()
	number := func(i int) int64 { return get(strconv.ParseInt(os.Args[i], 10, 64)) }
	cfg.MaxTxsBytes = number(1)
	cfg.MaxTxBytes = int(number(2))
	cfg.TTLNumBlocks = number(3)
	cfg.Size = int(number(4))
	cfg.CacheSize = int(number(5))
	pool := cat.NewTxPool(log.NewNopLogger(), cfg, a, 0)

	input := bufio.NewReader(os.Stdin)
	output := bufio.NewWriter(os.Stdout)
	var block *abci.RequestFinalizeBlock
	for {
		op, err := read(input)
		if err == io.EOF {
			break
		}
		must(err)
		b := op[1:]
		key := types.Tx(b).Key()
		var out []byte
		switch op[0] {
		case 0:
			req := new(abci.Request)
			must(req.Unmarshal(b))
			if v := req.GetFinalizeBlock(); v != nil {
				block = v
			}
			res := a.call(req)
			if res.GetCommit() != nil {
				var txs []*types.CachedTx
				var results []*abci.ExecTxResult
				for _, tx := range block.Txs {
					txs = append(txs, types.Tx(tx).ToCachedTx())
					results = append(results, new(abci.ExecTxResult))
				}
				pool.Lock()
				must(pool.Update(block.Height, txs, results, nil, nil))
				pool.Unlock()
			}
			out = get(res.Marshal())
		case 1:
			var reply *abci.ResponseCheckTx
			err := pool.CheckTx(b, func(r *abci.ResponseCheckTx) { reply = r }, mempool.TxInfo{})
			if err != nil {
				out = get(abci.ToResponseException(err.Error()).Marshal())
			} else {
				out = get(abci.ToResponseCheckTx(reply).Marshal())
			}
		case 2:
			out = list(pool.ReapMaxBytesMaxGas(limits(b)))
		case 3:
			_ = pool.RemoveTxByKey(key)
		case 4:
			pool.Flush()
		case 5:
			rejected, code, text := pool.WasRecentlyRejected(key)
			out = []byte{flag(pool.Has(key)), flag(pool.WasRecentlyEvicted(key)), flag(rejected)}
			out = append(binary.BigEndian.AppendUint32(out, code), text...)
		case 6:
			out = list(pool.ReapMaxTxs(int(int64(binary.BigEndian.Uint64(b)))))
		case 7:
			for _, n := range []int64{pool.Height(), int64(pool.Size()), pool.SizeBytes()} {
				out = binary.BigEndian.AppendUint64(out, uint64(n))
			}
		case 8:
			req := new(abci.RequestPrepareProposal)
			must(req.Unmarshal(b[16:]))
			for _, tx := range pool.ReapMaxBytesMaxGas(limits(b)) {
				req.Txs = append(req.Txs, tx.Tx)
			}
			out = get(a.call(abci.ToRequestPrepareProposal(req)).Marshal())
		default:
			panic(op[0])
		}
		write(output, out)
	}
	must(output.Flush())
}
