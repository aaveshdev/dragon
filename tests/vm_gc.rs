use dragon_lib::engine::*;
use std::collections::HashMap;
use std::sync::{Arc, Mutex};

/// Serialize integration tests that exercise the global VM GC so reclamation
/// counts are deterministic even when `cargo test` runs tests in parallel.
static GC_TEST_LOCK: Mutex<()> = Mutex::new(());

fn run_dragon(src: &str) -> Result<Vec<String>, DgnError> {
    let output: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));

    let env = Arc::new(Mutex::new(Env::new(None, None)));
    gc_register_env(&env);
    env.lock()
        .unwrap()
        .store
        .insert("__modules__".into(), DgnValue::new_map(HashMap::new()));
    populate_builtins(env.clone());

    let out_ln = output.clone();
    env.lock()
        .unwrap()
        .set(
            "showln",
            native_fn(move |args| {
                let s = args.iter().map(val_to_string).collect::<Vec<_>>().join(" ");
                out_ln.lock().unwrap().push(s);
                Ok(DgnValue::Null)
            }),
        )
        .unwrap();

    let tokens = lex(src)?;
    let mut parser = Parser::new(tokens);
    let ast = parser.parse().map_err(|e| DgnError::new(&e, 0))?;
    let mut chunk = Chunk::new();
    Compiler::compile_stmt(&mut chunk, &ast);
    chunk.emit(Instruction::Halt, 0);

    let rt = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_time()
        .build()
        .unwrap();

    rt.block_on(async {
        let mut vm = Vm::new();
        vm.run(&chunk, env.clone()).await
    })?;

    drop(env);
    // Clean up any cycles from this test script's root env before returning.
    gc_collect();

    let lines = output.lock().unwrap().clone();
    Ok(lines)
}

#[test]
fn reclaims_unreachable_list_cycles_issue_2() {
    let _guard = GC_TEST_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    gc_collect();

    let out = run_dragon(
        r#"
func make_cycles() {
    i = 0
    while i < 500 {
        a = []
        b = []
        a.push(b)
        b.push(a)
        i = i + 1
    }
}
make_cycles()
r1 = gc()
r2 = gc()
showln(r1)
showln(r2)
"#,
    )
    .expect("script should succeed");

    let r1: usize = out[0].parse().expect("numeric count");
    let r2: usize = out[1].parse().expect("numeric count");
    assert!(r1 >= 1000, "expected >= 1000 reclaimed cyclic lists, got {r1}");
    assert_eq!(r2, 0, "expected second gc() to reclaim 0, got {r2}");
}

#[test]
fn preserves_live_locals_nested_frames_loops_and_map_callbacks() {
    let _guard = GC_TEST_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    gc_collect();

    let out = run_dragon(
        r#"
func trigger_gc() {
    // Allocate a dead cycle alongside live caller state.
    d1 = []
    d2 = []
    d1.push(d2)
    d2.push(d1)
    d1 = null
    d2 = null
    gc()
    return [4, 5]
}

func inner(xs, mp) {
    local_list = [10, 20, 30]
    local_map = {k: "ok"}
    gc()

    // Mid-expression operand stack temporary + call that runs gc().
    combined = [1, 2, 3] + trigger_gc()

    // Live for-loop iterator stack across gc().
    loop_acc = []
    for item in [[100], [200], [300]] {
        gc()
        loop_acc.push(item[0])
    }

    // Native callback (list.map) holding intermediate Vec across gc().
    mapped = [1, 2, 3].map(func(x) {
        gc()
        return [x * 10]
    })

    showln("xs:", xs)
    showln("mp:", mp.name)
    showln("local_list:", local_list)
    showln("local_map:", local_map.k)
    showln("combined:", combined)
    showln("loop_acc:", loop_acc)
    showln("mapped:", mapped)
}

func outer() {
    xs = [7, 8, 9]
    mp = {name: "dragon"}
    inner(xs, mp)
    showln("outer_xs:", xs)
}

outer()
"#,
    )
    .expect("script should succeed");

    assert_eq!(
        out,
        vec![
            "xs: [7, 8, 9]",
            "mp: dragon",
            "local_list: [10, 20, 30]",
            "local_map: ok",
            "combined: [1, 2, 3, 4, 5]",
            "loop_acc: [100, 200, 300]",
            "mapped: [[10], [20], [30]]",
            "outer_xs: [7, 8, 9]",
        ]
    );
}

