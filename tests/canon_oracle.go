//go:build ignore

// Prints encodings of consensus data with the answer of celestia-core, one per
// line: kind, input, and the clean encoding or hash, or "-" for an error.
package main

import (
	"encoding/hex"
	"fmt"
	"math/rand"
	"os"
	"strconv"
	"time"

	"github.com/cometbft/cometbft/consensus"
	"github.com/cometbft/cometbft/crypto/ed25519"
	"github.com/cometbft/cometbft/crypto/tmhash"
	"github.com/cometbft/cometbft/libs/bits"
	cmtcons "github.com/cometbft/cometbft/proto/tendermint/consensus"
	cmtproto "github.com/cometbft/cometbft/proto/tendermint/types"
	cmtversion "github.com/cometbft/cometbft/proto/tendermint/version"
	"github.com/cometbft/cometbft/types"
	"github.com/cosmos/gogoproto/proto"
)

var r *rand.Rand

func rb(n int) []byte { b := make([]byte, n); r.Read(b); return b }

type field struct {
	num, wire int
	n         uint64
	data      []byte
	child     *node
	long      bool
	split     int
}
type node struct{ fields []*field }

// The message fields of each message, by name.
var schema = map[string]map[int]string{
	"block":    {1: "header", 2: "data", 3: "evlist", 4: "commit"},
	"header":   {1: "x", 4: "x", 5: "id"},
	"id":       {2: "x"},
	"commit":   {3: "id", 4: "sig"},
	"sig":      {3: "x"},
	"evlist":   {1: "ev"},
	"ev":       {1: "dup", 2: "attack"},
	"dup":      {1: "vote", 2: "vote", 5: "x"},
	"vote":     {4: "id", 5: "x"},
	"attack":   {1: "light", 3: "val", 5: "x"},
	"light":    {1: "sh", 2: "set"},
	"sh":       {1: "header", 2: "commit"},
	"set":      {1: "val", 2: "val"},
	"val":      {2: "x"},
	"proposal": {5: "id", 6: "x"},
	"message":  {1: "x", 2: "valid", 3: "m3", 4: "m4", 5: "m5", 6: "m6", 7: "x", 8: "maj", 9: "maj"},
	"valid":    {3: "x", 4: "x"},
	"m3":       {1: "proposal"},
	"m4":       {3: "x"},
	"m5":       {3: "part"},
	"part":     {3: "x"},
	"m6":       {1: "vote"},
	"maj":      {4: "id", 5: "x"},
}

