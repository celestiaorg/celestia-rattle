//! Narrow C ABI for the optional Rattle verifier. No private keys enter this code.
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
