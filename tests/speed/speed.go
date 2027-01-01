package main
import ("fmt";"os";"strconv";"runtime")
func fib(n int64) int64 { if n < 2 { return n }; return fib(n-1) + fib(n-2) }
func mix(n int64) int64 { s := int64(1); for i := int64(0); i < n; i++ { s = (s*31 + i) & 65535 }; return s }
func divide(n, d int64) int64 { a := int64(5); for i := int64(0); i < n; i++ { a = (a*31 + i) & 2147483647; a -= a / d }; return a }
func spring(n int64) float64 { x, v := 0.0, 1.0; for i := int64(0); i < n; i++ { v -= x * 0.01; x += v * 0.01 }; return x }
func sieve[T int64 | float64](n int) int { a := make([]T, n+1); f := 0; for i := 2; i <= n; i++ { if a[i] == 0 { f++; for j := i + i; j <= n; j += i { a[j] = 1 } } }; return f }
type Ball struct { x, v float64; hits int64 }
func (b *Ball) step(dt float64) { b.x += b.v * dt; if b.x > 10 { b.v = -b.v; b.hits++ }; if b.x < 0 { b.v = -b.v; b.hits++ } }
func balls(n int) int64 { var a []*Ball; for i := 0; i < 50; i++ { a = append(a, &Ball{float64(i) / 5, 1 + float64(i), 0}) }; for k := 0; k < n; k++ { for _, b := range a { b.step(0.01) } }; h := int64(0); for _, b := range a { h += b.hits }; return h }
func words(n int) int { m := map[string]int{}; for i := 0; i < n; i++ { m["k"+strconv.Itoa(i%500)] += i }; return len(m) }
func objects(n int) int { var a []*Ball; for i := 0; i < n; i++ { a = append(a, &Ball{float64(i), 0.5, 0}) }; r := len(a); runtime.KeepAlive(a); return r }
func texts(n int) int { var a []string; for i := 0; i < n; i++ { a = append(a, "k"+strconv.Itoa(i)) }; r := len(a); runtime.KeepAlive(a); return r }
func addLists(n int, k float64) float64 { a, b, c := make([]float64, 1000), make([]float64, 1000), make([]float64, 1000); for i := range b { b[i] = 1.5; c[i] = 0.25 }; for r := 0; r < n; r++ { b[r%1000] = float64(r); for i := range a { a[i] = b[i] + c[i]*k } }; return a[7] }
func total(n int) int64 { a := make([]int64, 1000); for i := range a { a[i] = 3 }; t := int64(0); for r := 0; r < n; r++ { a[r%1000] = int64(r); for i := range a { t += a[i] } }; return t }
func by() int64 { if s := os.Getenv("BY"); s != "" { d, _ := strconv.ParseInt(s, 10, 64); return d }; return 7 }
func shell(n int) int64 { a := make([]int64, n); x := int64(12345); for i := range a { x = x * 48271 % 2147483647; a[i] = x }; for gap := n / 2; gap > 0; gap /= 2 { for i := gap; i < n; i++ { v, j := a[i], i; for j >= gap && a[j-gap] > v { a[j] = a[j-gap]; j -= gap }; a[j] = v } }; return a[n/2] }
func knap(items, cp int) int64 { best := make([]int64, cp+1); for i := 1; i <= items; i++ { w, v := i*7%91+5, int64(i*13%83+1); for c := cp; c >= w; c-- { t := best[c-w] + v; if t > best[c] { best[c] = t } } }; return best[cp] }
func matmul(n int) int64 { a, b, c := make([]int64, n*n), make([]int64, n*n), make([]int64, n*n); for i := range a { a[i] = int64(i % 17); b[i] = int64(i % 13) }; for i := 0; i < n; i++ { for j := 0; j < n; j++ { s := int64(0); for k := 0; k < n; k++ { s += a[i*n+k] * b[k*n+j] }; c[i*n+j] = s } }; return c[n*n-5] }
func gcd(a, b int64) int64 { for b != 0 { a, b = b, a%b }; return a }
func gcds(n int64) int64 { s := int64(0); for i := int64(1); i <= n; i++ { s += gcd(i&1023, 36) }; return s }
type Vec struct { x, y, z float64 }
func (a Vec) plus(o Vec) Vec { return Vec{a.x + o.x, a.y + o.y, a.z + o.z} }
func (a Vec) times(k float64) Vec { return Vec{a.x * k, a.y * k, a.z * k} }
func (a Vec) dot(o Vec) float64 { return a.x*o.x + a.y*o.y + a.z*o.z }
func vecs(n int) float64 { p, v, s := Vec{}, Vec{1, 0.5, 0.25}, 0.0; for i := 0; i < n; i++ { p = p.plus(v.times(0.001)); s += p.dot(v) }; return s }
func main() { switch os.Getenv("BENCH") {
case "fib": fmt.Println(fib(35)); case "mix": fmt.Println(mix(300000000)); case "divide": fmt.Println(divide(100000000, 7)); case "spring": fmt.Println(spring(100000000))
case "divide_by": fmt.Println(divide(100000000, by())); case "add_lists": fmt.Println(addLists(300000, 2)); case "total": fmt.Println(total(300000)); case "shell": fmt.Println(shell(1000000)); case "knap": fmt.Println(knap(400, 200000)); case "matmul": fmt.Println(matmul(400)); case "gcds": fmt.Println(gcds(20000000)); case "vecs": fmt.Println(vecs(50000000)); case "sieve": fmt.Println(sieve[int64](10000000)); case "sieve_float": fmt.Println(sieve[float64](10000000)); case "balls": fmt.Println(balls(2000000)); case "words": fmt.Println(words(3000000)); case "objects": fmt.Println(objects(1000000)); case "texts": fmt.Println(texts(1000000)) } }
