use super::*;
use std::collections::VecDeque;
use std::sync::atomic::{fence, Ordering};
use std::sync::{OnceLock, Weak};

const DEFAULT_MIN_THRESHOLD: usize = 4096;

#[derive(Copy, Clone, Eq, PartialEq, Hash, Debug)]
enum NodeId {
    List(usize),
    Map(usize),
    Env(usize),
    Func(usize),
    Promise(usize),
}

enum WeakNode {
    List(Weak<Mutex<Vec<DgnValue>>>),
    Map(Weak<Mutex<HashMap<String, DgnValue>>>),
    Env(Weak<Mutex<Env>>),
    Func(Weak<DgnFunc>),
    Promise(Weak<AsyncMutex<PromiseState>>),
}

impl WeakNode {
    fn upgrade(&self) -> Option<StrongNode> {
        match self {
            WeakNode::List(w) => w.upgrade().map(StrongNode::List),
            WeakNode::Map(w) => w.upgrade().map(StrongNode::Map),
            WeakNode::Env(w) => w.upgrade().map(StrongNode::Env),
            WeakNode::Func(w) => w.upgrade().map(StrongNode::Func),
            WeakNode::Promise(w) => w.upgrade().map(StrongNode::Promise),
        }
    }

    fn strong_count(&self) -> usize {
        match self {
            WeakNode::List(w) => w.strong_count(),
            WeakNode::Map(w) => w.strong_count(),
            WeakNode::Env(w) => w.strong_count(),
            WeakNode::Func(w) => w.strong_count(),
            WeakNode::Promise(w) => w.strong_count(),
        }
    }
}

enum StrongNode {
    List(Arc<Mutex<Vec<DgnValue>>>),
    Map(Arc<Mutex<HashMap<String, DgnValue>>>),
    Env(Arc<Mutex<Env>>),
    Func(Arc<DgnFunc>),
    Promise(Arc<AsyncMutex<PromiseState>>),
}

impl StrongNode {
    fn id(&self) -> NodeId {
        match self {
            StrongNode::List(a) => NodeId::List(Arc::as_ptr(a) as usize),
            StrongNode::Map(a) => NodeId::Map(Arc::as_ptr(a) as usize),
            StrongNode::Env(a) => NodeId::Env(Arc::as_ptr(a) as usize),
            StrongNode::Func(a) => NodeId::Func(Arc::as_ptr(a) as usize),
            StrongNode::Promise(a) => NodeId::Promise(Arc::as_ptr(a) as usize),
        }
    }

    fn strong_count(&self) -> usize {
        match self {
            StrongNode::List(a) => Arc::strong_count(a),
            StrongNode::Map(a) => Arc::strong_count(a),
            StrongNode::Env(a) => Arc::strong_count(a),
            StrongNode::Func(a) => Arc::strong_count(a),
            StrongNode::Promise(a) => Arc::strong_count(a),
        }
    }
}

