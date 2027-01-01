"""Limit Windows builds to Android and Windows while retaining Apple targets on macOS."""
import re


_DECLARATION = re.compile(
    r'<TargetFrameworks(?:\s+Condition="([^"]*)")?>([^<]*)</TargetFrameworks>'
)
_ANDROID = re.compile(r'(net\d+\.\d+)-android')
_WINDOWS = re.compile(r'net\d+\.\d+-windows(?:\d+(?:\.\d+)*)?')
_WINDOWS_CONDITION = "$([MSBuild]::IsOSPlatform('windows'))"
_MAC_CONDITION = "$([MSBuild]::IsOSPlatform('OSX'))"
_OLD_APPLE_CONDITION = "!$([MSBuild]::IsOSPlatform('linux'))"


def adjust_target_frameworks(text):
    """Edit only recognized TargetFrameworks declarations, preserving other XML."""
    lines = text.splitlines(keepends=True)
    declarations = []
    for i, line in enumerate(lines):
        match = _DECLARATION.fullmatch(line.strip())
        if match:
            declarations.append((i, match.group(1), match.group(2)))
    if len(re.findall(r'<TargetFrameworks(?:\s|>)', text)) != len(declarations):
        raise ValueError('TargetFrameworks 声明格式已变化，请检查 .csproj')

    def fail():
        raise ValueError('无法安全识别目标框架声明，请检查 .csproj')

    if not declarations:
        fail()

    first_i, first_condition, first_value = declarations[0]
    parts = first_value.split(';')
    android = _ANDROID.fullmatch(parts[0])
    if first_condition is not None or not android:
        fail()
    net = android.group(1)
    apple = [net + '-ios', net + '-maccatalyst']
    win_pattern = re.compile(re.escape(net) + r'-windows(?:\d+(?:\.\d+)*)?')

    # 已经只声明 Android 和 Windows 的项目无需修改。
    if len(declarations) == 1 and len(parts) == 2 and win_pattern.fullmatch(parts[1]):
        return text
    if len(declarations) == 2 and parts == [net + '-android']:
        _, condition, value = declarations[1]
        if condition == _WINDOWS_CONDITION and value.startswith('$(TargetFrameworks);'):
            if win_pattern.fullmatch(value.removeprefix('$(TargetFrameworks);')):
                return text
        fail()

    if len(declarations) not in (2, 3):
        fail()
    last_i, win_condition, win_value = declarations[-1]
    if win_condition != _WINDOWS_CONDITION or not win_value.startswith('$(TargetFrameworks);'):
        fail()
    windows = win_value.removeprefix('$(TargetFrameworks);')
    if not win_pattern.fullmatch(windows):
        fail()

    if len(declarations) == 3:
        _, apple_condition, apple_value = declarations[1]
        if parts != [net + '-android'] or apple_value != '$(TargetFrameworks);' + ';'.join(apple):
            fail()
        if apple_condition == _MAC_CONDITION:
            return text
        if apple_condition != _OLD_APPLE_CONDITION:
            fail()
        apple_i = declarations[1][0]
        lines[apple_i] = lines[apple_i].replace(_OLD_APPLE_CONDITION, _MAC_CONDITION, 1)
    else:
        # 兼容旧版将 Apple 框架直接写在首条声明的形式。
        if parts != [net + '-android', *apple]:
            fail()
        line = lines[first_i]
        indent = re.match(r'[ \t]*', line).group()
        ending = '\r\n' if line.endswith('\r\n') else '\n' if line.endswith('\n') else ''
        if not ending:
            fail()
        lines[first_i] = (
            indent + '<TargetFrameworks>' + net + '-android</TargetFrameworks>' + ending
            + indent + '<TargetFrameworks Condition="' + _MAC_CONDITION + '">'
            + '$(TargetFrameworks);' + ';'.join(apple) + '</TargetFrameworks>' + ending
        )
    return ''.join(lines)
