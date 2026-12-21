"""Read and validate user settings; render project templates without editing the package."""
import json
import re
import uuid
from pathlib import PurePosixPath

CHART_KEYS = ("daily", "monthly", "yearly", "monthlyLine", "heatmap", "longest", "streak")
TOP_KEYS = ("daily", "monthly", "longest", "streak")
FONT_NAMES = ("ChartTitleFontSize", "BarLabelFontSize", "BarValueFontSize", "LineLabelFontSize")
FONT_KEYS = ("title", "bar_label", "bar_value", "line_label")


def require(test, message):
    if not test:
        raise ValueError("config.json: " + message)


def relative_path(value):
    require(isinstance(value, str) and value and "\\" not in value and
            ":" not in value and not PurePosixPath(value).is_absolute() and
            all(part not in ("", ".", "..") for part in value.split("/")),
            f"必须使用安全的相对路径：{value!r}")


def load_config(path):
    c = json.loads(path.read_text(encoding="utf-8-sig"))
    try:
        ins, paths, charts = c["installer"], c["paths"], c["charts"]
        for k in ("default_project", "state_filename", "backup_prefix"):
            require(isinstance(ins[k], str) and bool(ins[k]), "installer." + k)
        for k in ("state_filename", "backup_prefix"):
            require(not re.search(r'[\\/:*?"<>|]', ins[k]) and ins[k] not in (".", ".."), "installer." + k)
        for k in ("rcl_root", "mine_page", "locale", "maui_project", "achievement_page",
                  "achievement_data", "time_picker", "time_dialog", "date_picker"):
            relative_path(paths[k])
        for k in ("mine_page_markup", "achievement_service", "achievement_interface"):
            relative_path(paths[k])
        require(isinstance(c["features"]["achievement_recalculate"], str) and
                c["features"]["achievement_recalculate"], "features.achievement_recalculate")
        require(isinstance(paths["chart_templates"], list) and len(paths["chart_templates"]) == 4,
                "chart_templates 需要四个模板")
        for item in paths["chart_templates"]:
            relative_path(item["source"])
            relative_path(item["target"])
        require(len({x["target"] for x in paths["chart_templates"]}) == 4, "模板目标重复")
        require(len({PurePosixPath(x["source"]).name for x in paths["chart_templates"]}) == 4 and
                {PurePosixPath(x["source"]).name for x in paths["chart_templates"]} ==
                {"WritingChartBuilder.cs", "WritingChartsPage.razor", "WritingChartsPage.razor.cs", "writingCharts.js"},
                "模板源文件名必须与内置模板一致")
        c["features"].setdefault("media_sort", "媒体库按添加时间或日记时间排序")
        c["features"].setdefault("diary_share_actions", "日记分享扩展与 Windows 本地图片截图修复")
        for k in ("charts", "calibration", "achievements", "time", "date", "frameworks", "screenshot_limit",
                  "media_sort", "diary_share_actions"):
            require(isinstance(c["features"][k], str) and c["features"][k], "features." + k)
        for k in ("title", "translation", "icon", "route", "anchor_title", "anchor_icon"):
            require(isinstance(charts["menu"][k], str) and charts["menu"][k], "charts.menu." + k)
        for route in [charts["menu"]["route"], *charts["menu"]["previous_routes"]]:
            require(isinstance(route, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", route), "route 只允许字母和数字")
        for key in charts["default_blacklist"]:
            uuid.UUID(key)
        layout = charts["layout"]
        for k in ("single_width", "overview_width", "line_plot_height"):
            require(type(layout[k]) is int and layout[k] > 0, "layout." + k)
        for k in ("overview_margin", "overview_gap", "line_axis_label_padding", "render_delay_ms"):
            require(type(layout[k]) is int and layout[k] >= 0, "layout." + k)
        require(layout["single_width"] >= 1200 and
                layout["overview_width"] > 2 * layout["overview_margin"] + layout["overview_gap"],
                "画布宽度或边距不合理")
        limits = charts["limits"]
        for k in ("font_min", "font_max", "font_step", "top_min", "top_max"):
            require(type(limits[k]) is int and limits[k] > 0, "limits." + k)
        require(limits["font_min"] <= limits["font_max"] <= 1000 and
                limits["top_min"] <= limits["top_max"] <= 1000, "limits 范围错误")
        charts.setdefault("blacklist_charts", {k: k in ("daily", "longest") for k in CHART_KEYS})
        for k in CHART_KEYS:
            require(type(charts["blacklist_charts"][k]) is bool, "blacklist_charts." + k)
            require(type(charts["enabled"][k]) is bool, "enabled." + k)
            for group in ("single_fonts", "overview_fonts"):
                for part in ("title", "label"):
                    n = charts[group][k][part]
                    require(type(n) is int and limits["font_min"] <= n <= limits["font_max"], f"{group}.{k}.{part} 超出字号范围")
            require(type(charts["overview_fonts"][k]["use_single"]) is bool, "use_single 必须为布尔值")
        for k in TOP_KEYS:
            n = charts["top_counts"][k]
            require(type(n) is int and limits["top_min"] <= n <= limits["top_max"], "top_counts." + k)
        require(type(charts["overview_title_percent"]) is int and
                limits["font_min"] <= charts["overview_title_percent"] <= limits["font_max"], "overview_title_percent")
        require(isinstance(charts["font_family"], str) and
                re.fullmatch(r"[\w ,.-]+", charts["font_family"]), "font_family 仅允许字体名称、空格、逗号、点和连字符")
        for k in ("preview_length", "search_result_limit", "image_stream_max_bytes"):
            require(type(charts[k]) is int and charts[k] > 0, "charts." + k)
        for k in FONT_KEYS:
            require(type(charts["base_font_sizes"][k]) is int and charts["base_font_sizes"][k] > 0,
                    "base_font_sizes." + k)
        for k in ("daily", "monthly", "yearly", "monthlyLine", "longest", "streak",
                  "text", "axis_text", "value_text", "muted_text", "axis", "background", "title"):
            require(re.fullmatch(r"#[0-9a-fA-F]{6}", charts["colors"][k]), "colors." + k)
        for k in ("old_max_bytes", "max_bytes"):
            require(type(c["screenshot"][k]) is int and c["screenshot"][k] > 0, "screenshot." + k)
        require(isinstance(c["screenshot"]["previous_max_bytes"], list) and
                all(type(n) is int and n > 0 for n in c["screenshot"]["previous_max_bytes"]), "previous_max_bytes")
        require(PurePosixPath(c["screenshot"]["filename"]).name == c["screenshot"]["filename"], "screenshot.filename")
        require(isinstance(c["achievements"]["items"], list) and
                isinstance(c["achievements"]["translations"], dict), "achievements")
        for x in c["achievements"]["items"]:
            require(all(k in x for k in ("Name", "Kind", "Description", "Steps")) and
                    type(x["Steps"]) is int and x["Steps"] > 0, "成就项格式错误")
        require(all(isinstance(k, str) and isinstance(v, str)
                    for k, v in c["achievements"]["translations"].items()), "translations")
        require(type(c["achievements"]["merge_other_kinds"]) is bool, "merge_other_kinds")
        legacy = c["achievements"]["legacy_word"]
        require(isinstance(legacy["name"], str) and type(legacy["steps"]) is int and legacy["steps"] > 0,
                "achievements.legacy_word")
        for k in ("mobile_landscape", "desktop_landscape"):
            require(type(c["pickers"][k]) is bool, "pickers." + k)
        require(re.fullmatch(r"TimeFormat\.Hr\d+", c["pickers"]["time_format"]), "pickers.time_format")
        for k in ("source_base", "source_windows", "source_os"):
            require(isinstance(c["frameworks"][k], str) and c["frameworks"][k], "frameworks." + k)
        require(isinstance(c["frameworks"]["targets"], list) and c["frameworks"]["targets"] and
                all(isinstance(x, str) and re.fullmatch(r"[\w.-]+", x) for x in c["frameworks"]["targets"]),
                "frameworks.targets")
        require(isinstance(c["publish"]["project_file"], str), "publish.project_file")
        for k in ("windows", "android"):
            p = c["publish"][k]
            require(isinstance(p["framework"], str) and isinstance(p["arguments"], list)
                    and all(isinstance(a, str) for a in p["arguments"]), "publish." + k)
        require(isinstance(c["publish"]["configuration"], str), "publish.configuration")
        for k in ("sdk_directory", "jdk_directory"):
            require(isinstance(c["publish"]["android"][k], str), "publish.android." + k)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"config.json 缺少字段或类型错误：{exc}") from exc
    return c


def cs_string(value):
    return json.dumps(value, ensure_ascii=True)


def once(text, pattern, replacement, description, flags=0):
    result, count = re.subn(pattern, lambda _: replacement, text, flags=flags)
    if count != 1:
        raise ValueError(f"模板结构变化：{description} 匹配 {count} 次")
    return result


def render_chart_template(name, data, config):
    if name not in ("WritingChartBuilder.cs", "WritingChartsPage.razor", "WritingChartsPage.razor.cs"):
        return data
    bom = data.startswith(b"\xef\xbb\xbf")
    s = data.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in s else "\n"
    ch = config["charts"]
    limits = ch["limits"]
    if name == "WritingChartsPage.razor":
        s = once(s, r'@page "/writingCharts"', '@page "/' + ch["menu"]["route"] + '"', "图表路由")
        s = once(s, r'I18n\.T\("Writing charts"\)', 'I18n.T(' + cs_string(ch["menu"]["title"]) + ')', "图表标题")
        s = s.replace('min="100" max="300" step="5"',
                      f'min="{limits["font_min"]}" max="{limits["font_max"]}" step="{limits["font_step"]}"')
        s = s.replace('100%–300%', f'{limits["font_min"]}%–{limits["font_max"]}%')
        s = s.replace('min="1" max="50"',
                      f'min="{limits["top_min"]}" max="{limits["top_max"]}"')
    elif name == "WritingChartBuilder.cs":
        s = s.replace('n is < 1 or > 50', f'n is < {limits["top_min"]} or > {limits["top_max"]}')
        s = s.replace('榜单数量必须在 1 到 50 之间。', f'榜单数量必须在 {limits["top_min"]} 到 {limits["top_max"]} 之间。')
        for k in TOP_KEYS:
            prop = k[0].upper()+k[1:]+"Top"
            s = once(s, rf'public int {prop} \{{ get; set; \}} = \d+;',
                     f'public int {prop} {{ get; set; }} = {ch["top_counts"][k]};', prop)
        for k in CHART_KEYS:
            prop = {"yearly":"YearlyLine"}.get(k, k[0].upper()+k[1:])
            s = once(s, rf'public bool {prop} \{{ get; set; \}} = (?:true|false);',
                     f'public bool {prop} {{ get; set; }} = {str(ch["enabled"][k]).lower()};', prop)
        layout = ch["layout"]
        s = s.replace("const int width = 1200;", f'const int width = {layout["single_width"]};')
        s = s.replace("Math.Max(1200, values.Count", f'Math.Max({layout["single_width"]}, values.Count')
        s = s.replace("const int plotHeight = 176;", f'const int plotHeight = {layout["line_plot_height"]};')
        s = s.replace("LineLabelFontSize * textScale + 20)", f'LineLabelFontSize * textScale + {layout["line_axis_label_padding"]})')
        s = s.replace("const int width = 2480, margin = 20, gap = 24;",
                      f'const int width = {layout["overview_width"]}, margin = {layout["overview_margin"]}, gap = {layout["overview_gap"]};')
        for name_, key in zip(FONT_NAMES, FONT_KEYS):
            s = once(s, rf'(private const int {name_} = )\d+;', 
                     f'private const int {name_} = {ch["base_font_sizes"][key]};', name_)
        original = {"daily":"#4b86c5", "monthly":"#51a49a", "yearly":"#4475bd",
                    "monthlyLine":"#c9854d", "longest":"#a384be", "streak":"#d28a7a",
                    "text":"#40516a", "axis_text":"#52647a", "value_text":"#243447",
                    "muted_text":"#697586", "axis":"#b7c7d9", "background":"#f7f9fc", "title":"#20354d"}
        s = once(s, re.escape("Microsoft YaHei,Noto Sans CJK SC,sans-serif"),
                 ch["font_family"], "图表字体")
        mapping = {v:ch["colors"][k] for k,v in original.items()}
        s = re.sub("|".join(map(re.escape, mapping)), lambda m: mapping[m.group()], s)
    else:
        s = s.replace('await Task.Delay(50);', f'await Task.Delay({ch["layout"]["render_delay_ms"]});')
        s = s.replace('is < 100 or > 300', f'is < {limits["font_min"]} or > {limits["font_max"]}')
        s = s.replace('100% 到 300%', f'{limits["font_min"]}% 到 {limits["font_max"]}%')
        s = once(s, r'    private static readonly string DefaultExcludedText = string\.Join\(.*?\r?\n    \}\);',
                 '    private static readonly string DefaultExcludedText = ' +
                 cs_string("\n".join(ch["default_blacklist"])) + ';', "黑名单", re.S)
        selected = ", ".join(cs_string(k) for k in CHART_KEYS if ch["blacklist_charts"][k])
        s = once(s, r'private HashSet<string> blacklistCharts = new\(StringComparer\.Ordinal\) \{[^\r\n]*\};',
                 'private HashSet<string> blacklistCharts = new(StringComparer.Ordinal) { ' + selected + ' };', "黑名单图表开关")
        fields = dict(zip(CHART_KEYS, ("daily", "monthly", "yearlyLine", "monthlyLine", "heatmap", "longest", "streak")))
        props = {k:v[0].upper()+v[1:] for k,v in fields.items()}
        boolean = lambda x: "true" if x else "false"
        s = once(s, r'    private bool daily = .*?streak = (?:true|false);',
                 nl.join(f'    private bool {fields[k]} = {boolean(ch["enabled"][k])};' for k in CHART_KEYS),
                 "图表开关", re.S)
        s = once(s, r'    private int dailyTop = .*?streakTop = \d+;',
                 nl.join(f'    private int {k}Top = {ch["top_counts"][k]};' for k in TOP_KEYS), "榜单数量", re.S)
        s = once(s, r'private int overviewTitlePercent = \d+;',
                 f'private int overviewTitlePercent = {ch["overview_title_percent"]};', "综合图标题")
        for group, field, typ in (("single_fonts","chartFonts","ChartFontSettings"),
                                  ("overview_fonts","overviewFonts","OverviewChartFontSettings")):
            entries = []
            for k in CHART_KEYS:
                f = ch[group][k]
                extra = f', UseSingle = {boolean(f["use_single"])}' if group == "overview_fonts" else ""
                entries.append(f'        ["{k}"] = new() {{ TitlePercent = {f["title"]}, LabelPercent = {f["label"]}{extra} }}')
            block = f'    private readonly Dictionary<string, {typ}> {field} = new()' + nl + '    {' + nl + (','+nl).join(entries) + nl + '    };'
            s = once(s, rf'    private readonly Dictionary<string, {typ}> {field} = new\(\).*?\r?\n    \}};',
                     block, field, re.S)
        def switch(group, part):
            return "key switch { " + ", ".join(f'"{k}" => {ch[group][k][part]}' for k in CHART_KEYS) + ", _ => 100 }"
        s = s.replace("stored?.TitlePercent ?? 100", "stored?.TitlePercent ?? (" + switch("single_fonts","title") + ")")
        s = s.replace("stored?.LabelPercent ?? 100", "stored?.LabelPercent ?? (" + switch("single_fonts","label") + ")")
        s = s.replace('key == "heatmap" ? 100 : 200', "(" + switch("overview_fonts","title") + ")")
        s = s.replace('key == "heatmap" ? 125 : 200', "(" + switch("overview_fonts","label") + ")")
        s = s.replace("value.UseSingle = false;", "value.UseSingle = " +
                      "key switch { " + ", ".join(f'"{k}" => {boolean(ch["overview_fonts"][k]["use_single"])}' for k in CHART_KEYS) + ", _ => false };")
        for k in CHART_KEYS:
            s = once(s, rf'public bool {props[k]} \{{ get; set; \}} = (?:true|false);',
                     f'public bool {props[k]} {{ get; set; }} = {boolean(ch["enabled"][k])};', k)
        for k in TOP_KEYS:
            p = k[0].upper()+k[1:]+"Top"
            s = once(s, rf'public int {p} \{{ get; set; \}} = \d+;',
                     f'public int {p} {{ get; set; }} = {ch["top_counts"][k]};', p)
        s = once(s, r'public int OverviewTitlePercent \{ get; set; \} = \d+;',
                 f'public int OverviewTitlePercent {{ get; set; }} = {ch["overview_title_percent"]};', "综合图默认字号")
        s = once(s, r'\.Take\(100\)', f'.Take({ch["search_result_limit"]})', "搜索条数")
        s = once(s, r'const int previewLength = 100;', f'const int previewLength = {ch["preview_length"]};', "摘要长度")
        size = f'{ch["image_stream_max_bytes"]:,}'.replace(",", "_")
        s = once(s, r'reference\.OpenReadStreamAsync\(100_000_000\)', f'reference.OpenReadStreamAsync({size})', "图表图片流上限")
    return (b"\xef\xbb\xbf" if bom else b"") + s.encode("utf-8")
