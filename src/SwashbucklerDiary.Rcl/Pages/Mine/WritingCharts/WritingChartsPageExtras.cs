using System.Globalization;
using System.Text.Json;
using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;
using SwashbucklerDiary.Rcl.Essentials;

namespace SwashbucklerDiary.Rcl.Pages;

public partial class WritingChartsPage
{
    private const string ExtraSettingsKey = "writing-chart-extra-settings-v1";
    private static readonly (string Key, string Name)[] ExtraCharts = [
        ("basic", "基础信息"), ("mood", "心情比例"), ("location", "位置比例"), ("tags", "标签比例")
    ];
    private bool basic = true, mood = true, location = true, tags = true, groupLocations;
    private ExtraSettings extra = new();
    private string blacklistKind = "mood", blacklistInput = "";
    private readonly Dictionary<string, string> moodLabels = new(StringComparer.Ordinal) {
        ["ultraviolet"]="紫外线", ["windy"]="风", ["angry"]="生气", ["confused"]="困惑",
        ["cool"]="得意", ["cry"]="哭泣", ["dead"]="难受", ["devil"]="嘿嘿",
        ["excited"]="激动", ["frown"]="担忧", ["happy"]="开心", ["kiss"]="亲亲",
        ["lol"]="大笑", ["neutral"]="无感", ["poop"]="糟糕", ["sad"]="伤心",
        ["sick"]="病了", ["tongue"]="好吃", ["wink"]="眨眼"
    };
    private string newCategory = "", selectedCategory = "", bulkMode = "ignore";
    private HashSet<string> categorySelection = new(StringComparer.Ordinal);
    private Dictionary<string, bool> blacklistSelection = new(StringComparer.Ordinal);
    private int extraSlot = 1, locationSlot = 1;
    private ElementReference chartRoot;
    private IJSObjectReference? chartModule;
    private DotNetObjectReference<WritingChartsPage>? self;
    private List<Frame> images = [];
    private string? overviewSvg;
    private string? dateRange;
    private string? previewChartSvg;
    private string? previewId;
    private string? previewError;
    private bool previewNeedsInit;
    private string PreviewChartUrl => "data:image/svg+xml;base64," +
        Convert.ToBase64String(System.Text.Encoding.UTF8.GetBytes(previewChartSvg ?? ""));

    private void OpenChartPreview(string? svg)
    {
        if (busy || string.IsNullOrEmpty(svg)) return;
        previewChartSvg = svg;
        previewId = "chart-preview-" + Guid.NewGuid().ToString("N");
        previewError = null;
        previewNeedsInit = true;
    }

    private void PreviewKeyDown(Microsoft.AspNetCore.Components.Web.KeyboardEventArgs e, string svg)
    {
        if (e.Key is "Enter" or " ") OpenChartPreview(svg);
    }

    private async Task InitializeChartPreview()
    {
        if (!previewNeedsInit || previewChartSvg is null || previewId is not { } id) return;
        previewNeedsInit = false;
        try
        {
            var module = await ChartModule();
            bool initialized = await module.InvokeAsync<bool>("initChartPreview", id);
            if (previewId != id) return;
            previewError = initialized ? null : "缩放组件未能加载，请关闭预览后重试。";
            await InvokeAsync(StateHasChanged);
        }
        catch (JSException ex)
        {
            if (previewId != id) return;
            previewError = "图表缩放初始化失败：" + ex.Message;
            await InvokeAsync(StateHasChanged);
        }
    }

    private async Task PreviewVisibleChanged(bool visible)
    {
        if (visible) return;
        string? id = previewId;
        previewId = null;
        previewChartSvg = null;
        previewError = null;
        previewNeedsInit = false;
        if (chartModule is not null && id is not null)
        {
            try { await chartModule.InvokeVoidAsync("disposeChartPreview", id); }
            catch (JSDisconnectedException) { }
        }
    }

    private Task SavePreviewChart() => previewChartSvg is null
        ? Task.CompletedTask : SaveSvg(previewChartSvg, "chart");


    internal sealed class LocationPreset
    {
        public List<string> Categories { get; set; } = [];
        public Dictionary<string, string> Groups { get; set; } = new(StringComparer.Ordinal);
    }

