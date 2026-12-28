using System;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using LibVLCSharp.Shared;
using VlcPlayer = LibVLCSharp.Shared.MediaPlayer;

namespace DragonRuntime
{
    public sealed class DragonAudioPlugin : DragonPluginBase
    {
        public override string Namespace => "audio";

        readonly PluginContext ctx;
        // Playback is LibVLC (the same engine as VLC), so MKV/AVI/FLAC/Opus/HEVC/AC3 and friends play.
        LibVLC vlc;
        VlcPlayer player;
        Media current;
        bool buffering;
        readonly List<Dictionary<string, object>> items = new List<Dictionary<string, object>>();
        readonly Dictionary<string, string> albumTrack = new Dictionary<string, string>();
        readonly DispatcherTimer sleepTimer;
        readonly Random rng = new Random();
        int index = -1;
        bool playing;
        bool ended;
        bool shuffle;
        string repeat = "off";
        double speed = 1.0;
        long sleepEnd;
        long durationMs;
        double volume = 1.0;
        bool muted;
        string error = "";
        string subtitleLabel = "";
        // Video is drawn by LibVLC into memory (no window of its own) and shown in a WPF Image, so it can never pop out
        // into a separate window and normal WPF controls can sit on top of it.
        Border videoView;
        System.Windows.Controls.Image videoImage;
        WriteableBitmap frameBitmap;
        IntPtr frameBuf = IntPtr.Zero;
        int frameW, frameH, framePitch;
        readonly object frameLock = new object();
        bool framePending;
        LibVLCSharp.Shared.MediaPlayer.LibVLCVideoFormatCb fmtCb;
        LibVLCSharp.Shared.MediaPlayer.LibVLCVideoCleanupCb cleanCb;
        LibVLCSharp.Shared.MediaPlayer.LibVLCVideoLockCb lockCb;
        LibVLCSharp.Shared.MediaPlayer.LibVLCVideoUnlockCb unlockCb;
        LibVLCSharp.Shared.MediaPlayer.LibVLCVideoDisplayCb displayCb;

        static readonly string[] AudioExts = { ".mp3", ".m4a", ".aac", ".wav", ".wma", ".flac", ".ogg", ".opus", ".aiff", ".ape", ".wv", ".mka", ".dsf", ".mpc", ".ac3", ".dts" };
        static readonly string[] VideoExts = { ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".wmv", ".mpg", ".mpeg", ".ts", ".3gp", ".flv", ".ogv", ".rmvb", ".vob", ".m2ts", ".mts", ".divx", ".asf" };
        static readonly string[] Exts = AudioExts.Concat(VideoExts).ToArray();
        static bool IsVideo(string path) => VideoExts.Contains(Path.GetExtension(path).ToLowerInvariant());

        public DragonAudioPlugin(PluginContext context)
        {
            ctx = context;
            try
            {
                Core.Initialize();
                vlc = new LibVLC("--no-video-title-show", "--avcodec-hw=any", "--file-caching=300", "--network-caching=850");
                player = new VlcPlayer(vlc) { Volume = 100 };
                // LibVLC raises these on its own thread, so hop to the UI thread before touching the player.
                player.EndReached += (s, e) => ctx.Dispatcher.BeginInvoke(new Action(OnEnded));
                player.EncounteredError += (s, e) => ctx.Dispatcher.BeginInvoke(new Action(() => { error = "Can't play this file"; OnEnded(); }));
                player.Buffering += (s, e) => buffering = e.Cache < 100f;
                player.LengthChanged += (s, e) => { if (e.Length > 0) durationMs = e.Length; };
                SetupFrames();
            }
            catch (Exception ex)
            {
                error = "LibVLC could not start: " + ex.Message;
            }
            sleepTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
            sleepTimer.Tick += (s, e) =>
            {
                if (sleepEnd > 0 && Now() >= sleepEnd)
                {
                    sleepEnd = 0;
                    sleepTimer.Stop();
                    Pause();
                }
            };
        }

        static long Now() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();

        public override bool Handles(string method) =>
            method.StartsWith("audio.", StringComparison.Ordinal) || method.StartsWith("subtitle.", StringComparison.Ordinal) ||
            method == "media.query" || method == "media.art" || method == "media.pick" || method == "media.scan" ||
            method == "media.enrich" || method == "media.fullscreen" || method == "media.screenshot";

