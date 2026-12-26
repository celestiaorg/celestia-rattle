//! C ABI for verification, local consensus signing and protocol adapters.
use curve25519_dalek::{
    edwards::{CompressedEdwardsY, EdwardsPoint},
    scalar::Scalar,
    traits::IsIdentity,
};
use k256::ecdsa::{Signature, VerifyingKey, signature::Verifier};
use ripemd::Ripemd160;
use sha2::{Digest, Sha256, Sha512};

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
    // The library also reads the compact form of SEC1, which Go refuses.
    if !matches!(pk[0], 2 | 3) {
        return false;
    }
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

/// Verify a compact low-S secp256k1 signature of any key that Go can parse.
/// A solo machine may use an uncompressed or hybrid key.
///
/// # Safety
/// Rattle supplies immutable borrowed key, signing document and signature
/// slices for the duration of this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn verify_secp256k1(
    key: *const u8,
    key_len: usize,
    doc: *const u8,
    doc_len: usize,
    sig: *const u8,
    sig_len: usize,
) -> bool {
    if !matches!(key_len, 33 | 65) || sig_len != 64 || doc_len == 0 {
        return false;
    }
    let (key, doc, sig) = unsafe {
        (
            std::slice::from_raw_parts(key, key_len),
            std::slice::from_raw_parts(doc, doc_len),
            std::slice::from_raw_parts(sig, sig_len),
        )
    };
    let mut key = key.to_vec();
    match (key.len(), key[0]) {
        (33, 2 | 3) | (65, 4) => (),
        // The hybrid prefix repeats the parity of the second coordinate.
        (65, prefix @ (6 | 7)) if key[64] & 1 == prefix & 1 => key[0] = 4,
        _ => return false,
    }
    let Ok(key) = VerifyingKey::from_sec1_bytes(&key) else {
        return false;
    };
    let Ok(signature) = Signature::from_slice(sig) else {
        return false;
    };
    signature.normalize_s().is_none() && key.verify(doc, &signature).is_ok()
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

// The parts of an Ed25519 check that every caller shares. A and R may use
// noncanonical encodings, as in Go. S must be below the group order.
struct Ed25519Check {
    expected: EdwardsPoint,
    r: [u8; 32],
}

/// Compute R' = [S]B - [k]A for a borrowed key, message and signature.
///
/// # Safety
/// All three inputs are immutable Rattle slices valid during the call.
unsafe fn ed25519_check(
    pk: *const u8,
    pk_len: usize,
    data: *const u8,
    data_len: usize,
    sig: *const u8,
    sig_len: usize,
) -> Option<Ed25519Check> {
    if pk_len != 32 || sig_len != 64 || data_len == 0 {
        return None;
    }
    let pk = unsafe { *pk.cast::<[u8; 32]>() };
    let data = unsafe { std::slice::from_raw_parts(data, data_len) };
    let sig = unsafe { std::slice::from_raw_parts(sig, sig_len) };
    let r: [u8; 32] = sig[..32].try_into().ok()?;
    let s: Option<Scalar> = Scalar::from_canonical_bytes(sig[32..].try_into().ok()?).into();
    let a = CompressedEdwardsY(pk).decompress()?;
    let digest = Sha512::new()
        .chain_update(r)
        .chain_update(pk)
        .chain_update(data)
        .finalize();
    let k = Scalar::from_bytes_mod_order_wide(&digest.into());
    let expected = EdwardsPoint::vartime_double_scalar_mul_basepoint(&k, &-a, &s?);
    Some(Ed25519Check { expected, r })
}

/// Verify a CometBFT Ed25519 signature with the ZIP-215 rules, which
/// celestia-core uses for votes, headers and secret connections.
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
    let check = unsafe { ed25519_check(pk, pk_len, data, data_len, sig, sig_len) };
    let Some(check) = check else {
        return false;
    };
    // The cofactor clears small-order components of A and R.
    CompressedEdwardsY(check.r)
        .decompress()
        .is_some_and(|r| (r - check.expected).mul_by_cofactor().is_identity())
}

/// Verify a validator's signature over a Fibre promise. Settlement calls
/// Go's crypto/ed25519, which has no cofactor and compares R as bytes.
///
/// # Safety
/// All three inputs are immutable Rattle slices valid during the call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn fibre_signature(
    pk: *const u8,
    pk_len: usize,
    data: *const u8,
    data_len: usize,
    sig: *const u8,
    sig_len: usize,
) -> bool {
    let check = unsafe { ed25519_check(pk, pk_len, data, data_len, sig, sig_len) };
    check.is_some_and(|c| c.expected.compress().to_bytes() == c.r)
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

/// Hash data with an ICS23 operation and return the digest length. Return
/// zero for operations that the Go implementation does not support.
///
/// # Safety
/// Rattle supplies disjoint slices, and the output holds 64 bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn ics23_hash(
    op: usize,
    data: *const u8,
    len: usize,
    out: *mut u8,
    cap: usize,
) -> usize {
    use blake2::{Blake2b512, Blake2s256};
    use sha2::{Sha512, Sha512_256};
    if cap != 64 {
        return 0;
    }
    let data = if len == 0 {
        &[]
    } else {
        unsafe { std::slice::from_raw_parts(data, len) }
    };
    let out = unsafe { std::slice::from_raw_parts_mut(out, cap) };
    let mut put = |hash: &[u8]| {
        out[..hash.len()].copy_from_slice(hash);
        hash.len()
    };
    match op {
        1 => put(&Sha256::digest(data)),
        2 => put(&Sha512::digest(data)),
        4 => put(&Ripemd160::digest(data)),
        5 => put(&Ripemd160::digest(Sha256::digest(data))),
        6 => put(&Sha512_256::digest(data)),
        7 => put(&Blake2b512::digest(data)),
        8 => put(&Blake2s256::digest(data)),
        _ => 0,
    }
}

/// Decode a compressed SEC1 P-256 public key for the SDK interface registry.
///
/// # Safety
/// The Rattle caller provides a readable borrowed slice for this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn valid_p256(data: *const u8, len: usize) -> bool {
    if len != 33 {
        return false;
    }
    let data = unsafe { std::slice::from_raw_parts(data, len) };
    // Go does not read the compact form of SEC1.
    matches!(data[0], 2 | 3) && p256::PublicKey::from_sec1_bytes(data).is_ok()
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
    if !matches!(key[0], 2 | 3) {
        return false;
    }
    let Ok(public) = p256::ecdsa::VerifyingKey::from_sec1_bytes(key) else {
        return false;
    };
    let Ok(signature) = p256::ecdsa::Signature::from_slice(sig) else {
        return false;
    };
    signature.normalize_s().is_none() && public.verify(doc, &signature).is_ok()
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

/// Replace data shards by their parity over GF(2^16), as `restore_large_parts`
/// computes it. There are as many parity shards as data shards.
///
/// # Safety
/// The slice must be exclusively writable for the entire call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn encode_large(shards: *mut u8, len: usize, size: usize) -> bool {
    if size == 0 || size % 64 != 0 || len % size != 0 || !(129..=2049).contains(&(len / size)) {
        return false;
    }
    // SAFETY: See the slice contract above.
    let shards = unsafe { std::slice::from_raw_parts_mut(shards, len) };
    let count = len / size;
    let Ok(parity) = reed_solomon_simd::encode(count, count, shards.chunks_exact(size)) else {
        return false;
    };
    for (shard, parity) in shards.chunks_exact_mut(size).zip(parity) {
        shard.copy_from_slice(&parity);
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
