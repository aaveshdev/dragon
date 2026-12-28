package org.dragonlang.runtime

import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.graphics.Bitmap
import android.graphics.Color
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.provider.OpenableColumns
import android.view.PixelCopy
import android.view.SurfaceView
import android.view.TextureView
import android.view.View
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.documentfile.provider.DocumentFile
import org.videolan.libvlc.util.VLCVideoLayout
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

/**
 * dragon_audio on Android: LibVLC playback inside a Media3 session (DragonAudio, VlcPlayer), a video surface (VLCVideoLayout),
 * importing by file or folder picker, subtitle files (drawn by VLC), audio/subtitle track choice, fullscreen and snapshots.
 */
class DragonAudioPlugin(private val ctx: PluginContext) : DragonPlugin {
    private companion object {
        val AUDIO_EXT = setOf("mp3", "m4a", "aac", "wav", "flac", "ogg", "oga", "opus", "wma", "aiff", "ape", "wv", "mka", "dsf", "ac3", "dts")
        val VIDEO_EXT = setOf("mp4", "mkv", "webm", "mov", "avi", "m4v", "wmv", "flv", "mpg", "mpeg", "ts", "3gp", "ogv", "vob", "m2ts", "mts", "divx", "asf", "rmvb")
    }

    override val namespace = "audio"
    private val audio = DragonAudio(ctx.appContext, ctx.main)
    private val main: Handler = ctx.main
    private val io = Executors.newFixedThreadPool(2)

    private var videoView: VLCVideoLayout? = null
    private var fullscreen = false
    private var pickSeq = 0

    override fun handles(method: String) =
        method.startsWith("audio.") || method.startsWith("subtitle.") || method == "media.query" || method == "media.art" ||
            method == "media.pick" || method == "media.scan" || method == "media.enrich" || method == "media.fullscreen" ||
            method == "media.screenshot"

    override fun handle(method: String, args: JSONObject, reply: (Any?) -> Unit): Boolean = when (method) {
        "media.query" -> { audio.query(reply, args.optLong("minDurationMs", 30000L)); true }
        "media.art" -> { art(args.optString("albumId"), args.optInt("size", 256), reply); true }
        "media.pick" -> { pick(args.optBoolean("folder"), reply); true }
        "media.scan" -> { reply(JSONObject().put("items", JSONArray())); true }
        "media.enrich" -> { reply(null); true }
        "media.fullscreen" -> { toggleFullscreen(); reply(true); true }
        "media.screenshot" -> { screenshot(args.optString("title", "Snapshot"), reply); true }
        "subtitle.pick" -> { pickSubtitle(reply); true }
        "subtitle.load" -> {
            io.execute {
                val ok = try {
                    val text = args.optString("text", "")
                    val path = args.optString("path", "")
                    val file: File
                    if (text.isEmpty() && path.isNotEmpty()) {
                        file = cacheCopy(path)
                        audio.subtitleLabel = path.substringAfterLast('/')
                    } else {
                        file = File(ctx.appContext.cacheDir, "sub_" + System.currentTimeMillis() + ".srt")
                        file.writeText(text)
                        audio.subtitleLabel = args.optString("label", "Subtitles")
                    }
                    var added = false
                    val latch = java.util.concurrent.CountDownLatch(1)
                    audio.attachPlayer { p -> added = p.addSubtitle(file.absolutePath); latch.countDown() }
                    latch.await(3, java.util.concurrent.TimeUnit.SECONDS)
                    added
                } catch (e: Exception) { false }
                reply(ok)
            }
            true
        }
        "subtitle.off" -> { audio.subtitleLabel = ""; audio.attachPlayer { it.selectSubtitleTrack(-1) }; reply(true); true }
        else -> {
            if (method == "audio.setQueue" || method == "audio.skipTo" || method == "audio.next" || method == "audio.previous") {
                audio.subtitleLabel = ""
            }
            audio.handle(method, args, reply)
        }
    }

