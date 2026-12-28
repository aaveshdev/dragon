package org.dragonlang.runtime

import android.Manifest
import android.app.DatePickerDialog
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.TimePickerDialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.location.LocationManager
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.SoundPool
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.VibrationEffect
import android.os.Vibrator
import android.provider.OpenableColumns
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.app.ActivityCompat
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.Calendar
import java.util.concurrent.Executors

class DragonPlatform(private val activity: ComponentActivity, private val reply: (String, Any?) -> Unit) {
    private val io = Executors.newCachedThreadPool()
    private val main = Handler(Looper.getMainLooper())
    private var seq = 0
    val plugins: List<DragonPlugin> by lazy {
        DragonPlugins.create(PluginContext(activity, main, File(activity.filesDir, "dragon_docs")))
    }

    // ---- sound: SoundPool for short effects, one looping MediaPlayer for music; both read assets/<file> (copied to the cache once)
    private var pool: SoundPool? = null
    private val sfxIds = HashMap<String, Int>()
    private val sfxReady = HashSet<Int>()
    private val sfxWait = HashMap<Int, Float>()
    private var music: MediaPlayer? = null
    private var musicFile = ""
    private var musicVol = 0.5f
    private var soundPaused = false

    init {
        activity.lifecycle.addObserver(object : androidx.lifecycle.LifecycleEventObserver {
            override fun onStateChanged(source: androidx.lifecycle.LifecycleOwner, event: androidx.lifecycle.Lifecycle.Event) {
                if (event == androidx.lifecycle.Lifecycle.Event.ON_STOP) { gyroStop() }
                if (event == androidx.lifecycle.Lifecycle.Event.ON_START && gyroWanted) { gyroStart() }
                if (event == androidx.lifecycle.Lifecycle.Event.ON_STOP) { soundPaused = true; try { music?.pause() } catch (_: Exception) { } }
                if (event == androidx.lifecycle.Lifecycle.Event.ON_START) { soundPaused = false; try { music?.start() } catch (_: Exception) { } }
            }
        })
    }


    // ---- gyro aiming: gyro.start / gyro.read / gyro.stop. read returns {yaw, pitch} in radians since the last read, already in game directions
    // (yaw: + turns right, pitch: + looks up). The accelerometer gives "up", so turning the phone about the real vertical always turns the view,
    // and the sign of the screen-right axis is taken from which landscape side is up (so both landscape directions work).
    private var sensors: android.hardware.SensorManager? = null
    private var gyroWanted = false
    private var gyroRunning = false
    private var gyroYaw = 0.0
    private var gyroPitch = 0.0
    private var gyroLastNs = 0L
    private var gyroLastRead = 0L
    private val gyroUp = floatArrayOf(0f, 1f, 0f)
    private val gyroLock = Any()
    private val gyroListener = object : android.hardware.SensorEventListener {
        override fun onAccuracyChanged(s: android.hardware.Sensor?, a: Int) {}
        override fun onSensorChanged(e: android.hardware.SensorEvent) {
            if (e.sensor.type == android.hardware.Sensor.TYPE_ACCELEROMETER) {
                for (i in 0..2) gyroUp[i] += (e.values[i] - gyroUp[i]) * 0.12f
            } else if (e.sensor.type == android.hardware.Sensor.TYPE_GYROSCOPE) {
                val dt = if (gyroLastNs == 0L) 0.0 else Math.min(0.05, (e.timestamp - gyroLastNs) / 1e9)
                gyroLastNs = e.timestamp
                val n = Math.sqrt((gyroUp[0] * gyroUp[0] + gyroUp[1] * gyroUp[1] + gyroUp[2] * gyroUp[2]).toDouble())
                if (n < 1.0) return
                val wUp = (e.values[0] * gyroUp[0] + e.values[1] * gyroUp[1] + e.values[2] * gyroUp[2]) / n
                val wRight = if (gyroUp[0] < 0f) e.values[1].toDouble() else -e.values[1].toDouble()
                synchronized(gyroLock) { gyroYaw += -wUp * dt; gyroPitch += wRight * dt }
            }
        }
    }

