package org.dragonlang.runtime

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.core.app.NotificationCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import org.json.JSONObject
import java.io.File

// Deep links, scheduled notifications and motion sensors.
internal class DragonDevice(private val activity: ComponentActivity) {
    private var link: String? = null
    private val sensors = activity.getSystemService(Context.SENSOR_SERVICE) as SensorManager
    private val accel = FloatArray(3)
    private val gyro = FloatArray(3)
    private var wanted = false

    private val listener = object : SensorEventListener {
        override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
        override fun onSensorChanged(event: SensorEvent) {
            val into = if (event.sensor.type == Sensor.TYPE_GYROSCOPE) gyro else accel
            for (i in 0..2) into[i] = event.values[i]
        }
    }

    // Keeps the stack trace of an uncaught Java or Kotlin exception for Log.lastCrash() on the next start.
    private fun recordCrashes() {
        val file = File(activity.filesDir, "dragon_docs/dragon_crash.txt")
        val next = Thread.getDefaultUncaughtExceptionHandler()
        if (next is CrashRecorder) return
        Thread.setDefaultUncaughtExceptionHandler(CrashRecorder(file, next))
    }

    private class CrashRecorder(val file: File, val next: Thread.UncaughtExceptionHandler?) : Thread.UncaughtExceptionHandler {
        override fun uncaughtException(thread: Thread, error: Throwable) {
            try {
                file.parentFile?.mkdirs()
                file.writeText(error.stackTraceToString().take(20000))
            } catch (_: Exception) {
            }
            next?.uncaughtException(thread, error)
        }
    }

    init {
        recordCrashes()
        takeLink(activity.intent)
        activity.addOnNewIntentListener { intent -> takeLink(intent) }
        activity.lifecycle.addObserver(LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_STOP) sensors.unregisterListener(listener)
            if (event == Lifecycle.Event.ON_START && wanted) listen()
        })
    }

    private fun takeLink(intent: Intent?) {
        if (intent == null || intent.action != Intent.ACTION_VIEW) return
        // a launch from the recent-apps list repeats the old intent
        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        val data = intent.data ?: return
        if (!data.scheme.equals(activity.packageName, ignoreCase = true)) return
        link = data.toString()
        intent.data = null
    }

    private fun listen(): Boolean {
        sensors.unregisterListener(listener)
        var found = false
        for (type in intArrayOf(Sensor.TYPE_ACCELEROMETER, Sensor.TYPE_GYROSCOPE)) {
            val sensor = sensors.getDefaultSensor(type) ?: continue
            found = sensors.registerListener(listener, sensor, SensorManager.SENSOR_DELAY_GAME) || found
        }
        return found
    }

    private fun alarm(args: JSONObject): PendingIntent {
        val id = args.optInt("id", 1)
        val intent = Intent(activity, DragonAlarm::class.java)
            .putExtra("id", id)
            .putExtra("title", args.optString("title"))
            .putExtra("body", args.optString("body"))
        return PendingIntent.getBroadcast(activity, id, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    private fun alarms() = activity.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    fun cancel(args: JSONObject) {
        alarms().cancel(alarm(args))
    }

    private fun xyz(v: FloatArray) = JSONObject().put("x", v[0].toDouble()).put("y", v[1].toDouble()).put("z", v[2].toDouble())

    fun handle(method: String, args: JSONObject, allowed: Boolean, reply: (Any?) -> Unit) {
        when (method) {
            "crash.test" -> Handler(Looper.getMainLooper()).post { throw RuntimeException("Dragon test crash") }
            "link.take" -> {
                reply(JSONObject().put("url", link ?: JSONObject.NULL))
                link = null
            }
            "notify.schedule" -> {
                if (!allowed) {
                    reply(JSONObject().put("ok", false))
                    return
                }
                val at = System.currentTimeMillis() + (args.optDouble("seconds", 0.0) * 1000).toLong()
                alarms().setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, alarm(args))
                reply(JSONObject().put("ok", true))
            }
            "motion.start" -> {
                wanted = listen()
                reply(JSONObject().put("ok", wanted))
            }
            "motion.stop" -> {
                wanted = false
                sensors.unregisterListener(listener)
            }
            "motion.read" -> reply(JSONObject().put("accel", xyz(accel)).put("gyro", xyz(gyro)))
        }
    }
}

// Runs when a scheduled notification is due, whether or not the app is open.
class DragonAlarm : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(NotificationChannel("dragon", "Dragon", NotificationManager.IMPORTANCE_DEFAULT))
        }
        if (!manager.areNotificationsEnabled()) return
        val id = intent.getIntExtra("id", 1)
        val builder = NotificationCompat.Builder(context, "dragon")
            .setSmallIcon(context.applicationInfo.icon)
            .setContentTitle(intent.getStringExtra("title"))
            .setContentText(intent.getStringExtra("body"))
            .setAutoCancel(true)
        val open = context.packageManager.getLaunchIntentForPackage(context.packageName)
        if (open != null) builder.setContentIntent(PendingIntent.getActivity(context, id, open, PendingIntent.FLAG_IMMUTABLE))
        manager.notify(id, builder.build())
    }
}
