// Verify the test transactions with the reference SIGN_MODE_DIRECT encoder.
use prost::Message;
use std::io::Read;
use x_ante::signing::{SignerData, get_sign_bytes, verify_secp256k1};

fn main() {
    let mut input = Vec::new();
    std::io::stdin().read_to_end(&mut input).unwrap();
    let mut raw = input.as_slice();
    while !raw.is_empty() {
        let bytes = Vec::<u8>::decode_length_delimited(&mut raw).unwrap();
        let tx = app::txpipe::decode_tx(&bytes).unwrap();
        let signer = &tx.auth_info.signer_infos[0];
        let pk = signer.public_key.clone().unwrap();
        let sd = SignerData {
            address: "signer".into(),
            chain_id: "bank-test".into(),
            account_number: 12,
            sequence: signer.sequence,
            pub_key: pk.clone(),
        };
        if std::env::args().nth(1).as_deref() == Some("--amino") {
            use std::io::Write;
            let doc = get_sign_bytes(127, &sd, &tx).unwrap().unwrap();
            std::io::stdout()
                .write_all(&doc.encode_length_delimited_to_vec())
                .unwrap();
            continue;
        }
        let doc = get_sign_bytes(1, &sd, &tx).unwrap().unwrap();
        let key =
            celestia_proto::cosmos::crypto::secp256k1::PubKey::decode(pk.value.as_slice()).unwrap();
        println!("{}", verify_secp256k1(&key.key, &doc, &tx.signatures[0]));
    }
}
