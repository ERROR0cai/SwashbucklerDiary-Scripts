"""Prepare targeted achievement edits before writing any project files."""
import json
import re
from pathlib import Path

def configure_paths(paths):
    global ACHIEVEMENTS, PAGE
    ACHIEVEMENTS, PAGE = (Path(paths[k]) for k in ("achievement_data", "achievement_page"))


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
    return plan
