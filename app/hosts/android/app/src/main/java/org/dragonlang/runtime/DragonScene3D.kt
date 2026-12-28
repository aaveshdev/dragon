// Scene3DView on Android: draws a mesh exported by dragon_allegro (assets/<name>.mesh, format DGM1) with OpenGL ES 2.0.
package org.dragonlang.runtime

import android.content.Context
import android.graphics.BitmapFactory
import android.opengl.GLES20
import android.opengl.GLSurfaceView
import android.opengl.GLUtils
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.nio.ShortBuffer
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin
import kotlin.math.tan

// Contiguous triangle ranges; retain input order and the original VBO.
private data class S3Range(val first: Int, val count: Int, val bounds: FloatArray)
private class S3Part(var verts: FloatBuffer?, val count: Int, val texName: String, val ranges: List<S3Range>, val bounds: FloatArray?,
                     var indices: ShortBuffer? = null) {
    val indexed = indices != null
    var ibo = 0
    var tex = 0
    var vbo = 0
}

internal class S3Obj(val mesh: String, val x: Float, val y: Float, val z: Float, val yaw: Float, val tint: FloatArray)

internal data class S3Frame(val cam: FloatArray, val bg: Int, val objects: List<S3Obj>)

internal class Scene3DRenderer(private val context: Context, private val meshName: String) : GLSurfaceView.Renderer {
    @Volatile var frame = S3Frame(floatArrayOf(0f, 1.6f, 0f, 0f, 0f, 72f, 0f, 0f), 0xFF000000.toInt(), emptyList())
    private var program = 0
    private var uMat = 0
    private var uMo = 0
    private var uTint = 0
    private var uFg = 0
    private var uFc = 0
    private var uVp = 0
    private var uLs = 0
    private var uSm = 0
    private var uSh = 0
    private var uS = 0
    private var shadowProgram = 0
    private var sMat = 0
    private var sMo = 0
    private var shadowTex = 0
    private var shadowFbo = 0
    private var shadowOk = false
    private val SM = 1024
    private val meshes = HashMap<String, List<S3Part>>()
    private val textures = HashMap<String, Int>()
    private var width = 1
    private var height = 1
    private var perfStart = 0L
    private var perfCount = 0
    private var perfSubmit = 0L
    private var perfMax = 0L
    private var perfCulled = 0L
    private var perfMapVertices = 0L

    private fun meshBounds(data: FloatBuffer, first: Int, count: Int, indices: ShortBuffer? = null): FloatArray {
        val bounds = floatArrayOf(Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY,
            Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY)
        for (i in first until first + count) for (axis in 0..2) {
            val vertex = indices?.get(i)?.toInt()?.and(65535) ?: i
            val v = data.get(vertex * 8 + axis)
            bounds[axis] = minOf(bounds[axis], v)
            bounds[axis + 3] = maxOf(bounds[axis + 3], v)
        }
        return bounds
    }

    private fun meshRanges(data: FloatBuffer, count: Int, indices: ShortBuffer? = null): List<S3Range> {
        if (count < 768 || count % 3 != 0) return emptyList()
        val result = ArrayList<S3Range>()
        var first = 0
        while (first < count) {
            val n = minOf(768, count - first)
            result.add(S3Range(first, n, meshBounds(data, first, n, indices)))
            first += n
        }
        return result
    }

    // OpenGL clip volume: w +/- x, w +/- y, w +/- z >= 0.
    // The static map has no model transform. A whole range is rejected only
    // if the maximum of one clip-plane equation over its AABB is negative.
    private fun clipPlanes(m: FloatArray): FloatArray {
        val planes = FloatArray(24)
        for (axis in 0..2) for (side in 0..1) for (col in 0..3) {
            val sign = if (side == 0) 1f else -1f
            planes[(axis * 2 + side) * 4 + col] = m[col * 4 + 3] + sign * m[col * 4 + axis]
        }
        return planes
    }

    // Transform clip planes instead of transforming each mesh vertex.
    private fun localPlanes(planes: FloatArray, x: Float, y: Float, z: Float, yaw: Float): FloatArray {
        val result = planes.copyOf()
        val cs = cos(yaw)
        val sn = sin(yaw)
        for (i in 0 until 24 step 4) {
            val a = planes[i]
            val b = planes[i + 1]
            val c = planes[i + 2]
            result[i] = a * cs - c * sn
            result[i + 2] = a * sn + c * cs
            result[i + 3] = a * x + b * y + c * z + planes[i + 3]
        }
        return result
    }

