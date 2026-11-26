using System;
using System.Threading;
using System.Windows;
using System.Windows.Interop;

namespace TavernAdvisor.Overlay
{
    /// <summary>
    /// The Battlegrounds advice overlay as its own program (HDT ends plugins on Nov 30, 2026), started at logon (scripts/install_overlay.ps1's scheduled task "TavernAdvisor Overlay"); it idles
    /// until Hearthstone runs. One instance per user. "TavernAdvisor.Overlay.exe --exit" asks the running one to close (the
    /// installer, before it replaces the program).
    /// </summary>
    static class Program
    {
        const string MutexName = @"Local\TavernAdvisor.Overlay";
        const string ExitEventName = @"Local\TavernAdvisor.Overlay.Exit";

        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length > 0 && args[0] == "--exit")
            {
                if (EventWaitHandle.TryOpenExisting(ExitEventName, out EventWaitHandle running))
                    running.Set();
                return 0;
            }
            if (args.Length >= 3 && args[0] == "--render")
                return Render(args[1], args[2]);
            using var mutex = new Mutex(true, MutexName, out bool first);
            if (!first)
                return 0;   // already running
            using var exit = new EventWaitHandle(false, EventResetMode.AutoReset, ExitEventName);

            var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            var window = new OverlayWindow(Settings.Load());
            new WindowInteropHelper(window).EnsureHandle();
            // The exit request, from another thread
            ThreadPool.RegisterWaitForSingleObject(exit, (_, _) => app.Dispatcher.BeginInvoke(new Action(() =>
            {
                window.Close();
                app.Shutdown();
            })), null, Timeout.Infinite, true);
            return app.Run();
        }

        /// <summary>"--render advice.json out.png": the advice box drawn to a picture (a check of the drawing without
        /// Hearthstone), after 4 seconds for the card tiles to arrive.</summary>
        static int Render(string advicePath, string outPath)
        {
            var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            var view = new AdviceView(Settings.Load());
            var advice = System.Text.Json.Nodes.JsonNode.Parse(System.IO.File.ReadAllText(advicePath)) as System.Text.Json.Nodes.JsonObject;
            view.Show(advice, false);
            view.Box.Visibility = Visibility.Visible;
            var holder = new Window
            {
                WindowStyle = WindowStyle.None, ShowInTaskbar = false, ShowActivated = false, Left = -20000, Top = -20000,
                SizeToContent = SizeToContent.WidthAndHeight, Content = view.Box,
                Background = new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(60, 90, 120)),
            };
            holder.Show();
            var timer = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromSeconds(4) };
            timer.Tick += (_, _) =>
            {
                timer.Stop();
                var box = view.Box;
                var bitmap = new System.Windows.Media.Imaging.RenderTargetBitmap(
                    (int)Math.Ceiling(box.ActualWidth), (int)Math.Ceiling(box.ActualHeight), 96, 96, System.Windows.Media.PixelFormats.Pbgra32);
                bitmap.Render(box);
                var png = new System.Windows.Media.Imaging.PngBitmapEncoder();
                png.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bitmap));
                using (var f = System.IO.File.Create(outPath))
                    png.Save(f);
                holder.Close();
                app.Shutdown();
            };
            timer.Start();
            return app.Run();
        }
    }
}