func uv(b []byte) (uint64, []byte) {
	var v uint64
	for i := 0; ; i++ {
		v |= uint64(b[i]&127) << (7 * i)
		if b[i] < 128 {
			return v, b[i+1:]
		}
	}
}
func parse(b []byte, kind string) *node {
	n := &node{}
	for len(b) > 0 {
		var t uint64
		t, b = uv(b)
		f := &field{num: int(t >> 3), wire: int(t & 7)}
		if f.wire == 0 {
			f.n, b = uv(b)
		} else {
			var l uint64
			l, b = uv(b)
			f.data, b = b[:l], b[l:]
			if k, ok := schema[kind][f.num]; ok {
				f.child = parse(f.data, k)
			}
		}
		n.fields = append(n.fields, f)
	}
	return n
}
func put(out []byte, v uint64, long bool) []byte {
	start := len(out)
	for v >= 128 {
		out = append(out, byte(v)|128)
		v >>= 7
	}
	out = append(out, byte(v))
	if long {
		for len(out)-start < 2+r.Intn(9) && len(out)-start < 10 {
			out[len(out)-1] |= 128
			out = append(out, 0)
		}
		if len(out)-start == 10 && r.Intn(2) == 0 {
			out[len(out)-1] |= byte(r.Intn(64)) << 1
		}
	}
	return out
}
func (n *node) encode() []byte {
	var out []byte
	for _, f := range n.fields {
		parts := [][]byte{f.data}
		if f.child != nil {
			parts[0] = f.child.encode()
			if f.split > 0 && f.split < len(f.child.fields) {
				a, b := &node{f.child.fields[:f.split]}, &node{f.child.fields[f.split:]}
				parts = [][]byte{a.encode(), b.encode()}
			}
		}
		for _, p := range parts {
			tag := uint64(f.num)<<3 | uint64(f.wire)
			if f.long && r.Intn(4) == 0 {
				tag |= uint64(r.Intn(100)) << 35
			}
			out = put(out, tag, f.long && r.Intn(2) == 0)
			switch f.wire {
			case 0:
				out = put(out, f.n, f.long)
			case 2:
				out = put(out, uint64(len(p)), f.long)
				out = append(out, p...)
			default:
				out = append(out, f.data...)
			}
		}
	}
	return out
}
func (n *node) all() []*node {
	out := []*node{n}
	for _, f := range n.fields {
		if f.child != nil {
			out = append(out, f.child.all()...)
		}
	}
	return out
}
func pick(options ...uint64) uint64 { return options[r.Intn(len(options))] }
func (n *node) mutate() {
	all := n.all()
	m := all[r.Intn(len(all))]
	size := len(m.fields)
	extra := func() *field {
		f := &field{num: 1 + r.Intn(20), wire: []int{0, 1, 2, 2, 3, 5}[r.Intn(6)]}
		if r.Intn(3) > 0 {
			f.num += 100
		}
		f.n = r.Uint64() >> r.Intn(64)
		switch f.wire {
		case 1:
			f.data = rb(8)
		case 2:
			f.data = rb(r.Intn(4))
		case 3:
			// The group can end with another number.
			f.data = [][]byte{{0x0c}, {8, 1, 0x14}, {0x0b, 0x0c, 0x0c}, {8}, {}}[r.Intn(5)]
		case 5:
			f.data = rb(4)
		}
		return f
	}
	insert := func(f *field) {
		at := r.Intn(len(m.fields) + 1)
		m.fields = append(m.fields[:at:at], append([]*field{f}, m.fields[at:]...)...)
	}
	if size == 0 {
		insert(extra())
		return
	}
	i := r.Intn(size)
	c := *m.fields[i]
	switch r.Intn(11) {
	case 0, 1:
		insert(extra())
	case 2:
		insert(&c)
	case 3:
		j := r.Intn(size)
		m.fields[i], m.fields[j] = m.fields[j], m.fields[i]
	case 4, 5:
		c.long = true
		m.fields[i] = &c
	case 6, 7:
		c.split = 1 + r.Intn(5)
		m.fields[i] = &c
	case 8:
		if c.wire == 0 {
			c.n ^= pick(1<<8, 1<<9, 1<<31, 1<<32, 1<<33, 1<<63, 1, 3)
		} else if c.child == nil {
			c.data = rb(int(pick(0, 1, 20, 32, 33)))
		}
		if r.Intn(2) == 0 {
			insert(&c)
		} else {
			m.fields[i] = &c
		}
	case 9:
		m.fields = append(m.fields[:i:i], m.fields[i+1:]...)
	case 10:
		if c.child != nil {
			c.child = &node{}
			insert(&c)
		} else {
			c.wire = []int{0, 1, 2, 5}[r.Intn(4)]
			if c.wire == 1 {
				c.data = rb(8)
			} else if c.wire == 5 {
				c.data = rb(4)
			}
			m.fields[i] = &c
		}
	}
}

func must[T any](v T, err error) T {
	if err != nil {
		panic(err)
	}
	return v
}

var now = time.Unix(1700000000, 123456789).UTC()

