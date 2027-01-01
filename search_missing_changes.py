"""Add search-only missing-attribute filters without changing shared selectors."""
from pathlib import Path

DIALOG = """
<CustomMDialog Value="showMissingAttributes" ValueChanged="v => showMissingAttributes = v"
               ContentClass="rounded-lg" MaxWidth="420">
    <MCard>
        <MCardTitle>@I18n.T("Missing attributes")</MCardTitle>
        <MCardText>
            <p>@I18n.T("Missing attributes are separate from named values.")</p>
            @foreach (var item in new[] {
                (MissingAttribute.Tags, "Missing tags"),
                (MissingAttribute.Weather, "Missing weather"),
                (MissingAttribute.Mood, "Missing mood"),
                (MissingAttribute.Location, "Missing location"),
                (MissingAttribute.Files, "Missing files") })
            {
                <div style="padding:8px 0">
                    <label>
                        <input type="checkbox" checked="@PendingMissing(item.Item1)"
                               @onchange="e => SetPendingMissing(item.Item1, e)" />
                        @I18n.T(item.Item2)
                    </label>
                    <select aria-label="@I18n.T(item.Item2)" value="@PendingMode(item.Item1)"
                            disabled="@(!PendingMissing(item.Item1))"
                            @onchange="e => SetPendingMode(item.Item1, e)"
                            style="margin-left:12px;padding:4px;color:inherit;background:transparent;border:1px solid currentColor;border-radius:4px">
                        <option value="Priority" style="color:CanvasText;background:Canvas">@I18n.T("Missing priority")</option>
                        <option value="Either" style="color:CanvasText;background:Canvas">@I18n.T("Match either")</option>
                    </select>
                </div>
            }
            <p>@I18n.T("Missing priority explanation")</p>
        </MCardText>
        <MCardActions>
            <MButton Text="true" OnClick="() => showMissingAttributes = false">@I18n.T("Cancel")</MButton>
            <MButton Text="true" Color="primary" OnClick="ApplyMissingAttributes">@I18n.T("OK")</MButton>
        </MCardActions>
    </MCard>
</CustomMDialog>
"""

TRANSLATIONS = {
    "Missing attributes": "无属性筛选",
    "Missing attributes are separate from named values.": "此处仅匹配确实未设置的属性。名称为“无”或“null”的值请在原筛选器中选择。",
    "Missing tags": "没有标签",
    "Missing weather": "未设置天气",
    "Missing mood": "未设置心情",
    "Missing location": "未设置位置",
    "Missing files": "没有文件",
    "Missing priority": "强制优先",
    "Match either": "任意一个",
    "Missing priority explanation": "强制优先只匹配无属性；任意一个同时匹配无属性和原筛选条件。不同属性仍需同时满足。",
    "Missing filters take priority over selected values in the same category.": "同一属性同时选中普通值和无属性时，优先搜索无属性。取消勾选后恢复普通值筛选。",
}


def replace_once(text, old, new, label):
    if new in text:
        return text
    if text.count(old) != 1:
        raise ValueError(f"搜索功能无法定位 {label}，请检查上游搜索页面结构")
    return text.replace(old, new, 1)