    internal sealed class ExtraSettings
    {
        public Dictionary<string, List<WritingChartBuilder.Exclusion>> Lists { get; set; } = new()
        {
            ["mood"] = [], ["location"] = [], ["tags"] = []
        };
        public Dictionary<string, Dictionary<int, List<WritingChartBuilder.Exclusion>>> Slots { get; set; } = new()
        {
            ["mood"] = new(), ["location"] = new(), ["tags"] = new()
        };
        public Dictionary<string, string> Groups { get; set; } = new(StringComparer.Ordinal);
        public List<string> Categories { get; set; } = [];
        public Dictionary<int, LocationPreset> LocationSlots { get; set; } = new();
        public double PieLabelMinPercent { get; set; } = 2;
        public bool ExcludeOtherCategoryLocations { get; set; } = true;
        public Dictionary<string, ChartFontSettings> SingleFonts { get; set; } =
            ExtraCharts.ToDictionary(x => x.Key, _ => new ChartFontSettings());
        public Dictionary<string, OverviewChartFontSettings> OverviewFonts { get; set; } =
            ExtraCharts.ToDictionary(x => x.Key, x => DefaultExtraOverviewFont(x.Key));
        public int FontDefaultsVersion { get; set; }
        public bool GroupLocations { get; set; }
        public bool Basic { get; set; } = true;
        public bool Mood { get; set; } = true;
        public bool Location { get; set; } = true;
        public bool Tags { get; set; } = true;
    }

    internal sealed record BarPoint(string Label, long Value);
    internal sealed class BarLayout
    {
        public List<BarPoint> Rows { get; set; } = [];
        public string Color { get; set; } = "";
        public bool LongTitles { get; set; }
        public string Unit { get; set; } = "字";
        public double TitleScale { get; set; } = 1;
        public double LabelScale { get; set; } = 1;
        public int[] RowHeights { get; set; } = [];
    }

    internal sealed class Frame
    {
        public string Key { get; set; } = "";
        public string Title { get; set; } = "";
        public string Svg { get; set; } = "";
        public string OverviewSvg { get; set; } = "";
        public int Width { get; set; }
        public int Height { get; set; }
        public int OverviewWidth { get; set; }
        public int OverviewHeight { get; set; }
        public WritingChartBuilder.PieData? Pie { get; set; }
        public WritingChartBuilder.PieData? OverviewPie { get; set; }
        public double Rotation { get; set; }
        public BarLayout? OverviewBars { get; set; }
        [System.Text.Json.Serialization.JsonIgnore]
        public string Preview => "data:image/svg+xml;base64," +
            Convert.ToBase64String(System.Text.Encoding.UTF8.GetBytes(Svg));
        public WritingChartBuilder.Chart AsChart(bool overview = false)
        {
            var chart = new WritingChartBuilder.Chart(Key, Title, overview ? OverviewSvg : Svg,
                overview ? OverviewWidth : Width, overview ? OverviewHeight : Height);
            if (!overview || OverviewBars is not { } bars) return chart;
            return chart with
            {
                BarRows = bars.Rows.Select(r => (r.Label, r.Value)).ToList(),
                BarColor = bars.Color, LongTitles = bars.LongTitles, BarUnit = bars.Unit,
                TitleScale = bars.TitleScale, LabelScale = bars.LabelScale, RowHeights = bars.RowHeights
            };
        }

        public static BarLayout? CaptureBars(WritingChartBuilder.Chart chart) => chart.BarRows is null ? null : new()
        {
            Rows = chart.BarRows.Select(r => new BarPoint(r.Label, r.Value)).ToList(),
            Color = chart.BarColor, LongTitles = chart.LongTitles, Unit = chart.BarUnit,
            TitleScale = chart.TitleScale, LabelScale = chart.LabelScale, RowHeights = chart.RowHeights ?? []
        };
    }

    internal sealed class ResultState
    {
        public List<Frame> Frames { get; set; } = [];
        public string? OverviewSvg { get; set; }
        public string? DateRange { get; set; }
    }

    private async Task<IJSObjectReference> ChartModule() =>
        chartModule ??= await JS.InvokeAsync<IJSObjectReference>("import",
            "./_content/SwashbucklerDiary.Rcl/js/writingCharts.js");