enum LockedSlot<'a> {
    List(std::sync::MutexGuard<'a, Vec<DgnValue>>),
    Map(std::sync::MutexGuard<'a, HashMap<String, DgnValue>>),
    Env(std::sync::MutexGuard<'a, Env>),
    Promise(tokio::sync::MutexGuard<'a, PromiseState>),
    Func,
    Skipped,
}

struct GcInner {
    objects: Vec<WeakNode>,
    allocations: usize,
    threshold: usize,
}

/// Trial-deletion cycle collector for `Arc`-backed Dragon VM containers.
///
/// Instead of walking a manually maintained root set (which would miss live
/// function call frames, operand stack temporaries, native callback state,
/// and concurrent tasks), this collector uses `Arc::strong_count` to identify
/// exact external roots:
///
/// 1. Deduplicate live weak handles and upgrade one temporary `Arc` per node.
/// 2. `try_lock()` every mutex-backed container; any currently locked or
///    pending node is excluded from the candidate set so it (and everything
///    reachable from it) is conservatively treated as externally rooted.
/// 3. Read `strong_count - 1` for immutable `DgnFunc`s first, issue a `SeqCst`
///    fence, then read `strong_count - 1` for all locked containers so no
///    concurrent reference hand-off from a `DgnFunc` to its closure can hide a
///    live reference.
/// 4. Subtract internal edges within the candidate set. Any node with remaining
///    external references (`ext_refs > 0`) is a true root; BFS marks all nodes
///    reachable from roots as live.
/// 5. Move contents out of all unreachable nodes while locks are held, drop
///    all locks first, and then drop the moved-out values and temporary `Arc`s
///    to break cycles without running destructors under locks.
pub struct GcHeap {
    inner: Mutex<GcInner>,
    collect_lock: Mutex<()>,
    min_threshold: usize,
}

impl GcHeap {
    pub fn new() -> Self {
        Self::with_threshold(DEFAULT_MIN_THRESHOLD)
    }

    pub fn with_threshold(min_threshold: usize) -> Self {
        let min_threshold = min_threshold.max(1);
        GcHeap {
            inner: Mutex::new(GcInner {
                objects: Vec::new(),
                allocations: 0,
                threshold: min_threshold,
            }),
            collect_lock: Mutex::new(()),
            min_threshold,
        }
    }

    pub fn register(&self, val: &DgnValue) {
        let node = match val {
            DgnValue::List(l) => WeakNode::List(Arc::downgrade(l)),
            DgnValue::Map(m) | DgnValue::Instance(m) => WeakNode::Map(Arc::downgrade(m)),
            DgnValue::Class(e) => WeakNode::Env(Arc::downgrade(e)),
            DgnValue::Func(f) if !f.is_native => WeakNode::Func(Arc::downgrade(f)),
            DgnValue::Promise(p) => WeakNode::Promise(Arc::downgrade(p)),
            _ => return,
        };
        self.register_node(node);
    }

    pub fn register_env(&self, env: &Arc<Mutex<Env>>) {
        self.register_node(WeakNode::Env(Arc::downgrade(env)));
    }

    fn register_node(&self, node: WeakNode) {
        let should_auto = {
            let mut inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            inner.objects.push(node);
            inner.allocations += 1;
            inner.allocations >= inner.threshold
        };
        if should_auto {
            self.auto_collect();
        }
    }

    #[allow(dead_code)]
    pub fn check_auto(&self) -> usize {
        let should_check = {
            let inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            inner.allocations >= inner.threshold
        };
        if should_check {
            self.auto_collect()
        } else {
            0
        }
    }

    fn auto_collect(&self) -> usize {
        let Ok(_collect_guard) = self.collect_lock.try_lock() else {
            return 0;
        };
        let need_full = {
            let mut inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            if inner.allocations < inner.threshold {
                return 0;
            }
            inner.objects.retain(|w| w.strong_count() > 0);
            if inner.objects.len() < inner.threshold {
                inner.allocations = 0;
                false
            } else {
                true
            }
        };
        if need_full {
            self.collect_locked()
        } else {
            0
        }
    }

    pub fn collect(&self) -> usize {
        let _collect_guard = self.collect_lock.lock().unwrap_or_else(|e| e.into_inner());
        self.collect_locked()
    }

    #[cfg(test)]
    pub fn tracked_count(&self) -> usize {
        let mut inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
        inner.objects.retain(|w| w.strong_count() > 0);
        inner.objects.len()
    }

    fn collect_locked(&self) -> usize {
        // Step 1: Snapshot & deduplicate live weak entries without holding any container locks.
        let nodes: Vec<(NodeId, StrongNode)> = {
            let mut inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            let mut seen = HashSet::with_capacity(inner.objects.len());
            let mut strong = Vec::with_capacity(inner.objects.len());
            inner.objects.retain(|weak| {
                if let Some(node) = weak.upgrade() {
                    let id = node.id();
                    if seen.insert(id) {
                        strong.push((id, node));
                        true
                    } else {
                        false
                    }
                } else {
                    false
                }
            });
            strong
        };

        if nodes.is_empty() {
            let mut inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            inner.allocations = 0;
            inner.threshold = self.min_threshold;
            return 0;
        }

        let reclaimed = {
            // Step 2: Try-lock every mutex-backed candidate; skip contended/pending nodes.
            let n = nodes.len();
            let mut locked_slots: Vec<LockedSlot<'_>> = Vec::with_capacity(n);
            let mut in_set = vec![false; n];
            let mut id_to_idx: HashMap<NodeId, usize> = HashMap::with_capacity(n);

            for (i, (id, node)) in nodes.iter().enumerate() {
                let slot = match node {
                    StrongNode::List(l) => match l.try_lock() {
                        Ok(g) => LockedSlot::List(g),
                        Err(_) => LockedSlot::Skipped,
                    },
                    StrongNode::Map(m) => match m.try_lock() {
                        Ok(g) => LockedSlot::Map(g),
                        Err(_) => LockedSlot::Skipped,
                    },
                    StrongNode::Env(e) => match e.try_lock() {
                        Ok(g) => LockedSlot::Env(g),
                        Err(_) => LockedSlot::Skipped,
                    },
                    StrongNode::Promise(p) => match p.try_lock() {
                        Ok(g) => {
                            if matches!(&*g, PromiseState::Pending(_)) {
                                drop(g);
                                LockedSlot::Skipped
                            } else {
                                LockedSlot::Promise(g)
                            }
                        }
                        Err(_) => LockedSlot::Skipped,
                    },
                    StrongNode::Func(_) => LockedSlot::Func,
                };

                if !matches!(slot, LockedSlot::Skipped) {
                    in_set[i] = true;
                    id_to_idx.insert(*id, i);
                }
                locked_slots.push(slot);
            }

            // Step 3: Read strong counts (minus 1 for our own temporary handle in `nodes`).
            // Read immutable `Func` nodes first, fence, then read locked container nodes.
            let mut ext_refs = vec![0isize; n];
            for i in 0..n {
                if in_set[i] && matches!(nodes[i].1, StrongNode::Func(_)) {
                    ext_refs[i] = (nodes[i].1.strong_count() as isize) - 1;
                }
            }
            fence(Ordering::SeqCst);
            for i in 0..n {
                if in_set[i] && !matches!(nodes[i].1, StrongNode::Func(_)) {
                    ext_refs[i] = (nodes[i].1.strong_count() as isize) - 1;
                }
            }

            // Step 4: Record internal edges and subtract internal references.
            let mut edges: Vec<Vec<usize>> = vec![Vec::new(); n];
            for i in 0..n {
                if !in_set[i] {
                    continue;
                }
                let src_is_func = matches!(nodes[i].1, StrongNode::Func(_));
                let mut record_edge = |child_id: NodeId| {
                    if let Some(&j) = id_to_idx.get(&child_id) {
                        edges[i].push(j);
                        // Keep Func -> Func edges conservative so lockless hop depth stays <= 1.
                        if !(src_is_func && matches!(nodes[j].1, StrongNode::Func(_))) {
                            ext_refs[j] -= 1;
                        }
                    }
                };

                match &locked_slots[i] {
                    LockedSlot::List(guard) => {
                        for val in guard.iter() {
                            if let Some(cid) = value_node_id(val) {
                                record_edge(cid);
                            }
                        }
                    }
                    LockedSlot::Map(guard) => {
                        for val in guard.values() {
                            if let Some(cid) = value_node_id(val) {
                                record_edge(cid);
                            }
                        }
                    }
                    LockedSlot::Env(guard) => {
                        for val in guard.store.values() {
                            if let Some(cid) = value_node_id(val) {
                                record_edge(cid);
                            }
                        }
                        if let Some(parent) = &guard.parent {
                            record_edge(NodeId::Env(Arc::as_ptr(parent) as usize));
                        }
                    }
                    LockedSlot::Promise(guard) => {
                        if let PromiseState::Resolved(Ok(val)) = &**guard {
                            if let Some(cid) = value_node_id(val) {
                                record_edge(cid);
                            }
                        }
                    }
                    LockedSlot::Func => {
                        if let StrongNode::Func(f) = &nodes[i].1 {
                            record_edge(NodeId::Env(Arc::as_ptr(&f.closure) as usize));
                            if let Some(bt) = &f.bound_this {
                                if let Some(cid) = value_node_id(bt) {
                                    record_edge(cid);
                                }
                            }
                        }
                    }
                    LockedSlot::Skipped => {}
                }
            }

            // Step 5: Propagate liveness via BFS from all externally rooted nodes.
            let mut live = vec![false; n];
            let mut queue = VecDeque::new();
            for i in 0..n {
                if in_set[i] && ext_refs[i] > 0 {
                    live[i] = true;
                    queue.push_back(i);
                }
            }
            while let Some(u) = queue.pop_front() {
                for &v in &edges[u] {
                    if !live[v] {
                        live[v] = true;
                        queue.push_back(v);
                    }
                }
            }

            // Step 6: Extract internal contents of unreachable nodes while locks are held.
            let mut garbage_lists: Vec<Vec<DgnValue>> = Vec::new();
            let mut garbage_maps: Vec<HashMap<String, DgnValue>> = Vec::new();
            let mut garbage_envs: Vec<(HashMap<String, DgnValue>, Option<Arc<Mutex<Env>>>)> = Vec::new();
            let mut garbage_promises: Vec<PromiseState> = Vec::new();
            let mut reclaimed = 0usize;

            for i in 0..n {
                if !in_set[i] || live[i] {
                    continue;
                }
                reclaimed += 1;
                match &mut locked_slots[i] {
                    LockedSlot::List(guard) => {
                        garbage_lists.push(std::mem::take(&mut **guard));
                    }
                    LockedSlot::Map(guard) => {
                        garbage_maps.push(std::mem::take(&mut **guard));
                    }
                    LockedSlot::Env(guard) => {
                        garbage_envs.push((std::mem::take(&mut guard.store), guard.parent.take()));
                    }
                    LockedSlot::Promise(guard) => {
                        garbage_promises.push(std::mem::replace(
                            &mut **guard,
                            PromiseState::Resolved(Ok(DgnValue::Null)),
                        ));
                    }
                    LockedSlot::Func | LockedSlot::Skipped => {}
                }
            }

            // Step 7a: Release all container locks before running any destructors.
            drop(locked_slots);
            drop(garbage_lists);
            drop(garbage_maps);
            drop(garbage_envs);
            drop(garbage_promises);

            reclaimed
        };

        // Step 7b: Drop temporary strong references so broken cycles are deallocated immediately.
        drop(nodes);

        // Step 8: Prune newly dead weak entries and update adaptive threshold.
        {
            let mut inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            inner.objects.retain(|w| w.strong_count() > 0);
            let surviving = inner.objects.len();
            inner.allocations = 0;
            inner.threshold = surviving.saturating_mul(2).max(self.min_threshold);
        }

        reclaimed
    }
}

fn value_node_id(val: &DgnValue) -> Option<NodeId> {
    match val {
        DgnValue::List(l) => Some(NodeId::List(Arc::as_ptr(l) as usize)),
        DgnValue::Map(m) | DgnValue::Instance(m) => Some(NodeId::Map(Arc::as_ptr(m) as usize)),
        DgnValue::Class(e) => Some(NodeId::Env(Arc::as_ptr(e) as usize)),
        DgnValue::Func(f) => Some(NodeId::Func(Arc::as_ptr(f) as usize)),
        DgnValue::Promise(p) => Some(NodeId::Promise(Arc::as_ptr(p) as usize)),
        _ => None,
    }
}

fn global_heap() -> &'static GcHeap {
    static HEAP: OnceLock<GcHeap> = OnceLock::new();
    HEAP.get_or_init(GcHeap::new)
}

pub fn gc_register(val: &DgnValue) {
    global_heap().register(val);
}

pub fn gc_register_env(env: &Arc<Mutex<Env>>) {
    global_heap().register_env(env);
}

#[allow(dead_code)]
pub fn gc_check_auto() {
    global_heap().check_auto();
}

pub fn gc_collect() -> usize {
    global_heap().collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn make_list(heap: &GcHeap) -> Arc<Mutex<Vec<DgnValue>>> {
        let l = Arc::new(Mutex::new(Vec::new()));
        heap.register(&DgnValue::List(l.clone()));
        l
    }

    fn make_map(heap: &GcHeap) -> Arc<Mutex<HashMap<String, DgnValue>>> {
        let m = Arc::new(Mutex::new(HashMap::new()));
        heap.register(&DgnValue::Map(m.clone()));
        m
    }

    #[test]
    fn collects_unreachable_list_and_map_cycles() {
        let heap = GcHeap::new();
        let weak_a;
        let weak_b;
        let weak_m;
        {
            let a = make_list(&heap);
            let b = make_list(&heap);
            let m = make_map(&heap);

            a.lock().unwrap().push(DgnValue::List(b.clone()));
            b.lock().unwrap().push(DgnValue::Map(m.clone()));
            m.lock().unwrap().insert("back".into(), DgnValue::List(a.clone()));

            weak_a = Arc::downgrade(&a);
            weak_b = Arc::downgrade(&b);
            weak_m = Arc::downgrade(&m);
        }

        // Still alive due to reference cycle before collection.
        assert!(weak_a.upgrade().is_some());
        assert!(weak_b.upgrade().is_some());
        assert!(weak_m.upgrade().is_some());

        let reclaimed = heap.collect();
        assert_eq!(reclaimed, 3);
        assert!(weak_a.upgrade().is_none());
        assert!(weak_b.upgrade().is_none());
        assert!(weak_m.upgrade().is_none());
        assert_eq!(heap.tracked_count(), 0);
    }

    #[test]
    fn preserves_live_local_containers_not_in_global_env() {
        let heap = GcHeap::new();
        let local_list = make_list(&heap);
        local_list.lock().unwrap().push(DgnValue::Int(1));
        local_list.lock().unwrap().push(DgnValue::Int(2));
        local_list.lock().unwrap().push(DgnValue::Int(3));

        // Self-cycle that IS still reachable via a Rust stack local must also survive intact.
        let live_cycle = make_list(&heap);
        live_cycle.lock().unwrap().push(DgnValue::List(live_cycle.clone()));
        live_cycle.lock().unwrap().push(DgnValue::Int(42));

        // Unreachable dead cycle alongside live locals.
        let dead_weak;
        {
            let dead = make_list(&heap);
            dead.lock().unwrap().push(DgnValue::List(dead.clone()));
            dead_weak = Arc::downgrade(&dead);
        }

        let reclaimed = heap.collect();
        assert_eq!(reclaimed, 1);
        assert!(dead_weak.upgrade().is_none());
        assert_eq!(local_list.lock().unwrap().len(), 3);
        assert_eq!(live_cycle.lock().unwrap().len(), 2);
    }

    #[test]
    fn handles_multiple_edges_and_duplicate_registration() {
        let heap = GcHeap::new();
        let weak_a;
        {
            let a = make_list(&heap);
            // Register the same list multiple times to ensure deduplication works.
            heap.register(&DgnValue::List(a.clone()));
            heap.register(&DgnValue::List(a.clone()));

            // Store two internal self-references in the same list.
            a.lock().unwrap().push(DgnValue::List(a.clone()));
            a.lock().unwrap().push(DgnValue::List(a.clone()));
            weak_a = Arc::downgrade(&a);
        }

        assert!(weak_a.upgrade().is_some());
        assert_eq!(heap.collect(), 1);
        assert!(weak_a.upgrade().is_none());
    }

    #[test]
    fn collects_dead_closure_env_cycle_and_preserves_returned_closure() {
        let heap = GcHeap::new();
        let root_env = Arc::new(Mutex::new(Env::new(None, None)));
        heap.register_env(&root_env);

        // Dead closure cycle: scope -> func -> scope (with parent -> root_env).
        let weak_dead_scope;
        let weak_dead_func;
        {
            let dead_scope = Arc::new(Mutex::new(Env::new(Some(root_env.clone()), None)));
            heap.register_env(&dead_scope);
            let dead_fn = Arc::new(DgnFunc {
                name: Some("dead".into()),
                params: vec![],
                req_params: 0,
                body: None,
                closure: dead_scope.clone(),
                is_native: false,
                is_async: false,
                native_fn: None,
                compiled_chunk: None,
                bound_this: None,
            });
            let fn_val = DgnValue::Func(dead_fn.clone());
            heap.register(&fn_val);
            dead_scope.lock().unwrap().store.insert("dead".into(), fn_val);
            weak_dead_scope = Arc::downgrade(&dead_scope);
            weak_dead_func = Arc::downgrade(&dead_fn);
        }

        // Live closure returned to caller (only `live_fn` is held externally, not `live_scope`).
        let live_fn;
        let weak_live_scope;
        {
            let live_scope = Arc::new(Mutex::new(Env::new(Some(root_env.clone()), None)));
            heap.register_env(&live_scope);
            let captured_list = make_list(&heap);
            captured_list.lock().unwrap().push(DgnValue::Int(99));
            live_scope.lock().unwrap().store.insert("xs".into(), DgnValue::List(captured_list));

            let f = Arc::new(DgnFunc {
                name: Some("live".into()),
                params: vec![],
                req_params: 0,
                body: None,
                closure: live_scope.clone(),
                is_native: false,
                is_async: false,
                native_fn: None,
                compiled_chunk: None,
                bound_this: None,
            });
            let fn_val = DgnValue::Func(f.clone());
            heap.register(&fn_val);
            live_scope.lock().unwrap().store.insert("live".into(), fn_val);
            weak_live_scope = Arc::downgrade(&live_scope);
            live_fn = f;
        }

        let reclaimed = heap.collect();
        assert_eq!(reclaimed, 2); // dead_scope + dead_fn
        assert!(weak_dead_scope.upgrade().is_none());
        assert!(weak_dead_func.upgrade().is_none());

        // Returned closure and its captured scope/data must remain intact.
        let upgraded_scope = weak_live_scope.upgrade().expect("live closure scope must survive");
        let xs = upgraded_scope.lock().unwrap().get("xs").expect("captured list must survive");
        match xs {
            DgnValue::List(l) => assert_eq!(l.lock().unwrap().len(), 1),
            _ => panic!("expected list"),
        }
        drop(live_fn);
    }

    #[test]
    fn skips_locked_containers_without_deadlock_or_corruption() {
        let heap = GcHeap::new();
        let locked_list = make_list(&heap);
        let child = make_list(&heap);
        child.lock().unwrap().push(DgnValue::Int(7));
        locked_list.lock().unwrap().push(DgnValue::List(child.clone()));
        drop(child);

        // Hold the lock while collecting: must not deadlock, and child stays intact.
        let guard = locked_list.lock().unwrap();
        assert_eq!(heap.collect(), 0);
        assert_eq!(guard.len(), 1);
        match &guard[0] {
            DgnValue::List(c) => assert_eq!(c.lock().unwrap().len(), 1),
            _ => panic!("expected list"),
        }
    }

    #[test]
    fn collects_resolved_promise_cycles_and_preserves_pending() {
        let heap = GcHeap::new();

        let weak_resolved;
        {
            let p = Arc::new(AsyncMutex::new(PromiseState::Resolved(Ok(DgnValue::Null))));
            let p_val = DgnValue::Promise(p.clone());
            heap.register(&p_val);
            *p.try_lock().unwrap() = PromiseState::Resolved(Ok(p_val));
            weak_resolved = Arc::downgrade(&p);
        }

        let pending = Arc::new(AsyncMutex::new(PromiseState::Pending(Arc::new(AsyncMutex::new(None)))));
        heap.register(&DgnValue::Promise(pending.clone()));

        let reclaimed = heap.collect();
        assert_eq!(reclaimed, 1);
        assert!(weak_resolved.upgrade().is_none());
        assert!(matches!(&*pending.try_lock().unwrap(), PromiseState::Pending(_)));
    }

    #[test]
    fn auto_collect_reclaims_cycles_without_manual_gc() {
        let heap = GcHeap::with_threshold(32);
        for _ in 0..200 {
            let a = make_list(&heap);
            let b = make_list(&heap);
            a.lock().unwrap().push(DgnValue::List(b.clone()));
            b.lock().unwrap().push(DgnValue::List(a.clone()));
        }
        // Without auto-GC, 400 leaked lists would remain tracked.
        assert!(
            heap.tracked_count() < 64,
            "expected auto-GC to bound tracked objects, got {}",
            heap.tracked_count()
        );
    }

    #[test]
    fn collects_bound_method_cycle() {
        let heap = GcHeap::new();
        let class_env = Arc::new(Mutex::new(Env::new(None, None)));
        heap.register_env(&class_env);

        let weak_inst;
        let weak_bound;
        {
            let inst = Arc::new(Mutex::new(HashMap::new()));
            let inst_val = DgnValue::Instance(inst.clone());
            heap.register(&inst_val);

            let bound = Arc::new(DgnFunc {
                name: Some("on_tap".into()),
                params: vec![],
                req_params: 0,
                body: None,
                closure: class_env.clone(),
                is_native: false,
                is_async: false,
                native_fn: None,
                compiled_chunk: None,
                bound_this: Some(inst_val),
            });
            let bound_val = DgnValue::Func(bound.clone());
            heap.register(&bound_val);

            inst.lock().unwrap().insert("cb".into(), bound_val);
            weak_inst = Arc::downgrade(&inst);
            weak_bound = Arc::downgrade(&bound);
        }

        assert!(weak_inst.upgrade().is_some());
        assert!(weak_bound.upgrade().is_some());
        assert_eq!(heap.collect(), 2);
        assert!(weak_inst.upgrade().is_none());
        assert!(weak_bound.upgrade().is_none());
    }
}
