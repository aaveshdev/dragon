// Native Rust reference for locality.dgn; no third-party crates required.
use std::hint::black_box;
fn main() {
    if std::env::var("BENCH").unwrap_or_default() == "ascii_index" {
        let s = black_box("0123456789".repeat(20000));
        let n = s.len();
        let mut at = 7usize;
        let mut total = 0usize;
        for _ in 0..20000 {
            at = (at * 31 + 17) % n;
            total += (s.as_bytes()[at] - b'0') as usize;
        }
        println!("{} {}", n, total);
    } else {
        let s = black_box("é中🙂abc".repeat(20000) + "XYZ");
        let mut total = 0usize;
        for _ in 0..300 {
            let text = black_box(s.as_str());
            let pos = text.find(black_box("XYZ")).unwrap();
            total += text[..pos].chars().count();
        }
        println!("{}", total);
    }
}
