package org.dragonlang.runtime

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Typeface
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.referentialEqualityPolicy
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.layout
import androidx.compose.ui.unit.constrainHeight
import androidx.compose.ui.unit.constrainWidth
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.offset
import org.json.JSONArray
import org.json.JSONObject

// Shapes of a "canvas" node, read from JSON once. The frame thread prepares them, so the main thread
// only draws: no name lookups and no colour text to decode while a frame is on its way to the screen.
internal class CanvasOps(ops: JSONArray) {
    private val list = ArrayList<CanvasOp>(ops.length())

    init {
        for (i in 0 until ops.length()) {
            val o = ops.optJSONObject(i) ?: continue
            list.add(CanvasOp(o))
        }
    }

    fun draw(canvas: Canvas, density: Float) {
        for (op in list) op.draw(canvas, density)
    }

    companion object {
        const val KEY = "_ready"

        // Finds every canvas in a frame. Nodes hold their children in objects and arrays of any name.
        fun prepare(node: Any?) {
            when (node) {
                is JSONObject -> {
                    val ops = if (node.optString("type") == "canvas") node.optJSONArray("ops") else null
                    if (ops != null) {
                        node.put(KEY, CanvasOps(ops))
                        prepare(node.opt("child"))
                        return
                    }
                    for (name in node.keys()) {
                        val value = node.opt(name)
                        if (value is JSONObject || value is JSONArray) prepare(value)
                    }
                }
                is JSONArray -> for (i in 0 until node.length()) {
                    val value = node.opt(i)
                    if (value is JSONObject || value is JSONArray) prepare(value)
                }
            }
        }
    }
}

// One part of a game screen that changes from frame to frame: the shapes of a canvas, the place of a
// positioned box, a picture, or the 3D view. The screen reads it through Compose state, so a new
// value redraws or moves that part alone.
internal class LivePart(first: Any) {
    private val state = mutableStateOf(first, referentialEqualityPolicy())
    var value: Any
        get() = state.value
        set(next) { state.value = next }

    companion object {
        fun of(node: JSONObject): LivePart? = node.opt(CanvasOps.KEY) as? LivePart
    }
}

// A frame on its way to the screen. `rebuild` is false when only live parts differ from the one before.
internal class ReadyFrame(val json: JSONObject, var rebuild: Boolean) {
    private val parts = ArrayList<LivePart>()
    private val values = ArrayList<Any>()

    fun set(part: LivePart, value: Any) {
        parts.add(part)
        values.add(value)
    }

    fun apply() {
        for (i in parts.indices) parts[i].value = values[i]
    }
}

// Reads frames in order, on one thread at a time.
internal class FrameReader {
    private var last: JSONObject? = null

    fun read(raw: String): ReadyFrame {
        val json = JSONObject(raw)
        val before = last
        if (!raw.contains("\"scene3d\"")) {
            last = null
            CanvasOps.prepare(json)
            return ReadyFrame(json, true)
        }
        last = json
        val frame = ReadyFrame(json, true)
        frame.rebuild = !same(before, json, frame)
        return frame
    }

    // Compares two frames, and gives every live part of the new one its value on the way. It always
    // visits the whole new frame, even after a difference.
    private fun same(old: Any?, new: Any?, frame: ReadyFrame): Boolean {
        if (new is JSONObject) return sameObject(old as? JSONObject, new, frame)
        if (new is JSONArray) {
            val before = old as? JSONArray
            var equal = before != null && before.length() == new.length()
            for (i in 0 until new.length()) if (!same(before?.opt(i), new.opt(i), frame)) equal = false
            return equal
        }
        return old == new || (old is Number && new is Number && old.toDouble() == new.toDouble())
    }

    private fun sameObject(old: JSONObject?, new: JSONObject, frame: ReadyFrame): Boolean {
        val type = new.optString("type")
        val before = if (old != null && old.optString("type") == type) old else null
        val value = liveValue(type, new)
        var part: LivePart? = null
        if (value != null) {
            part = before?.let { LivePart.of(it) } ?: LivePart(value)
            frame.set(part, value)
        }
        // A picture is read from its own node, so nothing in it needs the rest of the screen.
        var equal = before != null && (value == null) == (LivePart.of(before) == null)
        if (type != "image" || value == null) {
            var count = 0
            for (name in new.keys()) {
                if (name == CanvasOps.KEY) continue
                count++
                if (value != null && isLive(type, name)) continue
                if (name == "commands" || name == "gcStats") continue
                if (before != null && !before.has(name)) equal = false
                if (!same(before?.opt(name), new.opt(name), frame)) equal = false
            }
            if (before != null) {
                val known = if (before.has(CanvasOps.KEY)) before.length() - 1 else before.length()
                if (known != count) equal = false
            }
        }
        if (part != null) new.put(CanvasOps.KEY, part)
        return equal
    }

    private fun isLive(type: String, name: String) = when (type) {
        "canvas" -> name == "ops"
        "positioned" -> name == "left" || name == "top"
        "scene3d" -> name == "camera" || name == "objects" || name == "background"
        else -> false
    }

    private fun liveValue(type: String, node: JSONObject): Any? = when (type) {
        "canvas" -> node.optJSONArray("ops")?.let { CanvasOps(it) }
        "scene3d" -> sceneFrame(node)
        "image" -> node
        "positioned" ->
            if (node.isNull("left") || node.isNull("top") || !node.isNull("right") || !node.isNull("bottom") ||
                !node.isNull("width") || !node.isNull("height")) null
            else floatArrayOf(num(node, "left", 0f), num(node, "top", 0f))
        else -> null
    }
}

