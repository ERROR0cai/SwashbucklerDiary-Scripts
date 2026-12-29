using System.Xml.Linq;
using SwashbucklerDiary.Rcl.Pages;
using B = SwashbucklerDiary.Rcl.Pages.WritingChartBuilder;

static void Check(bool value, string message)
{
    if (!value) throw new Exception(message);
}
var day = new DateOnly(2026, 1, 1);
B.Entry E(int offset, int words, string? mood, string? location, params string[] tags) =>
    new(Guid.NewGuid(), day.AddDays(offset), "标题", words, "")
    { Mood = mood, Location = location, Tags = tags };
var entries = new List<B.Entry> {
    E(0, 100, "开心", "家", "学习", "学习", "生活"),
    E(0, 200, "难过", "公司", "学习"),
    E(1, 300, null, "学校"),
    E(2, 400, "开心", null, "生活")
};
var opts = new B.Options {
    MoodExcluded = [new("难过", false)],
    LocationExcluded = [new("公司", true)],
    GroupLocations = true,
    LocationGroups = new() { ["家"] = "生活", ["学校"] = "生活" },
    TagExcluded = ["生活"],
    Excluded = [entries[0].Id],
    BlacklistCharts = ["daily"]
};
var pies = B.PieDefinitions(entries, entries.Skip(1).ToList(), opts);
var mood = pies.Single(p => p.Key == "mood").Slices;
Check(mood.Sum(s => s.Count) == 3, "忽视心情不计入基数");
Check(mood.Single(s => s.Name == "无").Count == 1, "无心情");
var loc = pies.Single(p => p.Key == "location").Slices;
Check(loc.Single(s => s.Name == "生活").Count == 2, "合并分类");
Check(loc.Single(s => s.Name == "无").Count == 2, "位置视为无");
opts.GroupLocations = false;
var rawLocations = B.PieDefinitions(entries, entries, opts).Single(p => p.Key == "location").Slices;
Check(rawLocations.Any(s => s.Name == "家") && !rawLocations.Any(s => s.Name == "生活"), "A 模式使用原位置");
opts.GroupLocations = true;
var groupedLocations = B.PieDefinitions(entries, entries, opts).Single(p => p.Key == "location").Slices;
Check(groupedLocations.Single(s => s.Name == "生活").Count == 2 &&
    !groupedLocations.Any(s => s.Name == "家"), "B 模式合并原位置");
var charts = B.Build(entries, opts);
Check(charts[0].Key == "basic" && charts.FindIndex(c => c.Key == "daily") > 0, "基础信息顺序");
Check(charts.Single(c => c.Key == "basic").Svg.Contains(">1,000<"), "基础信息默认无黑名单");
Check(charts.Single(c => c.Key == "tags").Svg.Contains("50.0%"), "标签每篇去重且分母为日记数");
foreach (var chart in charts) XDocument.Parse(chart.Svg);
var basicXml = XDocument.Parse(charts.Single(c => c.Key == "basic").Svg);
var basicTexts = basicXml.Descendants().Where(e => e.Name.LocalName == "text").ToList();
Check(int.Parse(basicTexts.Single(e => e.Value == "日记数").Attribute("font-size")!.Value) <
    int.Parse(basicTexts.Single(e => e.Value == "4").Attribute("font-size")!.Value), "基础信息数值字号大于小标题");
Check(!charts.Single(c => c.Key == "mood").Svg.Contains("拖动圆环"), "饼图无操作提示");
var unequal = B.Build(entries, opts, new Dictionary<string, B.FontScale> {
    ["mood"] = new(1, 1), ["location"] = new(3, 3)
});
var pairXml = XDocument.Parse(B.Overview(unequal, preserve: true).Svg);
var pieCells = pairXml.Root!.Elements().Where(e => e.Name.LocalName == "svg")
    .Where(e => e.Descendants().Any(d => d.Attribute("data-pie-layout") is not null)).ToList();
Check(pieCells.Count == 2 && pieCells[0].Attribute("viewBox")!.Value == pieCells[1].Attribute("viewBox")!.Value,
    "综合图饼图使用相同缩放画布");
var oldPie = System.Text.Json.JsonSerializer.Deserialize<B.PieData>(
    """{"Key":"mood","Title":"心情比例","Center":"心情比例","Slices":[{"Name":"happy","Count":1}]}""")!;
