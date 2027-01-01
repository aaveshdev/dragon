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
fn add_lists(n: usize, k: f64) -> f64 {
    let (mut a, mut b, c) = (vec![0.0f64; 1000], vec![1.5f64; 1000], vec![0.25f64; 1000]);
    for r in 0..n {
        b[r % 1000] = r as f64;
        for i in 0..1000 { a[i] = b[i] + c[i] * k; }
    }
    a[7]
}
fn total(n: usize) -> i64 {
    let mut a = vec![3i64; 1000];
    let mut t = 0;
    for r in 0..n {
        a[r % 1000] = r as i64;
        for i in 0..1000 { t += a[i]; }
    }
    t
}
fn shell(n: usize) -> i64 {
    let mut a = vec![0i64; n]; let mut x: i64 = 12345;
    for i in 0..n { x = x * 48271 % 2147483647; a[i] = x; }
    let mut gap = n / 2;
    while gap > 0 {
        for i in gap..n { let v = a[i]; let mut j = i; while j >= gap && a[j - gap] > v { a[j] = a[j - gap]; j -= gap; } a[j] = v; }
        gap /= 2;
    }
    a[n / 2]
}
fn knap(items: usize, cap: usize) -> i64 {
    let mut best = vec![0i64; cap + 1];
    for i in 1..=items {
        let w = i * 7 % 91 + 5; let v = (i * 13 % 83 + 1) as i64;
        let mut c = cap; while c >= w { let t = best[c - w] + v; if t > best[c] { best[c] = t; } c -= 1; }
    }
    best[cap]
}
fn matmul(n: usize) -> i64 {
    let mut a = vec![0i64; n * n]; let mut b = vec![0i64; n * n]; let mut c = vec![0i64; n * n];
    for i in 0..n * n { a[i] = (i % 17) as i64; b[i] = (i % 13) as i64; }
    for i in 0..n { for j in 0..n { let mut s = 0; for k in 0..n { s += a[i * n + k] * b[k * n + j]; } c[i * n + j] = s; } }
    c[n * n - 5]
}
fn gcd(mut a: i64, mut b: i64) -> i64 { while b != 0 { let t = a % b; a = b; b = t; } a }
fn gcds(n: i64) -> i64 { let mut s = 0; for i in 1..=n { s += gcd(i & 1023, 36); } s }
#[derive(Clone, Copy)] struct Vec3 { x: f64, y: f64, z: f64 }
impl Vec3 { fn plus(self, o: Vec3) -> Vec3 { Vec3 { x: self.x + o.x, y: self.y + o.y, z: self.z + o.z } } fn times(self, k: f64) -> Vec3 { Vec3 { x: self.x * k, y: self.y * k, z: self.z * k } } fn dot(self, o: Vec3) -> f64 { self.x * o.x + self.y * o.y + self.z * o.z } }
fn vecs(n: i64) -> f64 { let mut p = Vec3 { x: 0.0, y: 0.0, z: 0.0 }; let v = Vec3 { x: 1.0, y: 0.5, z: 0.25 }; let mut s = 0.0; for _ in 0..n { p = p.plus(v.times(0.001)); s += p.dot(v); } s }
fn main() {
    match std::env::var("BENCH").unwrap_or_default().as_str() {
        "fib" => println!("{}", fib(35)),
        "mix" => println!("{}", mix(300000000)),
        "divide" => println!("{}", divide(100000000, 7)),
        "divide_by" => println!("{}", divide(100000000, std::env::var("BY").map_or(7, |s| s.parse().unwrap()))),
        "add_lists" => println!("{}", add_lists(300000, 2.0)),
        "total" => println!("{}", total(300000)),
        "shell" => println!("{}", shell(1000000)),
        "knap" => println!("{}", knap(400, 200000)),
        "matmul" => println!("{}", matmul(400)),
        "gcds" => println!("{}", gcds(20000000)),
        "vecs" => println!("{}", vecs(50000000)),
        "spring" => println!("{}", spring(100000000)),
        "sieve" => println!("{}", sieve(10000000, 0i64, 1i64)),
        "sieve_float" => println!("{}", sieve(10000000, 0.0f64, 1.0f64)),
        "balls" => println!("{}", balls(2000000)),
        "words" => println!("{}", words(3000000)),
        "objects" => println!("{}", objects(1000000)),
        "texts" => println!("{}", texts(1000000)),
        _ => println!("empty"),
    }
}
