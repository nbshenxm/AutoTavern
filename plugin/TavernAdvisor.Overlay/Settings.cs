using System;
using System.IO;
using System.Text.Json.Nodes;

namespace TavernAdvisor.Overlay
{
    /// <summary>%APPDATA%\TavernAdvisor\overlay.json, the same keys as the HDT plugin's taverngym.plugin.json (read when
    /// the overlay's own file isn't there yet, so your settings carry over).</summary>
    class Settings
    {
        public string Repo = @"D:\GitHub\AutoTavern";
        public string Python = @"%USERPROFILE%\anaconda3\envs\taverngym\pythonw.exe";
        public bool StartAdvisor = true;
        public string Locale = "enUS";
        public double OverlayLeft = 0.02;
        public double OverlayTop = 0.42;
        public double StaleSeconds = 90;
        public int MaxSteps = 6;
        public double Scale = 1.0;
        public bool CardArt = true;
        /// <summary>"advisor_until": from this time on the advisor isn't run and nothing is shown (Battlegrounds
        /// Season 15, patch 37.2 on Dec 1, 2026: 162 new cards the simulator and the network don't know; docs/WRAPUP.md).
        /// Remove the key, or set a later time, to bring the advice back.</summary>
        public DateTime? AdvisorUntil;
        /// <summary>The advice is on: start_advisor and before advisor_until.</summary>
        public bool AdvisorOn => StartAdvisor && (AdvisorUntil == null || DateTime.Now < AdvisorUntil);
        /// <summary>The file read (for the log).</summary>
        public string Source = "defaults";

        /// <summary>Where advisor.live writes (its LIVE_DIR): advice.json, game.json, history.jsonl, flagged.jsonl.</summary>
        public static string LiveDir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "TavernAdvisor");
        public string AdviceFile => Path.Combine(LiveDir, "advice.json");
        public string GameFile => Path.Combine(LiveDir, "game.json");
        public string FlagFile => Path.Combine(LiveDir, "flagged.jsonl");

        public static string OwnFile => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "TavernAdvisor", "overlay.json");

        public static string PluginFile => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "HearthstoneDeckTracker", "Plugins", "TavernAdvisor", "taverngym.plugin.json");

        public static Settings Load()
        {
            var s = new Settings();
            foreach (string path in new[] { OwnFile, PluginFile })
            {
                if (!File.Exists(path))
                    continue;
                try
                {
                    if (JsonNode.Parse(File.ReadAllText(path)) is not JsonObject j)
                        continue;
                    s.Repo = Str(j, "repo") ?? s.Repo;
                    s.Python = Str(j, "python") ?? s.Python;
                    s.StartAdvisor = Bool(j, "start_advisor") ?? s.StartAdvisor;
                    s.Locale = Str(j, "locale") ?? s.Locale;
                    s.OverlayLeft = Num(j, "overlay_left") ?? s.OverlayLeft;
                    s.OverlayTop = Num(j, "overlay_top") ?? s.OverlayTop;
                    s.StaleSeconds = Num(j, "stale_seconds") ?? s.StaleSeconds;
                    s.MaxSteps = (int?)Num(j, "max_steps") ?? s.MaxSteps;
                    s.Scale = Num(j, "scale") ?? s.Scale;
                    s.CardArt = Bool(j, "card_art") ?? s.CardArt;
                    if (Str(j, "advisor_until") is string until && DateTime.TryParse(until, out DateTime t))
                        s.AdvisorUntil = t;
                    s.Source = path;
                    break;
                }
                catch (Exception)
                {
                    // unreadable: the next file, else the defaults
                }
            }
            s.Repo = Environment.ExpandEnvironmentVariables(s.Repo);
            s.Python = Environment.ExpandEnvironmentVariables(s.Python);
            return s;
        }

        /// <summary>The settings file's time, to reload it when you edit it (as the plugin did).</summary>
        public static DateTime Written() => File.Exists(OwnFile) ? File.GetLastWriteTime(OwnFile) : DateTime.MinValue;

        static string Str(JsonObject j, string key) => j[key] is JsonValue v && v.TryGetValue(out string s) ? s : null;
        static bool? Bool(JsonObject j, string key) => j[key] is JsonValue v && v.TryGetValue(out bool b) ? b : null;
        static double? Num(JsonObject j, string key) => j[key] is JsonValue v && v.TryGetValue(out double d) ? d : null;
    }
}
