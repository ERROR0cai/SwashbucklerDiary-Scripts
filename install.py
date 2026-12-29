"""交互式安装侠客日记的个人修改。"""
import argparse
import difflib
import hashlib
import subprocess
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

import extra_changes
import achievement_recalculate
import media_share_changes
import screenshot_local_images
import search_missing_changes
from extra_changes import merge_locale, prepare_extra_changes
from config_runtime import load_config, render_chart_template, cs_string


def configure(config):
    global CONFIG, ROOT, CHART_FILES, CHART_SOURCES, MINE, LOCALE, MAUI
    global FEATURES, TEMPLATE_FILES, STATE_NAME, FRAMEWORKS, TIME, TIME_DIALOG, DATE
    CONFIG = config
    paths = config['paths']
    ROOT = Path(paths['rcl_root'])
    CHART_SOURCES = {Path(x['target']): Path(x['source']) for x in paths['chart_templates']}
    CHART_FILES = list(CHART_SOURCES)
    MINE, LOCALE, MAUI = (Path(paths[k]) for k in ('mine_page', 'locale', 'maui_project'))
    extra_changes.configure_paths(paths)
    achievement_recalculate.configure_paths(paths)
    TIME, TIME_DIALOG, DATE = (Path(paths[k]) for k in ('time_picker', 'time_dialog', 'date_picker'))
    for name in ("WritingChartExtras.cs", "WritingChartsPageExtras.cs"):
        rel = ROOT / "Pages/Mine/WritingCharts" / name
        CHART_SOURCES[rel] = rel
        CHART_FILES.append(rel)
    TEMPLATE_FILES = set(CHART_FILES) | {TIME, TIME_DIALOG, DATE, ROOT / "Pages/Search/SearchPageMissing.cs"}
    STATE_NAME = config['installer']['state_filename']
    FRAMEWORKS = ';'.join(config['frameworks']['targets'])
    keys = ('charts', 'calibration', 'achievements', 'time', 'date', 'frameworks', 'screenshot_limit', 'achievement_recalculate', 'media_sort', 'diary_share_actions', 'search_missing')
    FEATURES = {str(i): (key, config['features'][key]) for i, key in enumerate(keys, 1)}



def read_utf8(path):
    data = path.read_bytes()
    bom = data.startswith(b'\xef\xbb\xbf')
    text = data.decode('utf-8-sig')
    return text, bom, '\r\n' if b'\r\n' in data else '\n'


def encode(text, bom):
    return (b'\xef\xbb\xbf' if bom else b'') + text.encode('utf-8')


def ask_yes_no(message):
    while True:
        answer = input(f"{message} [y/N] > ").strip().lower()
        if answer in ("y", "yes", "是"):
            return True
        if answer in ("", "n", "no", "否"):
            return False
        print("请输入 y 或 n。")


def post_update(project):
    if ask_yes_no("是否执行 git diff --check？"):
        result = subprocess.run(
            ["git", "diff", "--check"],
            cwd=project
        )

        if result.returncode != 0:
            print("Git 检查失败，停止发布。")
            return result.returncode

        print("Git 检查通过。")

    # 选择发布平台
    while True:
        print("\n请选择发布平台")
        print("  1. Windows")
        print("  2. Android")
        print("  3. Windows + Android")
        print("  0. 跳过发布")

        choice = input("> ").strip()

        if choice in ("0", "1", "2", "3"):
            break

        print("请输入 0、1、2 或 3。")

    if choice == "0":
        print("已跳过发布。")
        return 0

    settings = CONFIG['publish']
    def publish_command(platform):
        p = settings[platform]
        command = ["dotnet", "publish", settings["project_file"],
                   "-c", settings["configuration"], "-f", p["framework"], *p["arguments"]]
        if platform == "android":
            for key, prop in (("sdk_directory", "AndroidSdkDirectory"), ("jdk_directory", "JavaSdkDirectory")):
                if p[key]:
                    command.append(f"-p:{prop}={p[key]}")
        return command
    windows_command = publish_command("windows")
    android_command = publish_command("android")

    tasks = []

    if choice in ("1", "3"):
        tasks.append(("Windows", windows_command))

    if choice in ("2", "3"):
        tasks.append(("Android", android_command))

    failed = []

    for platform, command in tasks:
        print(f"\n开始发布 {platform} 版本……\n")

        try:
            result = subprocess.run(command, cwd=project)

            if result.returncode == 0:
                print(f"\n{platform} 发布成功。")
            else:
                print(f"\n{platform} 发布失败，退出码 {result.returncode}。")
                failed.append(platform)

        except OSError as exc:
            print(f"\n{platform} 无法启动发布命令：{exc}")
            failed.append(platform)

    if failed:
        print("\n发布失败的平台：" + "、".join(failed))
        return 1

    print("\n所选平台全部发布成功。")
    return 0