Check(oldPie.TitleScale == 1 && oldPie.LabelScale == 1, "旧饼图状态迁移");
var localized = new B.Options { MoodLabels = new() { ["开心"] = "快乐" } };
Check(B.PieDefinitions(entries, entries, localized)[0].Slices.Any(x => x.Name == "快乐"), "心情翻译");
var scaled = B.Build(entries, opts, new Dictionary<string, B.FontScale> {
    ["basic"] = new(2, 2), ["mood"] = new(2, 2), ["tags"] = new(2, 2)
});
Check(scaled.Single(c => c.Key == "mood").Svg.Contains("data-label-scale='2.000000'"), "饼图字号");
Check(scaled.Single(c => c.Key == "basic").Height > charts.Single(c => c.Key == "basic").Height, "基础信息字号");
var many = Enumerable.Range(0, 100).Select(i => E(i, 1, null, null,
    Enumerable.Range(0, 24).Where(t => i < (t < 12 ? 100 - t : 25 - t)).Select(t => "标签" + t).ToArray())).ToList();
var tagChart = B.Build(many, new B.Options()).Single(c => c.Key == "tags");
var tagXml = XDocument.Parse(tagChart.Svg);
var bars = tagXml.Descendants().Where(e => e.Name.LocalName == "rect" && e.Attribute("rx")?.Value == "5").ToList();
int Baseline(XElement bar) => int.Parse(bar.Attribute("y")!.Value) + int.Parse(bar.Attribute("height")!.Value);
var secondRow = bars.FirstOrDefault(bar => Baseline(bar) != Baseline(bars[0]));
Check(bars.Count == 24 && secondRow is not null && int.Parse(secondRow.Attribute("height")!.Value) < 60, "按行最大比例缩减高度");
// Tag rows use the minimum row count and each row spans the plot.
foreach (var (count, expectedRows) in new[] { (1, 1), (3, 1), (21, 1), (24, 2), (45, 2), (47, 3) })
{
    var input = new[] { E(0, 1, null, null, Enumerable.Range(0, count).Select(i => "标签" + i).ToArray()) }.ToList();
    var svg = XDocument.Parse(B.Build(input, new B.Options()).Single(c => c.Key == "tags").Svg);
    var rects = svg.Descendants().Where(e => e.Name.LocalName == "rect" && e.Attribute("rx")?.Value == "5").ToList();
    int canvasWidth = int.Parse(svg.Root!.Attribute("width")!.Value);
    var groups = rects.GroupBy(e => int.Parse(e.Attribute("y")!.Value) + int.Parse(e.Attribute("height")!.Value)).ToList();
    Check(rects.Count == count && groups.Count == expectedRows, $"标签使用最少行数 count={count} rects={rects.Count} rows={groups.Count} expected={expectedRows}");
    foreach (var group in groups)
    {
        int left = group.Min(e => int.Parse(e.Attribute("x")!.Value));
        int right = group.Max(e => int.Parse(e.Attribute("x")!.Value) + int.Parse(e.Attribute("width")!.Value));
        Check(left == 45 && right == canvasWidth - 35, "每行铺满");
    }
}
// Paired overview bars must use the same canvas height and thicken the shorter plot,
// including the preserve path used by the page to retain rotated pies.
var months = Enumerable.Range(1, 6).Select(m =>
    new B.Entry(Guid.NewGuid(), new DateOnly(2026, m, 1), "标题", 100 * m, "")).ToList();
var topCharts = B.Build(months, new B.Options { DailyTop = 3, MonthlyTop = 6 });
var topOverview = XDocument.Parse(B.Overview(topCharts, preserve: true).Svg);
var topCells = topOverview.Root!.Elements().Where(e => e.Name.LocalName == "svg" &&
    e.Descendants().Any(d => d.Attribute("fill")?.Value == "#4b86c5")).ToList();
Check(topCells.Count == 1, "找到单日综合图");
var dailyCell = topCells[0];
var monthlyCell = topOverview.Root!.Elements().Single(e => e.Name.LocalName == "svg" &&
    e.Descendants().Any(d => d.Attribute("fill")?.Value == "#51a49a"));
Check(dailyCell.Attribute("viewBox")!.Value == monthlyCell.Attribute("viewBox")!.Value &&
    dailyCell.Attribute("height")!.Value == monthlyCell.Attribute("height")!.Value, "配对柱图等高");