    private async Task InitializeChartExtras()
    {
        try
        {
            var translations = await StaticWebAssets.ReadRclJsonAsync<Dictionary<string, string>>("i18n/zh-CN.json");
            foreach (var pair in translations) moodLabels[pair.Key] = pair.Value;
        }
        catch (Exception) { /* Keep the built-in Chinese mood names if the asset is unavailable. */ }
        var saved = await JS.InvokeAsync<string?>("localStorage.getItem", ExtraSettingsKey);
        if (saved is not null)
        {
            extra = JsonSerializer.Deserialize<ExtraSettings>(saved) ?? new();
            foreach (string key in new[] { "mood", "location", "tags" })
            {
                if (!extra.Lists.ContainsKey(key)) extra.Lists[key] = [];
                if (!extra.Slots.ContainsKey(key)) extra.Slots[key] = new();
            }
            foreach (var chart in ExtraCharts)
            {
                if (!extra.SingleFonts.ContainsKey(chart.Key)) extra.SingleFonts[chart.Key] = new();
                if (!extra.OverviewFonts.ContainsKey(chart.Key))
                    extra.OverviewFonts[chart.Key] = DefaultExtraOverviewFont(chart.Key);
                else if (extra.FontDefaultsVersion == 0 && chart.Key is "basic" or "tags")
                {
                    // Migrate the previous default, retaining other saved values.
                    var font = extra.OverviewFonts[chart.Key];
                    if (font.TitlePercent == 200) font.TitlePercent = 100;
                    if (font.LabelPercent == 200) font.LabelPercent = 100;
                }
            }
            extra.FontDefaultsVersion = 1;
            extra.Categories = extra.Categories.Concat(extra.Groups.Values).Distinct(StringComparer.Ordinal).ToList();
            basic = extra.Basic; mood = extra.Mood; location = extra.Location;
            tags = extra.Tags; groupLocations = extra.GroupLocations;
        }
        LoadBlacklistSelection();
        if (extra.Categories.Count > 0) SelectCategory(extra.Categories[0]);
        var module = await ChartModule();
        self = DotNetObjectReference.Create(this);
        await module.InvokeVoidAsync("bindPieRotation", chartRoot, self);
        try
        {
            string? result = await module.InvokeAsync<string?>("loadChartState");
            if (result is not null && JsonSerializer.Deserialize<ResultState>(result) is { } state)
            {
                images = state.Frames ?? [];
                overviewSvg = state.OverviewSvg;
                dateRange = state.DateRange;
                // Upgrade saved v8 pie previews and their interaction metadata.
                bool upgraded = false;
                foreach (var frame in images.Where(f => f.Pie is not null))
                {
                    var pie = frame.Pie!;
                    if (pie.Key == "mood")
                        pie = pie with { Slices = pie.Slices.Select(x => x with { Name = moodLabels.GetValueOrDefault(x.Name, x.Name) }).ToList() };
                    frame.Pie = pie;
                    frame.OverviewPie ??= pie;
                    var single = WritingChartBuilder.Pie(pie, frame.Rotation);
                    var overview = WritingChartBuilder.Pie(frame.OverviewPie, frame.Rotation);
                    if (frame.Svg != single.Svg || frame.OverviewSvg != overview.Svg) upgraded = true;
                    frame.Svg = single.Svg; frame.Width = single.Width; frame.Height = single.Height;
                    frame.OverviewSvg = overview.Svg; frame.OverviewWidth = overview.Width; frame.OverviewHeight = overview.Height;
                }
                if (upgraded) { overviewSvg = null; await PersistResults(); }
            }
        }
        catch (JSException ex) { error = "读取上次图片失败：" + ex.Message; }
    }

    private async Task ExtraChanged()
    {
        extra.FontDefaultsVersion = 1;
        extra.Basic = basic; extra.Mood = mood; extra.Location = location;
        extra.Tags = tags; extra.GroupLocations = groupLocations;
        try { await JS.InvokeVoidAsync("localStorage.setItem", ExtraSettingsKey, JsonSerializer.Serialize(extra)); }
        catch (JSException ex) { error = "保存设置失败：" + ex.Message; }
    }

