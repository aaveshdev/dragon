package org.dragonlang.runtime

import android.content.Context
import android.content.res.Configuration
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.SystemClock
import android.view.Choreographer
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.max

class DragonHost(private val activity: ComponentActivity) {
    var frame by mutableStateOf<JSONObject?>(null)
        private set
    var fatalError by mutableStateOf<String?>(null)
        private set

    val drawers = mutableStateMapOf<String, Boolean>()

    val listStates = HashMap<Int, LazyListState>()
    val scrollStates = HashMap<Int, ScrollState>()
    var uiScope: CoroutineScope? = null

    private val main = Handler(Looper.getMainLooper())
    // Finished frames go to the main thread through this one. Its messages do not wait behind a
    // layout that is already scheduled, which would hold a frame back for a whole screen refresh.
    private val arrivals =
        if (android.os.Build.VERSION.SDK_INT >= 28) Handler.createAsync(Looper.getMainLooper()) else main
    // Every call into the Dragon runtime runs on this handler's thread. It is the main thread for
    // ordinary apps. A screen with a 3D view moves it to a thread of its own, so that building and
    // reading frames no longer takes time from drawing them.
    @Volatile private var engine = main
    private var moving = false
    // Frames and commands handed from the engine thread to the main thread.
    private val pending = AtomicReference<ReadyFrame?>(null)
    private val commands = ConcurrentLinkedQueue<JSONObject>()
    // While the engine has its own thread, this one turns its text into frames, in order. The engine
    // can then build the next frame at the same time. `ahead` counts frames built since the screen
    // last took one.
    @Volatile private var reader: Handler? = null
    private val ahead = AtomicInteger(0)
    private val frames = FrameReader()
    private var started = false
    private var rapidTick = false
    // A Choreographer belongs to one thread; it is replaced when the engine moves.
    private var choreographer = Choreographer.getInstance()
    @Volatile private var running = false
    // Nothing is on screen between ON_STOP and ON_START. Display-rate ticks wait for the return;
    // plain timers keep going. Both are used on the engine thread only.
    private var hidden = false
    private var held = false
    private var nextGameDue = 0L
    private val displayTick: Choreographer.FrameCallback = object : Choreographer.FrameCallback {
        override fun doFrame(frameTimeNanos: Long) {
            if (!running || fatalError != null) return
            // On high-refresh displays, use the same ~60Hz game tick rather
            // than doubling simulation/JSON work. A slower display ticks each vsync.
            if (SystemClock.uptimeMillis() < nextGameDue) {
                choreographer.postFrameCallback(this)
                return
            }
            loop.run()
        }
    }
    private var perfStart = 0L
    private var perfTicks = 0
    private var perfRenders = 0
    private var perfTickNs = 0L
    private var perfNativeNs = 0L
    private var perfNativeMax = 0L
    @Volatile private var perfParseNs = 0L
    private var perfWaits = 0
    @Volatile private var perfShown = 0
    @Volatile private var perfRebuilds = 0
    @Volatile private var perfWaitNs = 0L
    @Volatile private var arrivedAt = 0L
    private var perfMaxCpu = 0L
    // Memory cleanup, measured on the frames it falls in.
    private var lastTickNs = 0L
    private val gcPerf = GcPerf()

    private class GcPerf {
        private var runs = -1L
        private var count = 0L
        private var cleanMs = 0.0
        private var cleanMax = 0.0
        private var plain = 0
        private var plainMs = 0.0
        private var before = 0L
        private var after = 0L
        private var bytes = 0L

        @Synchronized fun frame(stats: org.json.JSONArray?, ms: Double) {
            if (stats == null) return
            val now = stats.optLong(0)
            val fresh = if (runs < 0) 0 else now - runs
            runs = now
            if (fresh > 0) {
                count += fresh
                cleanMs += ms
                cleanMax = maxOf(cleanMax, ms)
            } else {
                plain++
                plainMs += ms
            }
            before = stats.optLong(1)
            after = stats.optLong(2)
            bytes = stats.optLong(3)
        }

