using System;
using System.Diagnostics;
using System.IO;

namespace TavernAdvisor.Overlay
{
    /// <summary>The Battlegrounds live advisor (python -m advisor.live; the HDT plugin used to start it): running while
    /// Hearthstone is, stopped AwayS after Hearthstone closes, restarted at most once a minute if it exits.</summary>
    class Advisor
    {
        const double AwayS = 120;
        readonly Func<Settings> _settings;
        readonly Action<string> _log;
        Process _process;
        DateTime _lastStart = DateTime.MinValue;
        DateTime _hearthstoneSeen = DateTime.MinValue;

        public Advisor(Func<Settings> settings, Action<string> log)
        {
            _settings = settings;
            _log = log;
        }

        bool Running
        {
            get
            {
                try
                {
                    return _process != null && !_process.HasExited;
                }
                catch (InvalidOperationException)
                {
                    return false;
                }
            }
        }

        /// <summary>Every poll: whether Hearthstone runs now.</summary>
        public void Tick(bool hearthstoneRunning)
        {
            if (!_settings().AdvisorOn)
            {
                if (Running)
                {
                    _log("the advice is switched off (start_advisor / advisor_until): stopping the advisor");
                    Stop();
                }
                return;
            }
            if (hearthstoneRunning)
                _hearthstoneSeen = DateTime.Now;
            if ((DateTime.Now - _hearthstoneSeen).TotalSeconds > AwayS)
            {
                if (Running)
                {
                    _log("Hearthstone closed: stopping the advisor");
                    Stop();
                }
                return;
            }
            if (!Running && (DateTime.Now - _lastStart).TotalSeconds >= 60)
                Start();
        }

        void Start()
        {
            _lastStart = DateTime.Now;
            Settings s = _settings();
            if (!File.Exists(s.Python) || !Directory.Exists(s.Repo))
            {
                _log($"advisor not started: {s.Python} or {s.Repo} missing");
                return;
            }
            try
            {
                Directory.CreateDirectory(Settings.LiveDir);
                string logFile = Path.Combine(Settings.LiveDir, "live.log");
                _process = Process.Start(new ProcessStartInfo
                {
                    FileName = s.Python,
                    Arguments = $"-X utf8 -m advisor.live --locale {s.Locale} --live-dir \"{Settings.LiveDir}\" --log-file \"{logFile}\"",
                    WorkingDirectory = s.Repo,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                });
                _log($"advisor started (pid {_process?.Id})");
            }
            catch (Exception e)
            {
                _process = null;
                _log($"advisor failed to start: {e.Message}");
            }
        }

        public void Stop()
        {
            try
            {
                if (Running)
                    _process.Kill(entireProcessTree: true);
            }
            catch (Exception)
            {
                // already exited
            }
            _process = null;
        }
    }
}