    private IEnumerable<string> KnownNames(string kind) => (kind switch
    {
        "mood" => diaries.Select(d => d.Mood ?? ""),
        "location" => diaries.Select(d => d.Location ?? ""),
        _ => diaries.SelectMany(d => d.Tags)
    }).Where(s => !string.IsNullOrWhiteSpace(s)).Select(s => s.Trim())
        .Distinct(StringComparer.Ordinal).OrderBy(s => s, StringComparer.Ordinal);

    private void ChangeBlacklistKind(ChangeEventArgs e)
    {
        blacklistKind = e.Value?.ToString() ?? "mood";
        blacklistInput = ""; extraSlot = 1;
        LoadBlacklistSelection();
    }

    private void StageBlacklistName()
    {
        string name = blacklistInput.Trim();
        if (name.Length == 0) return;
        blacklistSelection.TryAdd(name, blacklistKind != "tags" && bulkMode == "missing");
        blacklistInput = "";
    }

    private async Task SaveExtraSlot()
    {
        if (extraSlot is < 1 or > 10) return;
        var slots = extra.Slots[blacklistKind];
        if (slots.ContainsKey(extraSlot) &&
            !await JS.InvokeAsync<bool>("confirm", $"覆盖 {extraSlot} 号预设吗？")) return;
        slots[extraSlot] = [.. extra.Lists[blacklistKind]];
        await ExtraChanged();
    }

    private async Task LoadExtraSlot()
    {
        if (!extra.Slots[blacklistKind].TryGetValue(extraSlot, out var list))
        { error = "此预设槽位尚未保存。"; return; }
        if (extra.Lists[blacklistKind].Count > 0 &&
            !await JS.InvokeAsync<bool>("confirm", "载入将替换当前名单，确定继续吗？")) return;
        extra.Lists[blacklistKind] = [.. list];
        LoadBlacklistSelection();
        await ExtraChanged();
    }

    private string DisplayName(string kind, string name) =>
        kind == "mood" ? moodLabels.GetValueOrDefault(name, name) : name;

    private void LoadBlacklistSelection() =>
        blacklistSelection = extra.Lists[blacklistKind].ToDictionary(x => x.Name, x => x.AsMissing, StringComparer.Ordinal);

    private IEnumerable<string> BlacklistNames =>
        KnownNames(blacklistKind).Concat(extra.Lists[blacklistKind].Select(x => x.Name))
            .Distinct(StringComparer.Ordinal).OrderBy(x => DisplayName(blacklistKind, x), StringComparer.Ordinal);

    private void ToggleBlacklist(string name, ChangeEventArgs e)
    {
        if (e.Value is true) blacklistSelection.TryAdd(name, false);
        else blacklistSelection.Remove(name);
    }

    private void SelectAllBlacklist()
    {
        foreach (var name in BlacklistNames) blacklistSelection.TryAdd(name, false);
    }

    private void SetBulkMode()
    {
        foreach (var name in blacklistSelection.Keys.ToArray()) blacklistSelection[name] = bulkMode == "missing";
    }

    private void SetItemMode(string name, ChangeEventArgs e)
    {
        if (blacklistSelection.ContainsKey(name)) blacklistSelection[name] = e.Value?.ToString() == "missing";
    }

    private async Task ApplyBlacklistSelection()
    {
        extra.Lists[blacklistKind] = blacklistSelection.Select(x =>
            new WritingChartBuilder.Exclusion(x.Key, blacklistKind != "tags" && x.Value)).ToList();
        await ExtraChanged();
    }

    private async Task ChangeLocationMode(ChangeEventArgs e)
    {
        groupLocations = string.Equals(e.Value?.ToString(), "B", StringComparison.Ordinal);
        await ExtraChanged();
    }

    private async Task ChangePieThreshold(ChangeEventArgs e)
    {
        if (!double.TryParse(e.Value?.ToString(), NumberStyles.Float, CultureInfo.InvariantCulture, out double value) ||
            !double.IsFinite(value) || value < 0 || value > 100)
        {
            error = "饼图标签显示下限须为 0% 到 100%。";
            return;
        }
        error = null;
        extra.PieLabelMinPercent = value;
        await ExtraChanged();
    }

