// Run with: node tests/test_paragraph_indent.js
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "../paragraph_indent.js"), "utf8");
// Expose the pure classifier in an isolated test context.
const instrumented = source.replace("    function start() {", "    globalThis.classify = firstContent;\n    function start() {");
const context = { document: { readyState: "loading", addEventListener() {} } };
vm.runInNewContext(instrumented, context);
const text = value => ({nodeType: 3, textContent: value});
const element = (tag, children = [], hidden = false) => ({
    nodeType: 1, tagName: tag.toUpperCase(), childNodes: children,
    matches(selector) {
        return (hidden && selector.includes("[hidden]")) ||
            selector.split(", ").includes(tag.toLowerCase());
    }
});
const img = () => element("img");
assert.equal(context.classify(text("  文字")), "text");
assert.equal(context.classify(element("a", [img(), text("后文")])), "image");
assert.equal(context.classify(element("strong", [text("文字"), img()])), "text");
assert.equal(context.classify(element("span", [text("  "), element("br"), img()])), "image");
assert.equal(context.classify(element("span", [text("隐藏")], true)), null);
assert.equal(context.classify(element("video")), "other");
console.log("Paragraph content classification passed");
