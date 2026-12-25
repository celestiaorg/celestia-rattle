//! C ABI for verification, local consensus signing and protocol adapters.
use k256::ecdsa::{Signature, VerifyingKey, signature::Verifier};
use ripemd::Ripemd160;
use sha2::{Digest, Sha256};

/// Verify a Cosmos secp256k1 address and compact low-S signature.
///
/// # Safety
/// Each pointer must denote a readable slice of the accompanying length
/// for the duration of this call. Rattle supplies borrowed, immutable slices.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn verify_cosmos_direct(
    pk: *const u8,
    pk_len: usize,
    addr: *const u8,
    addr_len: usize,
    data: *const u8,
    data_len: usize,
    sig: *const u8,
    sig_len: usize,
) -> bool {
    if pk_len != 33 || addr_len != 20 || sig_len != 64 || data_len == 0 {
        return false;
    }
    // SAFETY: Borrowed slices from the Rattle adapter live through this call.
    let (pk, addr, data, sig) = unsafe {
        (
            std::slice::from_raw_parts(pk, pk_len),
            std::slice::from_raw_parts(addr, addr_len),
            std::slice::from_raw_parts(data, data_len),
            std::slice::from_raw_parts(sig, sig_len),
        )
    };
    let Ok(key) = VerifyingKey::from_sec1_bytes(pk) else {
        return false;
    };
    let Ok(signature) = Signature::from_slice(sig) else {
        return false;
    };
    if signature.normalize_s().is_some() {
        return false;
    }
    let expected = Ripemd160::digest(Sha256::digest(pk));
    expected[..] == *addr && key.verify(data, &signature).is_ok()
}

/// Derive the Cosmos address of a compressed secp256k1 key.
///
/// # Safety
/// Rattle supplies a readable key and a disjoint writable address buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn cosmos_address(
    pk: *const u8,
    pk_len: usize,
    out: *mut u8,
    out_len: usize,
) -> bool {
    if pk_len != 33 || out_len != 20 {
        return false;
    }
    let pk = unsafe { std::slice::from_raw_parts(pk, pk_len) };
    let out = unsafe { std::slice::from_raw_parts_mut(out, out_len) };
    out.copy_from_slice(&Ripemd160::digest(Sha256::digest(pk)));
    true
}

/// Verify a validator's Ed25519 signature over the raw Fibre document.
///
/// # Safety
/// All three inputs are immutable Rattle slices valid during the call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn validator_signature(
    pk: *const u8,
    pk_len: usize,
    data: *const u8,
    data_len: usize,
    sig: *const u8,
    sig_len: usize,
) -> bool {
    if pk_len != 32 || sig_len != 64 || data_len == 0 {
        return false;
    }
    let pk = unsafe { &*pk.cast::<[u8; 32]>() };
    let data = unsafe { std::slice::from_raw_parts(data, data_len) };
    let sig = unsafe { &*sig.cast::<[u8; 64]>() };
    let Ok(key) = ed25519_dalek::VerifyingKey::from_bytes(pk) else {
        return false;
    };
    key.verify_strict(data, &ed25519_dalek::Signature::from_bytes(sig))
        .is_ok()
}

/// Hyperlane message and Merkle tree hashing.
///
/// # Safety
/// Input and output must be valid, disjoint Rattle slices.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn keccak256(data: *const u8, len: usize, out: *mut u8, n: usize) -> bool {
    if n != 32 || len == 0 {
        return false;
    }
    let data = unsafe { std::slice::from_raw_parts(data, len) };
    let out = unsafe { std::slice::from_raw_parts_mut(out, n) };
    out.copy_from_slice(&sha3::Keccak256::digest(data));
    true
}

mod groth16;
fn sha256(data: &[u8]) -> [u8; 32] {
    Sha256::digest(data).into()
}

