"""Prepare targeted achievement and picker edits before writing any project files."""
import json
import re
from pathlib import Path

def configure_paths(paths):
    global ACHIEVEMENTS, PAGE, TIME, TIME_DIALOG, DATE
    ACHIEVEMENTS, PAGE, TIME, TIME_DIALOG, DATE = (
        Path(paths[k]) for k in ("achievement_data", "achievement_page", "time_picker", "time_dialog", "date_picker"))


TIME_TEXT = '''@namespace SwashbucklerDiary.Rcl.Components
@inherits DialogComponentBase

<MultiSizeDisplay OnUpdate="UpdateDisplay">
    <MobileContent>
        <TimePickerDialog Visible="Visible"
                          VisibleChanged="InternalVisibleChanged"
                          Value="Value"
                          ValueChanged="InternalValueChanged"
                          Landscape="false">
        </TimePickerDialog>
    </MobileContent>

    <DesktopContent>
        <TimePickerDialog Visible="Visible"
                          VisibleChanged="InternalVisibleChanged"
                          Value="Value"
                          ValueChanged="InternalValueChanged"
                          Landscape="true">
        </TimePickerDialog>
    </DesktopContent>
</MultiSizeDisplay>
'''
TIME_DIALOG_TEXT = '''@namespace SwashbucklerDiary.Rcl.Components
@inherits DialogComponentBase

<CustomMDialog Value="Visible"
               ValueChanged="InternalVisibleChanged"
               ContentClass="rounded-lg"
               Width="@("auto")"
               OnBeforeShowContent="BeforeShowContent">
    <MTimePicker @bind-Value="internalValue"
                 Landscape="@Landscape"
                 Format="TimeFormat.Hr24"
                 Scrollable>
        <MSpacer></MSpacer>
        <MButton Text="true"
                 OnClick="HandleOnCancel">
            @(I18n.T("Cancel"))
        </MButton>
        <MButton Text="true"
                 Color="primary"
                 OnClick="HandleOnOK">
            @(I18n.T("OK"))
        </MButton>
    </MTimePicker>
</CustomMDialog>

@code {
    [Microsoft.AspNetCore.Components.Parameter]
    public bool Landscape { get; set; } = true;
}
'''
DATE_TEXT = '''@namespace SwashbucklerDiary.Rcl.Components
@inherits DialogComponentBase

<DatePickerDialog Visible="Visible"
                  VisibleChanged="InternalVisibleChanged"
                  Value="Value"
                  ValueChanged="InternalValueChanged"
                  Min="desktopMin"
                  Max="desktopMax">
</DatePickerDialog>
'''


def merge_locale(text, updates, newline):
    """Edit only selected values and append missing keys in a flat locale object."""
    decoder = json.JSONDecoder()

    def skip(i):
        while i < len(text) and text[i].isspace():
            i += 1
        return i

    i = skip(0)
    if text[i:i + 1] != '{':
        raise ValueError('本地化根节点必须是对象')
    i = skip(i + 1)
    edits, seen = [], set()
    while text[i:i + 1] != '}':
        key, end = decoder.raw_decode(text, i)
        if not isinstance(key, str) or key in seen:
            raise ValueError('本地化键无效或重复')
        seen.add(key)
        i = skip(end)
        if text[i:i + 1] != ':':
            raise ValueError('本地化缺少冒号')
        start = skip(i + 1)
        value, end = decoder.raw_decode(text, start)
        if key in updates and value != updates[key]:
            edits.append((start, end, json.dumps(
                updates[key], ensure_ascii=False)))
        i = skip(end)
        if text[i:i + 1] == ',':
            i = skip(i + 1)
        elif text[i:i + 1] != '}':
            raise ValueError('本地化对象格式异常')
    close = i
    missing = [(k, v) for k, v in updates.items() if k not in seen]
    if missing:
        prefix = text[:close].rstrip()
        trailing = prefix.endswith(',')
        separator = '' if trailing or prefix.endswith('{') else ','
        entries = (',' + newline).join(
            '  ' + json.dumps(k, ensure_ascii=False) + ': ' +
            json.dumps(v, ensure_ascii=False) for k, v in missing)
        edits.append((len(prefix), close, separator + newline + entries +
                      (',' if trailing else '') + newline))
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