def parse_json_with_trailing_commas(text):
    chars = []
    quoted = escaped = False
    for i, char in enumerate(text):
        if quoted:
            chars.append(char)
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
            chars.append(char)
        elif char == ',':
            following = text[i + 1:].lstrip()
            if not following or following[0] not in ']}':
                chars.append(char)
        else:
            chars.append(char)
    return json.loads(''.join(chars))


def windows_android_only(text, newline):
    lines = text.splitlines(keepends=True)
    f = CONFIG['frameworks']
    original = re.compile(r'^(?P<indent>[ \t]*)<TargetFrameworks>' +
                          re.escape(f['source_base']) + r'</TargetFrameworks>[ \t]*\r?\n?$')
    conditional = re.compile(r'^[ \t]*<TargetFrameworks Condition="' +
        re.escape("$([MSBuild]::IsOSPlatform('" + f['source_os'] + "'))") +
        r'">' + re.escape('$(TargetFrameworks);' + f['source_windows']) +
        r'</TargetFrameworks>[ \t]*\r?\n?$')
    for i in range(len(lines) - 1):
        match = original.fullmatch(lines[i])
        if match and conditional.fullmatch(lines[i + 1]):
            lines[i:i + 2] = [match['indent'] +
                              f'<TargetFrameworks>{FRAMEWORKS}</TargetFrameworks>' + newline]
            return ''.join(lines)
    if len(re.findall(r'<TargetFrameworks(?:\s|>)', text)) == 1 and re.search(
            rf'<TargetFrameworks>{re.escape(FRAMEWORKS)}</TargetFrameworks>', text):
        return text
    raise ValueError('目标框架声明已变化，无法安全替换，请检查 .csproj')


def ask_project():
    default_project = CONFIG['installer']['default_project']
    while True:
        raw = input(
            f'请输入克隆后的仓库根目录（留空默认 {default_project}，输入 0 退出）\n> ').strip()
        if raw == '0':
            return None
        if not raw:
            raw = default_project
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        project = Path(raw).expanduser().resolve()
        if not project.is_dir() or not (project / '.git').exists():
            print('路径不存在或不是 Git 仓库根目录，请重新输入。')
            continue
        if not (project / ROOT).is_dir():
            print('未找到 src/SwashbucklerDiary.Rcl，请输入项目根目录。')
            continue
        return project


def ask_features():
    print('\n请选择要更新的功能，可用逗号或空格分隔多个编号。')
    for number, (_, label) in FEATURES.items():
        print(f'  {number}. {label}')
    print('  A. 全选\n  0. 退出')
    while True:
        raw = input('请选择\n> ').strip().lower()
        if raw == '0':
            return set()
        if raw in ('a', 'all', '全选'):
            return {value[0] for value in FEATURES.values()}
        tokens = re.split(r'[,，\s]+', raw)
        if tokens and all(token in FEATURES for token in tokens):
            return {FEATURES[token][0] for token in tokens}
        print('请输入有效编号组合、A 或 0。')