    private async Task SaveLocationSlot()
    {
        if (locationSlot is < 1 or > 10) return;
        if (extra.LocationSlots.ContainsKey(locationSlot) &&
            !await JS.InvokeAsync<bool>("confirm", $"覆盖位置归纳 {locationSlot} 号预设吗？")) return;
        extra.LocationSlots[locationSlot] = new LocationPreset
        {
            Categories = [.. extra.Categories],
            Groups = new(extra.Groups, StringComparer.Ordinal)
        };
        await ExtraChanged();
    }

    private async Task LoadLocationSlot()
    {
        if (!extra.LocationSlots.TryGetValue(locationSlot, out var preset))
        {
            error = "该位置归纳槽位尚未保存。";
            return;
        }
        if ((extra.Categories.Count > 0 || extra.Groups.Count > 0) &&
            !await JS.InvokeAsync<bool>("confirm", "载入预设会替换当前位置归纳，继续吗？")) return;
        extra.Categories = [.. preset.Categories];
        extra.Groups = new(preset.Groups, StringComparer.Ordinal);
        SelectCategory(extra.Categories.FirstOrDefault() ?? "");
        error = null;
        await ExtraChanged();
    }

    private async Task AddCategory()
    {
        string name = newCategory.Trim();
        if (name.Length == 0) return;
        if (!extra.Categories.Contains(name, StringComparer.Ordinal)) extra.Categories.Add(name);
        newCategory = "";
        SelectCategory(name);
        await ExtraChanged();
    }

    private void SelectCategory(string name)
    {
        selectedCategory = name;
        categorySelection = extra.Groups.Where(x => x.Value == name).Select(x => x.Key).ToHashSet(StringComparer.Ordinal);
    }

    private void ChangeCategory(ChangeEventArgs e) => SelectCategory(e.Value?.ToString() ?? "");

    private async Task ToggleLocation(string name, ChangeEventArgs e)
    {
        if (e.Value is true) categorySelection.Add(name);
        else categorySelection.Remove(name);
        await ApplyCategory();
    }

    private IEnumerable<string> CategoryLocations =>
        KnownNames("location").Concat(extra.Groups.Keys).Distinct(StringComparer.Ordinal)
            .Where(name => !extra.ExcludeOtherCategoryLocations ||
                !extra.Groups.TryGetValue(name, out var group) ||
                string.IsNullOrEmpty(group) || group == selectedCategory)
            .OrderBy(x => x, StringComparer.Ordinal);

    private async Task ApplyCategory()
    {
        if (selectedCategory.Length == 0) return;
        foreach (var key in extra.Groups.Where(x => x.Value == selectedCategory && !categorySelection.Contains(x.Key)).Select(x => x.Key).ToArray())
            extra.Groups.Remove(key);
        foreach (var name in categorySelection) extra.Groups[name] = selectedCategory;
        await ExtraChanged();
    }

    private async Task DeleteCategory()
    {
        if (selectedCategory.Length == 0 || !await JS.InvokeAsync<bool>("confirm", "删除类别并恢复其位置原名吗？")) return;
        foreach (var key in extra.Groups.Where(x => x.Value == selectedCategory).Select(x => x.Key).ToArray())
            extra.Groups.Remove(key);
        extra.Categories.Remove(selectedCategory);
        SelectCategory("");
        await ExtraChanged();
    }

    private void ApplyExtras(WritingChartBuilder.Options options)
    {
        options.Basic = basic; options.Mood = mood; options.Location = location; options.Tags = tags;
        options.GroupLocations = groupLocations;
        options.PieLabelMinPercent = extra.PieLabelMinPercent;
        options.MoodExcluded = extra.Lists["mood"];
        options.LocationExcluded = extra.Lists["location"];
        options.TagExcluded = extra.Lists["tags"].Select(x => x.Name).ToHashSet(StringComparer.Ordinal);
        options.LocationGroups = extra.Groups
            .Where(p => !string.IsNullOrWhiteSpace(p.Key) && !string.IsNullOrWhiteSpace(p.Value))
            .GroupBy(p => p.Key.Trim(), StringComparer.Ordinal)
            .ToDictionary(g => g.Key, g => g.Last().Value.Trim(), StringComparer.Ordinal);
        options.MoodLabels = moodLabels;
    }

    private static OverviewChartFontSettings DefaultExtraOverviewFont(string key) => new()
    {
        TitlePercent = key is "basic" or "tags" ? 100 : 200,
        LabelPercent = key is "basic" or "tags" ? 100 : 200,
        UseSingle = false
    };

