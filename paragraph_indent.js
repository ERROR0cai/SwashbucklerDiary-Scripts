// Swashbuckler paragraph indentation
(() => {
    // Return the first visible content in reading order. Ignore Markdown markers
    // used by Vditor's editor and whitespace inserted by HTML formatting.
    function firstContent(node) {
        if (node.nodeType === 3) {
            return node.textContent.replace(/[\s\u200B\uFEFF]/g, "") ? "text" : null;
        }
        if (node.nodeType !== 1) return null;
        if (node.matches("script, style, [hidden], .vditor-ir__marker, .vditor-wysiwyg__marker")) return null;
        if (node.tagName === "IMG") return "image";
        if (node.tagName === "BR") return null;
        // Other embedded media count as content rather than as images.
        if (node.matches("video, audio, iframe, svg, math, input")) return "other";
        for (const child of node.childNodes) {
            const result = firstContent(child);
            if (result) return result;
        }
        return null;
    }

    function start() {
        const selector = ".first-line-indent .vditor-reset > p, .first-line-indent.vditor-reset > p";
        function update(p) {
            if (!p.matches(selector)) return;
            let first = null;
            for (const child of p.childNodes) {
                first = firstContent(child);
                if (first) break;
            }
            p.classList.toggle("swd-image-start", first === "image");
        }
        function collect(node, pending) {
            const el = node.nodeType === 1 ? node : node.parentElement;
            if (!el) return;
            const parent = el.closest(selector);
            if (parent) pending.add(parent);
            el.querySelectorAll(selector).forEach(p => pending.add(p));
        }
        document.querySelectorAll(selector).forEach(update);
        const observer = new MutationObserver(records => {
            const pending = new Set();
            for (const record of records) {
                if (record.type === "attributes") {
                    // Ignore our own paragraph class changes.
                    if (record.target.tagName !== "P") collect(record.target, pending);
                } else if (record.type === "characterData") {
                    const p = record.target.parentElement?.closest(selector);
                    if (p) pending.add(p);
                } else {
                    const p = record.target.nodeType === 1 && record.target.closest(selector);
                    if (p) pending.add(p);
                    record.addedNodes.forEach(node => collect(node, pending));
                }
            }
            pending.forEach(update);
        });
        observer.observe(document.documentElement, {
            subtree: true, childList: true, characterData: true,
            attributes: true, attributeFilter: ["class"]
        });
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
    else start();
})();
// End Swashbuckler paragraph indentation
