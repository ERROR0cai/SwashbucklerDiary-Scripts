"""Connect the location page to its virtualized data provider."""
import re

METHOD = 'LoadLocationsAsync'
START = '// Swashbuckler location list provider'
END = '// End Swashbuckler location list provider'


def patch(markup, code):
    nl = '\r\n' if '\r\n' in code else '\n'
    cards = list(re.finditer(r'<LocationCardList\b[^>]*>', markup))
    if len(cards) != 1:
        raise ValueError('无法唯一定位位置页面的 LocationCardList')
    card = cards[0]
    tag = card.group()
    if re.search(r'\bItemsProvider\s*=', tag):
        # Respect an upstream or manually supplied provider.
        return markup, code
    if METHOD in code or START in code or END in code:
        raise ValueError('位置加载方法已存在但未绑定，请检查 LocationPage')
    if not re.search(r'\bILocationService\s+LocationService\b', code):
        raise ValueError('位置服务声明已变化，请检查 LocationPage')
    anchors = list(re.finditer(r'(?m)^([ \t]*)async Task UpdateLocationsAsync\(\)', code))
    if len(anchors) != 1:
        raise ValueError('无法定位位置页面加载方法')
    anchor = anchors[0]
    indent = anchor.group(1)
    lines = [
        START,
        'private async ValueTask<Microsoft.AspNetCore.Components.Web.Virtualization.ItemsProviderResult<LocationModel>> LoadLocationsAsync(',
        '    Microsoft.AspNetCore.Components.Web.Virtualization.ItemsProviderRequest request,',
        '    List<SwashbucklerDiary.Rcl.Models.SortOption<LocationModel>> sortOptions)',
        '{',
        '    var parameters = new SwashbucklerDiary.Rcl.Models.VirtualizeQueryParameters',
        '    {',
        '        StartIndex = request.StartIndex,',
        '        Count = request.Count',
        '    };',
        '    var locations = await LocationService.QueryVirtualizeListAsync(parameters, sortOptions);',
        '    return new Microsoft.AspNetCore.Components.Web.Virtualization.ItemsProviderResult<LocationModel>(locations, parameters.TotalItemCount);',
        '}',
        END,
        '',
        ''
    ]
    block = nl.join(indent + line if line else '' for line in lines)
    code = code[:anchor.start()] + block + code[anchor.start():]
    tag = tag[:-1] + ' ItemsProvider="LoadLocationsAsync">'
    markup = markup[:card.start()] + tag + markup[card.end():]
    return markup, code


def prepare(project, root, read_utf8, encode):
    folder = root / 'Pages/Mine'
    markup_path = project / folder / 'LocationPage.razor'
    code_path = project / folder / 'LocationPage.razor.cs'
    markup, markup_bom, _ = read_utf8(markup_path)
    code, code_bom, _ = read_utf8(code_path)
    new_markup, new_code = patch(markup, code)
    yield markup_path, encode(new_markup, markup_bom)
    yield code_path, encode(new_code, code_bom)
