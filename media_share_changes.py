"""Small, checked edits for media sorting and diary sharing actions (SQLite)."""
from pathlib import Path
import re

RCL = "src/SwashbucklerDiary.Rcl"
RESOURCE = "src/SwashbucklerDiary.Shared/Models/ResourceModel.cs"
SQL = RCL + "/Extensions/ServiceCollectionExtensions/AddSqlsugar.cs"
BROWSE = RCL + "/Pages/FileBrowsePage.razor"
BROWSE_CS = BROWSE + ".cs"
READ = RCL + "/Pages/Diary/Read/ReadPage.razor.cs"
READ_FLAT = RCL + "/Pages/ReadPage.razor.cs"

TRANSLATIONS = {
    "Media sort by": "媒体排序依据",
    "Media added time": "添加时间",
    "Media diary time": "日记时间",
    "Ascending": "升序",
    "Descending": "降序",
    "Media sort unknown time": "时间未知的媒体排在最后，旧记录按原查询顺序近似排列；同一媒体关联多篇日记时取最晚日记时间。",
    "Copy text": "文字复制",
    "Save image": "图片保存",
    "Save failed": "保存失败",
}

def edit(text, old, new, marker):
    if marker in text:
        if new in text or new.replace("\n", "\r\n") in text:
            return text
        raise ValueError("发现不完整或已修改的功能标记：" + marker)
    nl = "\r\n" if "\r\n" in text else "\n"
    old = old.replace("\n", nl)
    new = new.replace("\n", nl)
    if text.count(old) != 1:
        raise ValueError("上游代码结构已变化，无法安全定位：" + marker)
    return text.replace(old, new, 1)


def _add_sort_controls(text):
    if "MediaSortControls" in text:
        if 'bind="mediaSortBy"' in text and 'bind="mediaSortDirection"' in text:
            return text
        raise ValueError("媒体排序控件标记存在，但控件不完整")
    # Locate the component itself, independently of its surrounding layout.
    matches = list(re.finditer(r'(?m)^([ \t]*)<SwiperTabItems\b', text))
    if len(matches) != 1:
        raise ValueError("无法唯一定位 FileBrowsePage 的 SwiperTabItems")
    m = matches[0]
    indent = m.group(1)
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = [
        '@* MediaSortControls *@',
        '<div class="d-flex flex-wrap align-center pa-2" style="gap: .75rem">',
        '    <label>@(I18n.T("Media sort by"))',
        '        <select @bind="mediaSortBy" @bind:after="UpdateResourcesAsync">',
        '            <option value="added">@(I18n.T("Media added time"))</option>',
        '            <option value="diary">@(I18n.T("Media diary time"))</option>',
        '        </select>',
        '    </label>',
        '    <select aria-label="Sort" @bind="mediaSortDirection" @bind:after="UpdateResourcesAsync">',
        '        <option value="desc">@(I18n.T("Descending"))</option>',
        '        <option value="asc">@(I18n.T("Ascending"))</option>',
        '    </select>',
        '    <small>@(I18n.T("Media sort unknown time"))</small>',
        '</div>',
    ]
    block = nl.join(indent + line for line in lines) + nl
    return text[:m.start()] + block + text[m.start():]