    private void ResetExtraFonts()
    {
        foreach (var chart in ExtraCharts)
        {
            extra.SingleFonts[chart.Key] = new();
            extra.OverviewFonts[chart.Key] = DefaultExtraOverviewFont(chart.Key);
        }
    }

    private async Task FontSettingsChanged()
    {
        await SettingsChanged();
        await ExtraChanged();
    }

    private async Task PersistResults()
    {
        var module = await ChartModule();
        await module.InvokeVoidAsync("saveChartState",
            JsonSerializer.Serialize(new ResultState { Frames = images, OverviewSvg = overviewSvg, DateRange = dateRange }));
    }

    private async Task Generate()
    {
        if (busy) return;
        busy = true; error = null;
        await InvokeAsync(StateHasChanged);
        await Task.Delay(50);
        try
        {
            if (!double.IsFinite(extra.PieLabelMinPercent) || extra.PieLabelMinPercent is < 0 or > 100)
                throw new ArgumentException("饼图标签显示下限须为 0% 到 100%。");
            if (overviewTitlePercent is < 100 or > 300 || chartFonts.Values.Any(f =>
                f.TitlePercent is < 100 or > 300 || f.LabelPercent is < 100 or > 300) ||
                overviewFonts.Values.Concat(extra.OverviewFonts.Values).Any(f => !f.UseSingle &&
                    (f.TitlePercent is < 100 or > 300 || f.LabelPercent is < 100 or > 300)) ||
                extra.SingleFonts.Values.Any(f => f.TitlePercent is < 100 or > 300 || f.LabelPercent is < 100 or > 300))
                throw new ArgumentException("图表标题和标签字号须在 100% 到 300% 之间。");
            diaries = WritingChartBuilder.Read(await DiaryService.QueryDiariesAsync());
            var options = new WritingChartBuilder.Options
            {
                Start = ParseDate(startText), End = ParseDate(endText),
                MonthlyYear = ParseYear(monthlyYearText), HeatmapYear = ParseYear(heatmapYearText),
                DailyTop = dailyTop, MonthlyTop = monthlyTop, LongestTop = longestTop, StreakTop = streakTop,
                Daily = daily, Monthly = monthly, YearlyLine = yearlyLine, MonthlyLine = monthlyLine,
                Heatmap = heatmap, Longest = longest, Streak = streak,
                Excluded = ParseIds(excludedText), BlacklistCharts = new(blacklistCharts, StringComparer.Ordinal)
            };
            ApplyExtras(options);
            var fonts = chartFonts.ToDictionary(x => x.Key, x =>
                new WritingChartBuilder.FontScale(x.Value.TitlePercent / 100d, x.Value.LabelPercent / 100d));
            foreach (var chart in ExtraCharts)
            {
                var f = extra.SingleFonts[chart.Key];
                fonts[chart.Key] = new(f.TitlePercent / 100d, f.LabelPercent / 100d);
            }
            var charts = WritingChartBuilder.Build(diaries, options, fonts);
            if (charts.Count == 0) throw new ArgumentException("请至少开启一张图。");
            var overviewChartFonts = overviewFonts.ToDictionary(x => x.Key, x =>
                x.Value.UseSingle ? fonts[x.Key] :
                new WritingChartBuilder.FontScale(x.Value.TitlePercent / 100d, x.Value.LabelPercent / 100d));
            foreach (var chart in ExtraCharts)
            {
                var f = extra.OverviewFonts[chart.Key];
                overviewChartFonts[chart.Key] = f.UseSingle ? fonts[chart.Key] : new(f.TitlePercent / 100d, f.LabelPercent / 100d);
            }
            var overviewCharts = WritingChartBuilder.Build(diaries, options, overviewChartFonts)
                .ToDictionary(c => c.Key);
            var full = diaries.Where(d => (options.Start is null || d.Day >= options.Start) &&
                (options.End is null || d.Day <= options.End)).ToList();
            var filtered = full.Where(d => !options.Excluded.Contains(d.Id)).ToList();
            var pies = WritingChartBuilder.PieDefinitions(full, filtered, options).ToDictionary(p => p.Key);
            var frames = charts.Select(c => new Frame
            {
                Key = c.Key, Title = c.Title, Svg = c.Svg, Width = c.Width, Height = c.Height,
                OverviewSvg = overviewCharts[c.Key].Svg, OverviewWidth = overviewCharts[c.Key].Width,
                OverviewHeight = overviewCharts[c.Key].Height,
                OverviewBars = Frame.CaptureBars(overviewCharts[c.Key]),
                Pie = pies.TryGetValue(c.Key, out var p) ? p with { TitleScale = fonts[c.Key].Title, LabelScale = fonts[c.Key].Label } : null,
                OverviewPie = pies.TryGetValue(c.Key, out var op) ? op with { TitleScale = overviewChartFonts[c.Key].Title, LabelScale = overviewChartFonts[c.Key].Label } : null
            }).ToList();
            await SettingsChanged();
            await ExtraChanged();
            dateRange = $"{options.Start ?? full.Min(d => d.Day):yyyy-MM-dd} 至 {options.End ?? full.Max(d => d.Day):yyyy-MM-dd}";
            images = frames; overviewSvg = null;
            await PersistResults();
        }
        catch (Exception ex) { error = "生成或保存图片状态失败：" + ex.Message; }
        finally { busy = false; await InvokeAsync(StateHasChanged); }
    }

