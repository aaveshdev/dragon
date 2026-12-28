package org.dragonlang.runtime

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.res.AssetFileDescriptor
import android.media.AudioManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackParameters
import androidx.media3.common.Player
import androidx.media3.common.SimpleBasePlayer
import androidx.media3.common.VideoSize
import androidx.media3.common.util.UnstableApi
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import org.videolan.libvlc.LibVLC
import org.videolan.libvlc.Media
import org.videolan.libvlc.MediaPlayer
import org.videolan.libvlc.interfaces.IMedia
import org.videolan.libvlc.util.VLCVideoLayout
import java.io.File

/**
 * A Media3 [Player] backed by LibVLC, so the media session, notification and lock-screen controls
 * (and therefore background playback) work while VLC decodes: MKV, AVI, FLV, WMV, FLAC, APE, Opus, AC3, DTS, HEVC...
 *
 * Everything runs on the main thread. LibVLC's own threads only post back to it.
 */
@OptIn(UnstableApi::class) class VlcPlayer(private val context: Context) : SimpleBasePlayer(Looper.getMainLooper()) {
    private val main = Handler(Looper.getMainLooper())
    private val libVlc = LibVLC(context, arrayListOf("--no-video-title-show", "--avcodec-hw=any", "--file-caching=300", "--network-caching=850"))
    private val mp = MediaPlayer(libVlc)
    private val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private val wake = (context.getSystemService(Context.POWER_SERVICE) as PowerManager).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "aster:play")

    private val items = ArrayList<MediaItem>()
    private val uids = ArrayList<Any>()
    private var uidSeq = 0L
    private var index = 0
    private var playWhenReady = false
    private var stateCode = Player.STATE_IDLE
    private var repeat = Player.REPEAT_MODE_OFF
    private var shuffle = false
    private var order: List<Int> = emptyList()
    private var speed = 1f
    private var vol = 1f
    private var lengthMs = 0L
    private var buffering = false
    private var current: Media? = null
    private var currentFd: AssetFileDescriptor? = null
    private var layout: VLCVideoLayout? = null
    private var released = false
    @Volatile var errorText: String = ""

    val audioSessionId: Int get() = 0

    private val noisy = object : BroadcastReceiver() {
        override fun onReceive(c: Context?, i: Intent?) { setPlay(false) }
    }
    private val focus = AudioManager.OnAudioFocusChangeListener { change ->
        when (change) {
            AudioManager.AUDIOFOCUS_LOSS, AudioManager.AUDIOFOCUS_LOSS_TRANSIENT -> setPlay(false)
            AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK -> mp.volume = (vol * 30).toInt()
            AudioManager.AUDIOFOCUS_GAIN -> mp.volume = (vol * 100).toInt()
        }
    }

    init {
        mp.setEventListener { ev ->
            when (ev.type) {
                MediaPlayer.Event.EndReached -> main.post { onEnded() }
                MediaPlayer.Event.EncounteredError -> main.post { errorText = "Can't play this file"; onEnded() }
                MediaPlayer.Event.LengthChanged -> main.post { lengthMs = ev.lengthChanged; invalidateState() }
                MediaPlayer.Event.Buffering -> { val b = ev.buffering < 100f; if (b != buffering) main.post { buffering = b; invalidateState() } }
                MediaPlayer.Event.Playing, MediaPlayer.Event.Paused, MediaPlayer.Event.Vout, MediaPlayer.Event.ESAdded ->
                    main.post { invalidateState() }
            }
        }
        context.registerReceiver(noisy, IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY))
    }

    // ---- state shown to the media session -----------------------------------------------------
    override fun getState(): State {
        val cmds = Player.Commands.Builder().addAll(
            Player.COMMAND_PLAY_PAUSE, Player.COMMAND_PREPARE, Player.COMMAND_STOP, Player.COMMAND_SEEK_IN_CURRENT_MEDIA_ITEM,
            Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM,
            Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM, Player.COMMAND_SEEK_TO_MEDIA_ITEM, Player.COMMAND_SET_SPEED_AND_PITCH,
            Player.COMMAND_SET_SHUFFLE_MODE, Player.COMMAND_SET_REPEAT_MODE, Player.COMMAND_GET_CURRENT_MEDIA_ITEM,
            Player.COMMAND_GET_TIMELINE, Player.COMMAND_GET_METADATA, Player.COMMAND_SET_MEDIA_ITEM, Player.COMMAND_CHANGE_MEDIA_ITEMS,
            Player.COMMAND_GET_VOLUME, Player.COMMAND_SET_VOLUME, Player.COMMAND_RELEASE
        ).build()
        val list = ArrayList<MediaItemData>()
        for (i in items.indices) {
            val b = MediaItemData.Builder(uids[i]).setMediaItem(items[i]).setMediaMetadata(items[i].mediaMetadata).setIsSeekable(true)
            if (i == index && lengthMs > 0) b.setDurationUs(lengthMs * 1000)
            list.add(b.build())
        }
        val sb = State.Builder()
            .setAvailableCommands(cmds)
            .setPlayWhenReady(playWhenReady, Player.PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST)
            .setPlaybackState(if (items.isEmpty()) Player.STATE_IDLE else if (buffering && stateCode == Player.STATE_READY) Player.STATE_BUFFERING else stateCode)
            .setPlaylist(list)
            .setCurrentMediaItemIndex(if (items.isEmpty()) 0 else index.coerceIn(0, items.size - 1))
            .setContentPositionMs(PositionSupplier { positionMs() })
            .setPlaybackParameters(PlaybackParameters(speed))
            .setRepeatMode(repeat)
            .setShuffleModeEnabled(shuffle)
            .setVolume(vol)
        val vt = try { mp.currentVideoTrack } catch (_: Throwable) { null }
        if (vt != null && vt.width > 0) sb.setVideoSize(VideoSize(vt.width, vt.height))
        return sb.build()
    }

    fun positionMs(): Long = try { mp.time.coerceAtLeast(0) } catch (_: Throwable) { 0L }
    val hasVideo: Boolean get() = try { mp.videoTracksCount > 0 } catch (_: Throwable) { false }

    // ---- handlers ---------------------------------------------------------------------------------
    override fun handleSetPlayWhenReady(playWhenReady: Boolean): ListenableFuture<*> { setPlay(playWhenReady); return Futures.immediateVoidFuture() }
    override fun handlePrepare(): ListenableFuture<*> { if (stateCode == Player.STATE_IDLE && items.isNotEmpty()) openIndex(index, playWhenReady); return Futures.immediateVoidFuture() }
    override fun handleStop(): ListenableFuture<*> { halt(); stateCode = Player.STATE_IDLE; playWhenReady = false; return Futures.immediateVoidFuture() }
    override fun handleRelease(): ListenableFuture<*> { shutdown(); return Futures.immediateVoidFuture() }

    override fun handleSetMediaItems(mediaItems: MutableList<MediaItem>, startIndex: Int, startPositionMs: Long): ListenableFuture<*> {
        items.clear(); uids.clear()
        for (m in mediaItems) { items.add(m); uids.add(uidSeq++) }
        index = if (startIndex == C.INDEX_UNSET) 0 else startIndex.coerceIn(0, (items.size - 1).coerceAtLeast(0))
        rebuildOrder()
        if (items.isEmpty()) { halt(); stateCode = Player.STATE_IDLE } else openIndex(index, false, if (startPositionMs == C.TIME_UNSET) 0 else startPositionMs)
        return Futures.immediateVoidFuture()
    }

    override fun handleAddMediaItems(at: Int, mediaItems: MutableList<MediaItem>): ListenableFuture<*> {
        var pos = at.coerceIn(0, items.size)
        for (m in mediaItems) { items.add(pos, m); uids.add(pos, uidSeq++); if (pos <= index && items.size > 1) index++; pos++ }
        if (items.size == mediaItems.size) { index = 0 }
        rebuildOrder()
        return Futures.immediateVoidFuture()
    }

    override fun handleRemoveMediaItems(from: Int, to: Int): ListenableFuture<*> {
        val f = from.coerceIn(0, items.size); val t = to.coerceIn(f, items.size)
        val removesCurrent = index in f until t
        for (i in t - 1 downTo f) { items.removeAt(i); uids.removeAt(i) }
        if (removesCurrent) { halt(); index = f.coerceAtMost((items.size - 1).coerceAtLeast(0)); stateCode = if (items.isEmpty()) Player.STATE_IDLE else Player.STATE_ENDED }
        else if (t <= index) index -= (t - f)
        rebuildOrder()
        return Futures.immediateVoidFuture()
    }

    override fun handleMoveMediaItems(from: Int, to: Int, newIndex: Int): ListenableFuture<*> {
        val moved = ArrayList<MediaItem>(); val movedIds = ArrayList<Any>()
        val curId = uids.getOrNull(index)
        for (i in from until to) { moved.add(items[i]); movedIds.add(uids[i]) }
        for (i in to - 1 downTo from) { items.removeAt(i); uids.removeAt(i) }
        val at = newIndex.coerceIn(0, items.size)
        items.addAll(at, moved); uids.addAll(at, movedIds)
        if (curId != null) index = uids.indexOf(curId).coerceAtLeast(0)
        rebuildOrder()
        return Futures.immediateVoidFuture()
    }

    override fun handleSeek(mediaItemIndex: Int, positionMs: Long, seekCommand: Int): ListenableFuture<*> {
        when (seekCommand) {
            Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM -> goNext()
            Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM -> goPrevious()
            else -> {
                if (mediaItemIndex in items.indices && mediaItemIndex != index) openIndex(mediaItemIndex, playWhenReady)
                if (positionMs != C.TIME_UNSET) mp.time = positionMs.coerceAtLeast(0)
            }
        }
        return Futures.immediateVoidFuture()
    }

    override fun handleSetRepeatMode(repeatMode: Int): ListenableFuture<*> { repeat = repeatMode; return Futures.immediateVoidFuture() }
    override fun handleSetShuffleModeEnabled(shuffleModeEnabled: Boolean): ListenableFuture<*> { shuffle = shuffleModeEnabled; rebuildOrder(); return Futures.immediateVoidFuture() }
    override fun handleSetPlaybackParameters(playbackParameters: PlaybackParameters): ListenableFuture<*> {
        speed = playbackParameters.speed.coerceIn(0.25f, 4f); mp.rate = speed; return Futures.immediateVoidFuture()
    }
    override fun handleSetVolume(v: Float): ListenableFuture<*> { vol = v.coerceIn(0f, 1f); mp.volume = (vol * 100).toInt(); return Futures.immediateVoidFuture() }

    // ---- playback ----------------------------------------------------------------------------------
    /** shuffle order always starts at the playing item */
    private fun rebuildOrder() {
        val all = items.indices.toMutableList()
        if (shuffle && all.size > 1) {
            all.remove(index); all.shuffle(); all.add(0, index)
        }
        order = all
    }

    fun nextIndexOrUnset(): Int {
        if (items.isEmpty()) return C.INDEX_UNSET
        if (repeat == Player.REPEAT_MODE_ONE) return index
        val pos = order.indexOf(index)
        if (pos >= 0 && pos + 1 < order.size) return order[pos + 1]
        return if (repeat == Player.REPEAT_MODE_ALL) order.firstOrNull() ?: C.INDEX_UNSET else C.INDEX_UNSET
    }

    fun goNext() {
        val n = nextIndexOrUnset()
        if (n == C.INDEX_UNSET) { setPlay(false); stateCode = Player.STATE_ENDED; invalidateState() } else openIndex(n, true)
    }

    fun goPrevious() {
        val pos = order.indexOf(index)
        if (positionMs() > 3000 || pos < 0) { mp.time = 0; return }
        if (pos > 0) openIndex(order[pos - 1], true)
        else if (repeat == Player.REPEAT_MODE_ALL && order.isNotEmpty()) openIndex(order.last(), true)
        else mp.time = 0
    }

    private fun onEnded() {
        if (released) return
        if (repeat == Player.REPEAT_MODE_ONE) { openIndex(index, true); return }
        goNext()
    }

    private fun mediaFor(uriText: String): Media {
        val u = Uri.parse(uriText)
        val m: Media = when (u.scheme) {
            "content" -> {
                val fd = context.contentResolver.openAssetFileDescriptor(u, "r")
                currentFd = fd
                Media(libVlc, fd)
            }
            null, "" -> Media(libVlc, Uri.fromFile(File(uriText)))
            else -> Media(libVlc, u)
        }
        m.setHWDecoderEnabled(true, false)
        return m
    }

    private fun openIndex(i: Int, play: Boolean, startMs: Long = 0) {
        if (i !in items.indices) return
        index = i
        errorText = ""
        lengthMs = 0
        stateCode = Player.STATE_READY
        try {
            val old = current
            val oldFd = currentFd
            currentFd = null
            val m = mediaFor(items[i].localConfiguration?.uri?.toString() ?: "")
            current = m
            mp.media = m
            mp.rate = speed
            mp.volume = (vol * 100).toInt()
            if (startMs > 0) m.addOption(":start-time=" + (startMs / 1000.0))
            old?.release()
            try { oldFd?.close() } catch (_: Exception) {}
            playWhenReady = play
            if (play) startPlaying()
        } catch (e: Throwable) {
            errorText = "Can't play this file"
        }
        invalidateState()
    }

    private fun startPlaying() {
        val r = audioManager.requestAudioFocus(focus, AudioManager.STREAM_MUSIC, AudioManager.AUDIOFOCUS_GAIN)
        if (r != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) { playWhenReady = false; return }
        mp.play()
        if (!wake.isHeld) wake.acquire(6 * 60 * 60 * 1000L)
    }

    private fun setPlay(play: Boolean) {
        if (items.isEmpty()) return
        if (play) {
            if (stateCode == Player.STATE_ENDED) { openIndex(order.firstOrNull() ?: 0, true); return }
            playWhenReady = true
            startPlaying()
        } else {
            playWhenReady = false
            if (mp.isPlaying) mp.pause()
            if (wake.isHeld) wake.release()
        }
        invalidateState()
    }

    private fun halt() {
        try { mp.stop() } catch (_: Throwable) {}
        if (wake.isHeld) wake.release()
        lengthMs = 0
    }

    private fun shutdown() {
        if (released) return
        released = true
        try { context.unregisterReceiver(noisy) } catch (_: Exception) {}
        try { audioManager.abandonAudioFocus(focus) } catch (_: Exception) {}
        halt()
        try { mp.detachViews() } catch (_: Throwable) {}
        try { mp.release() } catch (_: Throwable) {}
        try { current?.release() } catch (_: Throwable) {}
        try { currentFd?.close() } catch (_: Exception) {}
        try { libVlc.release() } catch (_: Throwable) {}
    }

    // ---- video, subtitles, tracks -------------------------------------------------------------------
    /**
     * (Re)attach VLC's output to [v]. Called every time the layout is added to a window (screen rotation, full screen,
     * going back to the normal player, a new video): the old Surface is gone by then, so VLC is pointed at the new one and
     * the video track is toggled once to make the decoder pick it up. Without this the picture stays black while audio plays.
     */
    fun attachVideo(v: VLCVideoLayout) {
        try { mp.detachViews() } catch (_: Throwable) {}
        layout = v
        mp.attachViews(v, null, true, false)
        mp.videoScale = MediaPlayer.ScaleType.SURFACE_BEST_FIT
        // wait for the surface to exist and be measured, then nudge the video output
        v.postDelayed({
            if (layout === v && !released) {
                try {
                    val t = mp.videoTrack
                    if (t >= 0 && mp.videoTracksCount > 0) { mp.videoTrack = -1; mp.videoTrack = t }
                    mp.videoScale = MediaPlayer.ScaleType.SURFACE_BEST_FIT
                } catch (_: Throwable) {}
            }
        }, 250)
    }

    fun detachVideo(v: VLCVideoLayout) {
        if (layout === v) { try { mp.detachViews() } catch (_: Throwable) {}; layout = null }
    }

    fun addSubtitle(path: String): Boolean = try { mp.addSlave(IMedia.Slave.Type.Subtitle, Uri.fromFile(File(path)), true) } catch (_: Throwable) { false }

    class Track(val id: Int, val name: String)
    fun audioTracks(): List<Track> = try { mp.audioTracks?.map { Track(it.id, it.name ?: "Track ${it.id}") } ?: emptyList() } catch (_: Throwable) { emptyList() }
    fun subtitleTracks(): List<Track> = try { mp.spuTracks?.map { Track(it.id, it.name ?: "Track ${it.id}") } ?: emptyList() } catch (_: Throwable) { emptyList() }
    val audioTrack: Int get() = try { mp.audioTrack } catch (_: Throwable) { -1 }
    val subtitleTrack: Int get() = try { mp.spuTrack } catch (_: Throwable) { -1 }
    fun selectAudioTrack(id: Int) { try { mp.audioTrack = id } catch (_: Throwable) {}; invalidateState() }
    fun selectSubtitleTrack(id: Int) { try { mp.spuTrack = id } catch (_: Throwable) {}; invalidateState() }
}