func id() types.BlockID {
	return types.BlockID{Hash: rb(32), PartSetHeader: types.PartSetHeader{Total: uint32(1 + r.Intn(300)), Hash: rb(32)}}
}
func vote(kind cmtproto.SignedMsgType, i int32, addr []byte) *types.Vote {
	v := &types.Vote{Type: kind, Height: 7, Round: int32(r.Intn(3)), BlockID: id(), Timestamp: now, ValidatorAddress: addr, ValidatorIndex: i, Signature: rb(64)}
	if kind == cmtproto.PrecommitType {
		v.Extension, v.ExtensionSignature = rb(5), rb(64)
	}
	return v
}
func commit(b types.BlockID, h int64) *types.Commit {
	return &types.Commit{Height: h, Round: int32(r.Intn(3)), BlockID: b, Signatures: []types.CommitSig{
		types.NewCommitSigAbsent(),
		{BlockIDFlag: types.BlockIDFlagCommit, ValidatorAddress: rb(20), Timestamp: now, Signature: rb(64)},
		{BlockIDFlag: types.BlockIDFlagNil, ValidatorAddress: rb(20), Timestamp: now.Add(time.Second), Signature: rb(64)},
	}}
}
func header(h int64) types.Header {
	return types.Header{Version: cmtversion.Consensus{Block: 11, App: 9}, ChainID: "chain", Height: h, Time: now, LastBlockID: id(),
		LastCommitHash: rb(32), DataHash: rb(32), ValidatorsHash: rb(32), NextValidatorsHash: rb(32), ConsensusHash: rb(32),
		AppHash: rb(32), LastResultsHash: rb(32), EvidenceHash: rb(32), ProposerAddress: rb(20)}
}
func evidence() types.EvidenceList {
	addr := rb(20)
	a, b := vote(cmtproto.PrecommitType, 1, addr), vote(cmtproto.PrecommitType, 1, addr)
	if a.BlockID.Key() > b.BlockID.Key() {
		a, b = b, a
	}
	var vals []*types.Validator
	for i := 0; i < 3; i++ {
		vals = append(vals, types.NewValidator(ed25519.PubKey(rb(32)), int64(10+i)))
	}
	set := types.NewValidatorSet(vals)
	h := header(9)
	h.ValidatorsHash = set.Hash()
	c := commit(types.BlockID{Hash: h.Hash(), PartSetHeader: id().PartSetHeader}, 9)
	return types.EvidenceList{
		&types.DuplicateVoteEvidence{VoteA: a, VoteB: b, TotalVotingPower: 30, ValidatorPower: 10, Timestamp: now},
		&types.LightClientAttackEvidence{ConflictingBlock: &types.LightBlock{SignedHeader: &types.SignedHeader{Header: &h, Commit: c}, ValidatorSet: set},
			CommonHeight: 5, ByzantineValidators: vals[:2], TotalVotingPower: 33, Timestamp: now},
	}
}
func evlist(l types.EvidenceList) *cmtproto.EvidenceList {
	out := &cmtproto.EvidenceList{}
	for _, e := range l {
		out.Evidence = append(out.Evidence, *must(types.EvidenceToProto(e)))
	}
	return out
}
func block() *cmtproto.Block {
	b := &types.Block{Header: header(8), LastCommit: commit(id(), 7)}
	b.Data = must(types.DataFromProto(&cmtproto.Data{Txs: [][]byte{rb(10), {}, rb(200)}, SquareSize: 2, Hash: rb(32)}))
	b.DataHash = b.Data.Hash()
	b.LastCommitHash = b.LastCommit.Hash()
	b.Evidence.Evidence = evidence()
	b.EvidenceHash = b.Evidence.Hash()
	return must(b.ToProto())
}
func array(n int) *bits.BitArray {
	a := bits.NewBitArray(n)
	for i := 0; i < n; i++ {
		a.SetIndex(i, r.Intn(2) == 0)
	}
	return a
}
func messages() []consensus.Message {
	ps := must(types.NewPartSetFromData(rb(70000), types.BlockPartSizeBytes))
	return []consensus.Message{
		&consensus.NewRoundStepMessage{Height: 7, Round: 1, Step: 3, SecondsSinceStartTime: 5, LastCommitRound: 2},
		&consensus.NewValidBlockMessage{Height: 7, Round: 1, BlockPartSetHeader: types.PartSetHeader{Total: 70, Hash: rb(32)}, BlockParts: array(70), IsCommit: true},
		&consensus.ProposalMessage{Proposal: &types.Proposal{Type: cmtproto.ProposalType, Height: 7, Round: 2, POLRound: int32(r.Intn(3) - 1), BlockID: id(), Timestamp: now, Signature: rb(64)}},
		&consensus.ProposalPOLMessage{Height: 7, ProposalPOLRound: 1, ProposalPOL: array(100)},
		&consensus.BlockPartMessage{Height: 7, Round: 1, Part: ps.GetPart(1)},
		&consensus.VoteMessage{Vote: vote(cmtproto.PrecommitType, 3, rb(20))},
		&consensus.VoteMessage{Vote: vote(cmtproto.PrevoteType, 3, rb(20))},
		&consensus.HasVoteMessage{Height: 7, Round: 1, Type: cmtproto.PrecommitType, Index: 9},
		&consensus.VoteSetMaj23Message{Height: 7, Round: 1, Type: cmtproto.PrevoteType, BlockID: id()},
		&consensus.VoteSetBitsMessage{Height: 7, Round: 1, Type: cmtproto.PrevoteType, BlockID: id(), Votes: array(100)},
	}
}