/// Verify the SP1 proof format indicated by the registered verifying key.
/// A call with no proof and no program or values only validates a new key.
///
/// # Safety
/// All inputs are borrowed slices. The caller provides a disjoint writable
/// error buffer, zero initialized by Rattle.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn verify_sp1(
    key: *const u8,
    key_len: usize,
    proof: *const u8,
    proof_len: usize,
    program: *const u8,
    program_len: usize,
    values: *const u8,
    values_len: usize,
    error: *mut u8,
    capacity: usize,
) -> usize {
    use groth16::VerifyError;
    if !matches!(key_len, 396 | 492) {
        return 3;
    }
    let key = unsafe { std::slice::from_raw_parts(key, key_len) };
    let Ok(vk) = groth16::new_verifying_key(key) else {
        return 3;
    };
    if proof_len == 0 && program_len == 0 && values_len == 0 {
        return 0;
    }
    if program_len != 32 || proof_len == 0 || values_len == 0 {
        return 4;
    }
    let (proof, program, values) = unsafe {
        (
            std::slice::from_raw_parts(proof, proof_len),
            std::slice::from_raw_parts(program, program_len),
            std::slice::from_raw_parts(values, values_len),
        )
    };
    let verify = if key_len == 396 {
        groth16::sp1_verify_v5
    } else {
        groth16::sp1_verify
    };
    let (code, log) = match verify(&vk, key, proof, program, values) {
        Ok(()) => return 0,
        Err(VerifyError::Length(l)) => (5, l),
        Err(VerifyError::Prefix(l)) => (6, l),
        Err(VerifyError::Invalid(l)) => (4, l),
        Err(VerifyError::Decode(l)) => (1, l),
    };
    let n = log.len().min(capacity);
    if n > 0 {
        unsafe {
            std::ptr::copy_nonoverlapping(log.as_ptr(), error, n);
        }
    }
    code
}

/// Check a single ICS23 existence or nonexistence proof. The caller
/// checks the path and chains the store root to the trusted app hash.
///
/// # Safety
/// Each input is a borrowed Rattle slice valid throughout this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn verify_ics23(
    proof: *const u8,
    n: usize,
    spec: *const u8,
    s: usize,
    root: *const u8,
    r: usize,
    key: *const u8,
    k: usize,
    value: *const u8,
    v: usize,
) -> bool {
    use ics23::HostFunctionsManager as Host;
    use prost::Message;
    if n == 0 || s == 0 || r != 32 || k == 0 {
        return false;
    }
    let (proof, spec, root, key) = unsafe {
        (
            std::slice::from_raw_parts(proof, n),
            std::slice::from_raw_parts(spec, s),
            std::slice::from_raw_parts(root, r).to_vec(),
            std::slice::from_raw_parts(key, k),
        )
    };
    let Ok(proof) = ics23::CommitmentProof::decode(proof) else {
        return false;
    };
    let Ok(spec) = ics23::ProofSpec::decode(spec) else {
        return false;
    };
    if spec != ics23::iavl_spec() && spec != ics23::tendermint_spec() {
        return false;
    }
    if v == 0 {
        return ics23::verify_non_membership::<Host>(&proof, &spec, &root, key);
    }
    let value = unsafe { std::slice::from_raw_parts(value, v) };
    ics23::verify_membership::<Host>(&proof, &spec, &root, key, value)
}

/// Decode a compressed SEC1 P-256 public key for the SDK interface registry.
///
/// # Safety
/// The Rattle caller provides a readable borrowed slice for this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn valid_p256(data: *const u8, len: usize) -> bool {
    len == 33
        && p256::PublicKey::from_sec1_bytes(unsafe { std::slice::from_raw_parts(data, len) })
            .is_ok()
}