def _add_sort_logic(text):
    if "MediaSortResources" in text:
        if 'mediaSortBy' in text and 'SortTime' in text:
            return text
        raise ValueError("媒体排序代码标记存在，但逻辑不完整")
    if re.search(r'\b(mediaSortBy|mediaSortDirection|SortMediaResources)\b', text):
        raise ValueError("媒体排序成员已存在，请检查名称冲突")
    methods = list(re.finditer(
        r'(?m)^([ \t]*)private\s+async\s+Task\s+UpdateResourcesAsync\s*\(\s*\)', text))
    queries = list(re.finditer(
        r'(?m)^([ \t]*)var\s+resources\s*=\s*await\s+ResourceService\.QueryAsync\s*\(\s*\)\s*;[^\S\r\n]*', text))
    if len(methods) != 1 or len(queries) != 1 or queries[0].start() < methods[0].end():
        raise ValueError("无法唯一定位 UpdateResourcesAsync 中的资源查询")
    method, query = methods[0], queries[0]
    # Verify the query is inside this method, allowing different formatting.
    opening = text.find("{", method.end())
    if opening < 0 or opening > query.start() or "}" in text[opening:query.start()]:
        raise ValueError("资源查询不在预期的方法开头")
    nl = "\r\n" if "\r\n" in text else "\n"
    indent = method.group(1)
    block = """// MediaSortResources
private string mediaSortBy = "added";
private string mediaSortDirection = "desc";

[Inject]
private IDiaryService MediaSortDiaryService { get; set; } = default!;

private async Task<List<ResourceModel>> SortMediaResources(List<ResourceModel> resources)
{
    var diaryTimes = new Dictionary<string, DateTime>(StringComparer.Ordinal);
    if (mediaSortBy == "diary")
    {
        var diaries = await MediaSortDiaryService.QueryDiariesAsync();
        foreach (var diary in diaries)
        {
            foreach (var resource in diary.Resources ?? [])
            {
                if (!diaryTimes.TryGetValue(resource.ResourceUri, out var time) || diary.CreateTime > time)
                    diaryTimes[resource.ResourceUri] = diary.CreateTime;
            }
        }
    }
    DateTime? SortTime(ResourceModel resource)
    {
        if (mediaSortBy == "added") return resource.AddedTime;
        return diaryTimes.TryGetValue(resource.ResourceUri, out var time) ? time : null;
    }
    var indexed = resources.Select((resource, index) => (resource, index));
    var byKnownTime = indexed.OrderBy(x => SortTime(x.resource) is null);
    return (mediaSortDirection == "asc"
        ? byKnownTime.ThenBy(x => SortTime(x.resource)).ThenByDescending(x => x.index)
        : byKnownTime.ThenByDescending(x => SortTime(x.resource)).ThenBy(x => x.index))
        .Select(x => x.resource).ToList();
}

"""
    insertion = nl.join(indent + line if line else "" for line in block.split("\n"))
    query_insert = nl + query.group(1) + "resources = await SortMediaResources(resources);"
    text = text[:query.end()] + query_insert + text[query.end():]
    return text[:method.start()] + insertion + text[method.start():]



def add_sort_controls(text):
    text = _add_sort_controls(text)
    for field in ("mediaSortBy", "mediaSortDirection"):
        pattern = (r'(@bind="' + field + r'"\s+@bind:after=")(?:UpdateResourcesAsync|SaveMediaSortAndRefreshAsync)(")')
        text, count = re.subn(pattern, r'\g<1>SaveMediaSortAndRefreshAsync\g<2>', text)
        if count != 1:
            raise ValueError("无法唯一定位媒体排序控件：" + field)
    return text