        @Synchronized fun report(seconds: Double): String {
            val text = "gc/s=${count / seconds} gcFrameAvgMs=${cleanMs / maxOf(1L, count)} gcFrameMaxMs=$cleanMax plainFrameAvgMs=${plainMs / maxOf(1, plain)} objectsBefore=$before objectsAfter=$after heapMB=${bytes / 1e6}"
            count = 0; cleanMs = 0.0; cleanMax = 0.0; plain = 0; plainMs = 0.0
            return text
        }
    }
    private var perfPlatformNs = 0L
    private var perfBytes = 0L

    private fun reportPerf() {
        val now = System.nanoTime()
        if (perfStart == 0L) { perfStart = now; return }
        val elapsed = now - perfStart
        if (elapsed < 2_000_000_000L) return
        val ticks = maxOf(1, perfTicks)
        val renders = maxOf(1, perfRenders)
        android.util.Log.i("DragonPerf", "background=${engine !== main} abi=${android.os.Build.SUPPORTED_ABIS.firstOrNull()} process64=${android.os.Process.is64Bit()} ticks/s=${perfTicks * 1e9 / elapsed} renders/s=${perfRenders * 1e9 / elapsed} shown/s=${perfShown * 1e9 / elapsed} skipped/s=${perfWaits * 1e9 / elapsed} rebuilds/s=${perfRebuilds * 1e9 / elapsed} handoverAvgMs=${perfWaitNs / maxOf(1, perfShown) / 1e6} tickAvgMs=${perfTickNs / ticks / 1e6} nativeRenderAvgMs=${perfNativeNs / renders / 1e6} nativeRenderMaxMs=${perfNativeMax / 1e6} cpuOfMaxMs=$perfMaxCpu parseAvgMs=${perfParseNs / renders / 1e6} platformMsPerTick=${perfPlatformNs / ticks / 1e6} charsPerFrame=${perfBytes / renders}")
        android.util.Log.i("DragonPerf", "${gcPerf.report(elapsed / 1e9)}")
        perfStart = now; perfTicks = 0; perfRenders = 0; perfWaits = 0; perfShown = 0; perfRebuilds = 0; perfWaitNs = 0; perfMaxCpu = 0
        perfTickNs = 0; perfNativeNs = 0; perfNativeMax = 0
        perfParseNs = 0; perfPlatformNs = 0; perfBytes = 0
    }
    private var mediaJson = ""
    val plugins: List<DragonPlugin> get() = platform.plugins

    private fun onEngineThread() = Looper.myLooper() == engine.looper

    private fun onEngine(block: () -> Unit) {
        if (onEngineThread()) block() else engine.post { block() }
    }