/// Verify the SDK's fixed width, low-S P-256 signature.
///
/// # Safety
/// Rattle supplies immutable borrowed key, signing document and signature
/// slices for the duration of this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn verify_p256(
    key: *const u8,
    key_len: usize,
    doc: *const u8,
    doc_len: usize,
    sig: *const u8,
    sig_len: usize,
) -> bool {
    if key_len != 33 || sig_len != 64 || doc_len == 0 {
        return false;
    }
    let (key, doc, sig) = unsafe {
        (
            std::slice::from_raw_parts(key, key_len),
            std::slice::from_raw_parts(doc, doc_len),
            std::slice::from_raw_parts(sig, sig_len),
        )
    };
    let Ok(public) = p256::ecdsa::VerifyingKey::from_sec1_bytes(key) else {
        return false;
    };
    let Ok(signature) = p256::ecdsa::Signature::from_slice(sig) else {
        return false;
    };
    signature.normalize_s().is_none() && public.verify(doc, &signature).is_ok()
}

/// One bounded zlib stream for SDK snapshots. Return 0 on malformed input
/// and usize::MAX when the caller should retry with a larger output slice.
///
/// # Safety
/// The adapter supplies disjoint borrowed input and mutable output slices.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snapshot_zlib(
    data: *const u8,
    len: usize,
    out: *mut u8,
    cap: usize,
    decode: usize,
) -> usize {
    use flate2::{Compression, Decompress, FlushDecompress, Status, write::ZlibEncoder};
    use std::io::Write;
    if len == 0 || cap == 0 {
        return 0;
    }
    // SAFETY: See the slice contract above.
    let (src, dst) = unsafe {
        (
            std::slice::from_raw_parts(data, len),
            std::slice::from_raw_parts_mut(out, cap),
        )
    };
    if decode != 0 {
        let mut decoder = Decompress::new(true);
        return match decoder.decompress(src, dst, FlushDecompress::Finish) {
            Ok(Status::StreamEnd) if decoder.total_in() == len as u64 => {
                decoder.total_out() as usize
            }
            Ok(Status::BufError | Status::Ok) if decoder.total_out() == cap as u64 => usize::MAX,
            _ => 0,
        };
    }
    let mut encoder = ZlibEncoder::new(dst, Compression::new(7));
    if encoder.write_all(src).is_err() || encoder.try_finish().is_err() {
        return 0;
    }
    encoder.total_out() as usize
}

/// Add whole 64-byte blocks to a SHA-256 state of eight big-endian words.
/// Return false, without a change, when a length does not fit.
///
/// # Safety
/// The adapter supplies disjoint borrowed input and mutable output slices.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sha256_blocks(
    state: *mut u8,
    state_len: usize,
    blocks: *const u8,
    len: usize,
) -> bool {
    if state_len != 32 || len % 64 != 0 {
        return false;
    }
    // SAFETY: See the slice contract above. A block is a plain array of 64
    // bytes, so any slice of whole blocks is a valid slice of arrays.
    let (state, blocks) = unsafe {
        (
            std::slice::from_raw_parts_mut(state, 32),
            std::slice::from_raw_parts(
                blocks.cast::<sha2::digest::generic_array::GenericArray<u8, _>>(),
                len / 64,
            ),
        )
    };
    let mut words = [0; 8];
    for (word, bytes) in words.iter_mut().zip(state.chunks(4)) {
        *word = u32::from_be_bytes(bytes.try_into().unwrap());
    }
    sha2::compress256(&mut words, blocks);
    for (word, bytes) in words.iter().zip(state.chunks_mut(4)) {
        bytes.copy_from_slice(&word.to_be_bytes());
    }
    true
}

type Streams = std::sync::Mutex<(usize, std::collections::BTreeMap<usize, flate2::Decompress>)>;
static INFLATE: Streams = std::sync::Mutex::new((0, std::collections::BTreeMap::new()));

/// Start one zlib stream. Rattle holds an identifier and never a pointer.
#[unsafe(no_mangle)]
pub extern "C" fn inflate_open() -> usize {
    let mut table = INFLATE.lock().unwrap();
    table.0 += 1;
    let id = table.0;
    table.1.insert(id, flate2::Decompress::new(true));
    id
}