        // The picture of a video. LibVLC draws into its own child window, so subtitles are rendered by LibVLC too.
        public override UIElement CreateView(string kind, string id, JsonElement parameters)
        {
            if (kind != "video" || player == null) return null;
            if (videoView == null)
            {
                videoImage = new System.Windows.Controls.Image { Stretch = Stretch.Uniform, SnapsToDevicePixels = true };
                RenderOptions.SetBitmapScalingMode(videoImage, BitmapScalingMode.HighQuality);
                videoView = new Border { Child = videoImage, Background = Brushes.Black };
                if (frameBitmap != null) videoImage.Source = frameBitmap;
            }
            else if (videoView.Parent is Decorator d) d.Child = null;
            else if (videoView.Parent is Panel pnl) pnl.Children.Remove(videoView);
            return videoView;
        }

        // ---- software video output -------------------------------------------------------------------
        void SetupFrames()
        {
            fmtCb = (ref IntPtr opaque, IntPtr chroma, ref uint width, ref uint height, ref uint pitches, ref uint lines) =>
            {
                // ask VLC for 32-bit BGRA and never more than 1080p wide (a 4K frame copied 30 times a second is too much)
                Marshal.Copy(Encoding.ASCII.GetBytes("RV32"), 0, chroma, 4);
                if (width > 1920) { height = (uint)((ulong)height * 1920 / width); width = 1920; }
                if (height > 1088) { width = (uint)((ulong)width * 1088 / height); height = 1088; }
                width &= ~1u; height &= ~1u;
                int w = (int)width, h = (int)height;
                lock (frameLock)
                {
                    if (frameBuf != IntPtr.Zero) Marshal.FreeHGlobal(frameBuf);
                    frameW = w; frameH = h; framePitch = w * 4;
                    frameBuf = Marshal.AllocHGlobal(framePitch * h);
                }
                pitches = (uint)framePitch;
                lines = (uint)h;
                return 1;
            };
            cleanCb = (ref IntPtr opaque) => { };
            lockCb = (opaque, planes) =>
            {
                System.Threading.Monitor.Enter(frameLock);
                Marshal.WriteIntPtr(planes, frameBuf);
                return IntPtr.Zero;
            };
            unlockCb = (opaque, picture, planes) => { System.Threading.Monitor.Exit(frameLock); };
            displayCb = (opaque, picture) =>
            {
                if (framePending) return;
                framePending = true;
                ctx.Dispatcher.BeginInvoke(new Action(ShowFrame), DispatcherPriority.Render);
            };
            player.SetVideoFormatCallbacks(fmtCb, cleanCb);
            player.SetVideoCallbacks(lockCb, unlockCb, displayCb);
        }

        void ShowFrame()
        {
            framePending = false;
            lock (frameLock)
            {
                if (frameBuf == IntPtr.Zero || frameW <= 0 || frameH <= 0) return;
                if (frameBitmap == null || frameBitmap.PixelWidth != frameW || frameBitmap.PixelHeight != frameH)
                {
                    frameBitmap = new WriteableBitmap(frameW, frameH, 96, 96, PixelFormats.Bgra32, null);
                    if (videoImage != null) videoImage.Source = frameBitmap;
                }
                frameBitmap.WritePixels(new Int32Rect(0, 0, frameW, frameH), frameBuf, framePitch * frameH, framePitch);
            }
        }

