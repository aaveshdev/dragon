package org.dragonlang.runtime

import android.content.Context
import android.content.pm.ApplicationInfo
import java.io.File

object DragonNative {
    private var loaded = false

    fun debuggable(context: Context) = context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0

    // Debug builds run the library that hot reload copied in, when it is newer than the installed app.
    // Release builds only ever load the library packaged with them.
    fun load(context: Context) {
        if (loaded) return
        loaded = true
        val hot = File(context.filesDir, "dragon_hot/libdragon_lib.so")
        if (debuggable(context) && hot.isFile) {
            val installed = context.packageManager.getPackageInfo(context.packageName, 0).lastUpdateTime
            if (hot.lastModified() >= installed) {
                try {
                    hot.setReadOnly()
                    System.load(hot.absolutePath)
                    return
                } catch (e: UnsatisfiedLinkError) {
                    android.util.Log.w("dragon", "hot reload library did not load: $e")
                }
            }
            hot.delete()
        }
        System.loadLibrary("dragon_lib")
    }

    external fun init(appDir: String, docsDir: String, mediaJson: String): String?

    external fun render(): String?

    external fun event(evt: String): Boolean
    external fun isDirty(): Boolean

    external fun tick(nowMs: Long): Long

    external fun platformCalls(): String?
    external fun platformResult(id: String, resultJson: String): Boolean

    external fun back(): Boolean
    external fun setMedia(mediaJson: String): Boolean
    external fun lifecycle(state: String): Boolean
    external fun lastError(): String?
}
