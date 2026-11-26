using System;
using System.Diagnostics;
using System.IO;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;

namespace TavernAdvisor.Overlay
{
    /// <summary>A see-through window over Hearthstone's game area that never takes the mouse or the focus
    /// (WS_EX_TRANSPARENT, WS_EX_NOACTIVATE), shown only while Hearthstone is the window in front, as HDT's overlay was.
    /// Every PollMs it follows Hearthstone's window, keeps the advisor running and redraws the advice when its file
    /// changes. It shows advice.json while a Battlegrounds game is on (game.json, written by advisor.live from the log;
    /// HDT's IsBattlegroundsMatch for the plugin), the advice is fresh and the combat phase isn't on.</summary>
    class OverlayWindow : Window
    {
        const int PollMs = 250;
        const int HotkeyId = 0x5441;   // Ctrl+Shift+B: "this advice is wrong" (Ctrl+Shift+F is the constructed advisor's)

        Settings _settings;
        DateTime _settingsWritten;
        readonly AdviceView _view;
        readonly Canvas _canvas = new Canvas();
        readonly Advisor _advisor;
        readonly DispatcherTimer _timer;
        IntPtr _hwnd, _hearthstone;
        DateTime _lastLookup = DateTime.MinValue;
        DateTime _shownWritten = DateTime.MinValue;
        bool _shownFlagged, _combat;
        (int, int, int, int) _placed;

        public OverlayWindow(Settings settings)
        {
            _settings = settings;
            _settingsWritten = Settings.Written();
            _view = new AdviceView(settings);
            _advisor = new Advisor(() => _settings, Log);
            Title = "Tavern Advisor";
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            Topmost = true;
            ShowInTaskbar = false;
            ShowActivated = false;
            ResizeMode = ResizeMode.NoResize;
            Left = Top = 0;
            Width = Height = 1;
            _canvas.Children.Add(_view.Box);
            Content = _canvas;
            SourceInitialized += (_, _) => Prepare();
            Closed += (_, _) => Cleanup();
            _timer = new DispatcherTimer(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(PollMs) };
            _timer.Tick += (_, _) => Poll();
        }

        void Prepare()
        {
            _hwnd = new WindowInteropHelper(this).Handle;
            int ex = Native.GetWindowLong(_hwnd, Native.GWL_EXSTYLE);
            Native.SetWindowLong(_hwnd, Native.GWL_EXSTYLE,
                ex | Native.WS_EX_TRANSPARENT | Native.WS_EX_LAYERED | Native.WS_EX_TOOLWINDOW | Native.WS_EX_NOACTIVATE);
            HwndSource.FromHwnd(_hwnd)?.AddHook(Hook);
            if (!Native.RegisterHotKey(_hwnd, HotkeyId, Native.MOD_CONTROL | Native.MOD_SHIFT | Native.MOD_NOREPEAT, 0x42))
                Log("Ctrl+Shift+B is taken (HDT's plugin?): no flagging from the overlay");
            Log($"overlay started (settings: {_settings.Source}; advice: {_settings.AdviceFile}; "
                + (_settings.AdvisorOn ? $"on until {_settings.AdvisorUntil?.ToString("s") ?? "-"}" : "switched off") + ")");
            _timer.Start();
        }

        void Cleanup()
        {
            _timer.Stop();
            if (_hwnd != IntPtr.Zero)
                Native.UnregisterHotKey(_hwnd, HotkeyId);
            _advisor.Stop();
        }

        IntPtr Hook(IntPtr hwnd, int msg, IntPtr wParam, IntPtr lParam, ref bool handled)
        {
            if (msg == Native.WM_HOTKEY && wParam.ToInt32() == HotkeyId)
            {
                FlagAdvice();
                handled = true;
            }
            return IntPtr.Zero;
        }

        /// <summary>The advice on screen, appended to flagged.jsonl as you saw it.</summary>
        void FlagAdvice()
        {
            try
            {
                if (!File.Exists(_settings.AdviceFile))
                    return;
                var line = new JsonObject
                {
                    ["flagged_at"] = DateTime.Now.ToString("s"),
                    ["advice"] = JsonNode.Parse(File.ReadAllText(_settings.AdviceFile)),
                };
                File.AppendAllText(_settings.FlagFile, line.ToJsonString() + Environment.NewLine);
                _shownWritten = DateTime.MinValue;   // redraw, with the note
            }
            catch (Exception)
            {
                // being written as we read: press again
            }
        }

