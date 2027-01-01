const fib=n=>n<2?n:fib(n-1)+fib(n-2);
function mix(n){let s=1;for(let i=0;i<n;i++)s=(s*31+i)&65535;return s}
function divide(n,d){let a=5;for(let i=0;i<n;i++){a=(a*31+i)&2147483647;a-=Math.floor(a/d)}return a}
function spring(n){let x=0,v=1;for(let i=0;i<n;i++){v-=x*0.01;x+=v*0.01}return x}
function sieve(n,A){const a=new A(n+1);let f=0;for(let i=2;i<=n;i++)if(a[i]===0){f++;for(let j=i+i;j<=n;j+=i)a[j]=1}return f}
class Ball{constructor(x,v){this.x=x;this.v=v;this.hits=0}step(dt){this.x+=this.v*dt;if(this.x>10){this.v=-this.v;this.hits++}if(this.x<0){this.v=-this.v;this.hits++}}}
function balls(n){const a=[];for(let i=0;i<50;i++)a.push(new Ball(i/5,1+i));for(let k=0;k<n;k++)for(const b of a)b.step(0.01);return a.reduce((h,b)=>h+b.hits,0)}
function words(n){const m=new Map();for(let i=0;i<n;i++){const k="k"+i%500;m.set(k,(m.get(k)??0)+i)}return m.size}
function objects(n){const a=[];for(let i=0;i<n;i++)a.push(new Ball(i,0.5));return a.length}
function texts(n){const a=[];for(let i=0;i<n;i++)a.push("k"+i);return a.length}
function addLists(n,k){const a=new Float64Array(1000),b=new Float64Array(1000).fill(1.5),c=new Float64Array(1000).fill(0.25);for(let r=0;r<n;r++){b[r%1000]=r;for(let i=0;i<1000;i++)a[i]=b[i]+c[i]*k}return a[7]}
function total(n){const a=new Array(1000).fill(3);let t=0;for(let r=0;r<n;r++){a[r%1000]=r;for(let i=0;i<1000;i++)t+=a[i]}return t}
function shell(n){const a=new Array(n).fill(0);let x=12345;for(let i=0;i<n;i++){x=x*48271%2147483647;a[i]=x}for(let gap=n>>1;gap>0;gap>>=1)for(let i=gap;i<n;i++){const v=a[i];let j=i;while(j>=gap&&a[j-gap]>v){a[j]=a[j-gap];j-=gap}a[j]=v}return a[n>>1]}
function knap(items,cap){const best=new Array(cap+1).fill(0);for(let i=1;i<=items;i++){const w=i*7%91+5,v=i*13%83+1;for(let c=cap;c>=w;c--){const t=best[c-w]+v;if(t>best[c])best[c]=t}}return best[cap]}
function matmul(n){const a=new Array(n*n).fill(0),b=new Array(n*n).fill(0),c=new Array(n*n).fill(0);for(let i=0;i<n*n;i++){a[i]=i%17;b[i]=i%13}for(let i=0;i<n;i++)for(let j=0;j<n;j++){let s=0;for(let k=0;k<n;k++)s+=a[i*n+k]*b[k*n+j];c[i*n+j]=s}return c[n*n-5]}
function gcd(a,b){while(b!==0){const t=a%b;a=b;b=t}return a}
function gcds(n){let s=0;for(let i=1;i<=n;i++)s+=gcd(i&1023,36);return s}
class Vec{constructor(x,y,z){this.x=x;this.y=y;this.z=z}plus(o){return new Vec(this.x+o.x,this.y+o.y,this.z+o.z)}times(k){return new Vec(this.x*k,this.y*k,this.z*k)}dot(o){return this.x*o.x+this.y*o.y+this.z*o.z}}
function vecs(n){let p=new Vec(0,0,0),s=0;const v=new Vec(1,.5,.25);for(let i=0;i<n;i++){p=p.plus(v.times(.001));s+=p.dot(v)}return s}
console.log({fib:()=>fib(35),mix:()=>mix(3e8),divide:()=>divide(1e8,7),divide_by:()=>divide(1e8,Number(process.env.BY??7)),add_lists:()=>addLists(3e5,2),total:()=>total(3e5),shell:()=>shell(1e6),knap:()=>knap(400,200000),matmul:()=>matmul(400),gcds:()=>gcds(2e7),vecs:()=>vecs(5e7),spring:()=>spring(1e8),sieve:()=>sieve(1e7,Int32Array),sieve_float:()=>sieve(1e7,Float64Array),balls:()=>balls(2e6),words:()=>words(3e6),objects:()=>objects(1e6),texts:()=>texts(1e6)}[process.env.BENCH]());