    [JSInvokable]
    public async Task RotatePie(string key, double angle)
    {
        if (busy || !double.IsFinite(angle)) return;
        var frame = images.FirstOrDefault(f => f.Key == key);
        if (frame?.Pie is null) return;
        frame.Rotation = ((angle % 360) + 360) % 360;
        var chart = WritingChartBuilder.Pie(frame.Pie, frame.Rotation);
        frame.Svg = chart.Svg;
        frame.OverviewSvg = WritingChartBuilder.Pie(frame.OverviewPie ?? frame.Pie, frame.Rotation).Svg;
        overviewSvg = null;
        try { await PersistResults(); }
        catch (JSException ex) { error = "保存旋转状态失败：" + ex.Message; }
        await InvokeAsync(StateHasChanged);
    }

    private async Task GenerateOverview()
    {
        if (busy || images.Count == 0) return;
        if (images.Any(f => (f.Key is "daily" or "monthly" or "longest" or "streak") && f.OverviewBars is null))
        {
            error = "旧图片缺少柱状图布局数据，请先重新生成单图，再生成综合概览。";
            return;
        }
        busy = true; error = null;
        await InvokeAsync(StateHasChanged);
        await Task.Delay(50);
        try
        {
            overviewSvg = WritingChartBuilder.Overview(images.Select(f => f.AsChart(true)).ToList(),
                overviewTitlePercent / 100d, preserve: true, dateRange: dateRange ?? "日期范围未记录").Svg;
            await PersistResults();
        }
        catch (Exception ex) { error = "生成综合概览失败：" + ex.Message; }
        finally { busy = false; await InvokeAsync(StateHasChanged); }
    }

    private string OverviewPreview => "data:image/svg+xml;base64," +
        Convert.ToBase64String(System.Text.Encoding.UTF8.GetBytes(overviewSvg ?? ""));

    private async Task SaveSvg(string svg, string key)
    {
        if (busy) return;
        try
        {
            if (!await PlatformIntegration.TryStorageWritePermission()) return;
            var module = await ChartModule();
            await using var reference = await module.InvokeAsync<IJSStreamReference>("renderPng", svg);
            await using var stream = await reference.OpenReadStreamAsync(100_000_000);
            string name = $"{key}_{DateTime.Now:yyyyMMdd_HHmmss}.png";
            string path = await AppFileSystem.CreateTempFileAsync(name, stream);
            if (await PlatformIntegration.SaveFileAsync(name, path))
                await AlertService.SuccessAsync("图片已保存");
        }
        catch (Exception ex) { error = "保存失败：" + ex.Message; }
    }

    protected override async ValueTask DisposeAsyncCore()
    {
        try
        {
            if (chartModule is not null)
            {
                if (previewId is not null)
                    await chartModule.InvokeVoidAsync("disposeChartPreview", previewId);
                await chartModule.InvokeVoidAsync("unbindPieRotation", chartRoot);
                await chartModule.DisposeAsync();
            }
        }
        finally
        {
            self?.Dispose();
            await base.DisposeAsyncCore();
        }
    }
}