    private fun onMain(block: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) block() else main.post { block() }
    }

    // For calls that must be finished before returning, such as saving state when the app stops.
    private fun onEngineAndWait(block: () -> Unit) {
        if (onEngineThread()) { block(); return }
        val done = CountDownLatch(1)
        if (engine.post { try { block() } finally { done.countDown() } }) done.await(1000, TimeUnit.MILLISECONDS)
    }

    // Runs on the main thread as its own message, so no runtime call is in progress.
    private fun moveEngine() {
        if (!running || engine !== main) return
        choreographer.removeFrameCallback(displayTick)
        main.removeCallbacks(loop)
        val ready = CountDownLatch(1)
        var looper: Looper? = null
        // Dragon code can recurse deeply, so ask for a stack as large as the main thread's.
        Thread(null, {
            android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_DISPLAY)
            Looper.prepare()
            looper = Looper.myLooper()
            ready.countDown()
            Looper.loop()
        }, "DragonEngine", 8L shl 20).start()
        ready.await()
        val frames = HandlerThread("DragonFrames", android.os.Process.THREAD_PRIORITY_DISPLAY)
        frames.start()
        reader = Handler(frames.looper)
        engine = Handler(looper!!)
        engine.post {
            choreographer = Choreographer.getInstance()
            loop.run()
        }
    }

    private val platform = DragonPlatform(activity) { id, value ->
        engine.post {
            val json = when (value) {
                null -> ""
                is JSONObject -> value.toString()
                is Boolean -> value.toString()
                else -> JSONObject.quote(value.toString())
            }
            // A gyro callback can arrive on every game tick. Deliver it now,
            // but allow the next scheduled fast tick to paint only once.
            val changed = DragonNative.platformResult(id, json)
            if (changed && !rapidTick) refresh()
            drainPlatform()
        }
    }

    private val loop: Runnable = object : Runnable {
        override fun run() {
            if (!running || fatalError != null) return
            // Include work time in the frame interval; schedule using monotonic uptime.
            val tickStart = SystemClock.uptimeMillis()
            val t0 = System.nanoTime()
            val next = DragonNative.tick(System.currentTimeMillis())
            lastTickNs = System.nanoTime() - t0
            perfTickNs += lastTickNs
            perfTicks++
            rapidTick = next in 0..16
            // Stay at most two frames ahead of the screen.
            if (DragonNative.isDirty()) {
                if (ahead.get() < 2) refresh() else perfWaits++
            }
            val platformStart = System.nanoTime()
            drainPlatform()
            perfPlatformNs += System.nanoTime() - platformStart
            reportPerf()
            val delay = if (next in 0..99) max(next, 8L) else 100L
            if (rapidTick && hidden) {
                held = true
            } else if (rapidTick) {
                nextGameDue = tickStart + delay - 4L
                choreographer.postFrameCallback(displayTick)
            } else {
                engine.postAtTime(this, max(tickStart + delay, SystemClock.uptimeMillis() + 1L))
            }
        }
    }

    fun start(media: JSONObject) {
        if (started) return
        started = true
        mediaJson = media.toString()
        val appDir = installApp(activity)
        val docs = File(activity.filesDir, "dragon_docs").apply { mkdirs() }
        val err = try {
            DragonNative.init(appDir.absolutePath, docs.absolutePath, mediaJson)
                ?: "The Dragon runtime stopped during start-up (init returned no text)"
        } catch (e: Throwable) {
            e.toString()
        }
        if (err.isNotEmpty()) {
            fatalError = err
            return
        }
        activity.lifecycle.addObserver(LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> onEngine { DragonNative.lifecycle("resumed"); refresh() }
                Lifecycle.Event.ON_PAUSE -> onEngineAndWait { DragonNative.lifecycle("inactive") }
                Lifecycle.Event.ON_STOP -> onEngineAndWait {
                    DragonNative.lifecycle("paused")
                    hidden = true
                    if (rapidTick) {
                        choreographer.removeFrameCallback(displayTick)
                        held = true
                    }
                }
                Lifecycle.Event.ON_START -> onEngine {
                    hidden = false
                    if (held) {
                        held = false
                        perfStart = 0L
                        loop.run()
                    }
                }
                else -> {}
            }
        })
        running = true
        refresh()
        drainPlatform()
        main.post(loop)
    }

    fun stop() {
        running = false
        val background = engine !== main
        onEngine {
            rapidTick = false
            choreographer.removeFrameCallback(displayTick)
            engine.removeCallbacks(loop)
            if (background) {
                Looper.myLooper()?.quitSafely()
                reader?.looper?.quitSafely()
            }
        }
    }

    fun updateMedia(media: JSONObject) {
        val s = media.toString()
        if (s == mediaJson || !started || fatalError != null) return
        mediaJson = s
        onEngine {
            DragonNative.setMedia(s)
            refresh()
        }
    }

    // GameView's ticker renders at the next scheduled frame; still deliver
    // every pointer update, but do not rebuild JSON for each movement event.
    fun dispatchQuiet(evt: String?) {
        if (!evt.isNullOrEmpty() && fatalError == null) onEngine { DragonNative.event(evt) }
    }

    fun dispatch(evt: String?) {
        if (evt == null || evt.isEmpty()) return
        onEngine {
            DragonNative.event(evt)
            if (!rapidTick) refresh()
            drainPlatform()
        }
    }

    fun back(): Boolean {
        val open = drawers.filterValues { it }.keys
        if (open.isNotEmpty()) {
            for (k in open) drawers[k] = false
            return true
        }
        if (onEngineThread()) {
            val handled = DragonNative.back()
            refresh()
            return handled
        }
        // The answer comes later: leave the app here if Dragon had nothing to go back to.
        engine.post {
            if (!DragonNative.back()) main.post { activity.finish() }
            refresh()
        }
        return true
    }

    fun canHandleBack(): Boolean {
        val f = frame ?: return false
        val ov = f.optJSONArray("overlays")
        return drawers.values.any { it } || f.optBoolean("canPop") || f.optBoolean("hasBack") || (ov != null && ov.length() > 0)
    }

    private fun refresh() {
        try {
            val t0 = System.nanoTime()
            val cpu0 = SystemClock.currentThreadTimeMillis()
            val raw = DragonNative.render() ?: "{}"
            val t1 = System.nanoTime()
            perfNativeNs += t1 - t0
            if (t1 - t0 > perfNativeMax) {
                perfNativeMax = t1 - t0
                perfMaxCpu = SystemClock.currentThreadTimeMillis() - cpu0
            }
            perfBytes += raw.length
            perfRenders++
            ahead.incrementAndGet()
            val ms = (t1 - t0 + lastTickNs) / 1e6
            lastTickNs = 0
            val background = reader
            if (background == null) {
                read(raw, ms)
            } else {
                background.post { read(raw, ms) }
            }
            // A 3D view marks a game. Screens with text fields stay on the main thread, where
            // typing is applied at once.
            if (!moving && engine === main && raw.contains("\"scene3d\"") && !raw.contains("\"textField\"")) {
                moving = true
                main.post { moveEngine() }
            }
        } catch (e: Exception) {
            badFrame(e)
        }
    }

    private fun badFrame(e: Exception) {
        val message = "Bad frame from the Dragon runtime: $e"
        onMain { fatalError = message }
    }

    private fun read(raw: String, ms: Double) {
        try {
            val t0 = System.nanoTime()
            val f = frames.read(raw)
            perfParseNs += System.nanoTime() - t0
            gcPerf.frame(f.json.optJSONArray("gcStats"), ms)
            publish(f)
        } catch (e: Exception) {
            badFrame(e)
        }
    }

    private fun publish(f: ReadyFrame) {
        val cmds = f.json.optJSONArray("commands")
        if (cmds != null) {
            for (i in 0 until cmds.length()) commands.add(cmds.getJSONObject(i))
        }
        if (engine === main) {
            pending.set(f)
            showPending()
        } else {
            arrivedAt = System.nanoTime()
            // A frame that replaces one the screen never took must also bring that one's changes.
            val missed = synchronized(pending) {
                pending.get()?.let { if (it.rebuild) f.rebuild = true }
                pending.getAndSet(f)
            }
            if (missed == null) arrivals.post { showPending() }
        }
    }

    private fun showPending() {
        val f = synchronized(pending) { pending.getAndSet(null) } ?: return
        ahead.set(0)
        f.apply()
        if (f.rebuild) {
            frame = f.json
            perfRebuilds++
        }
        if (arrivedAt != 0L) perfWaitNs += System.nanoTime() - arrivedAt
        perfShown++
        while (true) handleCommand(commands.poll() ?: break)
    }

    private fun handleCommand(c: JSONObject) {
        when (c.optString("cmd")) {
            "drawer" -> drawers[c.optString("side", "start")] = c.optString("op") == "open"
            "scroll" -> {
                val id = c.optInt("id", -1)
                val scope = uiScope ?: return
                val animate = c.optBoolean("animate")
                val ls = listStates[id]
                val ss = scrollStates[id]
                scope.launch {
                    if (ls != null) {
                        val idx = when {
                            c.has("index") -> c.optInt("index")
                            c.optBoolean("end") -> Int.MAX_VALUE
                            else -> -1
                        }
                        if (idx >= 0) {
                            val target = if (idx == Int.MAX_VALUE) max(0, ls.layoutInfo.totalItemsCount - 1) else idx
                            if (animate) ls.animateScrollToItem(target) else ls.scrollToItem(target)
                        } else if (c.has("offset")) {
                            val off = c.optDouble("offset", 0.0).toFloat()
                            if (animate) ls.animateScrollBy(off - ls.firstVisibleItemScrollOffset) else ls.scrollBy(off - ls.firstVisibleItemScrollOffset)
                        }
                    } else if (ss != null) {
                        val target = if (c.optBoolean("end")) ss.maxValue else c.optDouble("offset", 0.0).toInt()
                        if (animate) ss.animateScrollTo(target) else ss.scrollTo(target)
                    }
                }
            }
        }
    }

    private fun drainPlatform() {
        val txt = DragonNative.platformCalls() ?: return
        if (txt.length <= 2) return
        // Platform services expect the main thread.
        onMain {
            try {
                val arr = org.json.JSONArray(txt)
                for (i in 0 until arr.length()) platform.handle(arr.getJSONObject(i))
            } catch (e: Exception) {
            }
        }
    }

    companion object {
        fun installApp(ctx: Context): File {
            val dest = File(ctx.filesDir, "dragon_app")
            val stamp = try {
                ctx.packageManager.getPackageInfo(ctx.packageName, 0).lastUpdateTime.toString()
            } catch (e: Exception) {
                "0"
            }
            val marker = File(dest, ".installed")
            if (marker.exists() && marker.readText() == stamp) return dest
            dest.deleteRecursively()
            dest.mkdirs()
            copyAssetDir(ctx, "dragon", dest)
            marker.writeText(stamp)
            return dest
        }

        private fun copyAssetDir(ctx: Context, assetPath: String, out: File) {
            val names = ctx.assets.list(assetPath) ?: return
            out.mkdirs()
            for (n in names) {
                val child = "$assetPath/$n"
                val sub = ctx.assets.list(child)
                if (sub != null && sub.isNotEmpty()) {
                    copyAssetDir(ctx, child, File(out, n))
                } else {
                    ctx.assets.open(child).use { input -> File(out, n).outputStream().use { input.copyTo(it) } }
                }
            }
        }
    }
}

