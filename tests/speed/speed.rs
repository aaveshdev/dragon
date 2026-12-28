// The same measurements as speed.dgn, for comparison.
use std::collections::HashMap;
use std::hint::black_box as bb;

fn fib(n: i64) -> i64 { if n < 2 { n } else { fib(n - 1) + fib(n - 2) } }
fn mix(n: i64) -> i64 {
    let mut s: i64 = 1;
    for i in 0..n { s = (s * 31 + i) & 65535; }
    s
}
fn divide(n: i64, d: i64) -> i64 {
    let mut a: i64 = 5;
    for i in 0..n {
        a = (a * 31 + i) & 2147483647;
        a -= a / d;
    }
    a
}
fn spring(n: i64) -> f64 {
    let (mut x, mut v) = (0.0f64, 1.0f64);
    for _ in 0..n {
        v -= x * 0.01;
        x += v * 0.01;
    }
    x
}
fn sieve<T: Copy + PartialEq>(n: usize, no: T, yes: T) -> i64 {
    let mut a = vec![no; n + 1];
    let mut found = 0;
    for i in 2..=n {
        if a[i] == no {
            found += 1;
            let mut j = i + i;
            while j <= n { a[j] = yes; j += i; }
        }
    }
    found
}
struct Ball { x: f64, v: f64, hits: i64 }
impl Ball {
    fn step(&mut self, dt: f64) {
        self.x += self.v * dt;
        if self.x > 10.0 { self.v = -self.v; self.hits += 1; }
        if self.x < 0.0 { self.v = -self.v; self.hits += 1; }
    }
}
fn balls(n: i64) -> i64 {
    let mut all: Vec<Ball> = (0..50).map(|i| Ball { x: i as f64 / 5.0, v: 1.0 + i as f64, hits: 0 }).collect();
    for _ in 0..n { for b in all.iter_mut() { b.step(0.01); } }
    all.iter().map(|b| b.hits).sum()
}
fn words(n: i64) -> usize {
    let mut seen = HashMap::new();
    for i in 0..n { *seen.entry(format!("k{}", i % 500)).or_insert(0i64) += i; }
    seen.len()
}
fn objects(n: i64) -> usize {
    let all: Vec<Box<Ball>> = (0..n).map(|i| Box::new(Ball { x: i as f64, v: 0.5, hits: 0 })).collect();
    bb(&all).len()
}
fn texts(n: i64) -> usize {
    let all: Vec<String> = (0..n).map(|i| format!("k{}", i)).collect();
    bb(&all).len()
}
fn main() {
    match std::env::var("BENCH").unwrap_or_default().as_str() {
        "fib" => println!("{}", fib(bb(35))),
        "mix" => println!("{}", mix(bb(300000000))),
        "divide" => println!("{}", divide(bb(100000000), bb(7))),
        "spring" => println!("{}", spring(bb(100000000))),
        "sieve" => println!("{}", sieve(bb(10000000), 0i64, 1i64)),
        "sieve_float" => println!("{}", sieve(bb(10000000), 0.0f64, 1.0f64)),
        "balls" => println!("{}", balls(bb(2000000))),
        "words" => println!("{}", words(bb(3000000))),
        "objects" => println!("{}", objects(bb(1000000))),
        "texts" => println!("{}", texts(bb(1000000))),
        _ => println!("empty"),
    }
}