func answer(kind string, raw []byte) (out []byte, err error) {
	defer func() {
		if p := recover(); p != nil {
			fmt.Fprintln(os.Stderr, "panic", kind, p)
			err = fmt.Errorf("panic")
		}
	}()
	switch kind {
	case "commit":
		var p cmtproto.Commit
		if err := p.Unmarshal(raw); err != nil {
			return nil, err
		}
		c, err := types.CommitFromProto(&p)
		if err != nil {
			return nil, err
		}
		return c.ToProto().Marshal()
	case "evlist":
		var p cmtproto.EvidenceList
		if err := p.Unmarshal(raw); err != nil {
			return nil, err
		}
		var l types.EvidenceList
		for i := range p.Evidence {
			e, err := types.EvidenceFromProto(&p.Evidence[i])
			if err != nil {
				return nil, err
			}
			l = append(l, e)
		}
		return evlist(l).Marshal()
	case "block":
		var p cmtproto.Block
		if err := p.Unmarshal(raw); err != nil {
			return nil, err
		}
		b, err := types.BlockFromProto(&p)
		if err != nil {
			return nil, err
		}
		clean := must(must(b.ToProto()).Marshal())
		return append(b.Hash(), tmhash.Sum(clean)...), nil
	case "message":
		var p cmtcons.Message
		if err := p.Unmarshal(raw); err != nil {
			return nil, err
		}
		inner, err := p.Unwrap()
		if err != nil {
			return nil, err
		}
		m, err := consensus.MsgFromProto(inner)
		if err != nil {
			return nil, err
		}
		q := must(consensus.MsgToProto(m))
		w := q.(interface{ Wrap() proto.Message }).Wrap()
		return must(proto.Marshal(w)), nil
	}
	panic(kind)
}

func main() {
	seed, _ := strconv.ParseInt(os.Args[1], 10, 64)
	count, _ := strconv.Atoi(os.Args[2])
	r = rand.New(rand.NewSource(seed))
	for i := 0; i < count; i++ {
		kind := []string{"commit", "evlist", "block", "message", "message", "message"}[r.Intn(6)]
		var raw []byte
		switch kind {
		case "commit":
			raw = must(commit(id(), 7).ToProto().Marshal())
		case "evlist":
			l := evidence()
			raw = must(evlist(l[r.Intn(2):]).Marshal())
		case "block":
			raw = must(block().Marshal())
		case "message":
			all := messages()
			q := must(consensus.MsgToProto(all[r.Intn(len(all))]))
			raw = must(proto.Marshal(q.(interface{ Wrap() proto.Message }).Wrap()))
		}
		n := parse(raw, kind)
		for j := r.Intn(4); j > 0; j-- {
			n.mutate()
		}
		raw = n.encode()
		if len(raw) > 0 && r.Intn(40) == 0 {
			raw = raw[:r.Intn(len(raw))]
		}
		out, err := answer(kind, raw)
		text := "-"
		if err == nil {
			text = hex.EncodeToString(out)
		} else if len(os.Args) > 3 {
			text = err.Error()
		}
		fmt.Println(kind, hex.EncodeToString(raw)+".", text)
	}
}