        public override bool Handle(string method, JsonElement a, Action<object> reply)
        {
            switch (method)
            {
                case "media.query": Query(a.Int("minDurationMs") ?? 30000, reply); return true;
                case "media.pick": Pick(a.Bool("folder") ?? false, reply); return true;
                case "media.scan": ScanFolder(a.Str("dir") ?? "", reply); return true;
                case "media.enrich": reply(null); return true;
                case "media.fullscreen": ToggleFullscreen(); reply(true); return true;
                case "media.screenshot": Screenshot(a.Str("title") ?? "Snapshot", reply); return true;
                case "subtitle.pick": PickSubtitle(reply); return true;
                case "subtitle.load":
                    {
                        string txt = a.Str("text");
                        string path = a.Str("path");
                        try
                        {
                            if (txt != null)
                            {
                                path = Path.Combine(Path.GetTempPath(), "aster-sub-" + Guid.NewGuid().ToString("N") + ".srt");
                                File.WriteAllText(path, txt, new UTF8Encoding(false));
                                subtitleLabel = a.Str("label") ?? "Subtitles";
                            }
                            else subtitleLabel = Path.GetFileName(path ?? "");
                            reply(LoadSubtitleFile(path));
                        }
                        catch (Exception) { reply(false); }
                        return true;
                    }
                case "subtitle.off": subtitleLabel = ""; if (player != null) player.SetSpu(-1); reply(true); return true;
                case "subtitle.track": if (player != null) { player.SetSpu(a.Int("id") ?? -1); subtitleLabel = a.Str("name") ?? ""; } reply(true); return true;
                case "audio.track": if (player != null) player.SetAudioTrack(a.Int("id") ?? -1); reply(true); return true;
                case "audio.volume": volume = Math.Max(0, Math.Min(1, a.Num("value") ?? 1.0)); ApplyVolume(); reply(true); return true;
                case "audio.mute": muted = a.Bool("on") ?? false; ApplyVolume(); reply(true); return true;
                case "media.art": Art(a.Str("albumId") ?? "", reply); return true;
                case "audio.setQueue":
                    items.Clear();
                    foreach (var it in a.Arr("items")) items.Add(ToItem(it));
                    Load(a.Int("index") ?? 0, a.Bool("play") ?? true);
                    reply(true);
                    break;
                case "audio.play": Resume(); reply(true); break;
                case "audio.pause": Pause(); reply(true); break;
                case "audio.toggle": if (playing) Pause(); else Resume(); reply(true); break;
                case "audio.next": Advance(); reply(true); break;
                case "audio.previous":
                    if (player != null && player.Time > 3000) player.Time = 0;
                    else Load(Math.Max(0, index - 1), true);
                    reply(true);
                    break;
                case "audio.seek": if (player != null) player.Time = Math.Max(0, a.Int("ms") ?? 0); reply(true); break;
                case "audio.skipTo": Load(a.Int("index") ?? 0, true); reply(true); break;
                case "audio.shuffle": shuffle = a.Bool("on") ?? false; reply(true); break;
                case "audio.repeat": repeat = a.Str("mode") ?? "off"; reply(true); break;
                case "audio.speed":
                    speed = a.Num("value") ?? 1.0;
                    if (player != null) player.SetRate((float)speed);
                    reply(true);
                    break;
                case "audio.stop":
                    if (player != null) player.Stop();
                    items.Clear();
                    index = -1;
                    playing = false;
                    ended = false;
                    durationMs = 0;
                    reply(true);
                    break;
                case "audio.sleep":
                    {
                        double minutes = a.Num("minutes") ?? 0;
                        if (minutes <= 0) { sleepEnd = 0; sleepTimer.Stop(); }
                        else { sleepEnd = Now() + (long)(minutes * 60000); sleepTimer.Start(); }
                        reply(true);
                        break;
                    }
                case "audio.queue.add":
                    {
                        var it = a.Obj("item");
                        if (it.HasValue)
                        {
                            var item = ToItem(it.Value);
                            if ((a.Bool("next") ?? false) && index >= 0 && index < items.Count) items.Insert(index + 1, item);
                            else items.Add(item);
                        }
                        reply(true);
                        break;
                    }
                case "audio.queue.remove":
                    {
                        int i = a.Int("index") ?? -1;
                        if (i >= 0 && i < items.Count && i != index)
                        {
                            items.RemoveAt(i);
                            if (i < index) index--;
                        }
                        reply(true);
                        break;
                    }
                case "audio.queue.move":
                    {
                        int from = a.Int("from") ?? -1, to = a.Int("to") ?? -1;
                        if (from >= 0 && from < items.Count && to >= 0 && to < items.Count && from != to)
                        {
                            var it = items[from];
                            items.RemoveAt(from);
                            items.Insert(to, it);
                            if (index == from) index = to;
                            else if (from < index && to >= index) index--;
                            else if (from > index && to <= index) index++;
                        }
                        reply(true);
                        break;
                    }
                case "audio.eq.get": reply(null); break;
                case "audio.eq.set": reply(null); break;
                case "audio.state": reply(State()); break;
                default: reply(null); break;
            }
            return true;
        }

        static Dictionary<string, object> ToItem(JsonElement it)
        {
            return new Dictionary<string, object>
            {
                ["id"] = it.Str("id") ?? "",
                ["uri"] = it.Str("uri") ?? "",
                ["title"] = it.Str("title") ?? "",
                ["artist"] = it.Str("artist") ?? "",
                ["album"] = it.Str("album") ?? "",
                ["albumId"] = it.Str("albumId") ?? "",
                ["durationMs"] = (long)(it.Num("durationMs") ?? 0),
                ["kind"] = it.Str("kind") ?? "audio",
            };
        }