def add_sort_logic(text):
    text = _add_sort_logic(text)
    if "// MediaSortPersistence" in text:
        if all(name in text for name in ("LoadMediaSortAsync", "SaveMediaSortAndRefreshAsync",
                                         "MediaSortStorageKey", "await LoadMediaSortAsync();")):
            return text
        raise ValueError("媒体排序保存标记存在，但代码不完整")
    if re.search(r'\b(MediaSortStorageKey|MediaSortJs|LoadMediaSortAsync|SaveMediaSortAndRefreshAsync)\b', text):
        raise ValueError("媒体排序保存成员名称冲突")

    methods = list(re.finditer(
        r'(?m)^([ \t]*)protected\s+override\s+async\s+Task\s+OnAfterRenderAsync\s*\(\s*bool\s+firstRender\s*\)', text))
    if len(methods) != 1:
        raise ValueError("无法唯一定位媒体库 OnAfterRenderAsync")
    method = methods[0]
    opening = text.find("{", method.end())
    if opening < 0:
        raise ValueError("媒体库初始化方法结构已变化")
    first = re.match(r'\s*await\s+base\.OnAfterRenderAsync\s*\(\s*firstRender\s*\)\s*;\s*'
                     r'if\s*\(\s*firstRender\s*\)\s*\{\s*'
                     r'(?P<update>await\s+UpdateResourcesAsync\s*\(\s*\)\s*;)', text[opening + 1:])
    if not first:
        raise ValueError("媒体库首次加载流程已变化，请检查 OnAfterRenderAsync")
    update_at = opening + 1 + first.start("update")
    line_start = text.rfind("\n", 0, update_at) + 1
    update_indent = text[line_start:update_at]
    if update_indent.strip():
        raise ValueError("媒体库首次加载代码不在独立行")
    nl = "\r\n" if "\r\n" in text else "\n"
    text = text[:update_at] + "await LoadMediaSortAsync();" + nl + update_indent + text[update_at:]

    # Insert near the existing sorting members, preserving the rest of the page.
    anchors = list(re.finditer(r'(?m)^([ \t]*)// MediaSortResources[^\r\n]*', text))
    if len(anchors) != 1:
        raise ValueError("无法唯一定位媒体排序成员")
    anchor = anchors[0]
    indent = anchor.group(1)
    block = """// MediaSortPersistence
private const string MediaSortStorageKey = "SwashbucklerDiary.MediaSort.v1";

[Inject]
private Microsoft.JSInterop.IJSRuntime MediaSortJs { get; set; } = default!;

private async Task LoadMediaSortAsync()
{
    try
    {
        var saved = await MediaSortJs.InvokeAsync<string?>(
            "localStorage.getItem", new object?[] { MediaSortStorageKey });
        var parts = saved?.Split('|');
        if (parts is { Length: 2 } &&
            (parts[0] == "added" || parts[0] == "diary") &&
            (parts[1] == "asc" || parts[1] == "desc"))
        {
            mediaSortBy = parts[0];
            mediaSortDirection = parts[1];
        }
    }
    catch (Exception ex) when (ex is Microsoft.JSInterop.JSException or InvalidOperationException)
    {
        System.Diagnostics.Debug.WriteLine(ex);
    }
}

private async Task SaveMediaSortAndRefreshAsync()
{
    try
    {
        await MediaSortJs.InvokeAsync<object?>("localStorage.setItem",
            new object?[] { MediaSortStorageKey, $"{mediaSortBy}|{mediaSortDirection}" });
    }
    catch (Exception ex) when (ex is Microsoft.JSInterop.JSException or InvalidOperationException)
    {
        System.Diagnostics.Debug.WriteLine(ex);
    }
    await UpdateResourcesAsync();
}

"""
    insertion = nl.join(indent + line if line else "" for line in block.split("\n"))
    return text[:anchor.start()] + insertion + text[anchor.start():]


def add_share_items(text):
    if "DiaryShareExtraActions" in text:
        if '"Copy text"' in text and '"Save image"' in text:
            # Repair the icon in older installations, keeping other menu entries intact.
            return re.sub(
                r'(?m)^[^\r\n]*(?:"Save image"[^\r\n]*SaveDiaryImage|SaveDiaryImage[^\r\n]*"Save image")[^\r\n]*$',
                lambda m: (m.group(0).replace('"mdi:mdi-image-arrow-down-outline"', '"file_download"')),
                text)
        raise ValueError("分享扩展标记存在，但菜单不完整")
    dynamic = bool(re.search(r'List\s*<\s*DynamicListItem\s*>\s+shareItems\b', text))
    entry = bool(re.search(r'List\s*<\s*EntryListItem\s*>\s+shareItems\b', text))
    if dynamic == entry:
        raise ValueError("无法识别 shareItems 的菜单类型")
    pattern = r'(?m)^([ \t]*)new\(this,\s*[^\r\n]*"Photo sharing"[^\r\n]*\bShareImage\s*\),'
    matches = list(re.finditer(pattern, text))
    if len(matches) != 1:
        raise ValueError("无法唯一定位图片分享菜单项")
    m = matches[0]
    indent = m.group(1)
    nl = "\r\n" if "\r\n" in text else "\n"
    if dynamic:
        items = ['new(this, "Copy text", "content_copy", OnCopy),',
                 'new(this, "Save image", "file_download", SaveDiaryImage),']
    else:
        items = ['new(this, "content_copy", "Copy text", OnCopy),',
                 'new(this, "file_download", "Save image", SaveDiaryImage),']
    block = nl + indent + "// DiaryShareExtraActions" + nl + nl.join(indent + x for x in items)
    text = text[:m.end()] + block + text[m.end():]
    return edit(text, "        private async Task ShareImage()", """        // DiarySaveImage
        private async Task SaveDiaryImage()
        {
            AlertService.StartLoading();
            try
            {
                if (enableMarkdown && imageLazy && markdownPreview is not null)
                    await markdownPreview.RenderLazyLoadingImage();

                var filePath = await ScreenshotService.CaptureAsync($".{screenshotClass}");
                if (string.IsNullOrEmpty(filePath))
                {
                    await AlertService.ErrorAsync(I18n.T("Save failed"));
                    return;
                }
                await PlatformIntegration.SaveFileAsync("Screenshot.png", filePath);
            }
            catch (Exception)
            {
                await AlertService.ErrorAsync(I18n.T("Save failed"));
            }
            finally
            {
                AlertService.StopLoading();
            }
        }

        private async Task ShareImage()""", "DiarySaveImage")


