package org.dragonlang.runtime

import android.content.Context
import android.view.View
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.Result
import com.google.zxing.common.HybridBinarizer
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.Executors

// Camera preview (CameraX) with codes read by ZXing.
class DragonScannerPlugin(private val ctx: PluginContext) : DragonPlugin {
    override val namespace = "scanner"

    private val worker = Executors.newSingleThreadExecutor()
    private val reader = MultiFormatReader().apply { setHints(mapOf(DecodeHintType.TRY_HARDER to true)) }
    private var provider: ProcessCameraProvider? = null
    private var generation = 0
    private val found = ArrayList<JSONObject>()
    private var lastValue = ""
    private var lastTime = 0L

    override fun handle(method: String, args: JSONObject, reply: (Any?) -> Unit): Boolean {
        when (method) {
            "scanner.available" -> reply(JSONObject().put("ok", true))
            "scanner.take" -> {
                val codes = JSONArray()
                synchronized(found) {
                    for (code in found) codes.put(code)
                    found.clear()
                }
                reply(JSONObject().put("codes", codes))
            }
            else -> return false
        }
        return true
    }

    override fun createView(kind: String, id: String, params: JSONObject, context: Context): View? {
        if (kind != "scanner") return null
        val view = PreviewView(context)
        view.implementationMode = PreviewView.ImplementationMode.COMPATIBLE
        start(view)
        return view
    }

    override fun releaseView(kind: String, id: String) {
        if (kind != "scanner") return
        generation++
        provider?.unbindAll()
        synchronized(found) { found.clear() }
        lastValue = ""
    }

    private fun start(view: PreviewView) {
        val mine = ++generation
        val future = ProcessCameraProvider.getInstance(ctx.activity)
        future.addListener({
            if (mine == generation) {
                try {
                    val camera = future.get()
                    val preview = Preview.Builder().build()
                    preview.setSurfaceProvider(view.surfaceProvider)
                    val analysis = ImageAnalysis.Builder()
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .build()
                    analysis.setAnalyzer(worker) { image ->
                        try {
                            read(image)
                        } finally {
                            image.close()
                        }
                    }
                    camera.unbindAll()
                    camera.bindToLifecycle(ctx.activity, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
                    provider = camera
                } catch (e: Exception) {
                    android.util.Log.e("dragon", "camera could not start", e)
                }
            }
        }, ContextCompat.getMainExecutor(ctx.activity))
    }

    private fun decode(data: ByteArray, stride: Int, width: Int, height: Int): Result? {
        val source = PlanarYUVLuminanceSource(data, stride, height, 0, 0, width, height, false)
        return try {
            reader.decodeWithState(BinaryBitmap(HybridBinarizer(source)))
        } catch (e: ReaderException) {
            null
        } finally {
            reader.reset()
        }
    }

    private fun read(image: ImageProxy) {
        val plane = image.planes[0]     // brightness only, which is all a code needs
        val data = ByteArray(plane.buffer.remaining())
        plane.buffer.get(data)
        val width = image.width
        val height = image.height
        val stride = plane.rowStride
        var result = decode(data, stride, width, height)
        if (result == null) {
            // turned a quarter, so that barcodes are read with the phone upright too
            val turned = ByteArray(width * height)
            for (y in 0 until height) {
                for (x in 0 until width) turned[x * height + height - 1 - y] = data[y * stride + x]
            }
            result = decode(turned, height, height, width)
        }
        if (result == null) return
        val now = System.currentTimeMillis()
        if (result.text == lastValue && now - lastTime < 2000) return
        lastValue = result.text
        lastTime = now
        synchronized(found) {
            found.add(JSONObject().put("value", result.text).put("format", result.barcodeFormat.name))
        }
    }
}