        void Poll()
        {
            try
            {
                ReloadSettingsIfChanged();
                FindHearthstone();
                _advisor.Tick(_hearthstone != IntPtr.Zero);
                if (!InFront() || !Native.ClientRect(_hearthstone, out int x, out int y, out int w, out int h))
                {
                    Hide2();
                    return;
                }
                if (_placed != (x, y, w, h))
                {
                    _placed = (x, y, w, h);
                    Native.SetWindowPos(_hwnd, Native.HWND_TOPMOST, x, y, w, h, Native.SWP_NOACTIVATE | Native.SWP_NOOWNERZORDER);
                }
                string path = _settings.AdviceFile;
                if (!_settings.AdvisorOn || !InBattlegrounds() || !File.Exists(path)
                    || (DateTime.Now - File.GetLastWriteTime(path)).TotalSeconds > _settings.StaleSeconds)
                {
                    _view.Box.Visibility = Visibility.Collapsed;
                    return;
                }
                DateTime written = File.GetLastWriteTime(path);
                bool flagged = Flagged(written);
                if (written != _shownWritten || flagged != _shownFlagged)
                {
                    if (!Draw(path, flagged))
                        return;   // being written: the next poll
                    (_shownWritten, _shownFlagged) = (written, flagged);
                }
                if (_combat)
                {
                    _view.Box.Visibility = Visibility.Collapsed;
                    return;
                }
                Canvas.SetLeft(_view.Box, _canvas.ActualWidth * _settings.OverlayLeft);
                Canvas.SetTop(_view.Box, _canvas.ActualHeight * _settings.OverlayTop);
                _view.Box.Visibility = Visibility.Visible;
                if (Visibility != Visibility.Visible)
                    Show();
            }
            catch (Exception e)
            {
                Log($"poll failed: {e.GetType().Name}: {e.Message}");
            }
        }

        /// <summary>overlay.json edited while it runs: position, scale and the rest follow (the advisor's own options
        /// apply at its next start).</summary>
        void ReloadSettingsIfChanged()
        {
            DateTime written = Settings.Written();
            if (written == _settingsWritten)
                return;
            _settingsWritten = written;
            _settings = Settings.Load();
            _view.Apply(_settings);
            _shownWritten = DateTime.MinValue;   // redraw with the new settings
            Log($"settings reloaded ({_settings.Source}; the advice {(_settings.AdvisorOn ? "on" : "switched off")})");
        }

        void Hide2()
        {
            if (Visibility == Visibility.Visible)
                Hide();
        }

        /// <summary>Hearthstone's main window, looked up every 2 seconds (kept while it's still a window).</summary>
        void FindHearthstone()
        {
            if (_hearthstone != IntPtr.Zero && Native.IsWindow(_hearthstone) && (DateTime.Now - _lastLookup).TotalSeconds < 2)
                return;
            _lastLookup = DateTime.Now;
            IntPtr found = IntPtr.Zero;
            foreach (Process p in Process.GetProcessesByName("Hearthstone"))
            {
                using (p)
                {
                    if (found == IntPtr.Zero && p.MainWindowHandle != IntPtr.Zero)
                        found = p.MainWindowHandle;
                }
            }
            _hearthstone = found;
        }

        /// <summary>Hearthstone is the window in front, not minimized (the overlay itself never takes the focus).</summary>
        bool InFront() => _hearthstone != IntPtr.Zero && !Native.IsIconic(_hearthstone)
                          && Native.GetForegroundWindow() == _hearthstone;

        /// <summary>game.json's battlegrounds (a Battlegrounds game is on, from the log); without the file (an advisor
        /// older than it), always: the advice's freshness alone then decides.</summary>
        bool InBattlegrounds()
        {
            try
            {
                if (!File.Exists(_settings.GameFile))
                    return true;
                return JsonNode.Parse(File.ReadAllText(_settings.GameFile))?["battlegrounds"]?.GetValue<bool>() ?? true;
            }
            catch (Exception)
            {
                return _view.Box.Visibility == Visibility.Visible;   // being written: as before
            }
        }

        /// <summary>Marked as wrong in the last 30 seconds, this advice or an older one.</summary>
        bool Flagged(DateTime adviceWritten)
        {
            if (!File.Exists(_settings.FlagFile))
                return false;
            DateTime flagged = File.GetLastWriteTime(_settings.FlagFile);
            return (DateTime.Now - flagged).TotalSeconds < 30 && adviceWritten < flagged;
        }

        bool Draw(string path, bool flagged)
        {
            JsonObject advice;
            try
            {
                advice = JsonNode.Parse(File.ReadAllText(path)) as JsonObject;
            }
            catch (IOException)
            {
                return false;
            }
            catch (Exception e)
            {
                _view.ShowError("Tavern Advisor: unreadable advice (" + e.Message + ")");
                _combat = false;
                return true;
            }
            if (advice == null)
                return false;
            _combat = !_view.Show(advice, flagged);
            return true;
        }

        void Log(string message)
        {
            try
            {
                Directory.CreateDirectory(Settings.LiveDir);
                File.AppendAllText(Path.Combine(Settings.LiveDir, "overlay.log"),
                    $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} {message}{Environment.NewLine}");
            }
            catch (Exception)
            {
                // no log
            }
        }
    }
}