def prepare(project, read_utf8, encode, selected):
    staged = {}
    read_rel = READ
    if "diary_share_actions" in selected:
        candidates = [rel for rel in (READ, READ_FLAT) if (project / rel).is_file()]
        if not candidates:
            raise ValueError("找不到 ReadPage.razor.cs，已检查 Pages/Diary/Read 和 Pages")
        if len(candidates) > 1:
            raise ValueError("发现两份 ReadPage.razor.cs，请确认使用哪一份：" + "、".join(candidates))
        read_rel = candidates[0]

    def path_for(rel):
        return project / (read_rel if rel == READ else rel)

    def get(rel):
        path = path_for(rel)
        if path in staged:
            return staged[path]
        text, bom, _ = read_utf8(path)
        return text, bom

    def change(rel, old, new, marker):
        text, bom = get(rel)
        result = edit(text, old, new, marker)
        staged[path_for(rel)] = (result, bom)

    def transform(rel, fn):
        text, bom = get(rel)
        staged[path_for(rel)] = (fn(text), bom)

    if "media_sort" in selected:
        change(RESOURCE,
            "        public MediaResource ResourceType { get; set; }",
            """        public MediaResource ResourceType { get; set; }
        // MediaSortAddedTime: UTC; legacy records may have no timestamp.
        public DateTime? AddedTime { get; set; }""",
            "MediaSortAddedTime")
        # SQLite stamps new rows and preserves the original timestamp on navigation updates.
        change(SQL,
            "                    sqlSugar.AsTenant().GetConnection(config.ConfigId).CodeFirst.InitTables(types);",
            """                    var connection = sqlSugar.AsTenant().GetConnection(config.ConfigId);
                    connection.CodeFirst.InitTables(types);
                    // MediaSortTimestampTriggers
                    connection.Ado.ExecuteCommand(
                        "CREATE TRIGGER IF NOT EXISTS MediaSortStampInsert AFTER INSERT ON ResourceModel " +
                        "WHEN NEW.AddedTime IS NULL BEGIN UPDATE ResourceModel SET AddedTime = " +
                        "strftime('%Y-%m-%d %H:%M:%f', 'now') WHERE ResourceUri = NEW.ResourceUri; END;");
                    connection.Ado.ExecuteCommand(
                        "CREATE TRIGGER IF NOT EXISTS MediaSortKeepTime AFTER UPDATE OF AddedTime ON ResourceModel " +
                        "WHEN OLD.AddedTime IS NOT NULL AND NEW.AddedTime IS NOT OLD.AddedTime " +
                        "BEGIN UPDATE ResourceModel SET AddedTime = OLD.AddedTime WHERE ResourceUri = NEW.ResourceUri; END;");""",
            "MediaSortTimestampTriggers")
        transform(BROWSE, add_sort_controls)
        transform(BROWSE_CS, add_sort_logic)

    if "diary_share_actions" in selected:
        transform(READ, add_share_items)
        change(READ,
            "        private async Task ShareImage()",
            """        // DiarySaveImage
        private async Task SaveDiaryImage()
        {
            AlertService.StartLoading();
            try
            {
                if (enableMarkdown && imageLazy && markdownPreview is not null)
                    await markdownPreview.RenderLazyLoadingImage();

                var filePath = await ScreenshotService.CaptureAsync($".{screenshotClass}");
                if (string.IsNullOrEmpty(filePath))
                {
                    await AlertService.ErrorAsync(I18n.T("Save failed"));
                    return;
                }
                await PlatformIntegration.SaveFileAsync("Screenshot.png", filePath);
            }
            catch (Exception)
            {
                await AlertService.ErrorAsync(I18n.T("Save failed"));
            }
            finally
            {
                AlertService.StopLoading();
            }
        }

        private async Task ShareImage()""", "DiarySaveImage")
    return [(path, encode(text, bom)) for path, (text, bom) in staged.items()]