def patch_markup(markup, nl):
    """Place entries inside the desktop navigation and mobile toolbar."""
    import re

    # Remove the entry previously inserted outside the responsive layout.
    legacy = re.compile(
        r'[ 	]*<div class="px-4 py-2" data-search-missing-entry>\s*'
        r'<MButton Text="true" Color="primary" OnClick="OpenMissingAttributes">\s*'
        r'@I18n\.T\("Missing attributes"\)\s*</MButton>\s*</div>[ 	]*(?:\r?\n)?'
    )
    markup = legacy.sub("", markup)
    for old in (
        '<MChip Active="@(missingAttributes != MissingAttribute.None)" OnClick="OpenMissingAttributes">@I18n.T("Missing attributes")</MChip>',
        '<div class="px-4 mb-2"><MButton Text="true" OnClick="OpenMissingAttributes">@I18n.T("Missing attributes")</MButton></div>',
    ):
        markup = markup.replace(old + nl, "").replace(old, "")

    desktop = ('@* SearchMissingDesktopEntry *@' + nl +
        '<CustomMButton Class="rounded" Block Tonal Color="primary" OnClick="OpenMissingAttributes">' + nl +
        '    <wc-auto-scroll-text>@I18n.T("Missing attributes")</wc-auto-scroll-text>' + nl +
        '</CustomMButton>')
    mobile = ('@* SearchMissingMobileEntry *@' + nl +
        '<MButton Text="true" Color="primary" OnClick="OpenMissingAttributes">' + nl +
        '    @I18n.T("Missing attributes")' + nl +
        '</MButton>')

    if '@* SearchMissingDesktopEntry *@' not in markup:
        pattern = r'(?m)^([ \t]*)<div class="nav-card__actions\b[^"]*"[^>]*>'
        matches = list(re.finditer(pattern, markup))
        if len(matches) != 1:
            raise ValueError("无法定位新版搜索页桌面筛选操作区")
        m = matches[0]
        indent = m.group(1) + "    "
        block = nl + indent + desktop.replace(nl, nl + indent)
        markup = markup[:m.end()] + block + markup[m.end():]
    if '@* SearchMissingMobileEntry *@' not in markup:
        anchor = '<ExtensionContent>'
        if markup.count(anchor) != 1:
            raise ValueError("无法定位新版搜索页移动端工具栏")
        markup = markup.replace(anchor, anchor + nl + '                ' +
            mobile.replace(nl, nl + '                '), 1)

    dialog_start = '<CustomMDialog Value="showMissingAttributes"'
    if dialog_start in markup:
        start = markup.index(dialog_start)
        end = markup.index('</CustomMDialog>', start) + len('</CustomMDialog>')
        markup = markup[:start] + DIALOG.replace("\n", nl).strip() + markup[end:]
    else:
        markup += nl + DIALOG.replace("\n", nl)
    return markup


def prepare(project, package, root, read_utf8, encode):
    folder = root / "Pages/Search"
    page, code = folder / "SearchPage.razor", folder / "SearchPage.razor.cs"
    markup, bom, nl = read_utf8(project / page)
    yield project / page, encode(patch_markup(markup, nl), bom)

    text, bom, nl = read_utf8(project / code)
    text = replace_once(text, "private async Task ClearFilter()" + nl + "        {",
        "private async Task ClearFilter()" + nl + "        {" + nl + "            missingAttributes = MissingAttribute.None;", "清空筛选")
    text = replace_once(text, "private bool ShowClearFilter => ",
        "private bool ShowClearFilter => missingAttributes != MissingAttribute.None || ", "重置按钮")
    filters = [("Tags", "Tags"), ("Weather", "Weather"), ("Mood", "Mood"),
               ("Location", "Location"), ("Files", "Files")]
    for key, expr in filters:
        original = f"expable.And(exp{expr});"
        previous = f"expable.And(WithMissing(exp{expr}!, HasMissing(MissingAttribute.{key}), No{key}));"
        if key == "Tags":
            updated = "expable.And(WithMissingTags(expTags!, selectedTagIds, SearchFilterConditionForm.Tags == FilterCondition.AllComply));"
        elif key == "Files":
            updated = "expable.And(WithMissingFiles(expFiles!, SelectedFileTypes, SearchFilterConditionForm.FileTypes == FilterCondition.AllComply));"
        else:
            updated = f"expable.And(WithMissing(exp{expr}!, MissingAttribute.{key}, No{key}));"
        if previous in text:
            text = replace_once(text, previous, updated, key + " 筛选升级")
        else:
            text = replace_once(text, original, updated, key + " 混合筛选")
    marker = "if (MinDate != default)"
    missing_only = nl.join("            " + f"if (HasMissing(MissingAttribute.{k}) && !{flag}) expable.And(No{k});"
                           for k, flag in [("Tags", "IsTagsFiltered"), ("Weather", "IsWeatherFiltered"),
                                           ("Mood", "IsMoodFiltered"), ("Location", "IsLocationFiltered"),
                                           ("Files", "IsFileTypeFiltered")])
    if missing_only.strip() not in text:
        text = replace_once(text, marker, missing_only.strip() + nl + nl + "            " + marker, "空属性筛选")
    yield project / code, encode(text, bom)
    template = folder / "SearchPageMissing.cs"
    yield project / template, (package / template).read_bytes()
