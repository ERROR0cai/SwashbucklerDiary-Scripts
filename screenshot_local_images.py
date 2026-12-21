"""Local image support for the diary screenshot. Edits only recognized code blocks."""
import hashlib
import re

ROOT = "src/SwashbucklerDiary.Rcl"
MODULE = ROOT + "/Services/Screenshot/ScreenshotJSModule.cs"
SCRIPT = ROOT + "/wwwroot/js/screenshot.js"

# Upstream and the diagnostic version previously distributed.
KNOWN_JS = {
    "5d7bb65b73fd46f6fd41176c963d61ebaecdbc80f1ae665c6ffd9a560d917a2b",
    "51a783ea6af16841a3a3775033731d54d42d3e39cb6422c8395cc5638679debe",
}

JS_FUNCTIONS = """export function getScreenshotImageUrls(selector) {
    const el = document.querySelector(selector);
    if (!el) return [];
    return Array.from(el.querySelectorAll('img'), img => img.currentSrc || img.src)
        .filter(Boolean);
}

export async function getScreenshotStream(selector, proxyUrl, images = {}) {
    const el = document.querySelector(selector);
    if (!el) return null;
    const restore = [];
    try {
        for (const img of el.querySelectorAll('img')) {
            const url = img.currentSrc || img.src;
            const dataUrl = images[url];
            if (!dataUrl) continue;
            const src = img.getAttribute('src');
            const srcset = img.getAttribute('srcset');
            const loading = img.getAttribute('loading');
            restore.push(() => {
                for (const [key, value] of [
                    ['src', src], ['srcset', srcset], ['loading', loading]
                ]) {
                    if (value === null) img.removeAttribute(key);
                    else img.setAttribute(key, value);
                }
            });
            img.removeAttribute('srcset');
            img.loading = 'eager';
            img.src = dataUrl;
            await img.decode();
        }
        const out = await snapdom(el, {
            type: 'png',
            useProxy: proxyUrl || undefined
        });
        const blob = await out.toBlob(null);
        return new Uint8Array(await blob.arrayBuffer());
    } finally {
        restore.forEach(fn => fn());
    }
}"""

CS_METHOD = """        public async Task<Stream?> GetScreenshotStream(string selector, string proxyUrl)
        {
            var urls = await InvokeAsync<string[]>("getScreenshotImageUrls", selector);
            var images = new Dictionary<string, string>();
            foreach (var url in urls.Distinct())
            {
                if (!Uri.TryCreate(url, UriKind.Absolute, out var uri))
                    continue;
                if (uri.Scheme != "http" ||
                    !uri.Host.Equals("localhost", StringComparison.OrdinalIgnoreCase) ||
                    !uri.AbsolutePath.StartsWith("/appdata/", StringComparison.OrdinalIgnoreCase))
                    continue;

                var path = _mediaResourceManager.RelativeUrlToFilePath(uri.AbsolutePath);
                if (string.IsNullOrEmpty(path))
                    throw new IOException("无法解析本地图片路径");

                var root = Path.GetFullPath(_mediaResourceManager.AssetsDirectoryPath)
                    .TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
                var fullPath = Path.GetFullPath(path);
                if (!fullPath.StartsWith(root, StringComparison.OrdinalIgnoreCase))
                    throw new IOException("图片路径超出资源目录");

                var mime = Path.GetExtension(fullPath).ToLowerInvariant() switch
                {
                    ".jpg" or ".jpeg" => "image/jpeg",
                    ".png" => "image/png",
                    ".gif" => "image/gif",
                    ".webp" => "image/webp",
                    ".bmp" => "image/bmp",
                    ".avif" => "image/avif",
                    _ => throw new IOException("不支持的图片格式")
                };
                var bytes = await File.ReadAllBytesAsync(fullPath);
                images[url] = $"data:{mime};base64,{Convert.ToBase64String(bytes)}";
            }

            var dataReference = await InvokeAsync<IJSStreamReference>(
                "getScreenshotStream", selector, proxyUrl, images);
            if (dataReference is null) return null;
            return await dataReference.OpenReadStreamAsync(maxAllowedSize: SIZE);
        }"""


def patch_js(text):
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n").strip()
    if ("export function getScreenshotImageUrls(" in text and
        "images = {}" in text and "images[url]" in text):
        return text
    digest = hashlib.sha256(normalized.encode()).hexdigest()
    if digest not in KNOWN_JS:
        raise ValueError("screenshot.js 已有未知修改，请手动核对截图逻辑")
    nl = "\r\n" if "\r\n" in text else "\n"
    # Keep the existing import and replace the recognized exported function.
    start = text.index("export async function getScreenshotStream(")
    return text[:start] + JS_FUNCTIONS.replace("\n", nl) + nl


def patch_cs(text):
    nl = "\r\n" if "\r\n" in text else "\n"
    if "_mediaResourceManager" in text or "getScreenshotImageUrls" in text:
        if ("IMediaResourceManager" in text and "getScreenshotImageUrls" in text
                and '"getScreenshotStream"' in text):
            return text
        raise ValueError("截图服务已有不完整或未知的图片处理修改")
    ctor = re.compile(r'public ScreenshotJSModule\(IJSRuntime js\)\s*'
                      r': base\(js, "js/screenshot\.js"\)\s*\{\s*\}')
    matches = list(ctor.finditer(text))
    method = re.compile(
        r'(?m)^        public async Task<Stream\?> GetScreenshotStream\(string selector, string proxyUrl\)\s*'
        r'\{\s*var dataReference = await InvokeAsync<IJSStreamReference>\("getScreenshotStream", selector, proxyUrl\);\s*'
        r'if \(dataReference is null\) return null;\s*'
        r'return\s+await\s+dataReference\.OpenReadStreamAsync\s*\(\s*maxAllowedSize\s*:\s*(?P<size>[0-9_]+)\s*\)\s*;\s*\}')
    methods = list(method.finditer(text))
    if len(matches) != 1 or len(methods) != 1:
        raise ValueError("无法安全定位截图服务构造函数或读取方法")
    m = methods[0]
    text = text[:m.start()] + CS_METHOD.replace("SIZE", m.group("size")).replace("\n", nl) + text[m.end():]
    replacement = """private readonly IMediaResourceManager _mediaResourceManager;

        public ScreenshotJSModule(IJSRuntime js, IMediaResourceManager mediaResourceManager)
            : base(js, "js/screenshot.js")
        {
            _mediaResourceManager = mediaResourceManager;
        }"""
    return ctor.sub(lambda _: replacement.replace("\n", nl), text, count=1)


def prepare(project, plan, read_utf8, encode):
    result = []
    for rel, transform in ((MODULE, patch_cs), (SCRIPT, patch_js)):
        path = project / rel
        if path in plan:
            data = plan[path]
            bom = data.startswith(b"\xef\xbb\xbf")
            text = data.decode("utf-8-sig")
        else:
            text, bom, _ = read_utf8(path)
        result.append((path, encode(transform(text), bom)))
    return result