    // ---- video surface --------------------------------------------------------
    override fun createView(kind: String, id: String, params: JSONObject, context: Context): View? {
        if (kind != "video") return null
        val existing = videoView
        if (existing != null) {
            (existing.parent as? android.view.ViewGroup)?.removeView(existing)
            return existing
        }
        val v = VLCVideoLayout(context)
        v.setBackgroundColor(Color.BLACK)
        videoView = v
        // every time the view is put on screen (again), point VLC at its fresh Surface
        v.addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
            override fun onViewAttachedToWindow(view: View) { audio.attachPlayer { p -> p.attachVideo(v) } }
            override fun onViewDetachedFromWindow(view: View) { audio.attachPlayer { p -> p.detachVideo(v) } }
        })
        audio.attachPlayer { p -> p.attachVideo(v) }
        return v
    }

    override fun releaseView(kind: String, id: String) {
        // the view is kept and re-attached by createView, so playback continues across rebuilds
    }

    // ---- subtitles (VLC draws them) --------------------------------------------------------------
    /** VLC reads subtitles from a plain file, so copy content:// documents into the cache */
    private fun cacheCopy(path: String): File {
        if (!path.startsWith("content://")) return File(path)
        val name = "sub_" + System.currentTimeMillis() + "_" + (path.substringAfterLast('/').substringAfterLast("%2F")).take(40)
        val f = File(ctx.appContext.cacheDir, name)
        ctx.appContext.contentResolver.openInputStream(Uri.parse(path))?.use { i -> f.outputStream().use { o -> i.copyTo(o) } }
        return f
    }

    private fun pickSubtitle(reply: (Any?) -> Unit) {
        main.post {
            val launcher = ctx.activity.activityResultRegistry.register("aster_sub_${pickSeq++}", ActivityResultContracts.OpenDocument()) { uri ->
                if (uri == null) { reply(null); return@register }
                io.execute {
                    try {
                        val file = cacheCopy(uri.toString())
                        audio.attachPlayer { p -> p.addSubtitle(file.absolutePath) }
                        var name = "Subtitles"
                        ctx.appContext.contentResolver.query(uri, null, null, null, null)?.use { c ->
                            val i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                            if (c.moveToFirst() && i >= 0) name = c.getString(i)
                        }
                        audio.subtitleLabel = name
                        reply(JSONObject().put("name", name))
                    } catch (e: Exception) { reply(null) }
                }
            }
            launcher.launch(arrayOf("*/*"))
        }
    }

    // ---- importing -------------------------------------------------------------------
    private fun hash(s: String): String {
        var h = 5381L
        for (ch in s) h = (h * 33 + ch.code) % 2147483647L
        return h.toString(36)
    }

    private fun itemFor(uri: Uri, nameHint: String?, folder: String): JSONObject? {
        val cr = ctx.appContext.contentResolver
        var name = nameHint ?: "media"
        var size = 0L
        if (nameHint == null) {
            cr.query(uri, null, null, null, null)?.use { c ->
                val n = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val sz = c.getColumnIndex(OpenableColumns.SIZE)
                if (c.moveToFirst()) { if (n >= 0) name = c.getString(n) ?: name; if (sz >= 0) size = c.getLong(sz) }
            }
        }
        val mime = cr.getType(uri) ?: ""
        val lower = name.lowercase()
        val ext = lower.substringAfterLast('.', "")
        val isVideo = mime.startsWith("video/") || ext in VIDEO_EXT
        val isAudio = mime.startsWith("audio/") || ext in AUDIO_EXT
        if (!isVideo && !isAudio) return null
        var title = name.substringBeforeLast('.').replace('_', ' ')
        var artist = ""
        var album = folder
        var dur = 0L
        val r = MediaMetadataRetriever()
        try {
            r.setDataSource(ctx.appContext, uri)
            dur = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
            if (!isVideo) {
                r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_TITLE)?.takeIf { it.isNotBlank() }?.let { title = it }
                r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ARTIST)?.takeIf { it.isNotBlank() }?.let { artist = it }
                r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ALBUM)?.takeIf { it.isNotBlank() }?.let { album = it }
            }
        } catch (_: Exception) {
        } finally { try { r.release() } catch (_: Exception) {} }
        val id = "u" + hash(uri.toString())
        audio.pickedUris[id] = uri.toString()
        val o = JSONObject()
        o.put("id", id)
        o.put("uri", uri.toString())
        o.put("title", title)
        o.put("artist", if (artist.isEmpty() && !isVideo) "Unknown artist" else artist)
        o.put("album", album)
        o.put("albumId", if (isVideo) id else hash(album + "|" + artist))
        o.put("kind", if (isVideo) "video" else "audio")
        o.put("durationMs", dur)
        o.put("track", 0)
        o.put("year", 0)
        o.put("added", System.currentTimeMillis() / 1000)
        o.put("size", size)
        o.put("name", name)
        return o
    }

    private fun walk(dir: DocumentFile, depth: Int, out: JSONArray) {
        if (depth > 6 || out.length() >= 5000) return
        for (f in dir.listFiles()) {
            if (out.length() >= 5000) return
            if (f.isDirectory) walk(f, depth + 1, out)
            else itemFor(f.uri, f.name, dir.name ?: "Folder")?.let { out.put(it) }
        }
    }

    private fun pick(folder: Boolean, reply: (Any?) -> Unit) {
        main.post {
            val reg = ctx.activity.activityResultRegistry
            if (folder) {
                val launcher = reg.register("aster_dir_${pickSeq++}", ActivityResultContracts.OpenDocumentTree()) { uri ->
                    if (uri == null) { reply(JSONObject().put("items", JSONArray())); return@register }
                    io.execute {
                        val out = JSONArray()
                        try {
                            ctx.appContext.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        } catch (_: Exception) {}
                        try {
                            DocumentFile.fromTreeUri(ctx.appContext, uri)?.let { walk(it, 0, out) }
                        } catch (_: Exception) {}
                        reply(JSONObject().put("items", out))
                    }
                }
                launcher.launch(null)
            } else {
                val launcher = reg.register("aster_files_${pickSeq++}", ActivityResultContracts.OpenMultipleDocuments()) { uris ->
                    io.execute {
                        val out = JSONArray()
                        for (u in uris) {
                            try { ctx.appContext.contentResolver.takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch (_: Exception) {}
                            itemFor(u, null, "Imported")?.let { out.put(it) }
                        }
                        reply(JSONObject().put("items", out))
                    }
                }
                launcher.launch(arrayOf("audio/*", "video/*", "application/ogg", "application/x-matroska", "application/octet-stream"))
            }
        }
    }

    private fun art(key: String, size: Int, reply: (Any?) -> Unit) {
        io.execute {
            val p = when {
                key.startsWith("v") || key.startsWith("u") -> audio.videoThumb(key, size)
                else -> audio.art(key.toLongOrNull() ?: 0L, size)
            }
            reply(if (p == null) null else JSONObject().put("path", p))
        }
    }

    // ---- window ---------------------------------------------------------------------
    private fun toggleFullscreen() {
        main.post {
            val act = ctx.activity
            val win = act.window
            val ctl = WindowInsetsControllerCompat(win, win.decorView)
            if (!fullscreen) {
                fullscreen = true
                act.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                WindowCompat.setDecorFitsSystemWindows(win, false)
                ctl.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                ctl.hide(WindowInsetsCompat.Type.systemBars())
            } else {
                fullscreen = false
                act.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
                ctl.show(WindowInsetsCompat.Type.systemBars())
            }
        }
    }

    private fun findSurface(g: android.view.ViewGroup): View? {
        for (i in 0 until g.childCount) {
            val c = g.getChildAt(i)
            if (c is SurfaceView || c is TextureView) return c
            if (c is android.view.ViewGroup) findSurface(c)?.let { return it }
        }
        return null
    }

    private fun screenshot(title: String, reply: (Any?) -> Unit) {
        main.post {
            val v = videoView
            val surface = v?.let { findSurface(it) }
            if (v == null || surface == null || surface.width < 2) { reply(null); return@post }
            val bmp = Bitmap.createBitmap(surface.width, surface.height, Bitmap.Config.ARGB_8888)
            val done = { b: Bitmap ->
                io.execute {
                    try {
                        val name = title.replace(Regex("[^A-Za-z0-9 _-]"), "").trim().ifEmpty { "Snapshot" } + "-" + System.currentTimeMillis() + ".png"
                        val dir = File(ctx.appContext.getExternalFilesDir(android.os.Environment.DIRECTORY_PICTURES), "Aster")
                        dir.mkdirs()
                        val f = File(dir, name)
                        f.outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
                        reply(JSONObject().put("path", f.absolutePath))
                    } catch (e: Exception) { reply(null) }
                }
            }
            when {
                surface is TextureView -> { surface.getBitmap(bmp); done(bmp) }
                surface is SurfaceView && Build.VERSION.SDK_INT >= 26 ->
                    PixelCopy.request(surface, bmp, { r -> if (r == PixelCopy.SUCCESS) done(bmp) else reply(null) }, main)
                else -> reply(null)
            }
        }
    }
}