var dailyBar = dailyCell.Descendants().First(d => d.Name.LocalName == "rect" && d.Attribute("fill")?.Value == "#4b86c5");
var singleDailyBar = XDocument.Parse(topCharts.Single(c => c.Key == "daily").Svg).Descendants()
    .First(d => d.Name.LocalName == "rect" && d.Attribute("fill")?.Value == "#4b86c5");
Check(double.Parse(dailyBar.Attribute("height")!.Value) > double.Parse(singleDailyBar.Attribute("height")!.Value),
    "较矮柱图自动加粗");
var fontPairs = B.Build(months, new B.Options { DailyTop = 3, MonthlyTop = 3 },
    new Dictionary<string, B.FontScale> { ["daily"] = new(1, 1), ["monthly"] = new(3, 2) });
var sameCountOverview = XDocument.Parse(B.Overview(fontPairs, preserve: true).Svg);
var sameCells = sameCountOverview.Root!.Elements().Where(e => e.Name.LocalName == "svg" &&
    e.Descendants().Any(d => d.Attribute("fill")?.Value is "#4b86c5" or "#51a49a")).ToList();
Check(sameCells.Count == 2 && sameCells[0].Attribute("viewBox")!.Value == sameCells[1].Attribute("viewBox")!.Value,
    "相同数量不同字号的柱图等高");
var dated = B.Overview(charts, dateRange: "2026-01-01 至 2026-01-03");
Check(dated.Svg.Contains("2026-01-01 至 2026-01-03"), "综合图日期范围");
var rotated = B.Pie(pies[0], 45);
Check(rotated.Svg != B.Pie(pies[0], 0).Svg, "饼图旋转改变状态");
var overview = B.Overview(charts.Select(c => c.Key == rotated.Key ? rotated : c).ToList(), preserve: true);
string inner = rotated.Svg[(rotated.Svg.IndexOf('>') + 1)..rotated.Svg.LastIndexOf("</svg>", StringComparison.Ordinal)];
Check(overview.Svg.Contains(inner), "综合图保留旋转后的饼图");
XDocument.Parse(overview.Svg);
var thresholdPie = new B.PieData("mood", "心情比例", "心情比例",
    [new("常见", 98), new("少见", 1), new("边界", 1)]);
int LabelCount(B.PieData p) => XDocument.Parse(B.Pie(p, 45).Svg).Descendants()
    .Count(e => e.Attribute("data-pie-label") is not null);
Check(LabelCount(thresholdPie) == 1, "默认 2% 隐藏小标签");
Check(LabelCount(thresholdPie with { MinLabelPercent = 1 }) == 3, "阈值包含边界");
Check(LabelCount(thresholdPie with { MinLabelPercent = 0 }) == 3, "零阈值显示全部");
Check(XDocument.Parse(B.Pie(thresholdPie, 0).Svg).Descendants()
    .Count(e => e.Attribute("data-pie-slice") is not null) == 3, "隐藏标签保留扇区");
Check(oldPie.MinLabelPercent == 2, "旧饼图默认阈值");
var thresholdOptions = new B.Options { PieLabelMinPercent = 0.5 };
Check(B.PieDefinitions(entries, entries, thresholdOptions).All(p => p.MinLabelPercent == 0.5),
    "心情与位置共用阈值");
var allMissing = B.Pie(new("mood", "心情比例", "心情比例", []), 0);
XDocument.Parse(allMissing.Svg);
if (Environment.GetEnvironmentVariable("CHART_TEST_OUTPUT") is { } output)
    File.WriteAllText(output, B.Pie(pies[0], 0).Svg);
Console.WriteLine("统计图表测试通过");

namespace SwashbucklerDiary.Shared
{
    public class DiaryModel
    {
        public Guid Id { get; set; }
        public DateTime CreateTime { get; set; }
        public bool Template { get; set; }
        public string? Title { get; set; }
        public string? Content { get; set; }
        public string? Mood { get; set; }
        public string? Location { get; set; }
        public List<TagModel>? Tags { get; set; }
    }
    public class TagModel { public string? Name { get; set; } }
}
namespace SwashbucklerDiary.Rcl.Extensions
{
    public static class Extensions
    {
        public static int GetWordCount(this SwashbucklerDiary.Shared.DiaryModel d) => d.Content?.Length ?? 0;
    }
}
