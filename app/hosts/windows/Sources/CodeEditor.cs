using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;

namespace DragonRuntime
{
    // "codeEditor": one multi-line TextBox whose own text is transparent, laid over a TextBlock that draws the same text in
    // colour (the app sends the colours as per-line spans). Caret, selection, clipboard and IME are the TextBox's.
    internal static partial class R
    {
        static readonly Dictionary<string, string> codeCursorSent = new Dictionary<string, string>();

        static UIElement CodeEditorNode(JsonElement n, Ctx c)
        {
            string path = c.Path;
            string value = (n.Str("value") ?? "").Replace("\r\n", "\n");
            string onChanged = n.Str("onChanged"), onCursor = n.Str("onCursor");
            int tabSize = n.Int("tabSize") ?? 4;
            bool readOnly = n.Bool("readOnly") ?? false;
            bool showGutter = n.Bool("gutter") ?? true;
            double size = 14;
            var st = n.Obj("style");
            if (st.HasValue && st.Value.Num("size").HasValue) size = st.Value.Num("size").Value;
            var fam = new FontFamily("Cascadia Mono, Consolas, Courier New");
            Brush textBrush = Theme.BrushOf(n.Str("textColor")) ?? Brushes.White;
            Brush gutterBrush = Theme.BrushOf(n.Str("gutterColor")) ?? Brushes.Gray;
            Brush caretBrush = Theme.BrushOf(n.Str("caretColor")) ?? textBrush;
            Brush activeBrush = Theme.BrushOf(n.Str("activeColor"));
            Brush bg = Theme.BrushOf(n.Str("bg")) ?? Brushes.Transparent;

            string[] lines = value.Split('\n');

            // ---- coloured text (behind)
            var shown = new TextBlock { FontFamily = fam, FontSize = size, Foreground = textBrush, IsHitTestVisible = false, TextWrapping = TextWrapping.NoWrap, VerticalAlignment = VerticalAlignment.Top, HorizontalAlignment = HorizontalAlignment.Left };
            var spans = n.Arr("spans");
            for (int i = 0; i < lines.Length; i++)
            {
                if (i > 0) shown.Inlines.Add(new LineBreak());
                string ln = lines[i];
                bool done = false;
                if (i < spans.Count && spans[i].ValueKind == JsonValueKind.Array)
                {
                    var pieces = new List<Run>();
                    int at = 0;
                    bool ok = true;
                    foreach (var q in spans[i].EnumerateArray())
                    {
                        if (q.ValueKind != JsonValueKind.Array || q.GetArrayLength() < 2) { ok = false; break; }
                        int len = (int)q[0].GetDouble();
                        if (len < 0 || at + len > ln.Length) { ok = false; break; }
                        var run = new Run(ln.Substring(at, len));
                        at += len;
                        if (q[1].ValueKind == JsonValueKind.String)
                        {
                            var b = Theme.BrushOf(q[1].GetString());
                            if (b != null) run.Foreground = b;
                        }
                        if (q.GetArrayLength() > 2 && q[2].ValueKind == JsonValueKind.True) run.FontWeight = FontWeights.Bold;
                        if (q.GetArrayLength() > 3 && q[3].ValueKind == JsonValueKind.True) run.FontStyle = FontStyles.Italic;
                        pieces.Add(run);
                    }
                    if (ok && at == ln.Length)
                    {
                        foreach (var r in pieces) shown.Inlines.Add(r);
                        done = true;
                    }
                }
                if (!done) shown.Inlines.Add(new Run(ln));
            }

            // ---- the real field (front, text invisible)
            var tb = new TextBox
            {
                Text = value,
                FontFamily = fam,
                FontSize = size,
                Foreground = Brushes.Transparent,
                CaretBrush = caretBrush,
                SelectionBrush = Theme.Solid(Color.FromArgb(90, 120, 160, 255)),
                Background = Brushes.Transparent,
                BorderThickness = new Thickness(0),
                Padding = new Thickness(0),
                AcceptsReturn = true,
                AcceptsTab = true,
                TextWrapping = TextWrapping.NoWrap,
                IsReadOnly = readOnly,
                HorizontalAlignment = HorizontalAlignment.Left,
                VerticalAlignment = VerticalAlignment.Top,
                MinWidth = 200,
                SpellCheck = { IsEnabled = false },
            };
            tb.HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled;
            tb.VerticalScrollBarVisibility = ScrollBarVisibility.Disabled;

            double lineH = new FormattedText("Mg", CultureInfo.InvariantCulture, FlowDirection.LeftToRight, new Typeface(fam, FontStyles.Normal, FontWeights.Normal, FontStretches.Normal), size, Brushes.Black, 1.0).Height;

            // ---- active line band
            var band = new System.Windows.Shapes.Rectangle { Fill = activeBrush ?? Brushes.Transparent, Height = lineH, HorizontalAlignment = HorizontalAlignment.Stretch, VerticalAlignment = VerticalAlignment.Top, IsHitTestVisible = false };
            int caretLine = 0;
            int caret0 = Math.Min(c.State.CaretStart, value.Length);
            for (int i = 0; i < caret0; i++) if (value[i] == '\n') caretLine++;
            band.Margin = new Thickness(0, caretLine * lineH, 0, 0);
            if (activeBrush == null || c.State.FocusPath != path) band.Visibility = Visibility.Collapsed;

            var codeGrid = new Grid { MinWidth = 200, Margin = new Thickness(8, 8, 40, 40) };
            codeGrid.Children.Add(band);
            codeGrid.Children.Add(shown);
            codeGrid.Children.Add(tb);

            // The TextBox draws its first glyph a little off from a bare TextBlock; measure and match it.
            Action align = () =>
            {
                try
                {
                    if (tb.Text.Length == 0) return;
                    var r = tb.GetRectFromCharacterIndex(0);
                    if (!r.IsEmpty && !double.IsInfinity(r.Left)) shown.Margin = new Thickness(r.Left, r.Top, 0, 0);
                }
                catch { }
            };

            // ---- gutter
            var gutterText = new TextBlock { FontFamily = fam, FontSize = size, Foreground = gutterBrush, TextAlignment = TextAlignment.Right, IsHitTestVisible = false };
            var sbn = new StringBuilder();
            for (int i = 0; i < lines.Length; i++) { if (i > 0) sbn.Append('\n'); sbn.Append(i + 1); }
            gutterText.Text = sbn.ToString();
            var gutter = new Border { Child = gutterText, Padding = new Thickness(10, 8, 10, 40), Background = bg, MinWidth = 36, Visibility = showGutter ? Visibility.Visible : Visibility.Collapsed };

            // ---- scrolling: horizontal for long lines (code only), vertical for everything
            var hsv = new ScrollViewer { HorizontalScrollBarVisibility = ScrollBarVisibility.Auto, VerticalScrollBarVisibility = ScrollBarVisibility.Disabled, Content = codeGrid };
            var layout = new Grid();
            layout.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            layout.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            Grid.SetColumn(gutter, 0);
            Grid.SetColumn(hsv, 1);
            layout.Children.Add(gutter);
            layout.Children.Add(hsv);
            var vsv = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled, Content = layout, Background = bg };
            hsv.PreviewMouseWheel += (s, e) => { e.Handled = true; vsv.ScrollToVerticalOffset(vsv.VerticalOffset - e.Delta); };
            string vKey = path + ":v", hKey = path + ":h";
            if (c.State.ScrollOffsets.TryGetValue(vKey, out var savedV)) vsv.Loaded += (s, e) => vsv.ScrollToVerticalOffset(savedV);
            if (c.State.ScrollOffsets.TryGetValue(hKey, out var savedH)) hsv.Loaded += (s, e) => hsv.ScrollToHorizontalOffset(savedH);
            vsv.ScrollChanged += (s, e) => { if (!c.State.Rebuilding) c.State.ScrollOffsets[vKey] = vsv.VerticalOffset; };
            hsv.ScrollChanged += (s, e) => { if (!c.State.Rebuilding) c.State.ScrollOffsets[hKey] = hsv.HorizontalOffset; };

