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
    TEMPLATE_FILES = set(CHART_FILES) | {TIME, TIME_DIALOG, DATE}
    STATE_NAME = config['installer']['state_filename']
    FRAMEWORKS = ';'.join(config['frameworks']['targets'])
    keys = ('charts', 'calibration', 'achievements', 'time', 'date', 'frameworks', 'screenshot_limit', 'achievement_recalculate', 'media_sort', 'diary_share_actions')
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
        raise ValueError('未找到唯一的 ScreenshotJSModule.cs，请检查项目结构')

    path = matches[0]
    data = path.read_bytes()
    # Match the argument independently of line breaks and spacing.
    calls = list(re.finditer(rb'\bOpenReadStreamAsync\s*\(', data))
    pattern = re.compile(
        rb'\bOpenReadStreamAsync\s*\(\s*(?:maxAllowedSize\s*:\s*)?'
        rb'(?P<size>[0-9][0-9_]*)(?=\s*[,\)])'
    )
    found = list(pattern.finditer(data))
    if len(calls) != 1 or len(found) != 1:
        raise ValueError('无法唯一识别截图流上限，请检查 ScreenshotJSModule.cs 中的 OpenReadStreamAsync')

    match = found[0]
    size = int(match.group('size').replace(b'_', b''))
    settings = CONFIG['screenshot']
    recognized = {settings['old_max_bytes'], settings['max_bytes'], *settings['previous_max_bytes']}
    if size not in recognized:
        raise ValueError(
            f'截图流当前上限为 {size}，请将该值加入 config.json 的 screenshot.previous_max_bytes')
    replacement = f"{settings['max_bytes']:,}".replace(',', '_').encode('ascii')
    start, end = match.span('size')
    return path, data[:start] + replacement + data[end:]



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
            if rel.name == 'WritingChartsPage.razor':
                bom = content.startswith(b'\xef\xbb\xbf')
                text = content.decode('utf-8-sig')
                nl = '\r\n' if '\r\n' in text else '\n'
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
            conflict = state.get(rel.as_posix()) != digest(old)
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
    updates = select_updates(project, entries, bool(selected & {"media_sort", "diary_share_actions"}))
    if updates is None:
        return 0
    # 旧版安装且内容与当前模板完全一致时，可安全登记为已安装。
    adopted = adopt_matching_templates(project, plan, state)
    if not updates:
        if adopted != state:
            save_state(state_file, adopted)
        print('没有需要写入的项目文件。')
        return 0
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
