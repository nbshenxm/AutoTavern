using System;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;

namespace TavernAdvisor.Overlay
{
    /// <summary>The advice as the HDT plugin drew it (plugin/TavernAdvisor.HdtPlugin): the advice box (a title, one row
    /// per step, notes such as combat odds, warnings), the recommended lineup below it and a few genres below that, in
    /// one column (Box). Card tiles from Tiles.</summary>
    class AdviceView
    {
        static readonly FontFamily Font = new FontFamily("Segoe UI, Microsoft YaHei UI");

        Settings _settings;
        readonly StackPanel _panel = new StackPanel();
        readonly StackPanel _lineupPanel = new StackPanel();
        readonly StackPanel _genrePanel = new StackPanel();
        readonly Border _box, _lineupBox, _genreBox;

        /// <summary>The whole column: advice, lineup, genres.</summary>
        public StackPanel Box { get; } = new StackPanel { IsHitTestVisible = false };

        public AdviceView(Settings settings)
        {
            _box = Panel(_panel);
            _lineupBox = Panel(_lineupPanel);
            _genreBox = Panel(_genrePanel);
            _lineupBox.Margin = _genreBox.Margin = new Thickness(0, 6, 0, 0);
            Box.Children.Add(_box);
            Box.Children.Add(_lineupBox);
            Box.Children.Add(_genreBox);
            Box.Visibility = Visibility.Collapsed;
            Apply(settings);
        }

        /// <summary>New settings (scale, steps, locale): drawn with them from the next advice.</summary>
        public void Apply(Settings settings)
        {
            _settings = settings;
            Box.LayoutTransform = new ScaleTransform(settings.Scale, settings.Scale);
        }

        static Border Panel(StackPanel content) => new Border
        {
            Child = content,
            Padding = new Thickness(8, 5, 8, 6),
            CornerRadius = new CornerRadius(4),
            Background = new SolidColorBrush(Color.FromArgb(195, 25, 25, 28)),
            HorizontalAlignment = HorizontalAlignment.Left,
            Visibility = Visibility.Collapsed,
        };

        /// <summary>Draw an advice file's content; false when it says combat is on (nothing to show).</summary>
        public bool Show(JsonObject a, bool flagged)
        {
            if (Str(a, "phase") == "combat")
                return false;
            _panel.Children.Clear();
            _lineupPanel.Children.Clear();
            _genrePanel.Children.Clear();
            _lineupBox.Visibility = _genreBox.Visibility = Visibility.Collapsed;
            if (a["display"] is JsonObject d)
                ShowDisplay(d);
            else
                _panel.Children.Add(Text(Str(a, "action") ?? "(no suggestion)", 16, FontWeights.SemiBold));
            if (flagged)
                _panel.Children.Add(Text(Zh ? "已标记为错误（已保存）" : "Marked as wrong (saved)", 12, color: Colors.Orange));
            _box.Visibility = Visibility.Visible;
            return true;
        }

        public void ShowError(string message)
        {
            _panel.Children.Clear();
            _panel.Children.Add(Text(message, 12));
            _lineupBox.Visibility = _genreBox.Visibility = Visibility.Collapsed;
            _box.Visibility = Visibility.Visible;
        }

        bool Zh => (_settings.Locale ?? "").StartsWith("zh");

        /// <summary>The constructed advisor's layout: a title, one row per step, notes (combat odds), warnings; an
        /// Arrange step's warband order goes to the lineup panel below.</summary>
        void ShowDisplay(JsonObject d)
        {
            _panel.Children.Add(Text(Str(d, "title") ?? "", 15, FontWeights.SemiBold));
            if (d["lineup"] is JsonArray lineup)   // the warband as the plan leaves it (Arrange included)
                ShowLineup(lineup);
            if (d["genres"] is JsonArray genres)
                ShowGenres(genres);
            if (d["rows"] is JsonArray rows)
            {
                int shown = 0;
                foreach (JsonNode node in rows)
                {
                    if (node is not JsonObject row)
                        continue;
                    if (row["cards"] is JsonArray order && d["lineup"] is not JsonArray)   // older advice
                        ShowLineup(order);
                    if (shown++ >= _settings.MaxSteps)
                        break;
                    _panel.Children.Add(Row(row));
                }
                if (rows.Count > _settings.MaxSteps)
                    _panel.Children.Add(Text($"… +{rows.Count - _settings.MaxSteps}", 12, color: Color.FromRgb(190, 190, 190)));
            }
            if (d["notes"] is JsonArray notes)
                foreach (JsonNode note in notes)
                {
                    var t = Text(note?.ToString() ?? "", 12, color: Color.FromRgb(160, 210, 255));
                    t.Margin = new Thickness(0, 3, 0, 0);
                    _panel.Children.Add(t);
                }
            if (d["warnings"] is JsonArray warnings)
                foreach (JsonNode w in warnings)
                    _panel.Children.Add(Text("⚠ " + w, 11, color: Color.FromRgb(240, 190, 90)));
        }

