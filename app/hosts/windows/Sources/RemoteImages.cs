using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Media.Imaging;

namespace DragonRuntime
{
    // Images fetched with their own User-Agent (map tiles). Kept on disk for 7 days.
    // Everything here runs on the UI thread between awaits, so the tables need no locks.
    internal static class RemoteImages
    {
        static readonly HttpClient Http = new HttpClient();
        static readonly Dictionary<string, BitmapSource> memory = new Dictionary<string, BitmapSource>();
        static readonly Dictionary<string, Task<BitmapSource>> loading = new Dictionary<string, Task<BitmapSource>>();

        public static async void Into(System.Windows.Controls.Image image, Uri uri, string agent)
        {
            string url = uri.AbsoluteUri;
            if (memory.TryGetValue(url, out var known)) { image.Source = known; return; }
            try
            {
                if (!loading.TryGetValue(url, out var task)) loading[url] = task = Load(uri, agent);
                image.Source = await task;
            }
            catch (Exception) { }      // the image stays empty and is tried again on the next frame
            finally { loading.Remove(url); }
        }

        static async Task<BitmapSource> Load(Uri uri, string agent)
        {
            string folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DragonImages");
            string file = Path.Combine(folder, Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(uri.AbsoluteUri))));
            byte[] data;
            if (File.Exists(file) && DateTime.UtcNow - File.GetLastWriteTimeUtc(file) < TimeSpan.FromDays(7))
            {
                data = await File.ReadAllBytesAsync(file);
            }
            else
            {
                using var request = new HttpRequestMessage(HttpMethod.Get, uri);
                request.Headers.TryAddWithoutValidation("User-Agent", agent);
                using var response = await Http.SendAsync(request);
                response.EnsureSuccessStatusCode();
                data = await response.Content.ReadAsByteArrayAsync();
                Directory.CreateDirectory(folder);
                await File.WriteAllBytesAsync(file, data);
            }
            var bitmap = new BitmapImage();
            bitmap.BeginInit();
            bitmap.StreamSource = new MemoryStream(data);
            bitmap.CacheOption = BitmapCacheOption.OnLoad;
            bitmap.EndInit();
            bitmap.Freeze();
            if (memory.Count > 300) memory.Clear();
            memory[uri.AbsoluteUri] = bitmap;
            return bitmap;
        }
    }
}
