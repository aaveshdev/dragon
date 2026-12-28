package org.dragonlang.runtime

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.Build
import android.os.CancellationSignal
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.activity.ComponentActivity
import org.json.JSONObject
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

// Secure storage (values encrypted with an Android Keystore key), connectivity and biometrics.
internal class DragonSecurity(private val activity: ComponentActivity) {
    private val alias = "dragon_secure"

    private fun secretKey(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build()
        )
        return generator.generateKey()
    }

    private fun prefs() = activity.getSharedPreferences(alias, Context.MODE_PRIVATE)

    private fun set(name: String, value: String) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, secretKey())
        cipher.updateAAD(name.toByteArray())
        val sealed = cipher.doFinal(value.toByteArray())
        val text = Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" + Base64.encodeToString(sealed, Base64.NO_WRAP)
        prefs().edit().putString(name, text).apply()
    }

    // null when nothing is stored, or when a restored backup cannot be opened with this device's key
    private fun get(name: String): String? {
        val parts = prefs().getString(name, null)?.split(":") ?: return null
        if (parts.size != 2) return null
        return try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)))
            cipher.updateAAD(name.toByteArray())
            String(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)))
        } catch (e: Exception) {
            null
        }
    }

    private fun network(): JSONObject {
        val manager = activity.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val caps = manager.getNetworkCapabilities(manager.activeNetwork)
        val online = caps != null && caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        val type = when {
            !online || caps == null -> "none"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "mobile"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> "ethernet"
            else -> "other"
        }
        return JSONObject().put("online", online).put("type", type)
    }

    @Suppress("DEPRECATION")
    private fun biometricReady(): Boolean {
        if (Build.VERSION.SDK_INT < 28) return false
        if (Build.VERSION.SDK_INT == 28) return activity.packageManager.hasSystemFeature(PackageManager.FEATURE_FINGERPRINT)
        val manager = activity.getSystemService(BiometricManager::class.java) ?: return false
        val result = if (Build.VERSION.SDK_INT >= 30) manager.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_WEAK)
        else manager.canAuthenticate()
        return result == BiometricManager.BIOMETRIC_SUCCESS
    }

    private fun authenticate(reason: String, reply: (Any?) -> Unit) {
        if (Build.VERSION.SDK_INT < 28) {
            reply(JSONObject().put("ok", false).put("error", "needs Android 9 or newer"))
            return
        }
        val executor = activity.mainExecutor
        var answered = false
        fun answer(ok: Boolean, error: String?) {
            if (answered) return
            answered = true
            val out = JSONObject().put("ok", ok)
            if (error != null) out.put("error", error)
            reply(out)
        }
        val prompt = BiometricPrompt.Builder(activity)
            .setTitle(if (reason.isEmpty()) "Unlock" else reason)
            .setNegativeButton("Cancel", executor) { _, _ -> answer(false, "cancelled") }
            .build()
        prompt.authenticate(CancellationSignal(), executor, object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult?) {
                answer(true, null)
            }
            override fun onAuthenticationError(errorCode: Int, errString: CharSequence?) {
                answer(false, errString?.toString() ?: "failed")
            }
        })
    }

    private fun urlSafe(bytes: ByteArray) =
        Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)

    private fun random(size: Int) = urlSafe(ByteArray(size).also { SecureRandom().nextBytes(it) })

    // a one-time verifier, its SHA-256 challenge and a state value for one sign-in
    private fun pkce(): JSONObject {
        val verifier = random(32)
        val challenge = urlSafe(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray()))
        return JSONObject().put("verifier", verifier).put("challenge", challenge).put("state", random(16))
    }

    fun handle(method: String, args: JSONObject, reply: (Any?) -> Unit) {
        val name = args.optString("key")
        when (method) {
            "secure.set" -> { set(name, args.optString("value")); reply(JSONObject().put("ok", true)) }
            "secure.get" -> reply(JSONObject().put("value", get(name) ?: JSONObject.NULL))
            "secure.remove" -> { prefs().edit().remove(name).apply(); reply(JSONObject().put("ok", true)) }
            "network.status" -> reply(network())
            "auth.pkce" -> reply(pkce())
            "auth.web" -> {
                try {
                    activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(args.optString("url"))))
                    reply(JSONObject().put("waiting", true))
                } catch (e: Exception) {
                    reply(JSONObject().put("error", "no browser is available"))
                }
            }
            "biometric.available" -> reply(JSONObject().put("available", biometricReady()))
            "biometric.auth" -> authenticate(args.optString("reason"), reply)
        }
    }
}