def chart_menu(text, newline):
    menu = CONFIG['charts']['menu']
    title, icon, route = (cs_string(menu[k]) for k in ('title', 'icon', 'route'))
    anchor_title, anchor_icon = (re.escape(cs_string(menu[k])) for k in ('anchor_title', 'anchor_icon'))
    lines = text.splitlines(keepends=True)
    pattern = r'new\s*\(\s*this\s*,\s*'
    icon_first = pattern + anchor_icon + r'\s*,\s*' + anchor_title + r'\s*,'
    title_first = pattern + anchor_title + r'\s*,\s*' + anchor_icon + r'\s*,'
    locations = [(i, bool(re.search(icon_first, line))) for i, line in enumerate(lines)
                 if re.search(icon_first, line) or re.search(title_first, line)]
    if len(locations) != 1:
        raise ValueError('成就菜单结构已变化，无法插入图表入口')
    i, first = locations[0]
    args = (icon, title) if first else (title, icon)
    entry = f'new(this, {args[0]}, {args[1]}, () => To({route})),'
    routes = [route, *(cs_string(r) for r in menu['previous_routes'])]
    existing = [j for j, line in enumerate(lines) if re.search(pattern, line) and
                any(re.search(r'To\s*\(\s*' + re.escape(r) + r'\s*\)', line) for r in routes)]
    if len(existing) > 1:
        raise ValueError('发现多个图表菜单入口，请手动检查')
    if existing:
        j = existing[0]
        # 仅替换独立菜单项，避免覆盖同一行的其他代码。
        if not re.fullmatch(r'[ \t]*new\s*\(.*\),[ \t]*(?:\r?\n)?', lines[j]):
            raise ValueError('图表菜单行结构已变化，请手动检查')
        indent = re.match(r'[ \t]*', lines[j]).group()
        ending = '\r\n' if lines[j].endswith('\r\n') else ('\n' if lines[j].endswith('\n') else '')
        lines[j] = indent + entry + ending
    else:
        indent = re.match(r'[ \t]*', lines[i]).group()
        lines.insert(i + 1, indent + entry + newline)
    return ''.join(lines)


def increase_screenshot_limit(project):
    matches = list((project / ROOT).rglob(CONFIG['screenshot']['filename']))

    if len(matches) != 1:
        raise ValueError('未找到唯一的 ScreenshotJSModule.cs，请检查上游结构')

    path = matches[0]
    data = path.read_bytes()

    def expression(n):
        return f'OpenReadStreamAsync(maxAllowedSize: {n:,})'.replace(',', '_').encode('ascii')
    old = expression(CONFIG['screenshot']['old_max_bytes'])
    new = expression(CONFIG['screenshot']['max_bytes'])
    recognized = {old, new, *(expression(n) for n in CONFIG['screenshot']['previous_max_bytes'])}
    found = [value for value in recognized if value in data]
    if len(found) != 1 or data.count(found[0]) != 1:
        raise ValueError('截图流读取代码已变化，请检查 old_max_bytes 和 previous_max_bytes')
    return path, data.replace(found[0], new, 1)