            // ---- events
            tb.TextChanged += (s, e) =>
            {
                if (c.State.Rebuilding || tb.Text == value) return;
                c.State.CaretStart = tb.CaretIndex;
                c.State.SelectionLength = tb.SelectionLength;
                // One event carries the caret and the text: handler ids change after every frame, so a second event would be stale.
                string sel = tb.SelectionStart + "," + (tb.SelectionStart + tb.SelectionLength);
                if (onCursor != null) codeCursorSent[path] = sel;
                c.Fire(onChanged, sel + "\n" + tb.Text);
            };
            tb.SelectionChanged += (s, e) =>
            {
                if (c.State.Rebuilding) return;
                c.State.CaretStart = tb.CaretIndex;
                c.State.SelectionLength = tb.SelectionLength;
                if (tb.Text != value) return;   // typing: the text event carries the caret
                SendCodeCursor(c, onCursor, tb);
            };
            string onShortcut = n.Str("onShortcut");
            tb.PreviewKeyDown += (s, e) =>
            {
                string sc = CodeShortcut(e);
                if (sc != null && onShortcut != null) { e.Handled = true; c.Fire(onShortcut, sc); return; }
                CodeKey(tb, e, tabSize);
            };
            tb.GotKeyboardFocus += (s, e) => { c.State.FocusPath = path; };
            tb.LostKeyboardFocus += (s, e) => { if (!c.State.Rebuilding && c.State.FocusPath == path) c.State.FocusPath = null; };

