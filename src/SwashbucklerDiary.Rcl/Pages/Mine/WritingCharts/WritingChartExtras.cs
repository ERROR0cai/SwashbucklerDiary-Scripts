using System.Globalization;
using System.Text;

namespace SwashbucklerDiary.Rcl.Pages;

internal static partial class WritingChartBuilder
{
    internal sealed record Exclusion(string Name, bool AsMissing);
    internal sealed record Slice(string Name, int Count);
    internal sealed record PieData(string Key, string Title, string Center, List<Slice> Slices, double TitleScale = 1, double LabelScale = 1, double MinLabelPercent = 2);

    internal sealed partial class Options
    {
        public bool Basic { get; set; } = true;
        public bool Mood { get; set; } = true;
        public bool Location { get; set; } = true;
        public bool Tags { get; set; } = true;
        public bool GroupLocations { get; set; }
        public double PieLabelMinPercent { get; set; } = 2;
        public Dictionary<string, string> MoodLabels { get; set; } = new(StringComparer.Ordinal);
        public List<Exclusion> MoodExcluded { get; set; } = [];
        public List<Exclusion> LocationExcluded { get; set; } = [];
        public HashSet<string> TagExcluded { get; set; } = new(StringComparer.Ordinal);
        public Dictionary<string, string> LocationGroups { get; set; } = new(StringComparer.Ordinal);
    }

    private static string? Clean(string? value) =>
        string.IsNullOrWhiteSpace(value) ? null : value.Trim();

    private static List<Slice> CountPlaces(IEnumerable<Entry> entries, Func<Entry, string?> select,
        List<Exclusion> excluded, Dictionary<string, string>? groups = null)
    {
        var rules = excluded.GroupBy(x => x.Name, StringComparer.Ordinal)
            .ToDictionary(g => g.Key, g => g.Last().AsMissing, StringComparer.Ordinal);
        var counts = new Dictionary<(bool Missing, string Name), int>();
        foreach (var entry in entries)
        {
            string? name = Clean(select(entry));
            if (name is not null && rules.TryGetValue(name, out bool asMissing))
            {
                if (!asMissing) continue;
                name = null;
            }
            bool missing = name is null;
            if (name is not null && groups is not null && groups.TryGetValue(name, out var group))
                name = Clean(group) ?? name;
            var key = (missing, missing ? "无" : name!);
            counts[key] = counts.GetValueOrDefault(key) + 1;
        }
        // Keep a real value named “无” distinct from missing data.
        return counts.OrderByDescending(x => x.Value).ThenBy(x => x.Key.Name, StringComparer.Ordinal)
            .Select(x => new Slice(x.Key.Missing ? "无" : x.Key.Name == "无" ? "无（已记录）" : x.Key.Name, x.Value))
            .ToList();
    }

    internal static List<PieData> PieDefinitions(List<Entry> full, List<Entry> filtered, Options o)
    {
        List<Entry> For(string key) => o.BlacklistCharts.Contains(key) ? filtered : full;
        var result = new List<PieData>();
        if (o.Mood) result.Add(new("mood", "心情比例", "心情比例",
            CountPlaces(For("mood"), d => d.Mood, o.MoodExcluded)
                .Select(s => s with { Name = o.MoodLabels.GetValueOrDefault(s.Name, s.Name) }).ToList()));
        if (o.Location) result.Add(new("location", "位置比例", "位置比例",
            CountPlaces(For("location"), d => d.Location, o.LocationExcluded,
                o.GroupLocations ? o.LocationGroups : null)));
        return result.Select(p => p with { MinLabelPercent = o.PieLabelMinPercent }).ToList();
    }

