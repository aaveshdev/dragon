use std::collections::HashMap;
struct Node{left:Option<Box<Node>>,right:Option<Box<Node>>}
fn tree(d:i32)->Box<Node>{if d==0{return Box::new(Node{left:None,right:None})}Box::new(Node{left:Some(tree(d-1)),right:Some(tree(d-1))})}
fn count(n:&Node)->i64{match(&n.left,&n.right){(Some(l),Some(r))=>1+count(l)+count(r),_=>1}}
fn trees()->i64{let keep=tree(18);let mut s=0;for _ in 0..40{s+=count(&tree(14));}s+count(&keep)}
#[derive(Clone,Copy)]struct B{x:f64,y:f64,z:f64,vx:f64,vy:f64,vz:f64,m:f64}
fn nbody(n:i64)->f64{let v=[(0.0,0.0,0.0,0.0,0.0,0.0,39.47),(4.84,-1.16,-0.10,0.6,2.8,-0.02,0.037),(8.34,4.12,-0.4,-1.01,1.8,0.008,0.011),(12.89,-15.11,-0.22,1.08,0.86,-0.01,0.0017),(15.37,-25.9,0.179,0.979,0.594,-0.034,0.002)];
let mut b:Vec<B>=v.iter().map(|t|B{x:t.0,y:t.1,z:t.2,vx:t.3,vy:t.4,vz:t.5,m:t.6}).collect();
for _ in 0..n{for i in 0..5{for j in i+1..5{let(p,q)=(b[i],b[j]);let(dx,dy,dz)=(p.x-q.x,p.y-q.y,p.z-q.z);let d=dx*dx+dy*dy+dz*dz;let g=0.01/(d*d.sqrt());
b[i].vx-=dx*q.m*g;b[i].vy-=dy*q.m*g;b[i].vz-=dz*q.m*g;b[j].vx+=dx*p.m*g;b[j].vy+=dy*p.m*g;b[j].vz+=dz*p.m*g;}}for r in b.iter_mut(){r.x+=0.01*r.vx;r.y+=0.01*r.vy;r.z+=0.01*r.vz;}}b[0].x}
fn mandel(n:i64)->i64{let mut t=0;for y in 0..n{for x in 0..n{let cr=2.0*x as f64/n as f64-1.5;let ci=2.0*y as f64/n as f64-1.0;let(mut zr,mut zi)=(0.0f64,0.0f64);let mut i=0;while i<200&&zr*zr+zi*zi<4.0{let tt=zr*zr-zi*zi+cr;zi=2.0*zr*zi+ci;zr=tt;i+=1;}t+=i;}}t}
fn fannkuch(n:usize)->i64{let mut p:Vec<i64>=(0..n as i64).collect();let mut q=vec![0i64;n];let mut c=vec![0i64;n];let mut best=0;let mut r=n;loop{while r!=1{c[r-1]=r as i64;r-=1;}
if p[0]!=0{for i in 0..n{q[i]=p[i];}let mut f=0;let mut k=q[0];while k!=0{let(mut lo,mut hi)=(0usize,k as usize);while lo<hi{q.swap(lo,hi);lo+=1;hi-=1;}f+=1;k=q[0];}if f>best{best=f;}}
loop{if r==n{return best;}let p0=p[0];for i in 0..r{p[i]=p[i+1];}p[r]=p0;c[r]-=1;if c[r]>0{break;}r+=1;}}}
fn queens(n:i64,row:i64,cols:i64,d1:i64,d2:i64)->i64{if row==n{return 1}let mut s=0;let mut free=((1<<n)-1)& !(cols|d1|d2);while free!=0{let bit=free& -free;free^=bit;s+=queens(n,row+1,cols|bit,(d1|bit)<<1,(d2|bit)>>1);}s}
fn intmap(n:i64)->i64{let mut m:HashMap<i64,i64>=HashMap::new();for i in 0..n{*m.entry((i*7919)%200003).or_insert(0)+=1;}m.values().sum::<i64>()+m.len() as i64}
fn split(n:i64)->i64{let line="alpha,beta,gamma,delta,epsilon,zeta,eta,theta";let mut t=0;for _ in 0..n{let v:Vec<String>=std::hint::black_box(line).split(',').map(|s|s.to_string()).collect();for w in &v{t+=w.len() as i64;}}t}
fn build(n:i64)->i64{let mut s=String::new();for i in 0..n{s=s+"item "+&i.to_string()+", ";}s.len() as i64}
fn sorting(n:usize)->i64{let mut a:Vec<i64>=vec![];let mut x=12345i64;for _ in 0..n{x=x*48271%2147483647;a.push(x);}a.sort();a[n/2]}
fn collatz(n:i64)->i64{let mut best=0;for i in 1..n{let mut x=i;let mut c=0;while x!=1{if x%2==0{x>>=1}else{x=3*x+1}c+=1;}if c>best{best=c}}best}
fn floyd(n:usize)->i64{let mut d=vec![1000000i64;n*n];let mut x=7i64;for _ in 0..n*8{x=x*48271%2147483647;d[(x%(n*n)as i64)as usize]=x%100+1;}
for k in 0..n{for i in 0..n{let ik=d[i*n+k];for j in 0..n{let t=d[k*n+j]+ik;if t<d[i*n+j]{d[i*n+j]=t;}}}}d.iter().sum()}
fn insertion(n:usize)->i64{let mut a:Vec<i64>=vec![];let mut x=12345i64;for _ in 0..n{x=x*48271%2147483647;a.push(x);}for i in 1..n{let v=a[i];let mut j=i as i64-1;while j>=0&&a[j as usize]>v{a[(j+1)as usize]=a[j as usize];j-=1;}a[(j+1)as usize]=v;}a[n/2]}
fn matf(n:usize)->f64{let a=vec![1.5f64;n*n];let b=vec![0.25f64;n*n];let mut c=vec![0.0f64;n*n];for i in 0..n{for j in 0..n{let mut s=0.0;for k in 0..n{s+=a[i*n+k]*b[k*n+j];}c[i*n+j]=s;}}c[5]}
fn main(){let n=std::env::var("BENCH").unwrap_or_default();match n.as_str(){"trees"=>println!("{}",trees()),"nbody"=>println!("{}",(nbody(1000000)*1000.0) as i64),"mandel"=>println!("{}",mandel(600)),"fannkuch"=>println!("{}",fannkuch(9)),"queens"=>println!("{}",queens(11,0,0,0,0)),"intmap"=>println!("{}",intmap(5000000)),"split"=>println!("{}",split(500000)),"build"=>println!("{}",build(1000000)),"sorting"=>println!("{}",sorting(1000000)),"collatz"=>println!("{}",collatz(1000000)),"floyd"=>println!("{}",floyd(400)),"insertion"=>println!("{}",insertion(20000)),"matf"=>println!("{}",matf(400)),_=>{}}}