// Places a box at a live position. Same result as padding for a positive edge and offset for a
// negative one, but a move only lays the box out again.
internal fun Modifier.livePosition(part: LivePart): Modifier = layout { measurable, constraints ->
    val at = part.value as FloatArray
    val x = at[0].dp.roundToPx()
    val y = at[1].dp.roundToPx()
    val left = maxOf(x, 0)
    val top = maxOf(y, 0)
    val box = measurable.measure(constraints.offset(-left, -top))
    layout(constraints.constrainWidth(box.width + left), constraints.constrainHeight(box.height + top)) {
        box.placeRelative(x, y)
    }
}

private class CanvasOp(o: JSONObject) {
    private val kind = o.optString("op")
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val strokeWidth: Float
    private var a = 0f
    private var b = 0f
    private var c = 0f
    private var d = 0f
    private var start = 0f
    private var sweep = 0f
    private var center = false
    private var text = ""
    private var textSize = 14f
    private var cmds: Array<PathCmd>? = null

    init {
        val p = o.optJSONObject("paint")
        val main = colorOf(p) ?: BLACK
        paint.color = main
        strokeWidth = num(p, "width", 1f)
        if (kind == "line" || p?.optString("style") == "stroke") paint.style = Paint.Style.STROKE
        paint.strokeCap = when (p?.optString("cap")) {
            "round" -> Paint.Cap.ROUND
            "square" -> Paint.Cap.SQUARE
            else -> Paint.Cap.BUTT
        }
        when (kind) {
            "line" -> { a = num(o, "x1", 0f); b = num(o, "y1", 0f); c = num(o, "x2", 0f); d = num(o, "y2", 0f) }
            "circle" -> { a = num(o, "x", 0f); b = num(o, "y", 0f); c = num(o, "r", 0f) }
            "path" -> cmds = pathOf(o.optJSONArray("cmds"))
            "text" -> {
                val style = o.optJSONObject("style")
                a = num(o, "x", 0f); b = num(o, "y", 0f)
                text = o.optString("text")
                textSize = num(style, "size", 14f)
                paint.color = colorOf(style) ?: main
                paint.style = Paint.Style.FILL
                paint.textAlign = when (o.optString("align")) {
                    "center" -> Paint.Align.CENTER
                    "right" -> Paint.Align.RIGHT
                    else -> Paint.Align.LEFT
                }
                if (num(style, "weight", 400f) >= 700f) paint.typeface = Typeface.DEFAULT_BOLD
            }
            else -> {
                a = num(o, "x", 0f); b = num(o, "y", 0f); c = num(o, "w", 0f); d = num(o, "h", 0f)
                if (kind == "rrect") start = num(o, "r", 0f)
                if (kind == "arc") {
                    start = Math.toDegrees(num(o, "start", 0f).toDouble()).toFloat()
                    sweep = Math.toDegrees(num(o, "sweep", 0f).toDouble()).toFloat()
                    center = o.optBoolean("center")
                }
            }
        }
    }

    fun draw(canvas: Canvas, k: Float) {
        paint.strokeWidth = strokeWidth * k
        when (kind) {
            "rect" -> canvas.drawRect(a * k, b * k, (a + c) * k, (b + d) * k, paint)
            "text" -> {
                paint.textSize = textSize * k
                canvas.drawText(text, a * k, b * k + paint.textSize, paint)
            }
            "circle" -> canvas.drawCircle(a * k, b * k, c * k, paint)
            "rrect" -> canvas.drawRoundRect(a * k, b * k, (a + c) * k, (b + d) * k, start * k, start * k, paint)
            "line" -> canvas.drawLine(a * k, b * k, c * k, d * k, paint)
            "oval" -> canvas.drawOval(a * k, b * k, (a + c) * k, (b + d) * k, paint)
            "arc" -> canvas.drawArc(a * k, b * k, (a + c) * k, (b + d) * k, start, sweep, center, paint)
            "path" -> {
                val list = cmds ?: return
                val path = Path()
                for (cmd in list) cmd.add(path, k)
                canvas.drawPath(path, paint)
            }
        }
    }
}

private class PathCmd(private val kind: String, private val v: FloatArray) {
    fun add(path: Path, k: Float) {
        when (kind) {
            "M" -> path.moveTo(v[0] * k, v[1] * k)
            "L" -> path.lineTo(v[0] * k, v[1] * k)
            "Q" -> path.quadTo(v[0] * k, v[1] * k, v[2] * k, v[3] * k)
            "C" -> path.cubicTo(v[0] * k, v[1] * k, v[2] * k, v[3] * k, v[4] * k, v[5] * k)
            "Z" -> path.close()
        }
    }
}

private const val BLACK = 0xFF000000.toInt()

private fun pathOf(cmds: JSONArray?): Array<PathCmd> {
    val out = ArrayList<PathCmd>()
    if (cmds != null) {
        for (i in 0 until cmds.length()) {
            val cmd = cmds.optJSONArray(i) ?: continue
            out.add(PathCmd(cmd.optString(0), FloatArray(6) { cmd.optDouble(it + 1, 0.0).toFloat() }))
        }
    }
    return out.toTypedArray()
}

private fun num(o: JSONObject?, name: String, fallback: Float): Float {
    if (o == null || o.isNull(name)) return fallback
    return o.optDouble(name, fallback.toDouble()).toFloat()
}

// "#AARRGGBB" is what Dragon sends; anything else goes through the platform's own parser.
private fun colorOf(o: JSONObject?): Int? {
    if (o == null || o.isNull("color")) return null
    val s = o.optString("color")
    if (s.length == 9 && s[0] == '#') {
        val v = s.substring(1).toLongOrNull(16)
        if (v != null) return v.toInt()
    }
    return try { android.graphics.Color.parseColor(s) } catch (e: IllegalArgumentException) { null }
}