            int? caretReq = n.Int("caret");
            bool autofocus = n.Bool("autofocus") == true;
            tb.Loaded += (s, e) =>
            {
                align();
                if (caretReq.HasValue)
                {
                    tb.Focus();
                    Keyboard.Focus(tb);
                    tb.CaretIndex = Math.Max(0, Math.Min(caretReq.Value, tb.Text.Length));
                    c.State.CaretStart = tb.CaretIndex;
                    c.State.SelectionLength = 0;
                    int ln = tb.GetLineIndexFromCharacterIndex(tb.CaretIndex);
                    if (ln >= 0)
                    {
                        double top = 8 + ln * lineH;
                        vsv.ScrollToVerticalOffset(Math.Max(0, top - vsv.ViewportHeight / 3));
                    }
                }
                else if (c.State.FocusPath == path || (autofocus && c.State.FocusPath == null))
                {
                    tb.Focus();
                    Keyboard.Focus(tb);
                    tb.CaretIndex = Math.Min(c.State.CaretStart, tb.Text.Length);
                    if (c.State.SelectionLength > 0) tb.Select(tb.CaretIndex, Math.Min(c.State.SelectionLength, tb.Text.Length - tb.CaretIndex));
                }
            };
            return vsv;
        }

        static void SendCodeCursor(Ctx c, string onCursor, TextBox tb)
        {
            if (onCursor == null) return;
            int a = tb.SelectionStart;
            int b = a + tb.SelectionLength;
            string v = a + "," + b;
            string key = c.Path;
            if (codeCursorSent.TryGetValue(key, out var last) && last == v) return;
            codeCursorSent[key] = v;
            c.Fire(onCursor, v);
        }

        // Ctrl+S save, Ctrl+Z undo, Ctrl+Y / Ctrl+Shift+Z redo, F5 or Ctrl+Enter run, Ctrl+/ toggle comment.
        // The app owns the undo history (the field is rebuilt after every change), so these go to the app.
        static string CodeShortcut(KeyEventArgs e)
        {
            bool ctrl = (Keyboard.Modifiers & ModifierKeys.Control) != 0;
            bool shift = (Keyboard.Modifiers & ModifierKeys.Shift) != 0;
            Key k = e.Key == Key.System ? e.SystemKey : e.Key;
            if (k == Key.F5) return "run";
            if (!ctrl) return null;
            if (k == Key.S) return "save";
            if (k == Key.Z) return shift ? "redo" : "undo";
            if (k == Key.Y) return "redo";
            if (k == Key.Enter) return "run";
            if (k == Key.OemQuestion || k == Key.Divide) return "comment";
            return null;
        }