    private static List<Chart> AdditionalCharts(List<Entry> full, List<Entry> filtered, Options o, IReadOnlyDictionary<string, FontScale>? fonts)
    {
        List<Entry> For(string key) => o.BlacklistCharts.Contains(key) ? filtered : full;
        var result = new List<Chart>();
        FontScale Font(string key) => fonts is not null && fonts.TryGetValue(key, out var f) ? f : new();
        if (o.Basic)
        {
            var entries = For("basic");
            long words = entries.Sum(d => (long)d.Words);
            int days = entries.Select(d => d.Day).Distinct().Count();
            string Average(long n, int denominator) => denominator == 0 ? "—" :
                ((double)n / denominator).ToString("N2", CultureInfo.InvariantCulture);
            var values = new (string Label, string Value)[] {
                ("日记数", entries.Count.ToString("N0")), ("总字数", words.ToString("N0")),
                ("活跃天数", days.ToString("N0")), ("日均篇数", Average(entries.Count, days)),
                ("日均字数", Average(words, days)), ("篇均字数", Average(words, entries.Count))
            };
            var font = Font("basic");
            int valueSize = Math.Max(ChartTitleFontSize, BarLabelFontSize + 1);
            int cellWidth = Math.Max(390, values.Max(v => EstimateWidth(v.Value, valueSize, font.Label)) + 40);
            int cellHeight = Math.Max(105, (int)Math.Ceiling((BarLabelFontSize + valueSize + 34) * font.Label));
            int top = (int)Math.Ceiling(TitleBaseline(font.Title) + 20);
            int width = Math.Max(1200, 3 * cellWidth + 20), height = top + 2 * cellHeight + 20;
            var b = Begin(width, height, "基础信息", font.Title);
            for (int i = 0; i < values.Length; i++)
            {
                int x = 20 + i % 3 * cellWidth, y = top + i / 3 * cellHeight;
                b.Append($"<rect x='{x}' y='{y}' width='{cellWidth - 20}' height='{cellHeight - 10}' rx='12' fill='#e6edf6'/>");
                b.Append(Text(x + 18, y + 12 + BarLabelFontSize * font.Label, values[i].Label, BarLabelFontSize, "#52647a", scale: font.Label));
                b.Append(Text(x + 18, y + cellHeight - 23, values[i].Value, valueSize, "#20354d", scale: font.Label));
            }
            result.Add(End("basic", "基础信息", b, width, height));
        }
        foreach (var pie in PieDefinitions(full, filtered, o))
        {
            var font = Font(pie.Key);
            result.Add(Pie(pie with { TitleScale = font.Title, LabelScale = font.Label }, 0));
        }
        if (o.Tags)
        {
            var entries = For("tags");
            var rows = entries.SelectMany(d => d.Tags.Select(Clean).Where(t => t is not null)
                    .Select(t => t!).Distinct(StringComparer.Ordinal))
                .Where(t => !o.TagExcluded.Contains(t))
                .GroupBy(t => t, StringComparer.Ordinal)
                .Select(g => (Name: g.Key, Count: g.Count()))
                .OrderByDescending(x => x.Count).ThenBy(x => x.Name, StringComparer.Ordinal).ToList();
            var font = Font("tags");
            int columnWidth = Math.Max(32, (int)(0.8 * EstimateWidth("标签标…", LineLabelFontSize, font.Label)) + 4);
            int columns = Math.Max(1, 1120 / columnWidth);
            int width = Math.Max(1200, columnWidth + 80);
            // Use the minimum number of rows, then distribute tags evenly.
            int rowCount = rows.Count == 0 ? 0 : 1 + (rows.Count - 1) / columns;
            int plotLeft = 45, plotWidth = width - 80;
            double maxRatio = entries.Count == 0 || rows.Count == 0 ? 0 : (double)rows[0].Count / entries.Count;
            int y = (int)Math.Ceiling(TitleBaseline(font.Title) + 30);
            var body = new StringBuilder();
            for (int rowIndex = 0, offset = 0; rowIndex < rowCount; rowIndex++)
            {
                int count = rows.Count / rowCount + (rowIndex < rows.Count % rowCount ? 1 : 0);
                var row = rows.GetRange(offset, count);
                offset += count;
                // Fit each row between the same plot margins. Keep the
                // nominal gap at 1.5 times the bar width.
                int barWidth = Math.Max(1, (int)Math.Round(plotWidth / (count + (count - 1) * 1.5)));
                double rowMax = entries.Count == 0 ? 0 : (double)row[0].Count / entries.Count;
                int plotHeight = Math.Max(1, (int)Math.Ceiling(210 * (maxRatio == 0 ? 0 : rowMax / maxRatio)));
                int labelSpace = (int)Math.Ceiling((BarValueFontSize + 12) * font.Label);
                int bottom = y + labelSpace + plotHeight;
                body.Append($"<line x1='35' y1='{bottom}' x2='{width - 25}' y2='{bottom}' stroke='#b7c7d9'/>");
                for (int i = 0; i < row.Count; i++)
                {
                    double ratio = (double)row[i].Count / entries.Count;
                    int barHeight = (int)Math.Round(plotHeight * ratio / rowMax);
                    double center = plotLeft +
                        (count == 1 ? 0 : (int)Math.Round(i * (plotWidth - barWidth) / (double)(count - 1))) +
                        barWidth / 2d;
                    body.Append($"<rect x='{(int)(center - barWidth / 2d)}' y='{bottom - barHeight}' width='{barWidth}' height='{barHeight}' rx='5' fill='#51a49a'><title>{Escape(row[i].Name)}</title></rect>");
                    body.Append(Text(center, bottom - barHeight - 7 * font.Label,
                        (ratio * 100).ToString("F1", CultureInfo.InvariantCulture) + "%", BarValueFontSize, "#40516a", "middle", font.Label));
                    string label = row[i].Name.Length > 4 ? row[i].Name[..3] + "…" : row[i].Name;
                    body.Append(Text(center, bottom + (LineLabelFontSize + 5) * font.Label, label, LineLabelFontSize, "#40516a", "middle", font.Label));
                }
                y = bottom + (int)Math.Ceiling((BarLabelFontSize + 18) * font.Label);
            }
            int height = Math.Max(240, y + 12);
            var b = Begin(width, height, "标签占日记篇数比例", font.Title);
            b.Append(body);
            if (rows.Count == 0) b.Append(Text(30, y + 30, "无标签数据", BarLabelFontSize, "#697586", scale: font.Label));
            result.Add(End("tags", "标签占日记篇数比例", b, width, height));
        }
        return result;
    }