    private fun outside(b: FloatArray, planes: FloatArray): Boolean {
        if (b.any { !it.isFinite() }) return false
        for (i in 0 until 24 step 4) {
            val a = planes[i].toDouble()
            val c = planes[i + 1].toDouble()
            val d = planes[i + 2].toDouble()
            val e = planes[i + 3].toDouble()
            val x = a * b[if (a >= 0) 3 else 0]
            val y = c * b[if (c >= 0) 4 else 1]
            val z = d * b[if (d >= 0) 5 else 2]
            // Conservative margin for GPU float matrix arithmetic.
            val margin = 0.0001 * (kotlin.math.abs(x) + kotlin.math.abs(y) + kotlin.math.abs(z) + kotlin.math.abs(e) + 1.0)
            if (x + y + z + e < -margin) return true
        }
        return false
    }

    private fun shader(type: Int, src: String): Int {
        val s = GLES20.glCreateShader(type)
        GLES20.glShaderSource(s, src)
        GLES20.glCompileShader(s)
        return s
    }

    override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
        val vs = shader(GLES20.GL_VERTEX_SHADER,
            "attribute vec3 p;attribute vec2 t;attribute vec3 c;uniform mat4 m;uniform mat4 ls;uniform vec4 mo;varying vec2 vt;varying vec3 vc;varying float vw;varying vec4 sc;void main(){float cs=cos(mo.w),sn=sin(mo.w);vec3 q=vec3(cs*p.x+sn*p.z,p.y,-sn*p.x+cs*p.z)+mo.xyz;gl_Position=m*vec4(q,1.0);sc=ls*vec4(q,1.0);vt=t;vc=c;vw=gl_Position.w;}")
        val fs = shader(GLES20.GL_FRAGMENT_SHADER,
            "#ifdef GL_FRAGMENT_PRECISION_HIGH\nprecision highp float;\n#else\nprecision mediump float;\n#endif\nuniform sampler2D s;uniform sampler2D sm;uniform vec3 tint;uniform vec4 fg;uniform vec3 fc;uniform vec2 vp;uniform vec4 sh;varying vec2 vt;varying vec3 vc;varying float vw;varying vec4 sc;float unp(vec4 v){return dot(v,vec4(1.0,1.0/255.0,1.0/65025.0,1.0/16581375.0));}float shadowF(){vec3 p=sc.xyz/sc.w*0.5+0.5;if(p.x<0.0||p.x>1.0||p.y<0.0||p.y>1.0||p.z>1.0)return 1.0;float l=0.0;for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++){l+=step(p.z-sh.y,unp(texture2D(sm,p.xy+vec2(float(i),float(j))*sh.z)));}float e=min(min(p.x,1.0-p.x),min(p.y,1.0-p.y));return mix(1.0,l/9.0,smoothstep(0.0,0.08,e));}vec3 aces(vec3 x){return clamp((x*(2.51*x+0.03))/(x*(2.43*x+0.59)+0.14),0.0,1.0);}void main(){vec4 tx=texture2D(s,vt);vec3 col=tx.rgb*vc*tint;float lu=dot(col,vec3(0.299,0.587,0.114));col=mix(vec3(lu),col,1.12);col=mix(col,col*col*(3.0-2.0*col),0.22);col=mix(col,aces(col*1.1),0.5);if(sh.x>0.5)col*=mix(1.0-sh.w,1.0,shadowF());float f=clamp((vw-fg.x)/max(fg.y-fg.x,0.001),0.0,1.0)*fg.z;col=mix(col,fc,f*f*(3.0-2.0*f));vec2 q=(gl_FragCoord.xy/vp-0.5)*vec2(1.25,1.0);col*=1.0-0.32*smoothstep(0.35,0.85,length(q));gl_FragColor=vec4(col,mix(1.0,tx.a,fg.w));}")
        program = GLES20.glCreateProgram()
        GLES20.glAttachShader(program, vs)
        GLES20.glAttachShader(program, fs)
        GLES20.glBindAttribLocation(program, 0, "p")
        GLES20.glBindAttribLocation(program, 1, "t")
        GLES20.glBindAttribLocation(program, 2, "c")
        GLES20.glLinkProgram(program)
        uMat = GLES20.glGetUniformLocation(program, "m")
        uMo = GLES20.glGetUniformLocation(program, "mo")
        uTint = GLES20.glGetUniformLocation(program, "tint")
        uFg = GLES20.glGetUniformLocation(program, "fg")
        uFc = GLES20.glGetUniformLocation(program, "fc")
        uVp = GLES20.glGetUniformLocation(program, "vp")
        // ---- shadow pass resources: the same vertex shader, a fragment shader that writes the depth packed into RGBA
        val sfs = shader(GLES20.GL_FRAGMENT_SHADER, "precision highp float;vec4 pk(float d){vec4 e=fract(d*vec4(1.0,255.0,65025.0,16581375.0));e-=e.yzww*vec4(1.0/255.0,1.0/255.0,1.0/255.0,0.0);return e;}void main(){gl_FragColor=pk(gl_FragCoord.z);}")
        shadowProgram = GLES20.glCreateProgram()
        GLES20.glAttachShader(shadowProgram, vs)
        GLES20.glAttachShader(shadowProgram, sfs)
        GLES20.glBindAttribLocation(shadowProgram, 0, "p")
        GLES20.glBindAttribLocation(shadowProgram, 1, "t")
        GLES20.glBindAttribLocation(shadowProgram, 2, "c")
        GLES20.glLinkProgram(shadowProgram)
        sMat = GLES20.glGetUniformLocation(shadowProgram, "m")
        sMo = GLES20.glGetUniformLocation(shadowProgram, "mo")
        uLs = GLES20.glGetUniformLocation(program, "ls")
        uSm = GLES20.glGetUniformLocation(program, "sm")
        uSh = GLES20.glGetUniformLocation(program, "sh")
        uS = GLES20.glGetUniformLocation(program, "s")
        val ids = IntArray(1)
        GLES20.glGenTextures(1, ids, 0); shadowTex = ids[0]
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, shadowTex)
        GLES20.glTexImage2D(GLES20.GL_TEXTURE_2D, 0, GLES20.GL_RGBA, SM, SM, 0, GLES20.GL_RGBA, GLES20.GL_UNSIGNED_BYTE, null)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_NEAREST)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_NEAREST)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
        GLES20.glGenRenderbuffers(1, ids, 0); val rb = ids[0]
        GLES20.glBindRenderbuffer(GLES20.GL_RENDERBUFFER, rb)
        GLES20.glRenderbufferStorage(GLES20.GL_RENDERBUFFER, GLES20.GL_DEPTH_COMPONENT16, SM, SM)
        GLES20.glGenFramebuffers(1, ids, 0); shadowFbo = ids[0]
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, shadowFbo)
        GLES20.glFramebufferTexture2D(GLES20.GL_FRAMEBUFFER, GLES20.GL_COLOR_ATTACHMENT0, GLES20.GL_TEXTURE_2D, shadowTex, 0)
        GLES20.glFramebufferRenderbuffer(GLES20.GL_FRAMEBUFFER, GLES20.GL_DEPTH_ATTACHMENT, GLES20.GL_RENDERBUFFER, rb)
        shadowOk = GLES20.glCheckFramebufferStatus(GLES20.GL_FRAMEBUFFER) == GLES20.GL_FRAMEBUFFER_COMPLETE      // false: no soldier shadows, everything else still works
        GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
        meshes.clear()        // a new GL context: everything is uploaded again on demand
        textures.clear()
    }

    private fun meshParts(name: String): List<S3Part> {
        return meshes.getOrPut(name) {
            val list = if (name == meshName && name.endsWith(".mesh")) {
                loadIndexedMesh(name.removeSuffix(".mesh") + ".dgi") ?: loadMesh(name)
            } else loadMesh(name)
            for (p in list) {
                p.tex = textures.getOrPut(p.texName) { loadTexture(p.texName) }
                uploadPart(p)
            }
            list
        }
    }

    // Upload immutable geometry once per GL context, not once per draw.
    // Retain client-buffer fallback on drivers with insufficient GPU memory.
    private fun uploadPart(p: S3Part) {
        val data = p.verts ?: return
        val ids = IntArray(1)
        GLES20.glGenBuffers(1, ids, 0)
        if (ids[0] == 0) return
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, ids[0])
        data.position(0)
        GLES20.glBufferData(GLES20.GL_ARRAY_BUFFER, data.capacity() * 4, data, GLES20.GL_STATIC_DRAW)
        var error = GLES20.glGetError()
        val vbo = ids[0]
        val ix = p.indices
        var ibo = 0
        if (error == GLES20.GL_NO_ERROR && ix != null) {
            GLES20.glGenBuffers(1, ids, 0)
            ibo = ids[0]
            if (ibo != 0) {
                GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, ibo)
                ix.position(0)
                GLES20.glBufferData(GLES20.GL_ELEMENT_ARRAY_BUFFER, ix.capacity() * 2, ix, GLES20.GL_STATIC_DRAW)
                error = GLES20.glGetError()
            } else error = GLES20.GL_OUT_OF_MEMORY
        }
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0)
        GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, 0)
        if (error == GLES20.GL_NO_ERROR) {
            p.vbo = vbo; p.ibo = ibo
            p.verts = null; p.indices = null
        } else {
            GLES20.glDeleteBuffers(1, intArrayOf(vbo), 0)
            if (ibo != 0) GLES20.glDeleteBuffers(1, intArrayOf(ibo), 0)
            android.util.Log.w("DragonPerf", "VBO/IBO fallback: GL error $error")
        }
    }

    // Optional lossless DGI1 produced offline. A missing/malformed sidecar
    // falls back to the original DGM1; GLES2 uint16 indices need no extension.
    private fun loadIndexedMesh(name: String): List<S3Part>? {
        try {
            val bytes = context.assets.open(name).use { it.readBytes() }
            val bb = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
            if (bb.remaining() < 8 || bb.int != 0x31494744) return null
            val count = bb.int
            if (count <= 0 || count > bb.remaining() / 12) return null
            val out = ArrayList<S3Part>()
            for (i in 0 until count) {
                val nl = bb.int
                if (nl < 0 || nl > bb.remaining() - 8) return null
                val tex = ByteArray(nl); bb.get(tex)
                val nv = bb.int; val ni = bb.int
                if (nv !in 1..65535 || ni <= 0 || ni % 3 != 0 ||
                    nv.toLong() * 32 + ni.toLong() * 2 > bb.remaining().toLong()) return null
                val vertices = ByteBuffer.allocateDirect(nv * 32).order(ByteOrder.nativeOrder())
                vertices.put(bytes, bb.position(), nv * 32); vertices.position(0)
                bb.position(bb.position() + nv * 32)
                val ib = ByteBuffer.allocateDirect(ni * 2).order(ByteOrder.nativeOrder())
                ib.put(bytes, bb.position(), ni * 2); ib.position(0)
                bb.position(bb.position() + ni * 2)
                val vf = vertices.asFloatBuffer()
                val ix = ib.asShortBuffer()
                for (j in 0 until ni) if ((ix.get(j).toInt() and 65535) >= nv) return null
                out.add(S3Part(vf, ni, String(tex, Charsets.UTF_8), meshRanges(vf, ni, ix), null, ix))
            }
            if (bb.hasRemaining()) return null
            return out
        } catch (_: Exception) { return null }
    }

    private fun loadMesh(meshName: String): List<S3Part> {
        val out = ArrayList<S3Part>()
        try {
            val bytes = context.assets.open(meshName).use { it.readBytes() }
            val bb = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
            bb.position(4)
            val count = bb.int
            for (i in 0 until count) {
                val nl = bb.int
                val nameBytes = ByteArray(nl)
                bb.get(nameBytes)
                val vc = bb.int
                val direct = ByteBuffer.allocateDirect(vc * 32).order(ByteOrder.nativeOrder())
                val slice = ByteArray(vc * 32)
                bb.get(slice)
                direct.put(slice)
                direct.position(0)
                val floats = direct.asFloatBuffer()
                val ranges = if (meshName == this.meshName) meshRanges(floats, vc) else emptyList()
                val bounds = if (meshName != this.meshName && vc > 0) meshBounds(floats, 0, vc) else null
                out.add(S3Part(floats, vc, String(nameBytes, Charsets.UTF_8), ranges, bounds))
            }
        } catch (e: Exception) {
            android.util.Log.w("Scene3D", "mesh $meshName failed: $e")
        }
        return out
    }

    private fun loadTexture(name: String): Int {
        val ids = IntArray(1)
        GLES20.glGenTextures(1, ids, 0)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, ids[0])
        try {
            val bmp = context.assets.open(name).use { BitmapFactory.decodeStream(it) }
            GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, bmp, 0)
            bmp.recycle()
            GLES20.glGenerateMipmap(GLES20.GL_TEXTURE_2D)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR_MIPMAP_LINEAR)
        } catch (e: Exception) {
            android.util.Log.w("Scene3D", "texture $name failed: $e")
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        }
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_REPEAT)
        GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_REPEAT)
        return ids[0]
    }

    override fun onSurfaceChanged(gl: GL10?, w: Int, h: Int) {
        width = maxOf(w, 1)
        height = maxOf(h, 1)
        GLES20.glViewport(0, 0, w, h)
    }

    // column-major view-projection, the same maths as the WebGL and Metal renderers
    private fun matrix(c: FloatArray, aspect: Float): FloatArray {
        val yaw = c[3].toDouble()
        val pitch = c[4].toDouble()
        val cp = cos(pitch)
        val f = doubleArrayOf(-sin(yaw) * cp, sin(pitch), cos(yaw) * cp)
        var rx = -f[2]
        var rz = f[0]
        val rl = hypot(rx, rz).let { if (it == 0.0) 1.0 else it }
        rx /= rl
        rz /= rl
        val r = doubleArrayOf(rx, 0.0, rz)
        val u = doubleArrayOf(r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0])
        val e = doubleArrayOf(c[0].toDouble(), c[1].toDouble(), c[2].toDouble())
        val v = doubleArrayOf(
            r[0], u[0], -f[0], 0.0,
            r[1], u[1], -f[1], 0.0,
            r[2], u[2], -f[2], 0.0,
            -(r[0] * e[0] + r[1] * e[1] + r[2] * e[2]), -(u[0] * e[0] + u[1] * e[1] + u[2] * e[2]), f[0] * e[0] + f[1] * e[1] + f[2] * e[2], 1.0)
        val t = 1.0 / tan(c[5] * Math.PI / 360.0)
        val n = 0.1
        val fa = if (c.size > 6 && c[6] > 1f) c[6].toDouble() else 150.0
        val p = doubleArrayOf(
            t / aspect, 0.0, 0.0, 0.0,
            0.0, t, 0.0, 0.0,
            0.0, 0.0, (fa + n) / (n - fa), -1.0,
            0.0, 0.0, 2 * fa * n / (n - fa), 0.0)
        val m = FloatArray(16)
        for (col in 0 until 4) for (row in 0 until 4) {
            var s = 0.0
            for (k in 0 until 4) s += p[k * 4 + row] * v[col * 4 + k]
            m[col * 4 + row] = s.toFloat()
        }
        return m
    }

    // orthographic sun matrix around the camera (column-major, GL depth range), snapped to the shadow texels so it does not shimmer
    private fun lightMatrix(c: FloatArray, L: DoubleArray, half: Double): FloatArray {
        val d = 40.0
        val f = doubleArrayOf(-L[0], -L[1], -L[2])
        val up = if (Math.abs(L[1]) > 0.98) doubleArrayOf(0.0, 0.0, 1.0) else doubleArrayOf(0.0, 1.0, 0.0)
        var r = doubleArrayOf(f[1] * up[2] - f[2] * up[1], f[2] * up[0] - f[0] * up[2], f[0] * up[1] - f[1] * up[0])
        val rl = Math.sqrt(r[0] * r[0] + r[1] * r[1] + r[2] * r[2])
        r = doubleArrayOf(r[0] / rl, r[1] / rl, r[2] / rl)
        val u = doubleArrayOf(r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0])
        val e = doubleArrayOf(c[0] + L[0] * d, c[1] + L[1] * d, c[2] + L[2] * d)
        val v = doubleArrayOf(
            r[0], u[0], -f[0], 0.0,
            r[1], u[1], -f[1], 0.0,
            r[2], u[2], -f[2], 0.0,
            -(r[0] * e[0] + r[1] * e[1] + r[2] * e[2]), -(u[0] * e[0] + u[1] * e[1] + u[2] * e[2]), f[0] * e[0] + f[1] * e[1] + f[2] * e[2], 1.0)
        val ts = 2 * half / SM
        v[12] = Math.round(v[12] / ts) * ts
        v[13] = Math.round(v[13] / ts) * ts
        val fa = 2 * d
        val p = doubleArrayOf(1 / half, 0.0, 0.0, 0.0, 0.0, 1 / half, 0.0, 0.0, 0.0, 0.0, -2 / fa, 0.0, 0.0, 0.0, -1.0, 1.0)
        val m = FloatArray(16)
        for (col in 0 until 4) for (row in 0 until 4) {
            var s = 0.0
            for (k in 0 until 4) s += p[k * 4 + row] * v[col * 4 + k]
            m[col * 4 + row] = s.toFloat()
        }
        return m
    }

    override fun onDrawFrame(gl: GL10?) {
        val started = System.nanoTime()
        val snapshot = frame
        val b = snapshot.bg
        val camera = snapshot.cam
        val objs = snapshot.objects
        val sunO = objs.firstOrNull { it.mesh == "@sun" }
        var ls: FloatArray? = null
        // ---- shadow pass: the soldiers ("bot_*" meshes) are drawn from the sun into a packed-depth RGBA texture
        if (sunO != null && shadowOk) {
            val ll = Math.sqrt((sunO.x * sunO.x + sunO.y * sunO.y + sunO.z * sunO.z).toDouble()).let { if (it == 0.0) 1.0 else it }
            val lm = lightMatrix(camera, doubleArrayOf(sunO.x / ll, sunO.y / ll, sunO.z / ll), 26.0)
            ls = lm
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, shadowFbo)
            GLES20.glViewport(0, 0, SM, SM)
            GLES20.glClearColor(1f, 1f, 1f, 1f)
            GLES20.glEnable(GLES20.GL_DEPTH_TEST)
            GLES20.glDepthMask(true)
            GLES20.glDisable(GLES20.GL_BLEND)
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT or GLES20.GL_DEPTH_BUFFER_BIT)
            GLES20.glUseProgram(shadowProgram)
            GLES20.glEnableVertexAttribArray(0)
            GLES20.glDisableVertexAttribArray(1)
            GLES20.glDisableVertexAttribArray(2)
            GLES20.glUniformMatrix4fv(sMat, 1, false, lm, 0)
            val lightPlanes = clipPlanes(lm)
            for (o in objs) {
                if (!o.mesh.startsWith("bot_")) continue
                drawMesh(o.mesh, o.x, o.y, o.z, o.yaw, o.tint, sMo, false, localPlanes(lightPlanes, o.x, o.y, o.z, o.yaw))
            }
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0)
        }
        GLES20.glViewport(0, 0, width, height)
        GLES20.glClearColor(((b shr 16) and 255) / 255f, ((b shr 8) and 255) / 255f, (b and 255) / 255f, 1f)
        GLES20.glEnable(GLES20.GL_DEPTH_TEST)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT or GLES20.GL_DEPTH_BUFFER_BIT)
        GLES20.glUseProgram(program)
        GLES20.glEnableVertexAttribArray(0)
        GLES20.glEnableVertexAttribArray(1)
        GLES20.glEnableVertexAttribArray(2)
        val vp = matrix(camera, width.toFloat() / height)
        GLES20.glUniformMatrix4fv(uMat, 1, false, vp, 0)
        GLES20.glUniformMatrix4fv(uLs, 1, false, ls ?: FloatArray(16), 0)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE1)
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, shadowTex)
        GLES20.glUniform1i(uSm, 1)
        GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
        GLES20.glUniform1i(uS, 0)
        val fe = if (camera.size > 7) camera[7] else 0f
        GLES20.glUniform4f(uFg, fe * 0.3f, fe, if (fe > 0f) 1f else 0f, 0f)
        GLES20.glUniform3f(uFc, ((b shr 16) and 255) / 255f, ((b shr 8) and 255) / 255f, (b and 255) / 255f)
        GLES20.glUniform2f(uVp, width.toFloat(), height.toFloat())
        GLES20.glUniform4f(uSh, if (ls != null) 1f else 0f, 0.0009f, 1f / SM, 0.5f)      // only the map receives the soldiers' shadows
        val planes = clipPlanes(vp)
        drawMesh(meshName, 0f, 0f, 0f, 0f, floatArrayOf(1f, 1f, 1f), uMo, true, planes)
        GLES20.glUniform4f(uSh, 0f, 0.0009f, 1f / SM, 0.5f)
        for (o in objs) {
            if (o.mesh.startsWith("fx_") || o.mesh == "@sun") continue
            // meshes whose name starts with "sky" (the sky dome that follows the camera) are drawn without fog
            GLES20.glUniform4f(uFg, fe * 0.3f, fe, if (fe > 0f && !o.mesh.startsWith("sky")) 1f else 0f, 0f)
            drawMesh(o.mesh, o.x, o.y, o.z, o.yaw, o.tint, uMo, true,
                localPlanes(planes, o.x, o.y, o.z, o.yaw))
        }
        // "fx_" meshes (blob shadows, flashes) are alpha blended after everything else and do not write depth
        var blendOn = false
        for (o in objs) {
            if (!o.mesh.startsWith("fx_")) continue
            if (!blendOn) {
                blendOn = true
                GLES20.glEnable(GLES20.GL_BLEND)
                GLES20.glBlendFuncSeparate(GLES20.GL_SRC_ALPHA, GLES20.GL_ONE_MINUS_SRC_ALPHA, GLES20.GL_ZERO, GLES20.GL_ONE)
                GLES20.glDepthMask(false)
            }
            GLES20.glUniform4f(uFg, fe * 0.3f, fe, if (fe > 0f) 1f else 0f, 1f)
            drawMesh(o.mesh, o.x, o.y, o.z, o.yaw, o.tint, uMo, true, localPlanes(planes, o.x, o.y, o.z, o.yaw))
        }
        if (blendOn) { GLES20.glDisable(GLES20.GL_BLEND); GLES20.glDepthMask(true) }
        val end = System.nanoTime()
        if (perfStart == 0L) perfStart = started
        perfCount++
        perfSubmit += end - started
        perfMax = maxOf(perfMax, end - started)
        val elapsed = end - perfStart
        if (elapsed >= 2_000_000_000L) {
            android.util.Log.i("DragonPerf", "gl callbacks/s=${perfCount * 1e9 / elapsed} submitAvgMs=${perfSubmit / perfCount / 1e6} submitMaxMs=${perfMax / 1e6} mapVerticesCulledPct=${if (perfMapVertices == 0L) 0.0 else perfCulled * 100.0 / perfMapVertices}")
            perfStart = end; perfCount = 0; perfSubmit = 0; perfMax = 0; perfCulled = 0; perfMapVertices = 0
        }
    }

    private fun drawMesh(name: String, x: Float, y: Float, z: Float, yaw: Float, tint: FloatArray, moLoc: Int, textured: Boolean, planes: FloatArray? = null) {
        val parts = meshParts(name)
        GLES20.glUniform4f(moLoc, x, y, z, yaw)
        if (textured) GLES20.glUniform3f(uTint, tint[0], tint[1], tint[2])
        for (p in parts) {
            if (planes != null && p.bounds != null && outside(p.bounds, planes)) continue
            if (p.vbo != 0) {
                GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, p.vbo)
                GLES20.glVertexAttribPointer(0, 3, GLES20.GL_FLOAT, false, 32, 0)
                if (textured) {
                    GLES20.glVertexAttribPointer(1, 2, GLES20.GL_FLOAT, false, 32, 12)
                    GLES20.glVertexAttribPointer(2, 3, GLES20.GL_FLOAT, false, 32, 20)
                }
            } else {
                GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0)
                val data = p.verts ?: continue
                data.position(0)
                GLES20.glVertexAttribPointer(0, 3, GLES20.GL_FLOAT, false, 32, data)
                if (textured) {
                    data.position(3)
                    GLES20.glVertexAttribPointer(1, 2, GLES20.GL_FLOAT, false, 32, data)
                    data.position(5)
                    GLES20.glVertexAttribPointer(2, 3, GLES20.GL_FLOAT, false, 32, data)
                }
            }
            GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, p.ibo)
            if (textured) GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, p.tex)
            if (planes != null && name == meshName) perfMapVertices += p.count.toLong()
            if (planes == null || p.ranges.isEmpty()) {
                drawPart(p, 0, p.count)
            } else {
                // Merge adjacent visible ranges. Never reorder or skip any
                // partially visible triangle. Shadow culling uses the light's
                // own clip volume, never the player camera.
                var start = 0
                var run = 0
                for (r in p.ranges) {
                    if (outside(r.bounds, planes)) {
                        if (run > 0) drawPart(p, start, run)
                        run = 0
                        perfCulled += r.count.toLong()
                    } else {
                        if (run == 0) start = r.first
                        run += r.count
                    }
                }
                if (run > 0) drawPart(p, start, run)
            }
        }
        GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER, 0)
        GLES20.glBindBuffer(GLES20.GL_ELEMENT_ARRAY_BUFFER, 0)
    }

    private fun drawPart(p: S3Part, first: Int, count: Int) {
        if (!p.indexed) {
            GLES20.glDrawArrays(GLES20.GL_TRIANGLES, first, count)
        } else if (p.ibo != 0) {
            GLES20.glDrawElements(GLES20.GL_TRIANGLES, count, GLES20.GL_UNSIGNED_SHORT, first * 2)
        } else {
            val ix = p.indices ?: return
            ix.position(first)
            GLES20.glDrawElements(GLES20.GL_TRIANGLES, count, GLES20.GL_UNSIGNED_SHORT, ix)
        }
    }
}