        // Tab indents, Shift+Tab outdents, Enter keeps the indent (one level deeper after an opening bracket or colon),
        // Backspace in leading spaces removes one indent step.
        static void CodeKey(TextBox tb, KeyEventArgs e, int tab)
        {
            if (tb.IsReadOnly) return;
            string pad = new string(' ', tab);
            string v = tb.Text;
            int a = tb.SelectionStart, b = a + tb.SelectionLength;
            bool shift = (Keyboard.Modifiers & ModifierKeys.Shift) != 0;
            bool ctrl = (Keyboard.Modifiers & (ModifierKeys.Control | ModifierKeys.Alt)) != 0;
            if (e.Key == Key.Tab && !ctrl)
            {
                e.Handled = true;
                int ls = a == 0 ? 0 : v.LastIndexOf('\n', a - 1) + 1;
                bool multi = b > a && v.Substring(a, b - a).Contains("\n");
                if (multi || shift)
                {
                    int blockEnd = (b > a && v[b - 1] == '\n') ? b - 1 : b;
                    int ee = v.IndexOf('\n', blockEnd);
                    if (ee < 0) ee = v.Length;
                    var seg = v.Substring(ls, ee - ls).Split('\n');
                    for (int i = 0; i < seg.Length; i++)
                    {
                        if (!shift) { seg[i] = pad + seg[i]; continue; }
                        int k = 0;
                        while (k < tab && k < seg[i].Length && seg[i][k] == ' ') k++;
                        if (k == 0 && seg[i].Length > 0 && seg[i][0] == '\t') k = 1;
                        seg[i] = seg[i].Substring(k);
                    }
                    string outText = string.Join("\n", seg);
                    tb.Select(ls, ee - ls);
                    tb.SelectedText = outText;
                    tb.Select(ls, outText.Length);
                    return;
                }
                tb.SelectedText = pad;
                tb.CaretIndex = a + tab;
                return;
            }
            if (e.Key == Key.Enter && !ctrl)
            {
                e.Handled = true;
                int ls = a == 0 ? 0 : v.LastIndexOf('\n', a - 1) + 1;
                string before = v.Substring(ls, a - ls);
                int w = 0;
                while (w < before.Length && (before[w] == ' ' || before[w] == '\t')) w++;
                string lead = before.Substring(0, w);
                string trimmed = before.TrimEnd();
                char prev = trimmed.Length > 0 ? trimmed[trimmed.Length - 1] : ' ';
                char next = b < v.Length ? v[b] : ' ';
                bool opens = prev == '{' || prev == '[' || prev == '(' || prev == ':';
                bool closes = (prev == '{' && next == '}') || (prev == '[' && next == ']') || (prev == '(' && next == ')');
                if (closes)
                {
                    string ins = "\n" + lead + pad + "\n" + lead;
                    tb.SelectedText = ins;
                    tb.CaretIndex = a + 1 + lead.Length + tab;
                }
                else
                {
                    string ins = "\n" + lead + (opens ? pad : "");
                    tb.SelectedText = ins;
                    tb.CaretIndex = a + ins.Length;
                }
                return;
            }
            if (e.Key == Key.Back && tb.SelectionLength == 0 && a > 0)
            {
                int ls = v.LastIndexOf('\n', a - 1) + 1;
                string before = v.Substring(ls, a - ls);
                if (before.Length >= tab && before.Length % tab == 0 && before.Trim().Length == 0 && before.IndexOf('\t') < 0)
                {
                    e.Handled = true;
                    tb.Select(a - tab, tab);
                    tb.SelectedText = "";
                }
            }
        }
    }
}