def prepare(project, package, selected):
    plan = {}

    def add(path, data):
        plan[path] = data

    if 'screenshot_limit' in selected:
        path, data = increase_screenshot_limit(project)
        add(path, data)

    if 'charts' in selected:
        for rel in CHART_FILES:
            src, dst = package / CHART_SOURCES[rel], project / rel
            content = render_chart_template(CHART_SOURCES[rel].name, src.read_bytes(), CONFIG)
            if rel.name == "WritingChartsPageExtras.cs":
                limit = f'{CONFIG["charts"]["image_stream_max_bytes"]:,}'.replace(",", "_")
                content = content.replace(b"OpenReadStreamAsync(100_000_000)",
                                          f"OpenReadStreamAsync({limit})".encode())
                content = content.replace(b"await Task.Delay(50)",
                    f'await Task.Delay({CONFIG["charts"]["layout"]["render_delay_ms"]})'.encode())
            if rel.name == 'WritingChartsPage.razor':
                bom = content.startswith(b'\xef\xbb\xbf')
                text = content.decode('utf-8-sig')
                nl = '\r\n' if '\r\n' in text else '\n'
                component_dir = project / ROOT / "Components/AppBar"
                if (component_dir / "MyAppBar.razor").exists():
                    text = text.replace("<AppBar>", "<MyAppBar>").replace("</AppBar>", "</MyAppBar>")
                elif not (component_dir / "AppBar.razor").exists():
                    raise ValueError("未找到 AppBar 或 MyAppBar，请检查上游组件结构")
                namespace = '@using SwashbucklerDiary.Rcl.Components'
                if namespace not in text:
                    text = namespace + nl + text
                content = encode(text, bom)
            add(dst, content)
        old, bom, nl = read_utf8(project / MINE)
        new = chart_menu(old, nl)
        if new != old:
            add(project / MINE, encode(new, bom))

    updates = {}
    if 'charts' in selected:
        menu = CONFIG['charts']['menu']
        updates[menu['title']] = menu['translation']
    if 'achievements' in selected:
        translations = CONFIG['achievements']['translations']
        if not isinstance(translations, dict):
            raise ValueError('成就翻译必须是 JSON 对象')
        updates.update(translations)
    if 'media_sort' in selected:
        updates.update({k: v for k, v in media_share_changes.TRANSLATIONS.items()
                        if k not in ('Copy text', 'Save image', 'Save failed')})
    if 'search_missing' in selected:
        updates.update(search_missing_changes.TRANSLATIONS)
    if 'diary_share_actions' in selected:
        updates.update({k: media_share_changes.TRANSLATIONS[k]
                        for k in ('Copy text', 'Save image', 'Save failed')})
    if updates:
        old, bom, nl = read_utf8(project / LOCALE)
        parse_json_with_trailing_commas(old)
        new = merge_locale(old, updates, nl)
        parse_json_with_trailing_commas(new)
        if new != old:
            add(project / LOCALE, encode(new, bom))

    if 'frameworks' in selected:
        old, bom, nl = read_utf8(project / MAUI)
        new = windows_android_only(old, nl)
        if new != old:
            add(project / MAUI, encode(new, bom))

    add_extra = prepare_extra_changes(project, package, read_utf8, encode,
                                      parse_json_with_trailing_commas, selected, False, CONFIG)
    for path, data in add_extra:
        add(path, data)
    for path, data in media_share_changes.prepare(project, read_utf8, encode, selected):
        add(path, data)
    if 'search_missing' in selected:
        for path, data in search_missing_changes.prepare(project, package, ROOT, read_utf8, encode):
            add(path, data)
    if 'diary_share_actions' in selected:
        for path, data in screenshot_local_images.prepare(project, plan, read_utf8, encode):
            add(path, data)
    if 'achievement_recalculate' in selected:
        for path, data in achievement_recalculate.prepare_achievement_recalculate(
                project, read_utf8, encode, plan):
            add(path, data)
    return plan




def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_optional(path):
    return path.read_bytes() if path.exists() else None


def state_path(project):
    result = subprocess.run(
        ['git', 'rev-parse', '--git-path', STATE_NAME], cwd=project,
        capture_output=True, text=True, check=True)
    path = Path(result.stdout.strip())
    return path if path.is_absolute() else project / path


def read_state(path):
    if not path.exists():
        return {}
    state = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(state, dict) or any(
        not isinstance(k, str) or not isinstance(v, str) or
        not re.fullmatch(r'[0-9a-f]{64}', v) for k, v in state.items()
    ):
        raise ValueError(f'安装记录格式异常，请检查 {path}')
    return state


def is_dirty(project, path):
    result = subprocess.run(
        ['git', 'status', '--porcelain=v1', '--untracked-files=all', '--',
         path.relative_to(project).as_posix()],
        cwd=project, capture_output=True, check=True)
    return bool(result.stdout)