def calibrate_page(text):
    if 'UpdateUserState(Achievement.Diary, diaries.Count)' in text:
        return text
    if not re.search(r'partial class AchievementPage\b', text):
        raise ValueError('未找到 AchievementPage 类')
    if re.search(r'\bIDiaryService\s+DiaryService\b', text):
        raise ValueError('成就页已有 DiaryService，请检查上游接口')
    pattern = r'(?m)^([ \t]*)private async Task LoadAchievements\(\)\s*\{'
    matches = list(re.finditer(pattern, text))
    if len(matches) != 1 or 'await AchievementService.GetAchievements()' not in text:
        raise ValueError('成就页 LoadAchievements 结构已变化')
    match = matches[0]
    indent = match.group(1)
    nl = '\r\n' if '\r\n' in text else '\n'
    injection = ('[Microsoft.AspNetCore.Components.Inject]' + nl + indent +
                 'private IDiaryService DiaryService { get; set; } = default!;' +
                 nl + nl + indent)
    calibration = (nl + indent + '    var diaries = await DiaryService.QueryDiariesAsync();' +
                   nl + indent + '    await AchievementService.UpdateUserState(Achievement.Diary, diaries.Count);')
    return text[:match.start()] + indent + injection + match.group(0).lstrip() + calibration + text[match.end():]


def merge_achievements(current, personalized, legacy_word, merge_other_kinds=False):
    if not isinstance(current, list) or not isinstance(personalized, list):
        raise ValueError('成就配置必须是数组')
    for item in current + personalized:
        if not isinstance(item, dict) or not all(k in item for k in ('Name', 'Kind', 'Steps')):
            raise ValueError('成就项缺少 Name、Kind 或 Steps')
    selected = [x for x in personalized if merge_other_kinds or x['Kind'] in ('Diary', 'Word')]
    targets = {(x['Kind'], x['Steps']) for x in selected}
    if len(targets) != len(selected) or not selected:
        raise ValueError('个性化成就档位重复或为空')
    result, inserted = [], False
    for item in current:
        key = (item['Kind'], item['Steps'])
        old_word = item['Kind'] == 'Word' and item['Name'] == legacy_word['name'] and item['Steps'] == legacy_word['steps']
        if key in targets or old_word:
            if not inserted:
                result.extend(selected)
                inserted = True
        else:
            result.append(item)
    if not inserted:
        result.extend(selected)
    names = [x['Name'] for x in result]
    if len(names) != len(set(names)):
        raise ValueError('成就名称与上游其他成就冲突')
    return result


def prepare_extra_changes(project, package, read_utf8, encode, parse_json, selected, force, config):
    plan = []

    def load(rel):
        return read_utf8(project / rel)

    def add(rel, old, new, bom):
        if old != new or force:
            plan.append((project / rel, encode(new, bom)))

    if 'calibration' in selected:
        old, bom, nl = load(PAGE)
        new = calibrate_page(old)
        namespace = 'using SwashbucklerDiary.Rcl.Services;'
        if namespace not in new:
            new = namespace + nl + new
        add(PAGE, old, new, bom)
    if 'achievements' in selected:
        old, bom, nl = load(ACHIEVEMENTS)
        current = parse_json(old)
        personalized = config['achievements']['items']
        merged = merge_achievements(current, personalized, config['achievements']['legacy_word'],
                                    config['achievements']['merge_other_kinds'])
        if merged != current or force:
            new = json.dumps(merged, ensure_ascii=False,
                             indent=2).replace('\n', nl) + nl
            add(ACHIEVEMENTS, old, new, bom)
    pickers = []
    if 'time' in selected:
        settings = config['pickers']
        boolean = lambda x: 'true' if x else 'false'
        time_text = TIME_TEXT.replace('Landscape="false"', 'Landscape="__MOBILE__"')
        time_text = time_text.replace('Landscape="true"', 'Landscape="' + boolean(settings['desktop_landscape']) + '"')
        time_text = time_text.replace('__MOBILE__', boolean(settings['mobile_landscape']))
        dialog_text = TIME_DIALOG_TEXT.replace('Format="TimeFormat.Hr24"', 'Format="' + settings['time_format'] + '"')
        dialog_text = dialog_text.replace('Landscape { get; set; } = true;',
                                          'Landscape { get; set; } = ' + boolean(settings['desktop_landscape']) + ';')
        pickers.extend([
            (TIME, time_text, ('MultiSizeTimePicker', 'TimePickerDialog', 'CustomPMobileTimePicker')),
            (TIME_DIALOG, dialog_text, ('MTimePicker', 'TimeFormat.Hr')),
        ])
    if 'date' in selected:
        pickers.append((DATE, DATE_TEXT, ('DatePickerDialog', 'CustomPMobileDatePicker')))
    for rel, template, markers in pickers:
        old, bom, nl = load(rel)
        if not any(marker in old for marker in markers):
            raise ValueError(f'选择器结构已变化，请检查 {rel}')
        desired = template.replace('\n', nl)
        # 保留相同模板供安装器登记版本，写入前会过滤无变化文件。
        plan.append((project / rel, encode(desired, bom)))
    return plan