        void Load(int i, bool play)
        {
            if (items.Count == 0) return;
            if (i >= items.Count)
            {
                if (repeat == "all") i = 0;
                else { if (player != null) player.SetPause(true); playing = false; ended = true; return; }
            }
            i = Math.Max(0, i);
            index = i;
            ended = false;
            if (player == null) { playing = false; return; }
            string uri = (string)items[i]["uri"];
            durationMs = (long)items[i]["durationMs"];
            subtitleLabel = "";
            error = "";
            var old = current;
            Media m;
            Uri u;
            if (Uri.TryCreate(uri, UriKind.Absolute, out u) && u.Scheme != Uri.UriSchemeFile && u.Scheme.Length > 1) m = new Media(vlc, u);
            else m = new Media(vlc, Path.GetFullPath(uri), FromType.FromPath);
            current = m;
            ApplyVolume();
            player.Play(m);
            player.SetRate((float)speed);
            if (!play) player.SetPause(true);
            playing = play;
            if (old != null) old.Dispose();
        }

        bool IsVideoItem() => index >= 0 && index < items.Count && (string)items[index]["kind"] == "video";

        void ApplyVolume() { if (player != null) { player.Mute = muted; player.Volume = (int)Math.Round(volume * 100); } }

        bool LoadSubtitleFile(string path)
        {
            if (player == null || string.IsNullOrEmpty(path) || !File.Exists(path)) return false;
            return player.AddSlave(MediaSlaveType.Subtitle, new Uri(Path.GetFullPath(path)).AbsoluteUri, true);
        }

        void Resume()
        {
            if (items.Count == 0 || player == null) return;
            if (ended) { Load(0, true); return; }
            player.SetPause(false);
            if (!player.IsPlaying) player.Play();
            player.SetRate((float)speed);
            playing = true;
        }

        void Pause()
        {
            if (player != null) player.SetPause(true);
            playing = false;
        }

        void Advance()
        {
            if (items.Count == 0) return;
            if (shuffle && items.Count > 1)
            {
                int n;
                do { n = rng.Next(items.Count); } while (n == index);
                Load(n, true);
            }
            else Load(index + 1, true);
        }

        void OnEnded()
        {
            if (repeat == "one") { Load(index, true); return; }
            Advance();
        }

        Dictionary<string, object> State()
        {
            double pos = 0;
            try { if (player != null) pos = Math.Max(0, player.Time); } catch (Exception) { }
            var audioTracks = new List<object>(); var subTracks = new List<object>();
            int audioCur = -1, subCur = -1;
            try
            {
                if (player != null)
                {
                    if (player.AudioTrackDescription != null) foreach (var t in player.AudioTrackDescription) audioTracks.Add(new Dictionary<string, object> { ["id"] = t.Id, ["name"] = t.Name });
                    if (player.SpuDescription != null) foreach (var t in player.SpuDescription) subTracks.Add(new Dictionary<string, object> { ["id"] = t.Id, ["name"] = t.Name });
                    audioCur = player.AudioTrack; subCur = player.Spu;
                }
            }
            catch (Exception) { }
            long left = sleepEnd > 0 ? Math.Max(0, sleepEnd - Now()) : 0;
            string mediaId = index >= 0 && index < items.Count ? (string)items[index]["id"] : "";
            return new Dictionary<string, object>
            {
                ["active"] = items.Count > 0,
                ["playing"] = playing,
                ["buffering"] = buffering,
                ["ended"] = ended,
                ["positionMs"] = (long)pos,
                ["durationMs"] = durationMs,
                ["index"] = items.Count == 0 ? -1 : index,
                ["count"] = items.Count,
                ["mediaId"] = mediaId,
                ["nextIndex"] = !shuffle && index + 1 < items.Count ? index + 1 : -1,
                ["shuffle"] = shuffle,
                ["repeat"] = repeat,
                ["speed"] = speed,
                ["sleepLeftMs"] = left,
                ["volume"] = volume,
                ["muted"] = muted,
                ["kind"] = index >= 0 && index < items.Count ? (string)items[index]["kind"] : "audio",
                ["hasVideo"] = player != null && (IsVideoItem() || player.VideoTrackCount > 0),
                ["audioTracks"] = audioTracks, ["subtitleTracks"] = subTracks, ["audioTrack"] = audioCur, ["subtitleTrack"] = subCur,
                ["subtitle"] = subCur >= 0 ? (subtitleLabel == "" ? "On" : subtitleLabel) : "",
                ["error"] = error,
            };
        }