# SHA-256 of the bundled v7 templates, including the default rendered page.
# Other custom renders remain protected by the installation state or conflict prompt.
LEGACY_CHART_HASHES = {
    "WritingChartBuilder.cs": {"23e254a247a93e6b2b27e9e1e8d7e190850ec0233a0673c29f6d278d33ef18c9"},
    "WritingChartsPage.razor": {"07c2d4fa29ab7ccab6dc3a18613296f0ab0def0af13a8e84e6eddc4aa4f110d0"},
    "WritingChartsPage.razor.cs": {"6cb8de60ac8b8fc45098d157692934bea3885bebdbdb2590111eda07c0361c79",
                                  "a7bf4f29c686ff4aa4524b2f327cfc9766a27d95d5b59ffea6d09d3b1107660e"},
    "writingCharts.js": {"22808733ac8dc50080f1b6754e15115933607442544717062ece7690f9e6e9e4"},
}


# Recognize the exact v8 templates as well as v7 when the Git installation record is absent.
for _name, _hashes in {
    "WritingChartBuilder.cs": ["ce5d31319412d10bc0c793ed325dc0fe1b7e4b9aefa39499a1c0e7e95f3ab3d1"],
    "WritingChartExtras.cs": ["3fbf45ec614377be1b6d7b23fa5e294aee56bd41f8597b724f5aa17a1e3dedfc"],
    "WritingChartsPage.razor": ["9b19e3aef19eae893d0f3c7d052121f9ee972a3bd057acad0b9a0fdc86328726",
                                "e98839c5468ea4accab0c6f6aebc0f8f9df4c5c9200a8bd211f529eed1b402c4"],
    "WritingChartsPage.razor.cs": ["12a691296d2e3e868268433d1b90789d247fe8bde136477a5d67dac6d13515ba",
                                   "ad4263ba84c694cc9b4353f86b4a97a8d38c40275878ca732a465ea84e486f6a"],
    "WritingChartsPageExtras.cs": ["98b67967dc215bb5f73d86214eb56339442894def46c6af06043640aee7aaa08"],
    "writingCharts.js": ["743437240b45d1530218b8bf3a78021de3bc97980ed7709133f775c55c568741"],
}.items():
    LEGACY_CHART_HASHES.setdefault(_name, set()).update(_hashes)


# Exact v9 installed templates, for upgrades without a Git state file.
for _name, _hashes in {
    "WritingChartBuilder.cs": ["08b607a8327342ee4216586a315f4c9f0fe67790d3bcb8839f88cb96354ecd61"],
    "WritingChartExtras.cs": ["ae0aa6df3681166c966f78da9bdafddc0baf2434923dd7a0ff0dcb3985808be9"],
    "WritingChartsPage.razor": ["f52e87003ff698c08a764a02fb5878699aa5bb1e7b1a045344b660197ab5c4a1",
                                "fa5349bde95c9c8ecd53e1a3c253b2c28eaf7512b571ae0e72fe490cb21efc34"],
    "WritingChartsPage.razor.cs": ["a8706fbcf2b528b91f56be4063805c52157966af1128b270f5381f461cd15354"],
    "WritingChartsPageExtras.cs": ["e48395c1f7137c5a13fdb1d957abe70b393be1db6707646c296b60da61685106"],
    "writingCharts.js": ["f26b5122e16a25e2262f63e3a49a8a51d02f422bf813b3a6b4c7963932b93d2a"],
}.items():
    LEGACY_CHART_HASHES.setdefault(_name, set()).update(_hashes)



# Exact v10 installed templates, including the fork's AppBar variant.
for _name, _hashes in {
    "WritingChartBuilder.cs": ["67b6f1d585e821a6efb33ab790cb013692da5c89140ddfaa90af33678ba4476e"],
    "WritingChartExtras.cs": ["b2bcab611aff515c8decdc5531fa7b807d498e1d3998ec015687c31c2e5de3f8"],
    "WritingChartsPage.razor": ["d36792351535fc84da57e53dea496e459fd2675f118d19001c1cd5022b98fbb8",
                                "89ffbf0e17850eedbffb0bd4ccceb707ef03340557fa77125b57d1dc5108455b"],
    "WritingChartsPage.razor.cs": ["a8706fbcf2b528b91f56be4063805c52157966af1128b270f5381f461cd15354"],
    "WritingChartsPageExtras.cs": ["69e3634a68fe0e6992961ef69b7f001c5bb10e1986651463cbe7c47bc7b20d04"],
    "writingCharts.js": ["f26b5122e16a25e2262f63e3a49a8a51d02f422bf813b3a6b4c7963932b93d2a"],
}.items():
    LEGACY_CHART_HASHES.setdefault(_name, set()).update(_hashes)