        /// <summary>One step: "1. Play [H2] [tile: name] → [B4]", "or Buy [T3] [tile]",
        /// "2. Magnetize [H1] [tile] → [B2] [tile]", "5. Arrange ↓".</summary>
        FrameworkElement Row(JsonObject row)
        {
            var line = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 2, 0, 0) };
            // (a close second option is labelled "or" instead of numbered)
            string label = Str(row, "label");
            line.Children.Add(Text(string.IsNullOrEmpty(label) ? Int(row, "n") + "." : label, 13,
                margin: new Thickness(0, 0, 4, 0), width: 18));
            line.Children.Add(Text(Str(row, "verb") ?? "", 13, FontWeights.SemiBold, margin: new Thickness(0, 0, 6, 0)));
            AddBadge(line, Str(row, "badge"), Str(row, "badge_kind"));
            string card = Str(row, "card_id"), target = Str(row, "target_card_id");
            if (card != null)
                line.Children.Add(Tile(card, Str(row, "name"), 150, 30));
            if (target != null)
            {
                if (card != null)
                    line.Children.Add(Glyph("→"));
                AddBadge(line, Str(row, "target_badge"), Str(row, "target_badge_kind"));
                line.Children.Add(Tile(target, Str(row, "target_name"), 118, 30));
            }
            if (!string.IsNullOrEmpty(Str(row, "place")))
            {
                line.Children.Add(Glyph("→"));
                AddBadge(line, Str(row, "place"), "board");
            }
            if (row["cards"] is JsonArray)   // Arrange: the order is in the lineup panel below
                line.Children.Add(Glyph("↓"));
            return line;
        }

        /// <summary>A few genres, one line each: its key card's tile with the genre's name, its share, and the one or
        /// two cards it needs most.</summary>
        void ShowGenres(JsonArray genres)
        {
            _genrePanel.Children.Clear();
            foreach (JsonNode node in genres)
            {
                if (node is not JsonObject g)
                    continue;
                var line = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 2, 0, 0) };
                line.Children.Add(Tile(Str(g, "card_id"), Str(g, "name"), 190, 26));
                line.Children.Add(Text($"{Int(g, "pct")}%", 14, FontWeights.Bold, margin: new Thickness(8, 0, 8, 0), width: 40));
                if (g["need"] is JsonArray need && need.Count > 0)
                {
                    line.Children.Add(Text(Zh ? "缺" : "needs", 12, color: Color.FromRgb(190, 190, 190),
                        margin: new Thickness(0, 0, 4, 0)));
                    foreach (JsonNode c in need)
                        if (c is JsonObject co)
                            line.Children.Add(Tile(Str(co, "card_id"), Str(co, "name"), 120, 22, 3));
                }
                _genrePanel.Children.Add(line);
            }
            _genreBox.Visibility = _genrePanel.Children.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        }

        /// <summary>The recommended warband order, one card per line, position 1 (left) first.</summary>
        void ShowLineup(JsonArray cards)
        {
            _lineupPanel.Children.Clear();
            _lineupPanel.Children.Add(Text(Zh ? "推荐站位（从左到右）" : "Recommended lineup (left to right)", 14,
                FontWeights.SemiBold, margin: new Thickness(0, 0, 0, 3)));
            int i = 0;
            foreach (JsonNode node in cards)
            {
                if (node is not JsonObject c)
                    continue;
                var line = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 2, 0, 0) };
                AddBadge(line, (++i).ToString(), "board");
                // Copies of a card told apart: golden, Attack/Health, keywords
                string name = (Bool(c, "golden") == true ? "★ " : "") + Str(c, "name");
                line.Children.Add(Tile(Str(c, "card_id"), name, 190, 28));
                if (c["atk"] is JsonValue)
                    line.Children.Add(Text($"{Int(c, "atk")}/{Int(c, "hp")}", 14, FontWeights.Bold,
                        margin: new Thickness(8, 0, 4, 0)));
                if (c["keywords"] is JsonArray kws)
                    foreach (JsonNode k in kws)
                        line.Children.Add(new Border
                        {
                            Background = new SolidColorBrush(Color.FromRgb(70, 70, 78)),
                            CornerRadius = new CornerRadius(3),
                            Padding = new Thickness(4, 0, 4, 0),
                            Margin = new Thickness(0, 0, 3, 0),
                            Height = 20,
                            VerticalAlignment = VerticalAlignment.Center,
                            Child = new TextBlock
                            {
                                Text = k?.ToString() ?? "", Foreground = Brushes.White, FontFamily = Font, FontSize = 12,
                                VerticalAlignment = VerticalAlignment.Center,
                            },
                        });
                _lineupPanel.Children.Add(line);
            }
            _lineupBox.Visibility = i > 0 ? Visibility.Visible : Visibility.Collapsed;
        }

        static void AddBadge(Panel line, string text, string kind)
        {
            if (string.IsNullOrEmpty(text))
                return;
            Color c = kind switch
            {
                "hand" => Color.FromRgb(45, 105, 190),
                "board" => Color.FromRgb(40, 140, 80),
                "tavern" => Color.FromRgb(175, 120, 30),
                "power" => Color.FromRgb(125, 70, 170),
                _ => Color.FromRgb(90, 90, 90),
            };
            line.Children.Add(new Border
            {
                Background = new SolidColorBrush(c),
                CornerRadius = new CornerRadius(3),
                Padding = new Thickness(5, 0, 5, 0),
                Margin = new Thickness(0, 0, 4, 0),
                MinWidth = 34,
                Height = 24,
                VerticalAlignment = VerticalAlignment.Center,
                Child = new TextBlock
                {
                    Text = text, Foreground = Brushes.White, FontFamily = Font, FontWeight = FontWeights.Bold,
                    FontSize = 14, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
                },
            });
        }

        static TextBlock Glyph(string glyph) => new TextBlock
        {
            Text = glyph, Foreground = Brushes.White, FontSize = 16, FontFamily = new FontFamily("Segoe UI Symbol, Segoe UI"),
            Margin = new Thickness(4, 0, 4, 0), VerticalAlignment = VerticalAlignment.Center,
        };

        /// <summary>The card's tile art (as in HDT's deck list) with its name over it.</summary>
        FrameworkElement Tile(string cardId, string name, double width, double height, double gap = 0)
        {
            var grid = new Grid
            {
                Width = width, Height = height, ClipToBounds = true, VerticalAlignment = VerticalAlignment.Center,
                Background = new SolidColorBrush(Color.FromRgb(45, 45, 50)), Margin = new Thickness(0, 0, gap, 0),
            };
            if (_settings.CardArt && !string.IsNullOrEmpty(cardId))
            {
                var image = new Image { Stretch = Stretch.UniformToFill, HorizontalAlignment = HorizontalAlignment.Right };
                Tiles.Load(cardId, image);
                grid.Children.Add(image);
            }
            // Darker on the left, where the name is
            grid.Children.Add(new Border
            {
                Background = new LinearGradientBrush(Color.FromArgb(235, 20, 20, 22), Color.FromArgb(20, 20, 20, 22), 0),
            });
            grid.Children.Add(new TextBlock
            {
                Text = name ?? cardId ?? "?", Foreground = Brushes.White, FontFamily = Font, FontWeight = FontWeights.SemiBold,
                FontSize = 13 * height / 30, Margin = new Thickness(6, 0, 4, 0), VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis,
                Effect = new DropShadowEffect { ShadowDepth = 1, BlurRadius = 3, Opacity = 1, Color = Colors.Black },
            });
            return grid;
        }

        static TextBlock Text(string text, double size, FontWeight? weight = null, Color? color = null,
            Thickness? margin = null, double width = double.NaN) => new TextBlock
        {
            Text = text,
            Foreground = new SolidColorBrush(color ?? Colors.White),
            FontSize = size,
            FontWeight = weight ?? FontWeights.Normal,
            // Chinese card names fall back to Microsoft YaHei UI
            FontFamily = Font,
            TextWrapping = TextWrapping.Wrap,
            MaxWidth = 520,
            Width = width,
            Margin = margin ?? new Thickness(0),
            VerticalAlignment = VerticalAlignment.Center,
        };

        static string Str(JsonObject j, string key) => j[key] is JsonValue v && v.TryGetValue(out string s) ? s : null;
        static bool? Bool(JsonObject j, string key) => j[key] is JsonValue v && v.TryGetValue(out bool b) ? b : null;
        static long Int(JsonObject j, string key) =>
            j[key] is JsonValue v ? (v.TryGetValue(out long l) ? l : v.TryGetValue(out double d) ? (long)d : 0) : 0;
    }
}