        static string StableId(string s)
        {
            unchecked
            {
                ulong h = 1469598103934665603UL;
                foreach (char c in s) { h ^= c; h *= 1099511628211UL; }
                return (h & 0x7FFFFFFFFFFFFFFFUL).ToString();
            }
        }

        void Query(long minMs, Action<object> reply)
        {
            var folders = new List<string> { Environment.GetFolderPath(Environment.SpecialFolder.MyMusic), Environment.GetFolderPath(Environment.SpecialFolder.MyVideos) };
            Task.Run(() =>
            {
                var tracks = new List<object>();
                string error = null;
                try
                {
                    foreach (string folder in folders)
                    {
                        if (string.IsNullOrEmpty(folder) || !Directory.Exists(folder)) continue;
                        foreach (string path in EnumerateAudio(folder))
                        {
                            try { AddTrack(tracks, path, minMs); } catch (Exception) { }
                        }
                    }
                }
                catch (Exception e) { error = e.Message; }
                var res = new Dictionary<string, object> { ["tracks"] = tracks.OrderBy(t => (string)((Dictionary<string, object>)t)["title"], StringComparer.OrdinalIgnoreCase).ToList() };
                if (error != null) res["error"] = error;
                reply(res);
            });
        }

        static IEnumerable<string> EnumerateAudio(string root)
        {
            var stack = new Stack<string>();
            stack.Push(root);
            while (stack.Count > 0)
            {
                string dir = stack.Pop();
                string[] files = new string[0], subs = new string[0];
                try { files = Directory.GetFiles(dir); subs = Directory.GetDirectories(dir); } catch (Exception) { }
                foreach (string f in files)
                    if (Exts.Contains(Path.GetExtension(f).ToLowerInvariant())) yield return f;
                foreach (string d in subs) stack.Push(d);
            }
        }

        void AddTrack(List<object> tracks, string path, long minMs)
        {
            bool video = IsVideo(path);
            string title = Path.GetFileNameWithoutExtension(path).Replace('_', ' '), artist = video ? "" : "Unknown artist", album = video ? (Path.GetFileName(Path.GetDirectoryName(path)) ?? "Videos") : "Unknown album";
            long dur = 0;
            int trackNo = 0, year = 0;
            try
            {
                using (var f = TagLib.File.Create(path))
                {
                    if (!video && !string.IsNullOrWhiteSpace(f.Tag.Title)) title = f.Tag.Title;
                    string a = f.Tag.FirstAlbumArtist ?? f.Tag.FirstPerformer;
                    if (!string.IsNullOrWhiteSpace(a)) artist = a;
                    if (!string.IsNullOrWhiteSpace(f.Tag.Album)) album = f.Tag.Album;
                    dur = (long)f.Properties.Duration.TotalMilliseconds;
                    trackNo = (int)f.Tag.Track;
                    year = (int)f.Tag.Year;
                }
            }
            catch (Exception) { }
            if (!video && dur < minMs) return;
            string albumId = video ? StableId(path) : StableId(album + "|" + artist);
            lock (albumTrack) { if (!albumTrack.ContainsKey(albumId)) albumTrack[albumId] = path; }
            tracks.Add(new Dictionary<string, object>
            {
                ["id"] = StableId(path),
                ["uri"] = path,
                ["title"] = title,
                ["artist"] = artist,
                ["album"] = album,
                ["albumId"] = albumId,
                ["artistId"] = StableId(artist),
                ["durationMs"] = dur,
                ["track"] = trackNo,
                ["year"] = year,
                ["added"] = new DateTimeOffset(File.GetLastWriteTimeUtc(path)).ToUnixTimeSeconds(),
                ["size"] = new FileInfo(path).Length,
                ["kind"] = IsVideo(path) ? "video" : "audio",
                ["name"] = Path.GetFileName(path),
            });
        }