# Recognize exact v11 installed templates, including the fork AppBar variant.
for _name, _hashes in {
    "WritingChartBuilder.cs": ["67b6f1d585e821a6efb33ab790cb013692da5c89140ddfaa90af33678ba4476e"],
    "WritingChartExtras.cs": ["b2bcab611aff515c8decdc5531fa7b807d498e1d3998ec015687c31c2e5de3f8"],
    "WritingChartsPage.razor": ["d9aedf2b77db634f3e0f2c8ac89cf636981b14e70e8b9035b25021333f1077dd",
                                "14c5cf032befdced2fcc8e417c4fc6e0dafaabf3db75dc4d8a233fa7dff2b4ee"],
    "WritingChartsPage.razor.cs": ["bc31be47cb275265df96d54207fa26d893d3635e67dc782dc140d8b61db5071d"],
    "WritingChartsPageExtras.cs": ["f03623025bedc4891a61b9d8bcf5d8ec9640b2d4ded0070a04b98675d806d1fa"],
    "writingCharts.js": ["2931c77b42f9fba4bc7d46a0060f9a96910ba3fbe6dc59d84277666d4844d466"],
}.items():
    LEGACY_CHART_HASHES.setdefault(_name, set()).update(_hashes)



# Recognize v12 installed templates when the Git state file is absent.
for _name, _hashes in {
    "WritingChartBuilder.cs": ["2e0e4966cab85a2cff0f36501e883dfde379fc301f2df56ae642860fbaede578"],
    "WritingChartsPageExtras.cs": ["ff9c0d85a62ca5a172dbcc5ba4d5b521d06307ce746eac3cc371b7ae8f34cd5b"],
}.items():
    LEGACY_CHART_HASHES.setdefault(_name, set()).update(_hashes)



# Recognize exact v13 templates for direct upgrades without an installation record.
for _name, _hashes in {
    "WritingChartBuilder.cs": ["2e0e4966cab85a2cff0f36501e883dfde379fc301f2df56ae642860fbaede578"],
    "WritingChartExtras.cs": ["b2bcab611aff515c8decdc5531fa7b807d498e1d3998ec015687c31c2e5de3f8"],
    "WritingChartsPage.razor": ["63139de86823f0a1af745795c72e6a933d6876c6e24bfccfedf1813f1513adff",
                                "c567efc54e8829d454752fb8fcdf6a08d1ea3742d3dbeb0055d7144a3a0762ef"],
    "WritingChartsPage.razor.cs": ["bc31be47cb275265df96d54207fa26d893d3635e67dc782dc140d8b61db5071d"],
    "WritingChartsPageExtras.cs": ["5cc6172f192ab3286eece801273c269865946156bcdd15279bb7f6a87b003db2"],
    "writingCharts.js": ["1570a3b400ea2d1701ee4d78394bfe69c67c0d1a10d5d1ab20b236c2fedcb012"],
}.items():
    LEGACY_CHART_HASHES.setdefault(_name, set()).update(_hashes)



