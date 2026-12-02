"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { parseMarkdown, renderMarkdown } = require("../static/markdown.js");

class FakeNode {
	constructor(tag, text = "") { this.tag = tag; this.text = text; this.children = []; this.attributes = {}; }
	appendChild(node) { this.children.push(node); return node; }
	setAttribute(name, value) { this.attributes[name] = value; }
	replaceChildren(...nodes) { this.children = nodes; }
}

const fakeDocument = {
	createElement: (tag) => new FakeNode(tag),
	createTextNode: (text) => new FakeNode("#text", text),
};

function flatten(node) {
	return [node, ...node.children.flatMap(flatten)];
}

test("başlık, kalın metin, listeler ve HTTPS kaynak bağlantıları tanınır", () => {
	const blocks = parseMarkdown("## Sonuç\n\n**Tek doz:** 10 mg\n\n- İlk kaynak\n- [TİTCK](https://titck.gov.tr/kub.pdf)");
	assert.equal(blocks[0].type, "h2");
	assert.equal(blocks[1].children[0].type, "strong");
	assert.equal(blocks[2].type, "ul");
	assert.equal(blocks[2].items[1][0].type, "link");
});

test("ham HTML metin olarak kalır ve güvensiz bağlantı etkinleştirilmez", () => {
	const blocks = parseMarkdown('<img src=x onerror="alert(1)"> [tıkla](javascript:alert(1))');
	assert.equal(blocks[0].type, "paragraph");
	assert.equal(blocks[0].children.some((token) => token.type === "link"), false);
	assert.match(blocks[0].children.map((token) => token.value || "").join(""), /<img/);
});

test("bitişik Python güvenlik kartı Markdown'da ayrı blok olur", () => {
	const blocks = parseMarkdown("Gemini açıklaması burada [2].PYTHON GÜVENLİK KARTI (İLAÇ GÜVENLİĞİ VE YAN ETKİLERİ)\nKart içeriği.");
	assert.equal(blocks.length, 2);
	assert.equal(blocks[0].type, "paragraph");
	assert.equal(blocks[1].type, "paragraph");
	assert.match(blocks[1].children.map((token) => token.value || "").join(""), /^PYTHON GÜVENLİK KARTI/);
});

test("DOM çıktısı yalnız izinli düğümler üretir; ham işaretleme HTML olarak ayrıştırılmaz", () => {
	const target = new FakeNode("div");
	renderMarkdown('# Başlık\n\n**Güvenli** <script>alert(1)</script>\n\n- [Kaynak](https://example.org/ref)', target, fakeDocument);
	const nodes = flatten(target);
	assert.equal(nodes.some((node) => node.tag === "script" || node.tag === "img"), false);
	assert.equal(nodes.some((node) => node.tag === "strong"), true);
	const link = nodes.find((node) => node.tag === "a");
	assert.ok(link);
	assert.equal(link.attributes.href, "https://example.org/ref");
	assert.equal(link.attributes.rel, "noopener noreferrer");
	assert.equal(nodes.some((node) => node.tag === "#text" && node.text.includes("<script>")), true);
});

test("model/API yanıtı SafeMarkdown ile DOM'a çiziliyor ve innerHTML kullanmıyor", () => {
	const fs = require("node:fs");
	const source = fs.readFileSync("static/script.js", "utf8");
	assert.equal(source.includes("innerHTML"), false);
	assert.match(source, /function renderMarkdown\(target, text\) \{\s*SafeMarkdown\.renderMarkdown\(text \|\| "", target, document\);\s*\}/);
});