internal fun sceneFrame(n: JSONObject): S3Frame {
    val camObj = n.optJSONObject("camera")
    val cam = floatArrayOf(
        camObj?.optDouble("x", 0.0)?.toFloat() ?: 0f, camObj?.optDouble("y", 1.6)?.toFloat() ?: 1.6f,
        camObj?.optDouble("z", 0.0)?.toFloat() ?: 0f, camObj?.optDouble("yaw", 0.0)?.toFloat() ?: 0f,
        camObj?.optDouble("pitch", 0.0)?.toFloat() ?: 0f, camObj?.optDouble("fov", 72.0)?.toFloat() ?: 72f,
        camObj?.optDouble("far", 0.0)?.toFloat() ?: 0f, camObj?.optDouble("fog", 0.0)?.toFloat() ?: 0f)
    val bg = n.optLong("background", 0xFF000000L).toInt()
    val objs = ArrayList<S3Obj>()
    val arr = n.optJSONArray("objects")
    if (arr != null) {
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val t = o.optJSONArray("tint")
            objs.add(S3Obj(o.optString("mesh"), o.optDouble("x", 0.0).toFloat(), o.optDouble("y", 0.0).toFloat(), o.optDouble("z", 0.0).toFloat(),
                o.optDouble("yaw", 0.0).toFloat(),
                floatArrayOf(t?.optDouble(0, 1.0)?.toFloat() ?: 1f, t?.optDouble(1, 1.0)?.toFloat() ?: 1f, t?.optDouble(2, 1.0)?.toFloat() ?: 1f)))
        }
    }
    return S3Frame(cam, bg, objs)
}

@Composable
internal fun NScene3D(n: JSONObject) {
    val w = n.optDouble("width", 300.0).toFloat()
    val h = n.optDouble("height", 300.0).toFloat()
    val mesh = n.optString("mesh")
    val live = LivePart.of(n)
    val fixed = if (live == null) sceneFrame(n) else null
    val holder = remember(mesh) { arrayOfNulls<Scene3DRenderer>(1) }
    key(mesh) {   // a different room mesh needs a fresh GL view and renderer
    AndroidView(
        modifier = Modifier.size(w.dp, h.dp),
        factory = { ctx ->
            val r = Scene3DRenderer(ctx.applicationContext, mesh)
            holder[0] = r
            GLSurfaceView(ctx).apply {
                setEGLContextClientVersion(2)
                setEGLConfigChooser(8, 8, 8, 8, 24, 0)
                setRenderer(r)
                renderMode = GLSurfaceView.RENDERMODE_WHEN_DIRTY
            }
        },
        update = { view ->
            // reading the live part here runs this block again for each new frame, and nothing else
            (live?.value as? S3Frame ?: fixed)?.let { holder[0]?.frame = it }
            view.requestRender()
        })
    }
}