# Recognize exact v14 templates for direct upgrades.
for _name, _hashes in {
    "WritingChartBuilder.cs": ["2e0e4966cab85a2cff0f36501e883dfde379fc301f2df56ae642860fbaede578"],
    "WritingChartExtras.cs": ["36c33bb83a7b01eae2a80b598a30bb228bf69729f57a8a61cc28a451e7eb7d17"],
    "WritingChartsPage.razor": ["278035b8c5905847becce0a4133e3591aa557d4f74ad70ff918099a6deba978b",
                                "1a0074b58c72811fdf5710f03087c63605228890a49cbee322224f788d63b74a"],
    "WritingChartsPage.razor.cs": ["bc31be47cb275265df96d54207fa26d893d3635e67dc782dc140d8b61db5071d"],
    "WritingChartsPageExtras.cs": ["694dfdfdb6c66fe069aee9902a15acdbc3e57090788103c4df107997b7d13aa1"],
    "writingCharts.js": ["1570a3b400ea2d1701ee4d78394bfe69c67c0d1a10d5d1ab20b236c2fedcb012"],
}.items():
    LEGACY_CHART_HASHES.setdefault(_name, set()).update(_hashes)


def review_plan(project, plan, state):
    entries = []
    for path, new in plan.items():
        rel = path.relative_to(project)
        old = read_optional(path)
        if old == new:
            continue
        if old is None:
            reason = '新增'
            conflict = False
        elif rel in TEMPLATE_FILES:
            # Recognize the exact bundled v7 chart templates when upgrading without a state file.
            legacy = LEGACY_CHART_HASHES.get(rel.name, set()) if rel in CHART_FILES else set()
            conflict = state.get(rel.as_posix()) != digest(old) and digest(old) not in legacy
            reason = ('冲突：未记录的文件或安装后已修改' if conflict
                      else '安全更新：与上次安装内容一致')
        else:
            conflict = is_dirty(project, path)
            reason = ('冲突：局部修改的文件存在 Git 未提交改动' if conflict
                      else '局部修改')
        entries.append((path, old, new, conflict, reason))
    return entries


def show_summary(project, entries):
    if not entries:
        print('所选功能没有文件变更。')
        return
    print('\n修改预览')
    for i, (path, old, new, conflict, reason) in enumerate(entries, 1):
        print(f'  {i}. [{reason}] {path.relative_to(project)}')


def show_diff(project, entry):
    path, old, new, _, _ = entry
    rel = path.relative_to(project).as_posix()
    before = (old or b'').decode('utf-8-sig', errors='replace').splitlines()
    after = new.decode('utf-8-sig', errors='replace').splitlines()
    print('\n'.join(difflib.unified_diff(
        before, after, fromfile='/dev/null' if old is None else 'a/' + rel,
        tofile='b/' + rel, lineterm='')) or '文本内容相同，可能仅换行或 BOM 不同。')


def preview(project, entries, noninteractive=False, all_diffs=False):
    show_summary(project, entries)
    if not entries:
        return
    if all_diffs:
        for entry in entries:
            show_diff(project, entry)
    elif not noninteractive:
        while True:
            choice = input('输入编号查看差异，A 查看全部，0 退出预览\n> ').strip().lower()
            if choice in ('', '0'):
                return
            if choice == 'a':
                for entry in entries:
                    show_diff(project, entry)
            elif choice.isdigit() and 1 <= int(choice) <= len(entries):
                show_diff(project, entries[int(choice) - 1])
            else:
                print('请输入有效编号、A 或 0。')


def select_updates(project, entries, require_complete=False):
    selected = []
    for entry in entries:
        path, old, new, conflict, reason = entry
        if conflict:
            print(f'\n{path.relative_to(project)} — {reason}')
            while True:
                answer = input(
                    '覆盖此文件？[y] 覆盖 / [n] 跳过 / [d] 看差异 / [q] 取消全部 > ').strip().lower()
                if answer in ('y', 'yes', '是'):
                    break
                if answer in ('', 'n', 'no', '否'):
                    print('已选择跳过。')
                    break
                if answer == 'd':
                    show_diff(project, entry)
                elif answer in ('q', 'quit'):
                    print('已取消，未写入文件。')
                    return None
                else:
                    print('请输入 y、n、d 或 q。')
            if answer not in ('y', 'yes', '是'):
                if require_complete:
                    print('所选新功能包含相互依赖的文件，已取消本次写入。')
                    return None
                continue
        selected.append(entry)
    return selected


