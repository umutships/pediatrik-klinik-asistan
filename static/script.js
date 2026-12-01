"use strict";

const byId = (id) => document.getElementById(id);

function makeElement(tag, className, text) {
	const node = document.createElement(tag);
	if (className) node.className = className;
	if (text !== undefined && text !== null) node.textContent = String(text);
	return node;
}

function showTab(tab) {
	const calculator = tab === "calculator";
	byId("calculator-section").hidden = !calculator;
	byId("chat-section").hidden = calculator;
	byId("calculator-tab").setAttribute("aria-selected", String(calculator));
	byId("chat-tab").setAttribute("aria-selected", String(!calculator));
}

function updateIndicationField() {
	const required = byId("ilac").value === "amoxicillin";
	const group = byId("indication-group");
	const field = byId("endikasyon");
	group.hidden = !required;
	field.required = required;
	if (!required) field.value = "";
}

function ageLabel(months) {
	const value = Number(months);
	if (!Number.isFinite(value)) return "Belirtilmedi";
	if (value < 12) return `${value} ay`;
	const years = Math.floor(value / 12);
	const remainder = value % 12;
	return remainder ? `${years} yıl ${remainder} ay` : `${years} yıl`;
}

function renderMarkdown(target, text) {
	SafeMarkdown.renderMarkdown(text || "", target, document);
}

function addNotice(parent, title, message, severity = "warning", details = []) {
	const card = makeElement("section", `notice notice-${severity}`);
	card.setAttribute("role", severity === "warning" ? "alert" : "status");
	card.appendChild(makeElement("h3", "notice-title", title));
	if (message) card.appendChild(makeElement("p", "notice-message", message));
	if (details.length) {
		const list = makeElement("ul", "notice-list");
		for (const detail of details) list.appendChild(makeElement("li", "", detail));
		card.appendChild(list);
	}
	parent.appendChild(card);
	return card;
}

function renderSources(target, evidence = [], linkedSources = []) {
	const unique = new Map();
	for (const item of [...(evidence || []), ...(linkedSources || [])]) {
		if (!item || typeof item !== "object") continue;
		const key = item.url || `${item.title || item.source || "Kaynak"}:${item.page || ""}`;
		if (!unique.has(key)) unique.set(key, item);
	}
	const sources = [...unique.values()];
	target.replaceChildren();
	if (!sources.length) {
		target.hidden = true;
		return;
	}
	target.hidden = false;
	target.appendChild(makeElement("h3", "section-title", "Kaynaklar"));
	const list = makeElement("ul", "source-list");
	for (const source of sources) {
		const item = makeElement("li", "source-item");
		const label = source.label || source.title || source.source || source.id || "Kaynak";
		const metadata = [source.pmcid, source.source && source.source !== label ? source.source : null,
			source.page ? `Sayfa ${source.page}` : null].filter(Boolean).join(" · ");
		if (source.url && SafeMarkdown.safeHttpsUrl(source.url)) {
			const link = makeElement("a", "source-link", label);
			link.href = SafeMarkdown.safeHttpsUrl(source.url);
			link.target = "_blank";
			link.rel = "noopener noreferrer";
			item.appendChild(link);
		} else {
			item.appendChild(makeElement("span", "source-link", label));
		}
		if (metadata) item.appendChild(makeElement("span", "source-meta", metadata));
		if (source.text && source.text !== label) {
			const details = makeElement("details", "source-excerpt");
			details.appendChild(makeElement("summary", "", "Alıntıyı göster"));
			details.appendChild(makeElement("p", "", source.text));
			item.appendChild(details);
		}
		list.appendChild(item);
	}
	target.appendChild(list);
}