    private fun gyroStart(): Boolean {
        gyroWanted = true
        if (gyroRunning) return true
        val sm = sensors ?: (activity.getSystemService(Context.SENSOR_SERVICE) as android.hardware.SensorManager).also { sensors = it }
        val g = sm.getDefaultSensor(android.hardware.Sensor.TYPE_GYROSCOPE) ?: return false
        val a = sm.getDefaultSensor(android.hardware.Sensor.TYPE_ACCELEROMETER) ?: return false
        sm.registerListener(gyroListener, g, android.hardware.SensorManager.SENSOR_DELAY_GAME)
        sm.registerListener(gyroListener, a, android.hardware.SensorManager.SENSOR_DELAY_GAME)
        synchronized(gyroLock) { gyroYaw = 0.0; gyroPitch = 0.0 }
        gyroLastNs = 0L
        gyroRunning = true
        return true
    }

    private fun gyroStop() {
        if (gyroRunning) { try { sensors?.unregisterListener(gyroListener) } catch (_: Exception) { } }
        gyroRunning = false
    }

    private fun gyroRead(id: String) {
        if (!gyroRunning && !gyroStart()) { reply(id, JSONObject().put("error", "nogyro")); return }
        val now = System.nanoTime()
        var y = 0.0
        var p = 0.0
        synchronized(gyroLock) { y = gyroYaw; p = gyroPitch; gyroYaw = 0.0; gyroPitch = 0.0 }
        if (gyroLastRead != 0L && now - gyroLastRead > 250_000_000L) { y = 0.0; p = 0.0 }      // stale (paused): drop it
        gyroLastRead = now
        reply(id, JSONObject().put("yaw", y).put("pitch", p))
    }

    private fun assetPath(file: String): String? {
        return try {
            val f = File(activity.cacheDir, "snd_" + file.replace('/', '_'))
            if (!f.exists() || f.length() == 0L) activity.assets.open(file).use { i -> f.outputStream().use { o -> i.copyTo(o) } }
            f.absolutePath
        } catch (e: Exception) { null }
    }