#[unsafe(no_mangle)]
pub extern "C" fn inflate_close(id: usize) {
    INFLATE.lock().unwrap().1.remove(&id);
}

/// Decode the next part of a stream. Return 0 on malformed input. Otherwise
/// bits 62 and 63 hold 1 when the stream continues and 2 at its end, bits 31
/// to 61 the consumed bytes and bits 0 to 30 the produced bytes. Slices take
/// two registers each, so a third one would not reach this function intact.
///
/// # Safety
/// The adapter supplies disjoint borrowed input and mutable output slices.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn inflate_step(
    id: usize,
    data: *const u8,
    len: usize,
    out: *mut u8,
    cap: usize,
) -> usize {
    if cap == 0 || len >= 1 << 31 || cap >= 1 << 31 {
        return 0;
    }
    // SAFETY: See the slice contract above.
    let (src, dst) = unsafe {
        (
            std::slice::from_raw_parts(data, len),
            std::slice::from_raw_parts_mut(out, cap),
        )
    };
    // Take the decoder out so that streams never wait for each other.
    let Some(mut decoder) = INFLATE.lock().unwrap().1.remove(&id) else {
        return 0;
    };
    let (before_in, before_out) = (decoder.total_in(), decoder.total_out());
    let status = match decoder.decompress(src, dst, flate2::FlushDecompress::None) {
        Ok(flate2::Status::StreamEnd) => 2,
        Ok(_) => 1,
        Err(_) => return 0,
    };
    let used = (decoder.total_in() - before_in) as usize;
    let made = (decoder.total_out() - before_out) as usize;
    INFLATE.lock().unwrap().1.insert(id, decoder);
    status << 62 | used << 31 | made
}

/// Restore GF(2^16) shards using the same SIMD library as celestia-rs.
///
/// # Safety
/// The first slice must be exclusively writable for the entire call and
/// disjoint from the readable presence flags supplied by Rattle.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn restore_large_parts(
    data: *mut u8,
    len: usize,
    flags: *const u8,
    count: usize,
) -> bool {
    const SIZE: usize = 65536;
    if !(258..=4098).contains(&count) || count % 2 != 0 || len != SIZE * count {
        return false;
    }
    let data = unsafe { std::slice::from_raw_parts_mut(data, len) };
    let flags = unsafe { std::slice::from_raw_parts(flags, count) };
    let n = count / 2;
    let (original, parity) = data.split_at_mut(n * SIZE);
    if flags[..n].contains(&0) {
        let result = reed_solomon_simd::decode(
            n,
            n,
            original
                .chunks_exact(SIZE)
                .enumerate()
                .filter(|(i, _)| flags[*i] != 0),
            parity
                .chunks_exact(SIZE)
                .enumerate()
                .filter(|(i, _)| flags[n + *i] != 0),
        );
        let Ok(recovered) = result else {
            return false;
        };
        for (i, bytes) in recovered {
            original[i * SIZE..(i + 1) * SIZE].copy_from_slice(&bytes);
        }
    }
    let Ok(encoded) = reed_solomon_simd::encode(n, n, original.chunks_exact(SIZE)) else {
        return false;
    };
    for (i, shard) in parity.chunks_exact_mut(SIZE).enumerate() {
        if flags[n + i] != 0 && shard != encoded[i] {
            return false;
        }
        shard.copy_from_slice(&encoded[i]);
    }
    true
}

