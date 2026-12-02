(function (root, factory) {
	const api = factory();
	if (typeof module === "object" && module.exports) module.exports = api;
	if (root) root.SafeMarkdown = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
	"use strict";

	const SAFE_TAGS = new Set(["h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "strong", "em", "code", "pre", "blockquote", "a"]);

	function safeHttpsUrl(value) {
		try {
			const parsed = new URL(value);
			return parsed.protocol === "https:" ? parsed.href : null;
		} catch (_) {
			return null;
		}
	}

	function parseInline(input, depth = 0) {
		if (depth > 8) return [{ type: "text", value: input }];
		const tokens = [];
		let index = 0;
		let plain = "";
		const flush = () => {
			if (plain) tokens.push({ type: "text", value: plain });
			plain = "";
		};

		while (index < input.length) {
			const rest = input.slice(index);
			const link = rest.match(/^\[([^\]]+)\]\(([^\s)]+)(?:\s+"[^"]*")?\)/);
			if (link) {
				const href = safeHttpsUrl(link[2]);
				if (href) {
					flush();
					tokens.push({ type: "link", href, children: parseInline(link[1], depth + 1) });
				} else {
					plain += link[0];
				}
				index += link[0].length;
				continue;
			}

			let matched = false;
			for (const [marker, type] of [["**", "strong"], ["__", "strong"], ["`", "code"], ["*", "em"], ["_", "em"]]) {
				if (!rest.startsWith(marker)) continue;
				const end = input.indexOf(marker, index + marker.length);
				if (end <= index + marker.length) continue;
				const value = input.slice(index + marker.length, end);
				flush();
				tokens.push({ type, children: type === "code" ? null : parseInline(value, depth + 1), value: type === "code" ? value : null });
				index = end + marker.length;
				matched = true;
				break;
			}
			if (matched) continue;
			plain += input[index];
			index += 1;
		}
		flush();
		return tokens;
	}

	function parseMarkdown(markdown) {
		const blocks = [];
		let paragraph = [];
		let list = null;
		let code = null;
		const flushParagraph = () => {
			if (paragraph.length) blocks.push({ type: "paragraph", children: parseInline(paragraph.join(" ")) });
			paragraph = [];
		};
		const flushList = () => {
			if (list) blocks.push(list);
			list = null;
		};

		const separated = String(markdown || "").replace(
			/([^\n])\n?(?=PYTHON GÜVENLİK KARTI \(İLAÇ GÜVENLİĞİ VE YAN ETKİLERİ\)|=== AKADEMİK YAN ETKİ ve AŞIRI KULLANIM BİLGİSİ ===)/g,
			"$1\n\n",
		);
		for (const line of separated.replace(/\r\n?/g, "\n").split("\n")) {
			if (code) {
				if (/^\s*```/.test(line)) {
					blocks.push({ type: "pre", value: code.join("\n") });
					code = null;
				} else code.push(line);
				continue;
			}
			if (/^\s*```/.test(line)) {
				flushParagraph(); flushList(); code = [];
				continue;
			}
			if (!line.trim()) { flushParagraph(); flushList(); continue; }

			const heading = line.match(/^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/);
			if (heading) {
				flushParagraph(); flushList();
				blocks.push({ type: `h${heading[1].length}`, children: parseInline(heading[2]) });
				continue;
			}

			const quote = line.match(/^\s{0,3}>\s?(.*)$/);
			if (quote) {
				flushParagraph(); flushList();
				blocks.push({ type: "blockquote", children: parseInline(quote[1]) });
				continue;
			}

			const unordered = line.match(/^\s*[-*+]\s+(.+)$/);
			const ordered = line.match(/^\s*\d+[.)]\s+(.+)$/);
			const item = unordered || ordered;
			if (item) {
				flushParagraph();
				const type = unordered ? "ul" : "ol";
				if (list && list.type !== type) flushList();
				if (!list) list = { type, items: [] };
				list.items.push(parseInline(item[1]));
				continue;
			}
			flushList();
			paragraph.push(line.trim());
		}
		if (code) blocks.push({ type: "pre", value: code.join("\n") });
		flushParagraph(); flushList();
		return blocks;
	}

	function renderMarkdown(markdown, container, doc = document) {
		container.replaceChildren();
		const appendInline = (parent, tokens) => {
			for (const token of tokens) {
				if (token.type === "text") {
					parent.appendChild(doc.createTextNode(token.value));
					continue;
				}
				const tag = token.type === "link" ? "a" : token.type;
				if (!SAFE_TAGS.has(tag)) {
					parent.appendChild(doc.createTextNode(token.value || ""));
					continue;
				}
				const node = doc.createElement(tag);
				if (tag === "a") {
					const href = safeHttpsUrl(token.href);
					if (!href) {
						appendInline(parent, token.children);
						continue;
					}
					node.setAttribute("href", href);
					node.setAttribute("target", "_blank");
					node.setAttribute("rel", "noopener noreferrer");
				}
				if (tag === "code") node.appendChild(doc.createTextNode(token.value || ""));
				else if (token.children) appendInline(node, token.children);
				parent.appendChild(node);
			}
		};

		for (const block of parseMarkdown(markdown)) {
			const node = doc.createElement(block.type);
			if (block.type === "pre") {
				const code = doc.createElement("code");
				code.appendChild(doc.createTextNode(block.value));
				node.appendChild(code);
			}
			else if (block.type === "ul" || block.type === "ol") {
				for (const children of block.items) {
					const item = doc.createElement("li"); appendInline(item, children); node.appendChild(item);
				}
			} else appendInline(node, block.children || []);
			container.appendChild(node);
		}
	}

	return { parseMarkdown, renderMarkdown, safeHttpsUrl };
});