function addDoseCard(parent, item, parsed) {
	const card = makeElement("article", "dose-card");
	const label = item.drug === "paracetamol" ? "Parasetamol" :
		item.drug === "ibuprofen" ? "İbuprofen" :
		item.drug === "amoxicillin" ? "Amoksisilin" : item.drug;
	card.appendChild(makeElement("h3", "dose-card-title", label));
	if (item.blocked || !item.ok || !item.calculation) {
		addNotice(card, "Doz önerisi verilmedi", item.error || "Güvenlik kontrolü tamamlanamadı.", "warning", item.safety_warnings || []);
		parent.appendChild(card);
		return;
	}

	const calc = item.calculation;
	const details = makeElement("p", "patient-context",
		`${label} · ${ageLabel(parsed.age_months)} · ${parsed.weight_kg} kg`);
	card.appendChild(details);
	const grid = makeElement("dl", "dose-facts");
	const addFact = (term, value, className = "") => {
		const row = makeElement("div", `dose-fact ${className}`.trim());
		row.appendChild(makeElement("dt", "", term));
		row.appendChild(makeElement("dd", "", value));
		grid.appendChild(row);
	};
	const formatRange = (range) => range && Number.isFinite(Number(range.min)) && Number.isFinite(Number(range.max))
		? `${range.min}–${range.max} mg` : null;

	if (calc.single_dose_mg) addFact("Tek doz aralığı", formatRange(calc.single_dose_mg));
	if (calc.daily_max_mg !== undefined) addFact("Günlük maksimum", `${calc.daily_max_mg} mg`);
	if (calc.calculated_daily_mg) addFact("Hesaplanan günlük aralık", formatRange(calc.calculated_daily_mg));
	if (calc.interval_hours) addFact("Uygulama aralığı", `${calc.interval_hours.min}–${calc.interval_hours.max} saat`);
	if (calc.doses_per_day !== undefined) addFact("Günlük uygulama sayısı", `${calc.doses_per_day} kez`);
	if (item.display_limits && item.display_limits.max_doses_per_day !== undefined) {
		addFact("KÜB günlük uygulama üst sınırı", `${item.display_limits.max_doses_per_day} kez`, "dose-fact-limit");
	}
	if (calc.standard_daily_mg) addFact("Standart günlük doz aralığı", formatRange(calc.standard_daily_mg));
	if (calc.high_daily_mg) addFact("Yüksek günlük doz aralığı", formatRange(calc.high_daily_mg));
	card.appendChild(grid);

	const notes = item.titck_check && item.titck_check.warnings || [];
	if (notes.length) addNotice(card, "KÜB/KT sınırları ve uyarılar", "Ürün bilgileri farklılık gösterebilir; ilgili ürünün belgesi doğrulanmalıdır.", "caution", notes);
	if (calc.tier_selection) addNotice(card, "Endikasyon notu", calc.tier_selection, "info");
	if (item.explanation || item.answer) {
		const explanation = makeElement("div", "markdown-content dose-explanation");
		renderMarkdown(explanation, item.explanation || item.answer);
		card.appendChild(explanation);
	}

	const profile = item.safety_profile;
	if (profile) {
		const safety = makeElement("section", "safety-card");
		safety.appendChild(makeElement("h4", "", `${profile.name || label}: güvenlik bilgisi`));
		for (const [heading, key] of [["Olağan kullanımda görülebilen etkiler", "ordinary_effects"], ["Aşırı/yanlış kullanımda bildirilen etkiler", "excess_effects"], ["Acil değerlendirme gerektirebilen bulgular", "red_flags"]]) {
			if (!Array.isArray(profile[key]) || !profile[key].length) continue;
			safety.appendChild(makeElement("h5", "", heading));
			const list = makeElement("ul", "notice-list");
			for (const value of profile[key]) list.appendChild(makeElement("li", "", value));
			safety.appendChild(list);
		}
		if (profile.note) safety.appendChild(makeElement("p", "safety-note", profile.note));
		card.appendChild(safety);
	}
	parent.appendChild(card);
}

function renderDoseResult(data) {
	const root = byId("dose-output");
	root.replaceChildren();
	root.hidden = false;
	const parsed = data.parsed || {};
	const drugs = Array.isArray(parsed.drugs) ? parsed.drugs.map((item) => item.drug).filter(Boolean) : [];
	const resultItems = Array.isArray(data.results) ? data.results : [];
	const displayDrug = drugs.join(", ") || parsed.drug || byId("ilac").value.trim();

	if (data.intent === "suspected_exposure") {
		addNotice(root, "Şüpheli gerçek ilaç maruziyeti", "Otomatik doz hesabı yapılmadı. 114 Ulusal Zehir Danışma Merkezi ile hemen görüşün; solunum güçlüğü, nöbet, bilinç kaybı veya başka ağır belirtilerde 112’yi arayın. Kusturmaya çalışmayın.", "urgent");
		const answer = makeElement("div", "markdown-content");
		renderMarkdown(answer, data.answer || "");
		root.appendChild(answer);
		renderSources(byId("dose-sources"), data.safety_evidence || [], (data.safety_profile && data.safety_profile.sources) || []);
		return;
	}

	const context = makeElement("section", "patient-summary");
	context.appendChild(makeElement("h3", "section-title", "Girilen bilgiler"));
	context.appendChild(makeElement("p", "", `İlaç: ${displayDrug}`));
	if (parsed.age_months !== undefined && parsed.age_months !== null) context.appendChild(makeElement("p", "", `Yaş: ${ageLabel(parsed.age_months)}`));
	if (parsed.weight_kg !== undefined && parsed.weight_kg !== null) context.appendChild(makeElement("p", "", `Kilo: ${parsed.weight_kg} kg`));
	root.appendChild(context);

	if (Array.isArray(data.validation_warnings) && data.validation_warnings.length) {
		addNotice(root, "Girdi kontrolü", "Yaş veya kilo yorumlanırken uyarı oluştu.", "caution", data.validation_warnings);
	}

	if (resultItems.length) {
		const resultList = makeElement("div", "dose-results");
		for (const item of resultItems) addDoseCard(resultList, item, parsed);
		root.appendChild(resultList);
	} else if (data.error || data.answer) {
		addNotice(root, data.intent === "safety" ? "Güvenlik bilgisi" : "Sonuç oluşturulamadı",
			data.error || "", data.intent === "safety" ? "urgent" : "warning");
		if (data.answer) {
			const answer = makeElement("div", "markdown-content");
			renderMarkdown(answer, data.answer);
			root.appendChild(answer);
		}
	}

	if (data.disclaimer) root.appendChild(makeElement("p", "disclaimer", data.disclaimer));
	const evidence = resultItems.flatMap((item) => item.evidence || []);
	const kubSources = resultItems.flatMap((item) => item.reference_sources || (item.titck_check && item.titck_check.sources) || []);
	const safetySources = resultItems.flatMap((item) => (item.safety_profile && item.safety_profile.sources) || []);
	renderSources(byId("dose-sources"), [...evidence, ...resultItems.flatMap((item) => item.safety_evidence || [])], [...kubSources, ...safetySources]);
}