def save_state(state_file, state):
    state_file.parent.mkdir(parents=True, exist_ok=True)
    temporary = state_file.with_name(state_file.name + '.tmp')
    temporary.write_text(json.dumps(
        state, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(state_file)


def adopt_matching_templates(project, plan, state):
    updated = dict(state)
    for path, content in plan.items():
        rel = path.relative_to(project)
        if rel in TEMPLATE_FILES and read_optional(path) == content:
            updated[rel.as_posix()] = digest(content)
    return updated


def apply_plan(project, entries, state_file, state, adopted=None):
    if not entries:
        print('没有需要写入的文件。')
        return
    # 在备份前检查文件是否在预览或询问期间发生变化。
    for path, old, new, _, _ in entries:
        if read_optional(path) != old:
            raise ValueError(f'{path.relative_to(project)} 在检查后发生变化，请重新运行')

    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup = project / (CONFIG['installer']['backup_prefix'] + stamp)
    for path, old, _, _, _ in entries:
        if old is not None:
            saved = backup / path.relative_to(project)
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, saved)
    if backup.exists():
        print(f'原文件备份在 {backup}')

    updated_state = dict(state if adopted is None else adopted)
    for path, old, new, _, _ in entries:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(new)
        rel = path.relative_to(project)
        if rel in TEMPLATE_FILES:
            updated_state[rel.as_posix()] = digest(new)
        print(f'已更新：{rel}')
    # 安装记录保存在 Git 内部目录，不会被提交。
    if updated_state != state:
        save_state(state_file, updated_state)
    print('所选修改已写入。')


def ask_mode():
    while True:
        print('\n请选择操作模式')
        print('  1. 预览修改（不写入文件）')
        print('  2. 普通更新（有冲突时逐文件询问）')
        print('  0. 退出')
        choice = input('> ').strip()
        if choice in ('0', '1', '2'):
            return choice
        print('请输入 0、1 或 2。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path, nargs='?',
                        default=Path(__file__).parent)
    parser.add_argument('--config', type=Path, help='配置文件路径，默认使用功能包中的 config.json')
    parser.add_argument('--dry-run', action='store_true', help='只预览，不写入')
    parser.add_argument('--diff', action='store_true', help='预览时输出全部差异')
    args = parser.parse_args()
    if args.diff and not args.dry_run:
        parser.error('--diff 需要与 --dry-run 一起使用')
    package = args.package.resolve()
    configure(load_config(args.config or package / 'config.json'))
    project = ask_project()
    if project is None:
        print('已取消。')
        return 0
    if project == package:
        print('错误：功能包与项目仓库不能是同一目录。', file=sys.stderr)
        return 1
    selected = ask_features()
    if not selected:
        print('已取消。')
        return 0
    mode = '1' if args.dry_run else ask_mode()
    if mode == '0':
        print('已取消。')
        return 0

    print('\n正在检查并准备所选修改……')
    state_file = state_path(project)
    state = read_state(state_file)
    plan = prepare(project, package, selected)
    entries = review_plan(project, plan, state)
    if mode == '1':
        preview(project, entries, noninteractive=args.dry_run,
                all_diffs=args.diff)
        return 0

    show_summary(project, entries)
    updates = select_updates(project, entries, bool(selected & {"charts", "media_sort", "diary_share_actions", "search_missing"}))
    if updates is None:
        return 0
    # 旧版安装且内容与当前模板完全一致时，可安全登记为已安装。
    adopted = adopt_matching_templates(project, plan, state)
    if not updates:
        if adopted != state:
            save_state(state_file, adopted)
        print('没有需要写入的项目文件，继续询问是否发布。')
        return post_update(project)
    apply_plan(project, updates, state_file, state, adopted)
    return post_update(project)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        print('\n操作已中止。', file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f'\n更新失败：{type(exc).__name__}: {exc}', file=sys.stderr)
        print('若写入阶段失败，请检查仓库内的 .writing-charts-backup-* 备份。', file=sys.stderr)
        sys.exit(1)