@Composable
fun DragonApp(host: DragonHost) {
    val density = LocalDensity.current
    val cfg = LocalConfiguration.current
    val ctx = LocalContext.current
    val sys = WindowInsets.systemBars
    val ime = WindowInsets.ime
    val scope = rememberCoroutineScope()
    host.uiScope = scope

    val dark = (cfg.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES
    val media = JSONObject()
        .put("width", cfg.screenWidthDp)
        .put("height", cfg.screenHeightDp)
        .put("pixelRatio", density.density.toDouble())
        .put("fastFrameJson", true)
        .put("gcStats", true)
        .put("top", with(density) { sys.getTop(density).toDp().value.toDouble() })
        .put("bottom", with(density) { sys.getBottom(density).toDp().value.toDouble() })
        .put("left", 0)
        .put("right", 0)
        .put("keyboard", with(density) { ime.getBottom(density).toDp().value.toDouble() })
        .put("brightness", if (dark) "dark" else "light")
        .put("textScale", cfg.fontScale.toDouble())
        .put("locale", cfg.locales.get(0).toString())

    LaunchedEffect(Unit) { host.start(media) }
    LaunchedEffect(media.toString()) { host.updateMedia(media) }

    BackHandler(enabled = host.canHandleBack()) {
        if (!host.back()) (ctx as? android.app.Activity)?.finish()
    }

    val f = host.frame
    val err = host.fatalError
    if (err != null) {
        FatalErrorScreen(err)
        return
    }
    if (f == null) {
        Box(Modifier.fillMaxSize())
        return
    }
    val scheme = dragonColorScheme(f.optJSONObject("theme"), dark)
    MaterialTheme(colorScheme = scheme) {
        Surface(Modifier.fillMaxSize(), color = scheme.background) {
            DragonFrame(host, f)
        }
    }
}