async function fetchJSON(url, body) {
	const response = await fetch(url, {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify(body),
	});
	const data = await response.json();
	if (!response.ok && !data.error) throw new Error(`İstek başarısız: ${response.status}`);
	return data;
}

async function hesapla() {
	const output = byId("dose-output");
	const formData = {
		yas: byId("yas").value,
		kilo: byId("kilo").value,
		ilac: byId("ilac").value,
		endikasyon: byId("endikasyon").value,
	};
	if (!formData.yas || !formData.kilo || !formData.ilac.trim()) {
		output.replaceChildren();
		addNotice(output, "Eksik bilgi", "Yaş, kilo ve ilaç adını girin.", "warning");
		output.hidden = false;
		return;
	}
	if (formData.ilac === "amoxicillin" && !formData.endikasyon) {
		output.replaceChildren();
		addNotice(output, "Endikasyon gerekli", "Amoksisilin için doz hesabı yapmadan önce Pnömoni (CAP) veya Akut Otitis Media (AOM) seçin.", "warning");
		output.hidden = false;
		byId("endikasyon").focus();
		return;
	}
	output.replaceChildren(makeElement("p", "loading", "Hesaplama güvenlik kontrollerinden geçiriliyor…"));
	output.hidden = false;
	try {
		const data = await fetchJSON("/hesapla", formData);
		renderDoseResult(data);
	} catch (error) {
		output.replaceChildren();
		addNotice(output, "İstek tamamlanamadı", error.message, "warning");
	}
}

async function soruSor() {
	const output = byId("chat-output");
	const question = byId("soru").value.trim();
	if (!question) {
		output.replaceChildren();
		addNotice(output, "Eksik bilgi", "Lütfen bir soru yazın.", "warning");
		output.hidden = false;
		return;
	}
	output.replaceChildren(makeElement("p", "loading", "Yanıt hazırlanıyor…"));
	output.hidden = false;
	try {
		const data = await fetchJSON("/soru", { soru: question });
		output.replaceChildren();
		if (data.intent === "suspected_exposure") {
			addNotice(output, "Şüpheli gerçek ilaç maruziyeti", "Doz hesaplanmadı. 114 Ulusal Zehir Danışma Merkezi ile görüşün; ağır belirtilerde 112’yi arayın. Kusturmaya çalışmayın.", "urgent");
		} else if (data.intent === "safety") {
			addNotice(output, "İlaç güvenliği bilgisi", "Aşağıdaki bilgiler tanı veya kişiye özel toksisite değerlendirmesi değildir.", "caution");
		}
		if (data.answer) {
			const answer = makeElement("div", "markdown-content");
			renderMarkdown(answer, data.answer);
			output.appendChild(answer);
		} else if (data.error) addNotice(output, "Yanıt oluşturulamadı", data.error, "warning");
		if (data.disclaimer) output.appendChild(makeElement("p", "disclaimer", data.disclaimer));
		const profiles = [...(data.safety_profiles || []), ...(data.safety_profile ? [data.safety_profile] : [])];
		renderSources(byId("chat-sources"), [...(data.evidence || []), ...(data.safety_evidence || [])],
			profiles.flatMap((profile) => profile.sources || []));
	} catch (error) {
		output.replaceChildren();
		addNotice(output, "İstek tamamlanamadı", error.message, "warning");
	}
}

document.addEventListener("DOMContentLoaded", () => {
	byId("calculator-tab").addEventListener("click", () => showTab("calculator"));
	byId("chat-tab").addEventListener("click", () => showTab("chat"));
	byId("ilac").addEventListener("change", updateIndicationField);
	byId("calculate-button").addEventListener("click", hesapla);
	byId("ask-button").addEventListener("click", soruSor);
	updateIndicationField();
	showTab("calculator");
});