#[test]
fn collects_class_instance_and_bound_method_cycles() {
    let _guard = GC_TEST_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    gc_collect();

    let out = run_dragon(
        r#"
class Node {
    func init(v) {
        this.v = v
        this.next = null
    }
}

class Widget {
    func init(label) {
        this.label = label
        this.cb = this.get_label
    }
    func get_label() {
        return this.label
    }
}

func make_garbage() {
    i = 0
    while i < 50 {
        a = new Node(i)
        b = new Node(i + 1)
        a.next = b
        b.next = a

        w = new Widget("dead")
        i = i + 1
    }
}

live_w = new Widget("alive")
make_garbage()
reclaimed = gc()
showln(reclaimed)
showln(live_w.cb())
"#,
    )
    .expect("script should succeed");

    let reclaimed: usize = out[0].parse().expect("numeric count");
    // 50 * (2 Nodes + 1 Widget + 1 bound method) = 200 cyclic objects.
    assert!(
        reclaimed >= 200,
        "expected >= 200 reclaimed instance/bound-method objects, got {reclaimed}"
    );
    assert_eq!(out[1], "alive");
}

#[test]
fn collects_dead_closures_and_local_classes_while_preserving_returned_closures() {
    let _guard = GC_TEST_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    gc_collect();

    let out = run_dragon(
        r#"
func make_one_dead_closure() {
    func recurse() {
        return recurse
    }
    xs = []
    f = func() { return xs }
    xs.push(f)
}

func make_dead_closures() {
    i = 0
    while i < 40 {
        make_one_dead_closure()
        i = i + 1
    }
}

func make_dead_class() {
    class Temp {
        func val() { return 123 }
    }
    t = new Temp()
    return t.val()
}

func make_counter(start) {
    box = [start]
    return func() {
        box[0] = box[0] + 1
        return box[0]
    }
}

c = make_counter(10)
make_dead_closures()
v = make_dead_class()
reclaimed = gc()
showln(reclaimed)
showln(v)
showln(c())
showln(c())
"#,
    )
    .expect("script should succeed");

    let reclaimed: usize = out[0].parse().expect("numeric count");
    assert!(reclaimed >= 40, "expected dead closures/classes reclaimed, got {reclaimed}");
    assert_eq!(out[1], "123");
    assert_eq!(out[2], "11");
    assert_eq!(out[3], "12");
}

#[test]
fn preserves_pending_async_promises_during_gc() {
    let _guard = GC_TEST_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    gc_collect();

    let out = run_dragon(
        r#"
async func worker(data) {
    sleep(0.05)
    return data
}

p = worker([10, 20, 30])
gc()
res = await p
showln(res)
"#,
    )
    .expect("script should succeed");

    assert_eq!(out, vec!["[10, 20, 30]"]);
}

#[test]
fn concurrent_threads_and_gc_do_not_corrupt_or_deadlock() {
    let _guard = GC_TEST_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    gc_collect();

    let out = run_dragon(
        r#"
import "thread"

results = [0, 0, 0, 0]

func worker(idx) {
    acc = 0
    i = 0
    while i < 50 {
        xs = [i, i + 1, i + 2]
        // Create cyclic garbage while also mutating live lists and running gc().
        c1 = []
        c2 = []
        c1.push(c2)
        c2.push(c1)
        c1 = null
        c2 = null
        if i % 10 == 0 {
            gc()
        }
        acc = acc + xs[0] + xs[1] + xs[2]
        i = i + 1
    }
    results[idx] = acc
}

thread.spawn(worker, [0])
thread.spawn(worker, [1])
thread.spawn(worker, [2])
thread.spawn(worker, [3])

// Wait for worker threads to finish while main thread also calls gc().
waited = 0
while ((results[0] == 0 or results[1] == 0 or results[2] == 0 or results[3] == 0) and waited < 200) {
    gc()
    sleep(0.01)
    waited = waited + 1
}

showln(results)
"#,
    )
    .expect("script should succeed");

    // sum_{i=0..49} (3i + 3) = 3 * (49*50/2) + 150 = 3825
    assert_eq!(out, vec!["[3825, 3825, 3825, 3825]"]);
}

#[test]
fn auto_gc_reclaims_cycles_during_long_loop_without_manual_gc() {
    let _guard = GC_TEST_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    gc_collect();

    let out = run_dragon(
        r#"
func spam_cycles() {
    i = 0
    while i < 6000 {
        a = []
        b = []
        a.push(b)
        b.push(a)
        i = i + 1
    }
}
spam_cycles()
remaining = gc()
showln(remaining)
"#,
    )
    .expect("script should succeed");

    let remaining: usize = out[0].parse().expect("numeric count");
    assert!(
        remaining < 12000,
        "expected auto-GC to collect earlier cycles during loop (12000 allocated, {remaining} still remaining at end)"
    );
}
