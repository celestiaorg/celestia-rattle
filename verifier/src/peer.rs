//! SecretConnection primitives for the Rattle stream adapter. Keep all
//! X25519, transcript derivation and AEAD operations in established libraries.
use chacha20poly1305::{ChaCha20Poly1305, KeyInit, Nonce, Tag, aead::AeadInPlace};
use x25519_dalek::{PublicKey, StaticSecret};
use zeroize::Zeroizing;

/// # Safety
/// The input and output slices must be valid and disjoint.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn peer_ephemeral(
    seed: *const u8,
    n: usize,
    out: *mut u8,
    len: usize,
) -> bool {
    if n != 32 || len != 32 {
        return false;
    }
    let secret = StaticSecret::from(unsafe { *seed.cast::<[u8; 32]>() });
    unsafe {
        out.cast::<[u8; 32]>()
            .write(PublicKey::from(&secret).to_bytes())
    };
    true
}

/// # Safety
/// Rattle supplies two readable slices and a separate writable result.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn peer_session(
    seed: *const u8,
    n: usize,
    remote: *const u8,
    m: usize,
    out: *mut u8,
    len: usize,
) -> bool {
    if n != 32 || m != 32 || len != 96 {
        return false;
    }
    let secret = StaticSecret::from(unsafe { *seed.cast::<[u8; 32]>() });
    let local = PublicKey::from(&secret).to_bytes();
    let remote = unsafe { *remote.cast::<[u8; 32]>() };
    let shared = secret.diffie_hellman(&PublicKey::from(remote));
    if local == remote || !shared.was_contributory() {
        return false;
    }
    let mut transcript = merlin::Transcript::new(b"TENDERMINT_SECRET_CONNECTION_TRANSCRIPT_HASH");
    transcript.append_message(b"EPHEMERAL_LOWER_PUBLIC_KEY", &local.min(remote));
    transcript.append_message(b"EPHEMERAL_UPPER_PUBLIC_KEY", &local.max(remote));
    transcript.append_message(b"DH_SECRET", shared.as_bytes());
    let mut material = Zeroizing::new([0u8; 96]);
    if hkdf::Hkdf::<sha2::Sha256>::new(None, shared.as_bytes())
        .expand(
            b"TENDERMINT_SECRET_CONNECTION_KEY_AND_CHALLENGE_GEN",
            &mut *material,
        )
        .is_err()
    {
        return false;
    }
    let result = unsafe { &mut *out.cast::<[u8; 96]>() };
    let (recv, send) = if local < remote { (0, 32) } else { (32, 0) };
    result[..32].copy_from_slice(&material[recv..recv + 32]);
    result[32..64].copy_from_slice(&material[send..send + 32]);
    transcript.challenge_bytes(b"SECRET_CONNECTION_MAC", &mut result[64..]);
    true
}

/// # Safety
/// The key must be readable and the frame must be an exclusive writable slice.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn peer_frame(
    key: *const u8,
    n: usize,
    seq: usize,
    frame: *mut u8,
    len: usize,
    open: usize,
) -> bool {
    if n != 32 || len != 1044 || seq == usize::MAX {
        return false;
    }
    let key = unsafe { &*key.cast::<[u8; 32]>() };
    let frame = unsafe { &mut *frame.cast::<[u8; 1044]>() };
    let (body, tag) = frame.split_at_mut(1028);
    let cipher = ChaCha20Poly1305::new(key.into());
    let mut nonce = Nonce::default();
    nonce[4..].copy_from_slice(&(seq as u64).to_le_bytes());
    if open != 0 {
        cipher
            .decrypt_in_place_detached(&nonce, b"", body, Tag::from_slice(tag))
            .is_ok()
    } else if let Ok(mac) = cipher.encrypt_in_place_detached(&nonce, b"", body) {
        tag.copy_from_slice(&mac);
        true
    } else {
        false
    }
}