/// Verify a recoverable EIP-191 signature and return the Ethereum signer.
///
/// # Safety
/// The inputs and output must be valid, disjoint Rattle slices.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn eth_signer(
    hash: *const u8,
    h: usize,
    sig: *const u8,
    s: usize,
    address: *mut u8,
    a: usize,
) -> bool {
    use k256::ecdsa::RecoveryId;
    if (h, s, a) != (32, 65, 20) {
        return false;
    }
    let digest = unsafe { std::slice::from_raw_parts(hash, h) };
    let raw = unsafe { std::slice::from_raw_parts(sig, s) };
    let Ok(mut signature) = Signature::from_slice(&raw[..64]) else {
        return false;
    };
    let Some(mut id) = raw[64].checked_sub(27).and_then(RecoveryId::from_byte) else {
        return false;
    };
    // Ethereum permits high-S signatures. k256 expects normalized signatures.
    if let Some(normalized) = signature.normalize_s() {
        signature = normalized;
        id = RecoveryId::new(!id.is_y_odd(), id.is_x_reduced());
    }
    let Ok(key) = VerifyingKey::recover_from_prehash(digest, &signature, id) else {
        return false;
    };
    let point = key.to_encoded_point(false);
    let hashed = sha3::Keccak256::digest(&point.as_bytes()[1..]);
    unsafe { std::slice::from_raw_parts_mut(address, a) }.copy_from_slice(&hashed[12..]);
    true
}

/// Calculate a candidate root for one ICS23 existence proof. The caller
/// verifies each key/value binding and compares the final root to consensus.
///
/// # Safety
/// Input and output must be disjoint slices valid for the call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn ics23_subroot(
    data: *const u8,
    len: usize,
    out: *mut u8,
    cap: usize,
) -> bool {
    use ics23::{HostFunctionsManager, commitment_proof::Proof};
    use prost::Message;
    if len == 0 || cap != 32 {
        return false;
    }
    let bytes = unsafe { std::slice::from_raw_parts(data, len) };
    let Ok(proof) = ics23::CommitmentProof::decode(bytes) else {
        return false;
    };
    let Some(Proof::Exist(existence)) = proof.proof else {
        return false;
    };
    let Ok(root) = ics23::calculate_existence_root::<HostFunctionsManager>(&existence) else {
        return false;
    };
    if root.len() != cap {
        return false;
    }
    unsafe { std::slice::from_raw_parts_mut(out, cap) }.copy_from_slice(&root);
    true
}
mod transport;

/// RFC 6455 opening handshake. SHA-1 is required by this wire format.
///
/// # Safety
/// Rattle supplies disjoint, valid input and output slices.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn websocket_accept(
    key: *const u8,
    len: usize,
    out: *mut u8,
    n: usize,
) -> bool {
    if n != 20 || len == 0 {
        return false;
    }
    let key = unsafe { std::slice::from_raw_parts(key, len) };
    let out = unsafe { std::slice::from_raw_parts_mut(out, n) };
    let mut digest = sha1::Sha1::new();
    digest.update(key);
    digest.update(b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11");
    out.copy_from_slice(&digest.finalize());
    true
}

/// Derive the public half of a newly generated local validator keypair.
///
/// # Safety
/// Rattle passes disjoint readable seed and writable public key slices.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn consensus_public(
    seed: *const u8,
    n: usize,
    out: *mut u8,
    len: usize,
) -> bool {
    if n != 32 || len != 32 {
        return false;
    }
    let seed = unsafe { &*seed.cast::<[u8; 32]>() };
    let key = ed25519_dalek::SigningKey::from_bytes(seed);
    unsafe { out.cast::<[u8; 32]>().write(key.verifying_key().to_bytes()) };
    true
}

/// # Safety
/// The three slices must be valid and the output must not alias either input.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn consensus_sign(
    pair: *const u8,
    n: usize,
    data: *const u8,
    size: usize,
    out: *mut u8,
    len: usize,
) -> bool {
    use ed25519_dalek::Signer;
    if n != 64 || len != 64 || size == 0 {
        return false;
    }
    let pair = unsafe { &*pair.cast::<[u8; 64]>() };
    let Ok(key) = ed25519_dalek::SigningKey::from_keypair_bytes(pair) else {
        return false;
    };
    let sig = key.sign(unsafe { std::slice::from_raw_parts(data, size) });
    unsafe { out.cast::<[u8; 64]>().write(sig.to_bytes()) };
    true
}
mod peer;
