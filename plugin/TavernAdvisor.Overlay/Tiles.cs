using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Threading.Tasks;
using System.Windows.Controls;
using System.Windows.Media.Imaging;

namespace TavernAdvisor.Overlay
{
    /// <summary>Card tile art (the strip HDT's deck list shows), from HearthstoneJSON's public art server, kept in
    /// %LOCALAPPDATA%\TavernAdvisor\tiles. Only card ids are sent. A tile not cached yet appears when it arrives; one that
    /// fails isn't asked for again this run (the name alone shows).</summary>
    static class Tiles
    {
        static readonly HttpClient Http = new HttpClient { Timeout = TimeSpan.FromSeconds(15) };
        static readonly Dictionary<string, BitmapImage> Loaded = new Dictionary<string, BitmapImage>();
        static readonly Dictionary<string, Task<bool>> Fetching = new Dictionary<string, Task<bool>>();
        static readonly HashSet<string> Failed = new HashSet<string>();

        static string Dir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "TavernAdvisor", "tiles");

        /// <summary>Show the tile in image (now or when downloaded). UI thread only.</summary>
        public static void Load(string cardId, Image image)
        {
            if (string.IsNullOrEmpty(cardId) || Failed.Contains(cardId) || cardId.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
                return;
            if (Loaded.TryGetValue(cardId, out BitmapImage bitmap))
            {
                image.Source = bitmap;
                return;
            }
            string file = Path.Combine(Dir, cardId + ".png");
            if (File.Exists(file) && TryRead(cardId, file) is BitmapImage cached)
            {
                image.Source = cached;
                return;
            }
            if (!Fetching.TryGetValue(cardId, out Task<bool> fetch))
                Fetching[cardId] = fetch = Download(file, cardId);
            var dispatcher = image.Dispatcher;
            fetch.ContinueWith(t => dispatcher.BeginInvoke(new Action(() =>
            {
                Fetching.Remove(cardId);
                if (t.Status == TaskStatus.RanToCompletion && t.Result && TryRead(cardId, file) is BitmapImage got)
                    image.Source = got;
                else
                    Failed.Add(cardId);
            })));
        }

        static BitmapImage TryRead(string cardId, string file)
        {
            try
            {
                var bitmap = new BitmapImage();
                bitmap.BeginInit();
                bitmap.CacheOption = BitmapCacheOption.OnLoad;   // the file isn't kept open
                bitmap.UriSource = new Uri(file);
                bitmap.EndInit();
                bitmap.Freeze();
                Loaded[cardId] = bitmap;
                return bitmap;
            }
            catch (Exception)
            {
                return null;
            }
        }

        static async Task<bool> Download(string file, string cardId)
        {
            try
            {
                byte[] data = await Http.GetByteArrayAsync($"https://art.hearthstonejson.com/v1/tiles/{cardId}.png").ConfigureAwait(false);
                Directory.CreateDirectory(Dir);
                string part = file + ".part";
                await File.WriteAllBytesAsync(part, data).ConfigureAwait(false);
                File.Move(part, file, true);
                return true;
            }
            catch (Exception)
            {
                return false;
            }
        }
    }
}