        // ---- importing -----------------------------------------------------------
        void Pick(bool folder, Action<object> reply)
        {
            ctx.Dispatcher.BeginInvoke(new Action(() =>
            {
                var paths = new List<string>();
                try
                {
                    if (folder)
                    {
                        var dlg = new Microsoft.Win32.OpenFolderDialog { Title = "Add folder" };
                        if (dlg.ShowDialog() == true) paths.Add(dlg.FolderName);
                    }
                    else
                    {
                        var dlg = new Microsoft.Win32.OpenFileDialog
                        {
                            Multiselect = true, Title = "Add media",
                            Filter = "Media files|" + string.Join(";", Exts.Select(x => "*" + x)) + "|All files|*.*"
                        };
                        if (dlg.ShowDialog() == true) paths.AddRange(dlg.FileNames);
                    }
                }
                catch (Exception) { }
                Task.Run(() => reply(new Dictionary<string, object> { ["items"] = BuildItems(paths) }));
            }));
        }

        void ScanFolder(string dir, Action<object> reply)
        {
            if (string.IsNullOrEmpty(dir)) dir = Environment.GetFolderPath(Environment.SpecialFolder.MyMusic);
            Task.Run(() => reply(new Dictionary<string, object> { ["items"] = BuildItems(new List<string> { dir }) }));
        }

        List<object> BuildItems(List<string> paths)
        {
            var list = new List<object>();
            foreach (string p in paths)
            {
                try
                {
                    if (Directory.Exists(p))
                    {
                        foreach (string f in EnumerateAudio(p))
                        {
                            if (list.Count >= 5000) break;
                            try { AddTrack(list, f, 0); } catch (Exception) { }
                        }
                    }
                    else if (File.Exists(p) && Exts.Contains(Path.GetExtension(p).ToLowerInvariant())) AddTrack(list, p, 0);
                }
                catch (Exception) { }
            }
            return list;
        }

        // ---- subtitles ---------------------------------------------------------------
        void PickSubtitle(Action<object> reply)
        {
            ctx.Dispatcher.BeginInvoke(new Action(() =>
            {
                try
                {
                    var dlg = new Microsoft.Win32.OpenFileDialog { Title = "Load subtitles", Filter = "Subtitles|*.srt;*.vtt;*.ass;*.ssa|All files|*.*" };
                    if (dlg.ShowDialog() == true)
                    {
                        subtitleLabel = Path.GetFileName(dlg.FileName);
                        LoadSubtitleFile(dlg.FileName);
                        reply(new Dictionary<string, object> { ["name"] = subtitleLabel });
                        return;
                    }
                }
                catch (Exception) { }
                reply(null);
            }));
        }

        // ---- window ---------------------------------------------------------------------
        WindowStyle savedStyle; WindowState savedState; bool full;
        void ToggleFullscreen()
        {
            ctx.Dispatcher.BeginInvoke(new Action(() =>
            {
                var w = Application.Current != null ? Application.Current.MainWindow : null;
                if (w == null) return;
                if (!full) { savedStyle = w.WindowStyle; savedState = w.WindowState; w.WindowStyle = WindowStyle.None; w.WindowState = WindowState.Maximized; full = true; }
                else { w.WindowStyle = savedStyle; w.WindowState = savedState; full = false; }
            }));
        }

        void Screenshot(string title, Action<object> reply)
        {
            ctx.Dispatcher.BeginInvoke(new Action(() =>
            {
                try
                {
                    if (player == null || player.VideoTrack == -1) { reply(null); return; }
                    string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyPictures), "Aster");
                    Directory.CreateDirectory(dir);
                    string safe = Regex.Replace(title, "[^A-Za-z0-9 _-]", "").Trim();
                    string dest = Path.Combine(dir, (safe.Length == 0 ? "Snapshot" : safe) + "-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + ".png");
                    reply(player.TakeSnapshot(0, dest, 0, 0) ? new Dictionary<string, object> { ["path"] = dest } : null);
                }
                catch (Exception) { reply(null); }
            }));
        }

        void Art(string albumId, Action<object> reply)
        {
            string src;
            lock (albumTrack) { albumTrack.TryGetValue(albumId, out src); }
            if (src == null) { reply(null); return; }
            Task.Run(() =>
            {
                try
                {
                    string dir = Path.Combine(ctx.DocsDir, "art");
                    Directory.CreateDirectory(dir);
                    string dest = Path.Combine(dir, albumId + ".jpg");
                    if (!File.Exists(dest))
                    {
                        using (var f = TagLib.File.Create(src))
                        {
                            if (f.Tag.Pictures.Length == 0) { reply(null); return; }
                            File.WriteAllBytes(dest, f.Tag.Pictures[0].Data.Data);
                        }
                    }
                    reply(new Dictionary<string, object> { ["path"] = dest });
                }
                catch (Exception) { reply(null); }
            });
        }
    }
}
