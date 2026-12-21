// Use the same SDK arithmetic as x_ante::fee::verify_min_fee.
use math::{Int, LegacyDec};
use std::io::BufRead;

fn main() {
    for line in std::io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut parts = line.split_whitespace();
        let price = LegacyDec::from_str_go(parts.next().unwrap()).unwrap();
        let gas = parts.next().unwrap().parse::<u64>().unwrap();
        let price = price.max(x_ante::fee::default_min_gas_price());
        let amount = price
            .checked_mul_int(&Int::from_u64(gas))
            .unwrap()
            .ceil()
            .unwrap()
            .truncate_int();
        println!("{} {}", amount, x_ante::fee::get_tx_priority(&amount, gas));
    }
}