    private static readonly string[] PieColors = [
        "#c65e38", "#a87120", "#39864b", "#198575", "#207ca8", "#4c66b4",
        "#7954a9", "#ad467d", "#856147", "#536f7a", "#82701e"
    ];

    private static string PieColor(int index)
    {
        if (index < PieColors.Length) return PieColors[index];
        double hue = (index * 137.508 % 360) / 60;
        double chroma = .55, x = chroma * (1 - Math.Abs(hue % 2 - 1)), m = .19;
        var (r, g, b) = (int)hue switch
        {
            0 => (chroma, x, 0d),
            1 => (x, chroma, 0d),
            2 => (0d, chroma, x),
            3 => (0d, x, chroma),
            4 => (x, 0d, chroma),
            _ => (chroma, 0d, x)
        };
        return $"#{(int)((r + m) * 255):X2}{(int)((g + m) * 255):X2}{(int)((b + m) * 255):X2}";
    }

    internal static Chart Pie(PieData data, double rotation)
    {
        const double outer = 230, inner = 120;
        int total = data.Slices.Sum(s => s.Count);
        string Label(Slice s) => (s.Name.Length > 10 ? s.Name[..9] + "…" : s.Name) + " " +
            (100d * s.Count / total).ToString("F1", CultureInfo.InvariantCulture) + "%";
        double minPercent = double.IsFinite(data.MinLabelPercent) ? Math.Clamp(data.MinLabelPercent, 0, 100) : 2;
        bool ShowLabel(Slice s) => minPercent == 0 || (double)s.Count * 100 / total >= minPercent;
        var visible = total == 0 ? [] : data.Slices.Where(ShowLabel).ToList();
        int textWidth = visible.Select(s => EstimateWidth(Label(s), BarLabelFontSize, data.LabelScale)).DefaultIfEmpty(0).Max();
        int cx = Math.Max(600, (int)outer + 70 + textWidth + 20), width = cx * 2;
        int spacing = (int)Math.Ceiling((BarLabelFontSize + 9) * data.LabelScale);
        int top = Math.Max(115, (int)Math.Ceiling(TitleBaseline(data.TitleScale) + 35));
        int height = Math.Max(720, top + 65 + Math.Max(540, visible.Count * spacing));
        double cy = (top + height - 65) / 2d;
        var b = Begin(width, height, data.Title, data.TitleScale);
        if (total == 0)
        {
            b.Append(Text(cx, cy, "无数据", 24, "#697586", "middle"));
            return End(data.Key, data.Title, b, width, height);
        }
        string N(double x) => x.ToString("F6", CultureInfo.InvariantCulture);
        b.Append($"<g data-pie-layout='1' data-cx='{cx}' data-cy='{N(cy)}' data-r='{outer}' data-top='{top}' data-bottom='{height - 65}' data-spacing='{spacing}' data-label-scale='{N(data.LabelScale)}' data-width='{width}' data-height='{height}'>");
        double angle = (-90 + rotation) * Math.PI / 180;
        var labels = new List<(double Mid, string Text, string Color)>();
        string Point(double r, double a) => N(cx + r * Math.Cos(a)) + " " + N(cy + r * Math.Sin(a));
        for (int i = 0; i < data.Slices.Count; i++)
        {
            var slice = data.Slices[i];
            double span = 2 * Math.PI * slice.Count / total;
            string color = PieColor(i);
            double mid = angle + span / 2, end = angle + span;
            string path = $"M {Point(outer, angle)} A {outer} {outer} 0 0 1 {Point(outer, mid)} " +
                $"A {outer} {outer} 0 0 1 {Point(outer, end)} L {Point(inner, end)} " +
                $"A {inner} {inner} 0 0 0 {Point(inner, mid)} A {inner} {inner} 0 0 0 {Point(inner, angle)} Z";
            b.Append($"<path data-pie-slice='1' d='{path}' fill='{color}'><title>{Escape(slice.Name)} · {slice.Count}</title></path>");
            if (ShowLabel(slice)) labels.Add((mid, Label(slice), color));
            angle = end;
        }
        foreach (bool right in new[] { false, true })
        {
            var side = labels.Where(l => (Math.Cos(l.Mid) >= 0) == right)
                .OrderBy(l => cy + (outer + 28) * Math.Sin(l.Mid)).ToList();
            double[] ys = side.Select(l => cy + (outer + 28) * Math.Sin(l.Mid)).ToArray();
            for (int i = 0; i < ys.Length; i++)
                ys[i] = Math.Max(top + i * spacing, i == 0 ? ys[i] : Math.Max(ys[i], ys[i - 1] + spacing));
            for (int i = ys.Length - 1; i >= 0; i--)
                ys[i] = Math.Min(height - 65 - (ys.Length - 1 - i) * spacing,
                    i == ys.Length - 1 ? ys[i] : Math.Min(ys[i], ys[i + 1] - spacing));
            for (int i = 0; i < side.Count; i++)
            {
                var l = side[i];
                double elbow = cx + (right ? outer + 35 : -outer - 35);
                double tip = cx + (right ? outer + 55 : -outer - 55);
                double x = cx + outer * Math.Cos(l.Mid), y = cy + outer * Math.Sin(l.Mid);
                b.Append($"<g data-pie-label='1' data-mid='{N(l.Mid)}'><polyline points='{N(x)},{N(y)} {N(elbow)},{N(ys[i])} {N(tip)},{N(ys[i])}' fill='none' stroke='{l.Color}' stroke-width='2'/>");
                b.Append(Text(tip + (right ? 7 : -7), ys[i] + 6 * data.LabelScale, l.Text,
                    BarLabelFontSize, l.Color, right ? "start" : "end", data.LabelScale)).Append("</g>");
            }
        }
        b.Append(Text(cx, cy + 9 * data.LabelScale, data.Center, ChartTitleFontSize, "#20354d", "middle", data.LabelScale));
        b.Append("</g>");
        return End(data.Key, data.Title, b, width, height);
    }
}
