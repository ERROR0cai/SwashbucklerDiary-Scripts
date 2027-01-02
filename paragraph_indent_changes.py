"""Patch only the upstream first-line indentation rules and append a DOM helper."""
import re

START = "// Swashbuckler paragraph indentation"
END = "// End Swashbuckler paragraph indentation"


def patch_css(text):
    """Support upstream's image reset and local CSS with separate base rules."""
    nl = '\r\n' if '\r\n' in text else '\n'
    selectors = (r'\.first-line-indent\s+\.vditor-reset\s*>\s*p',
                 r'\.first-line-indent\.vditor-reset\s*>\s*p')
    override = ('.first-line-indent .vditor-reset > p.swd-image-start,' + nl +
                '.first-line-indent.vditor-reset > p.swd-image-start {' + nl +
                '    text-indent: 0;' + nl + '}')
    # Recognize the rule installed by the previous script.
    installed = (r'(?m)^[ \t]*' + selectors[0] + r'\.swd-image-start\s*,\s*' +
                 selectors[1] + r'\.swd-image-start\s*\{\s*text-indent:\s*0(?:px|rem|em)?;\s*\}')
    installed_matches = list(re.finditer(installed, text))
    if len(installed_matches) > 1:
        raise ValueError('缩进修复规则重复')
    legacy = (r'(?m)^[ \t]*' + selectors[0] + r':has\(img\)\s*,\s*' +
              selectors[1] + r':has\(img\)\s*\{\s*text-indent:\s*initial;\s*\}')
    legacy_matches = list(re.finditer(legacy, text))
    if len(legacy_matches) > 1 or (legacy_matches and installed_matches):
        raise ValueError('缩进图片规则重复，请检查 app.css')
    if legacy_matches:
        m = legacy_matches[0]
        return text[:m.start()] + override + text[m.end():]
    if installed_matches:
        return text

    # Older local versions declare the two base selectors separately and
    # have no p:has(img) reset. Both separate and grouped base rules work.
    base_rule = (r'(?m)^[ \t]*(' + selectors[0] + r'|' + selectors[1] +
                 r')(?:\s*,\s*(?:' + selectors[0] + r'|' + selectors[1] +
                 r'))?\s*\{\s*text-indent:\s*2rem;\s*\}')
    matches = list(re.finditer(base_rule, text))
    found = [any(re.search(sel + r'(?=\s*[,\{])', m.group(0)) for m in matches)
             for sel in selectors]
    if not all(found):
        raise ValueError('无法定位两种首行缩进基础规则，请检查 app.css')
    last = matches[-1].end()
    return text[:last] + nl + nl + override + text[last:]


def patch_utility(text, helper):
    nl = '\r\n' if '\r\n' in text else '\n'
    block = helper.strip().replace('\r\n', '\n').replace('\n', nl)
    if START in text or END in text:
        if text.count(START) != 1 or text.count(END) != 1:
            raise ValueError('缩进修复标记异常')
        begin, end = text.index(START), text.index(END) + len(END)
        if end < begin:
            raise ValueError('缩进修复标记顺序异常')
        return text[:begin] + block + text[end:]
    return text.rstrip() + nl + nl + block + nl


def prepare(project, package, root, read_utf8, encode):
    css = root / 'wwwroot/css/app.css'
    utility = root / 'wwwroot/js/utility.js'
    old, bom, _ = read_utf8(project / css)
    yield project / css, encode(patch_css(old), bom)
    old, bom, _ = read_utf8(project / utility)
    helper = (package / 'paragraph_indent.js').read_text(encoding='utf-8')
    yield project / utility, encode(patch_utility(old, helper), bom)