    private fun sfxId(file: String): Int? {
        sfxIds[file]?.let { return it }
        val sp = pool ?: SoundPool.Builder().setMaxStreams(8)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_GAME).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            .build().also { p ->
                p.setOnLoadCompleteListener { pl, id, status ->
                    if (status == 0) {
                        sfxReady.add(id)
                        sfxWait.remove(id)?.let { v -> pl.play(id, v, v, 1, 0, 1f) }
                    }
                }
                pool = p
            }
        val path = assetPath(file) ?: return null
        val id = sp.load(path, 1)
        sfxIds[file] = id
        return id
    }

    private fun playSfx(file: String, vol: Float) {
        val id = sfxId(file) ?: return
        val v = vol.coerceIn(0f, 1f)
        if (sfxReady.contains(id)) pool?.play(id, v, v, 1, 0, 1f) else sfxWait[id] = v
    }

    private fun playMusic(file: String, vol: Float) {
        musicVol = vol
        if (file == musicFile && music != null) { music?.setVolume(vol, vol); if (!soundPaused) try { music?.start() } catch (_: Exception) { }; return }
        stopMusic()
        val path = assetPath(file) ?: return
        try {
            val mp = MediaPlayer()
            mp.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_GAME).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            mp.setDataSource(path)
            mp.isLooping = true
            mp.setVolume(vol, vol)
            mp.prepare()
            if (!soundPaused) mp.start()
            music = mp
            musicFile = file
        } catch (e: Exception) { music = null; musicFile = "" }
    }

    private fun stopMusic() {
        try { music?.stop() } catch (_: Exception) { }
        try { music?.release() } catch (_: Exception) { }
        music = null
        musicFile = ""
    }

    private fun key(prefix: String): String = "dragon_" + prefix + "_" + (seq++)

    private val security by lazy { DragonSecurity(activity) }
    private val device = DragonDevice(activity)

    fun handle(call: JSONObject) {
        val id = call.optString("id")
        val method = call.optString("method")
        val args = call.optJSONObject("args") ?: JSONObject()
        try {
            when (method) {
                "http" -> http(id, args)
                "clipboard.set" -> {
                    val cm = activity.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    cm.setPrimaryClip(ClipData.newPlainText("dragon", args.optString("text")))
                }
                "clipboard.get" -> {
                    val cm = activity.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    val t = cm.primaryClip?.getItemAt(0)?.coerceToText(activity)?.toString() ?: ""
                    reply(id, JSONObject().put("text", t))
                }
                "toast" -> Toast.makeText(
                    activity, args.optString("message"),
                    if (args.optBoolean("long")) Toast.LENGTH_LONG else Toast.LENGTH_SHORT
                ).show()
                "openUrl" -> {
                    val i = Intent(Intent.ACTION_VIEW, Uri.parse(args.optString("url")))
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    activity.startActivity(i)
                    reply(id, true)
                }
                "share" -> {
                    val i = Intent(Intent.ACTION_SEND)
                    i.type = "text/plain"
                    i.putExtra(Intent.EXTRA_TEXT, args.optString("text"))
                    if (args.has("subject")) i.putExtra(Intent.EXTRA_SUBJECT, args.optString("subject"))
                    activity.startActivity(Intent.createChooser(i, null))
                }
                "sound.preload" -> {
                    val a = args.optJSONArray("files")
                    if (a != null) for (i in 0 until a.length()) sfxId(a.optString(i))
                }
                "sound.play" -> playSfx(args.optString("file"), args.optDouble("volume", 1.0).toFloat())
                "sound.music" -> playMusic(args.optString("file"), args.optDouble("volume", 0.5).toFloat())
                "sound.musicVolume" -> { musicVol = args.optDouble("volume", 0.5).toFloat(); music?.setVolume(musicVol, musicVol) }
                "sound.stopMusic" -> stopMusic()
                "haptic", "vibrate" -> vibrate(if (method == "vibrate") args.optLong("ms", 40) else 20L)
                "deviceInfo" -> reply(
                    id, JSONObject()
                        .put("platform", "android")
                        .put("model", Build.MODEL)
                        .put("manufacturer", Build.MANUFACTURER)
                        .put("sdk", Build.VERSION.SDK_INT)
                        .put("release", Build.VERSION.RELEASE)
                )
                "permission.check" -> reply(id, JSONObject().put("granted", hasPermission(args.optString("name"))))
                "permission.request" -> requestPermission(id, args.optString("name"))
                "notify" -> notify(args)
                "notify.cancel" -> {
                    device.cancel(args)
                    (activity.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
                        .cancel(args.optInt("id", 1))
                }
                "datePicker" -> datePicker(id, args.optString("initial"))
                "timePicker" -> timePicker(id, args.optString("initial"))
                "pickFile" -> if (args.optBoolean("multi")) pickFiles(id, args) else pickFile(id, args)
                "takePhoto" -> takePhoto(id, args)
                "file.base64" -> io.execute { fileBase64(id, args.optString("path")) }
                "file.write" -> io.execute { fileWrite(id, args) }
                "file.open" -> fileOpen(id, args)
                "share.file" -> shareFiles(id, args)
                "location" -> location(id)
                "gyro.start" -> reply(id, if (gyroStart()) JSONObject().put("ok", true) else JSONObject().put("error", "nogyro"))
                "gyro.stop" -> { gyroWanted = false; gyroStop() }
                "gyro.read" -> gyroRead(id)
                "statusBar" -> { }
                "orientation" -> {
                    activity.requestedOrientation = when (args.optString("mode")) {
                        "portrait" -> ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
                        "landscape" -> ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
                        else -> ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
                    }
                }
                "secure.set", "secure.get", "secure.remove", "network.status", "biometric.available", "biometric.auth", "auth.pkce", "auth.web" ->
                    security.handle(method, args) { r -> reply(id, r) }
                "link.take", "notify.schedule", "motion.start", "motion.stop", "motion.read", "crash.test" ->
                    device.handle(method, args, hasPermission("notifications")) { r -> reply(id, r) }
                "exit" -> activity.finish()
                else -> {
                    val handled = plugins.any { it.handles(method) && it.handle(method, args) { r -> reply(id, r) } }
                    if (!handled) reply(id, null)
                }
            }
        } catch (e: Exception) {
            reply(id, JSONObject().put("error", e.toString()))
        }
    }

    private fun http(id: String, a: JSONObject) {
        io.execute {
            val out = JSONObject()
            try {
                val conn = URL(Uri.encode(a.optString("url"), "%:/?#[]@!\$&'()*+,;=-._~")).openConnection() as HttpURLConnection
                if (a.optBoolean("insecure") && conn is javax.net.ssl.HttpsURLConnection) {
                    val trustAll = arrayOf<javax.net.ssl.TrustManager>(object : javax.net.ssl.X509TrustManager {
                        override fun checkClientTrusted(c: Array<java.security.cert.X509Certificate>, t: String) {}
                        override fun checkServerTrusted(c: Array<java.security.cert.X509Certificate>, t: String) {}
                        override fun getAcceptedIssuers(): Array<java.security.cert.X509Certificate> = arrayOf()
                    })
                    val ctx = javax.net.ssl.SSLContext.getInstance("TLS")
                    ctx.init(null, trustAll, java.security.SecureRandom())
                    conn.sslSocketFactory = ctx.socketFactory
                    conn.hostnameVerifier = javax.net.ssl.HostnameVerifier { _, _ -> true }
                }
                conn.requestMethod = a.optString("method", "GET")
                val t = a.optInt("timeout", 30000)
                conn.connectTimeout = t
                conn.readTimeout = t
                val hs = a.optJSONObject("headers")
                if (hs != null) {
                    val it = hs.keys()
                    while (it.hasNext()) {
                        val k = it.next()
                        conn.setRequestProperty(k, hs.optString(k))
                    }
                }
                if (a.has("bodyParts") && conn.requestMethod != "GET") {
                    conn.doOutput = true
                    val parts = a.getJSONArray("bodyParts")
                    conn.outputStream.use { os ->
                        for (i in 0 until parts.length()) {
                            val p = parts.getJSONObject(i)
                            if (p.has("text")) os.write(p.getString("text").toByteArray(Charsets.UTF_8))
                            else if (p.has("base64")) os.write(android.util.Base64.decode(p.getString("base64"), android.util.Base64.DEFAULT))
                        }
                    }
                } else if (a.has("body") && conn.requestMethod != "GET") {
                    conn.doOutput = true
                    conn.outputStream.use { it.write(a.optString("body").toByteArray()) }
                }
                val code = conn.responseCode
                val stream = if (code in 200..399) conn.inputStream else conn.errorStream
                val binary = a.optBoolean("binary")
                val body = if (binary) android.util.Base64.encodeToString(stream?.use { it.readBytes() } ?: ByteArray(0), android.util.Base64.NO_WRAP)
                    else stream?.bufferedReader()?.use { it.readText() } ?: ""
                if (binary) out.put("base64", true)
                val hdrs = JSONObject()
                for ((k, v) in conn.headerFields) {
                    if (k != null && v != null && v.isNotEmpty()) hdrs.put(k.lowercase(), v[0])
                }
                out.put("status", code).put("body", body).put("headers", hdrs)
            } catch (e: Exception) {
                out.put("status", 0).put("error", e.toString())
            }
            reply(id, out)
        }
    }

    private fun vibrate(ms: Long) {
        @Suppress("DEPRECATION")
        val v = activity.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator ?: return
        if (Build.VERSION.SDK_INT >= 26) v.vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE))
        else @Suppress("DEPRECATION") v.vibrate(ms)
    }

    private fun androidPermission(name: String): String? = when (name) {
        "camera" -> Manifest.permission.CAMERA
        "microphone" -> Manifest.permission.RECORD_AUDIO
        "location" -> Manifest.permission.ACCESS_FINE_LOCATION
        "contacts" -> Manifest.permission.READ_CONTACTS
        "storage" -> if (Build.VERSION.SDK_INT >= 33) Manifest.permission.READ_MEDIA_IMAGES else Manifest.permission.READ_EXTERNAL_STORAGE
        "audio" -> if (Build.VERSION.SDK_INT >= 33) Manifest.permission.READ_MEDIA_AUDIO else Manifest.permission.READ_EXTERNAL_STORAGE
        "video" -> if (Build.VERSION.SDK_INT >= 33) Manifest.permission.READ_MEDIA_VIDEO else Manifest.permission.READ_EXTERNAL_STORAGE
        "notifications" -> if (Build.VERSION.SDK_INT >= 33) Manifest.permission.POST_NOTIFICATIONS else null
        else -> name
    }

    private fun hasPermission(name: String): Boolean {
        val p = androidPermission(name) ?: return true
        return ContextCompat.checkSelfPermission(activity, p) == PackageManager.PERMISSION_GRANTED
    }

    private fun requestPermission(id: String, name: String) {
        val p = androidPermission(name)
        if (p == null || hasPermission(name)) {
            reply(id, JSONObject().put("granted", true))
            return
        }
        main.post {
            val launcher = activity.activityResultRegistry.register(
                key("perm"), ActivityResultContracts.RequestPermission()
            ) { granted -> reply(id, JSONObject().put("granted", granted)) }
            launcher.launch(p)
        }
    }

    private fun notify(a: JSONObject) {
        val nm = activity.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(NotificationChannel("dragon", "Dragon", NotificationManager.IMPORTANCE_DEFAULT))
        }
        if (!hasPermission("notifications")) return
        val n = NotificationCompat.Builder(activity, "dragon")
            .setSmallIcon(activity.applicationInfo.icon)
            .setContentTitle(a.optString("title"))
            .setContentText(a.optString("body"))
            .setAutoCancel(true)
            .build()
        nm.notify(a.optInt("id", 1), n)
    }

    private fun datePicker(id: String, initial: String) {
        val c = Calendar.getInstance()
        val p = initial.split("-")
        if (p.size == 3) {
            c.set(p[0].toIntOrNull() ?: c.get(Calendar.YEAR), (p[1].toIntOrNull() ?: 1) - 1, p[2].toIntOrNull() ?: 1)
        }
        main.post {
            val d = DatePickerDialog(activity, { _, y, m, day ->
                reply(id, JSONObject().put("date", String.format("%04d-%02d-%02d", y, m + 1, day)))
            }, c.get(Calendar.YEAR), c.get(Calendar.MONTH), c.get(Calendar.DAY_OF_MONTH))
            d.setOnCancelListener { reply(id, null) }
            d.show()
        }
    }

    private fun timePicker(id: String, initial: String) {
        val p = initial.split(":")
        val h = p.getOrNull(0)?.toIntOrNull() ?: 12
        val m = p.getOrNull(1)?.toIntOrNull() ?: 0
        main.post {
            val d = TimePickerDialog(activity, { _, hh, mm ->
                reply(id, JSONObject().put("time", String.format("%02d:%02d", hh, mm)))
            }, h, m, true)
            d.setOnCancelListener { reply(id, null) }
            d.show()
        }
    }

    // files the app keeps: photos and documents it made (cache files can be removed by the system at any time)
    private fun keepDir(): File = File(activity.filesDir, "dragon_files").apply { mkdirs() }
    private fun safeName(name: String): String = name.replace(Regex("[^A-Za-z0-9._ -]"), "_").takeLast(80).ifEmpty { "file" }
    private fun shareUri(path: String): Uri =
        FileProvider.getUriForFile(activity, activity.packageName + ".dragonfiles", File(path))

    // copies a picked file; with maxWidth or maxHeight set, a picture is also turned upright and shrunk
    private fun importPicked(uri: Uri, a: JSONObject): JSONObject {
        var name = "file"
        activity.contentResolver.query(uri, null, null, null, null)?.use { c ->
            val i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (c.moveToFirst() && i >= 0) name = c.getString(i)
        }
        val out = File(keepDir(), "picked_" + System.nanoTime() + "_" + safeName(name))
        activity.contentResolver.openInputStream(uri)?.use { input ->
            out.outputStream().use { input.copyTo(it) }
        }
        val path = if (a.has("maxWidth") || a.has("maxHeight")) shrink(out, a) else out.absolutePath
        return JSONObject().put("name", name).put("path", path).put("uri", uri.toString())
    }

    // returns the path of an upright JPEG no larger than asked; the source file is removed
    private fun shrink(source: File, a: JSONObject): String {
        val maxW = a.optInt("maxWidth", 1920)
        val maxH = a.optInt("maxHeight", 1920)
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(source.absolutePath, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return source.absolutePath
        val turn = when (ExifInterface(source.absolutePath).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1)) {
            ExifInterface.ORIENTATION_ROTATE_90 -> 90f
            ExifInterface.ORIENTATION_ROTATE_180 -> 180f
            ExifInterface.ORIENTATION_ROTATE_270 -> 270f
            else -> 0f
        }
        val sideways = turn == 90f || turn == 270f
        val w = if (sideways) bounds.outHeight else bounds.outWidth
        val h = if (sideways) bounds.outWidth else bounds.outHeight
        var sample = 1
        while (w / (sample * 2) >= maxW || h / (sample * 2) >= maxH) sample *= 2
        val decoded = BitmapFactory.decodeFile(source.absolutePath, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: return source.absolutePath
        val scale = minOf(1f, maxW.toFloat() / (w / sample), maxH.toFloat() / (h / sample))
        val m = Matrix().apply { postScale(scale, scale); postRotate(turn) }
        val bmp = Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, m, true)
        val out = File(keepDir(), "photo_" + System.nanoTime() + ".jpg")
        out.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, a.optInt("quality", 85), it) }
        source.delete()
        return out.absolutePath
    }

    private fun pickFile(id: String, a: JSONObject) {
        main.post {
            val launcher = activity.activityResultRegistry.register(
                key("pick"), ActivityResultContracts.OpenDocument()
            ) { uri ->
                if (uri == null) {
                    reply(id, null)
                } else {
                    io.execute {
                        try { reply(id, importPicked(uri, a)) } catch (e: Exception) { reply(id, null) }
                    }
                }
            }
            launcher.launch(arrayOf(a.optString("mime", "*/*")))
        }
    }

    private fun pickFiles(id: String, a: JSONObject) {
        main.post {
            val launcher = activity.activityResultRegistry.register(
                key("pickMany"), ActivityResultContracts.OpenMultipleDocuments()
            ) { uris ->
                io.execute {
                    val files = JSONArray()
                    for (uri in uris) {
                        try { files.put(importPicked(uri, a)) } catch (e: Exception) { }
                    }
                    reply(id, JSONObject().put("files", files))
                }
            }
            launcher.launch(arrayOf(a.optString("mime", "*/*")))
        }
    }

    // an app that declares CAMERA must hold it before it may start the camera app
    private fun takePhoto(id: String, a: JSONObject) {
        main.post {
            val info = activity.packageManager.getPackageInfo(activity.packageName, PackageManager.GET_PERMISSIONS)
            val declared = info.requestedPermissions?.contains(Manifest.permission.CAMERA) == true
            if (declared && !hasPermission("camera")) {
                val ask = activity.activityResultRegistry.register(
                    key("camperm"), ActivityResultContracts.RequestPermission()
                ) { granted -> if (granted) capture(id, a) else reply(id, JSONObject().put("error", "camera permission denied")) }
                ask.launch(Manifest.permission.CAMERA)
            } else {
                capture(id, a)
            }
        }
    }

    // the camera app writes the full picture to our file; it is then shrunk to the asked size
    private fun capture(id: String, a: JSONObject) {
        try {
            val raw = File(keepDir(), "camera_" + System.nanoTime() + ".jpg")
            val launcher = activity.activityResultRegistry.register(
                key("photo"), ActivityResultContracts.TakePicture()
            ) { saved: Boolean ->
                if (!saved) {
                    raw.delete()
                    reply(id, null)
                } else {
                    io.execute {
                        try {
                            val path = shrink(raw, a)
                            reply(id, JSONObject().put("name", File(path).name).put("path", path))
                        } catch (e: Throwable) {
                            reply(id, JSONObject().put("error", e.toString()))
                        }
                    }
                }
            }
            launcher.launch(shareUri(raw.absolutePath))
        } catch (e: Exception) {
            reply(id, JSONObject().put("error", e.toString()))
        }
    }

    private fun fileBase64(id: String, path: String) {
        try {
            val bytes = File(path).readBytes()
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            reply(id, JSONObject().put("data", android.util.Base64.encodeToString(bytes, android.util.Base64.NO_WRAP))
                .put("size", bytes.size).put("width", maxOf(bounds.outWidth, 0)).put("height", maxOf(bounds.outHeight, 0)))
        } catch (e: Throwable) {
            reply(id, null)
        }
    }

    // parts: {text} is written one byte per character, {base64} is decoded
    private fun fileWrite(id: String, a: JSONObject) {
        try {
            val out = File(keepDir(), safeName(a.optString("name")))
            val parts = a.getJSONArray("parts")
            out.outputStream().use { os ->
                for (i in 0 until parts.length()) {
                    val p = parts.getJSONObject(i)
                    if (p.has("text")) os.write(p.getString("text").toByteArray(Charsets.ISO_8859_1))
                    else if (p.has("base64")) os.write(android.util.Base64.decode(p.getString("base64"), android.util.Base64.DEFAULT))
                }
            }
            reply(id, JSONObject().put("name", out.name).put("path", out.absolutePath))
        } catch (e: Throwable) {
            reply(id, null)
        }
    }

    private fun fileOpen(id: String, a: JSONObject) {
        main.post {
            try {
                val view = Intent(Intent.ACTION_VIEW)
                    .setDataAndType(shareUri(a.optString("path")), a.optString("mime", "*/*"))
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                activity.startActivity(view)
                reply(id, JSONObject().put("ok", true))
            } catch (e: Exception) {
                reply(id, JSONObject().put("ok", false))
            }
        }
    }

    private fun shareFiles(id: String, a: JSONObject) {
        main.post {
            try {
                val list = ArrayList<Uri>()
                val paths = a.getJSONArray("paths")
                for (i in 0 until paths.length()) list.add(shareUri(paths.getString(i)))
                val send = Intent(if (list.size == 1) Intent.ACTION_SEND else Intent.ACTION_SEND_MULTIPLE)
                send.type = a.optString("mime", "*/*")
                if (list.size == 1) send.putExtra(Intent.EXTRA_STREAM, list[0])
                else send.putParcelableArrayListExtra(Intent.EXTRA_STREAM, list)
                if (list.isNotEmpty()) {
                    val clip = ClipData.newRawUri("", list[0])
                    for (i in 1 until list.size) clip.addItem(ClipData.Item(list[i]))
                    send.clipData = clip
                }
                val to = a.optString("to", "")
                if (to.isNotEmpty()) send.putExtra(Intent.EXTRA_EMAIL, arrayOf(to))
                send.putExtra(Intent.EXTRA_SUBJECT, a.optString("subject", ""))
                send.putExtra(Intent.EXTRA_TEXT, a.optString("text", ""))
                send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                activity.startActivity(Intent.createChooser(send, null))
                reply(id, JSONObject().put("ok", true))
            } catch (e: Exception) {
                reply(id, JSONObject().put("ok", false))
            }
        }
    }

    @Suppress("MissingPermission")
    private fun location(id: String) {
        if (!hasPermission("location")) {
            reply(id, null)
            return
        }
        val lm = activity.getSystemService(Context.LOCATION_SERVICE) as LocationManager
        var best: android.location.Location? = null
        for (p in lm.getProviders(true)) {
            val l = lm.getLastKnownLocation(p) ?: continue
            if (best == null || l.accuracy < best.accuracy) best = l
        }
        if (best == null) reply(id, null)
        else reply(id, JSONObject().put("lat", best.latitude).put("lng", best.longitude).put("accuracy", best.accuracy.toDouble()))
    }
}
