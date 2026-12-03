/* =========================================================
   Pediatrik Klinik Asistan — istemci tarafı
   ========================================================= */

const DRUGS = {
	paracetamol: { label: "Parasetamol", color: "#0ea5e9" },
	ibuprofen:   { label: "İbuprofen",   color: "#f97316" },
	amoxicillin: { label: "Amoksisilin", color: "#8b5cf6" },
};

const INDICATIONS = {
	community_acquired_pneumonia: "Toplum kökenli pnömoni",
	acute_otitis_media: "Akut otitis media",
	cap: "Toplum kökenli pnömoni",
	aom: "Akut otitis media",
};

const ICONS = {
	warn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m21.7 18-8-14a2 2 0 0 0-3.5 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3Z"/><path d="M12 9v4M12 17h.01"/></svg>',
	info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>',
	error: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/></svg>',
	check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
	phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2Z"/></svg>',
};

/* ---------------- Yardımcılar ---------------- */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

function esc(s) {
	return String(s ?? "")
		.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
		.replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function num(n) {
	if (n === null || n === undefined || isNaN(n)) return "—";
	return Number(n).toLocaleString("tr-TR", { maximumFractionDigits: 1 });
}

function range(r, unit = "mg") {
	if (!r) return "—";
	const v = r.min === r.max ? num(r.min) : `${num(r.min)}–${num(r.max)}`;
	return `${v}<small>${unit}</small>`;
}

function ageText(months) {
	if (months === null || months === undefined) return "—";
	const m = Math.round(months);
	const y = Math.floor(m / 12), r = m % 12;
	if (y === 0) return `${r} ay`;
	return r ? `${y} yaş ${r} ay` : `${y} yaş`;
}

function drugLabel(key) {
	return DRUGS[key]?.label || key || "—";
}

/** Gemini çıktısı için küçük ve güvenli bir markdown dönüştürücü. */
function md(text) {
	if (!text) return "";
	const lines = esc(String(text).replace(/\r/g, "")).split("\n");
	let html = "", list = null;

	const inline = (s) => s
		.replace(/`([^`]+)`/g, "<code>$1</code>")
		.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
		.replace(/(^|[^*])\*(?!\s)(.+?)\*(?!\*)/g, "$1<em>$2</em>")
		.replace(/\[(\d+(?:\s*[,–-]\s*\d+)*)\]/g, '<span class="cite">$1</span>')
		.replace(/(https?:\/\/[^\s<)]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');

	const closeList = () => { if (list) { html += `</${list}>`; list = null; } };

	for (const raw of lines) {
		const line = raw.trimEnd();
		let m;
		if (!line.trim()) { closeList(); continue; }
		if ((m = line.match(/^\s*#{1,6}\s+(.*)$/))) {
			closeList(); html += `<h4>${inline(m[1])}</h4>`;
		} else if ((m = line.match(/^\s*[-*•]\s+(.*)$/))) {
			if (list !== "ul") { closeList(); html += "<ul>"; list = "ul"; }
			html += `<li>${inline(m[1])}</li>`;
		} else if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
			if (list !== "ol") { closeList(); html += "<ol>"; list = "ol"; }
			html += `<li>${inline(m[1])}</li>`;
		} else {
			closeList(); html += `<p>${inline(line)}</p>`;
		}
	}
	closeList();
	return html;
}

function alertBox(type, body, title = "") {
	const icon = type === "danger" ? ICONS.error : type === "warn" ? ICONS.warn : ICONS.info;
	return `<div class="alert ${type}">${icon}<div>${title ? `<div class="alert-title">${esc(title)}</div>` : ""}${body}</div></div>`;
}

function collapse(title, body, { open = false, badge = "" } = {}) {
	return `<details class="collapse"${open ? " open" : ""}>
		<summary><span>${title}</span>${badge}</summary>
		<div class="collapse-body">${body}</div>
	</details>`;
}

/* ---------------- Yanıt bileşenleri ---------------- */
function statsFor(calc, tc) {
	if (!calc || !calc.ok) return "";
	const adj = tc?.adjusted || {};
	const cards = [];

	const stat = (label, value, { note = "", cls = "" } = {}) =>
		`<div class="stat ${cls}"><div class="stat-label">${label}</div><div class="stat-value">${value}</div>${note ? `<div class="stat-note">${note}</div>` : ""}</div>`;

	if (calc.single_dose_mg) {
		if (adj.single_dose_max_mg !== undefined) {
			cards.push(stat("Tek doz", range({ min: Math.min(calc.single_dose_mg.min, adj.single_dose_max_mg), max: adj.single_dose_max_mg }),
				{ cls: "adjusted", note: `TİTCK sınırı uygulandı <span class="strike">${num(calc.single_dose_mg.max)} mg</span>` }));
		} else {
			cards.push(stat("Tek doz", range(calc.single_dose_mg), { cls: "highlight", note: "PMC kuralına göre" }));
		}
	}
	if (calc.interval_hours) {
		cards.push(stat("Doz aralığı", range(calc.interval_hours, "saat"), { note: "her doz arası" }));
	}
	if (calc.doses_per_day) {
		cards.push(stat("Günlük doz sayısı", `${calc.doses_per_day}<small>×/gün</small>`));
	}
	if (calc.daily_max_mg !== undefined) {
		if (adj.daily_max_mg !== undefined) {
			cards.push(stat("Günlük maksimum", `${num(adj.daily_max_mg)}<small>mg</small>`,
				{ cls: "adjusted", note: `TİTCK sınırı uygulandı <span class="strike">${num(calc.daily_max_mg)} mg</span>` }));
		} else {
			cards.push(stat("Günlük maksimum", `${num(calc.daily_max_mg)}<small>mg</small>`, { note: "24 saatte" }));
		}
	}
	if (calc.calculated_daily_mg) {
		cards.push(stat("Günlük toplam", range(calc.calculated_daily_mg), {
			note: calc.daily_absolute_max_mg ? `mutlak üst sınır ${num(calc.daily_absolute_max_mg)} mg` : "",
		}));
	}
	if (calc.standard_daily_mg) {
		cards.push(stat("Standart doz (günlük)", range(calc.standard_daily_mg), { cls: "highlight", note: "bölünmüş dozlar" }));
	}
	if (calc.high_daily_mg) {
		cards.push(stat("Yüksek doz (günlük)", range(calc.high_daily_mg), { note: "risk faktörü varsa" }));
	}
	return `<div class="stats">${cards.join("")}</div>`;
}

function titckSection(tc) {
	if (!tc) return "";
	const badge = tc.agrees_with_pmc
		? `<span class="badge ok">${ICONS.check} Uyumlu</span>`
		: `<span class="badge warn">Fark var</span>`;
	const warnings = (tc.warnings || []).length
		? `<ul class="clean">${tc.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : "";
	const sources = (tc.sources || []).map(s =>
		`<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)}</a></li>`).join("");
	return collapse("📄 TİTCK KÜB karşılaştırması", `
		<p><strong>KÜB özeti:</strong> ${esc(tc.titck_summary)}</p>
		${warnings}
		<p class="muted small" style="margin:12px 0 4px">Kaynaklar (KÜB ürüne özeldir):</p>
		<ul class="clean small">${sources}</ul>`, { badge });
}

function safetySection(p, { open = false } = {}) {
	if (!p) return "";
	const list = (arr) => `<ul class="clean">${(arr || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul>`;
	const sources = (p.sources || []).map(s =>
		`<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.id)}</a> — <span class="muted">${esc(s.population || "")}</span></li>`).join("");
	return collapse(`⚠️ Yan etki &amp; güvenlik — ${esc(p.name || drugLabel(p.drug))}`, `
		<div style="display:grid;gap:14px">
			<div><div class="section-title">Olağan kullanımda görülebilen etkiler</div>${list(p.ordinary_effects)}</div>
			<div><div class="section-title">Aşırı / yanlış kullanımda olası etkiler <span class="badge info">tanı değildir</span></div>${list(p.excess_effects)}</div>
			<div><div class="section-title">🚩 Acil değerlendirme gerektiren bulgular</div>
				<div class="chip-row">${(p.red_flags || []).map(f => `<span class="flag">${esc(f)}</span>`).join("")}</div></div>
			${alertBox("info", `<p>${esc(p.note)}</p>`, "Kanıt sınırlaması")}
			<div><div class="section-title">Akademik kaynaklar</div><ul class="clean small">${sources}</ul></div>
		</div>`, { open });
}

function evidenceSection(hits, title = "📚 Kullanılan kaynak parçaları") {
	if (!hits || !hits.length) return "";
	const items = hits.map((h, i) => `
		<li class="source">
			<div class="source-num">${i + 1}</div>
			<div>
				<div class="source-title">${esc(h.title || h.source)}</div>
				<div class="source-meta">${esc(h.pmcid || h.source)} · sayfa ${esc(h.page)}${h.score !== undefined ? ` · benzerlik ${Number(h.score).toFixed(2)}` : ""}</div>
				<div class="source-text">${esc(h.text)}</div>
				${h.url ? `<a href="${esc(h.url)}" target="_blank" rel="noopener">${esc(h.url)}</a>` : ""}
			</div>
		</li>`).join("");
	return collapse(title, `<ul class="source-list">${items}</ul>`, { badge: `<span class="badge info">${hits.length}</span>` });
}

function drugResultCard(r) {
	const d = DRUGS[r.drug] || { label: r.drug, color: "#64748b" };
	const calc = r.calculation;
	const tc = r.titck_check;
	const indication = calc?.indication || r.indication;

	let badge = "";
	if (!r.ok) badge = `<span class="badge danger">Hesaplanamadı</span>`;
	else if (tc && !tc.agrees_with_pmc) badge = `<span class="badge warn">TİTCK farkı var</span>`;
	else if (tc) badge = `<span class="badge ok">${ICONS.check} TİTCK ile uyumlu</span>`;

	let body;
	if (!r.ok) {
		body = alertBox("danger", `<p>${esc(r.error || "Bilinmeyen hata")}</p>`);
	} else {
		body = `
			${statsFor(calc, tc)}
			${calc?.tier_selection ? alertBox("info", `<p>${esc(calc.tier_selection)}</p>`) : ""}
			${r.explanation ? `<div><div class="section-title">🧠 Açıklama</div><div class="prose">${md(r.explanation)}</div></div>` : ""}
			${titckSection(tc)}
			${safetySection(r.safety_profile)}
			${evidenceSection(r.evidence)}`;
	}

	return `<div class="card drug-result">
		<div class="drug-result-head">
			<h3><span class="drug-dot" style="--c:${d.color}"></span>${esc(d.label)}
				${indication ? `<span class="badge info">${esc(INDICATIONS[indication] || indication)}</span>` : ""}</h3>
			${badge}
		</div>
		<div class="drug-result-body">${body}</div>
	</div>`;
}

function emergencyBlock(answer) {
	const first = String(answer || "").split(/\n\s*\n?===/)[0];
	const lines = first.split("\n").map(s => s.replace(/^⚠️\s*/, "").trim()).filter(Boolean);
	const [title, ...rest] = lines;
	return `<div class="emergency">
		<h3>${ICONS.warn} ${esc(title || "Şüpheli ilaç maruziyeti")}</h3>
		${rest.map(l => `<p>${esc(l)}</p>`).join("")}
		<div class="call-row">
			<a class="call" href="tel:114">${ICONS.phone} 114 Zehir Danışma</a>
			<a class="call" href="tel:112">${ICONS.phone} 112 Acil</a>
		</div>
	</div>`;
}

/** Sunucu yanıtını (doz/güvenlik/araştırma/maruziyet) zengin HTML'e çevirir. */
function renderResponse(data) {
	const parts = [];
	const intent = data.intent;
	const parsed = data.parsed || {};

	if (intent === "suspected_exposure") {
		parts.push(emergencyBlock(data.answer));
		(data.safety_profiles || []).forEach(p => parts.push(safetySection(p, { open: true })));
		return parts.join("");
	}

	(data.validation_warnings || []).forEach(w => parts.push(alertBox("warn", `<p>${esc(w)}</p>`, "Girdi uyarısı")));

	if (intent === "dose" && data.results) {
		const drugs = data.results.map(r => drugLabel(r.drug)).join(", ");
		parts.push(`<div class="card patient-bar">
			<span class="pill">👶 Yaş: <b>${ageText(parsed.age_months)}</b></span>
			<span class="pill">⚖️ Kilo: <b>${num(parsed.weight_kg)} kg</b></span>
			<span class="pill">💊 ${esc(drugs)}</span>
		</div>`);
		if (data.results.length > 1 || (data.unsupported_drugs || []).length) {
			parts.push(alertBox("warn", "<p>Dozlar her ilaç için <strong>ayrı ayrı</strong> hesaplanmıştır. Birlikte/art arda kullanım ve etkileşimler değerlendirilmez; hekim veya eczacıya danışın.</p>", "Birden fazla ilaç"));
		}
		data.results.forEach(r => parts.push(drugResultCard(r)));
		if ((data.unsupported_drugs || []).length) {
			parts.push(alertBox("warn", `<p>${esc(data.unsupported_drugs.join(", "))}</p>`, "Desteklenmeyen ilaç(lar) — hesaplanmadı"));
		}
	} else if (intent === "safety" && data.safety_profiles) {
		if (data.safety_profiles.length > 1) {
			parts.push(alertBox("warn", "<p>Kartlar her ilaç için ayrı hazırlanmıştır; birlikte kullanım ve etkileşimler değerlendirilmez.</p>"));
		}
		data.safety_profiles.forEach(p => parts.push(safetySection(p, { open: data.safety_profiles.length === 1 })));
		parts.push(evidenceSection(data.safety_evidence, "📚 Güvenlik kanıt özetleri"));
	} else if (data.answer) {
		parts.push(`<div class="prose">${md(data.answer)}</div>`);
		parts.push(evidenceSection(data.evidence));
	}

	if (data.error && !data.answer) {
		parts.push(alertBox("danger", `<p>${esc(data.error)}</p>`, "Hesaplanamadı"));
	}

	if (!parts.length) parts.push(alertBox("info", "<p>Sonuç bulunamadı.</p>"));
	return parts.join("");
}

async function postJSON(url, body) {
	let res;
	try {
		res = await fetch(url, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify(body),
		});
	} catch {
		throw new Error("Sunucuya ulaşılamadı. Uygulamanın çalıştığından emin olun.");
	}
	let data;
	try { data = await res.json(); } catch { throw new Error(`Sunucu geçersiz yanıt döndürdü (HTTP ${res.status}).`); }
	if (!res.ok && data?.error) throw new Error(data.error);
	return data;
}

/* ---------------- Tema ---------------- */
$("#theme-toggle").addEventListener("click", () => {
	const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
	document.documentElement.dataset.theme = next;
	localStorage.setItem("theme", next);
});

/* ---------------- Sekmeler ---------------- */
function moveIndicator() {
	const active = $(".tab.active");
	const ind = $(".tab-indicator");
	if (!active || !ind) return;
	const a = active.getBoundingClientRect();
	const p = active.parentElement.getBoundingClientRect();
	ind.style.left = "0";
	ind.style.width = a.width + "px";
	ind.style.transform = `translateX(${a.left - p.left - active.parentElement.clientLeft}px)`;
}

$$(".tab").forEach(tab => tab.addEventListener("click", () => {
	$$(".tab").forEach(t => t.classList.toggle("active", t === tab));
	$$(".panel").forEach(p => p.classList.toggle("active", p.id === tab.dataset.tab));
	moveIndicator();
	if (tab.dataset.tab === "chat") $("#soru").focus();
}));
window.addEventListener("resize", moveIndicator);
window.addEventListener("load", moveIndicator);
moveIndicator();

/* ---------------- Doz hesaplama formu ---------------- */
const state = { yasBirimi: "yil", ilac: null, endikasyon: null };

function bindSegmented(container, onChange) {
	$$(".seg", container).forEach(btn => btn.addEventListener("click", () => {
		$$(".seg", container).forEach(b => b.classList.toggle("active", b === btn));
		onChange(btn.dataset.value);
	}));
}

bindSegmented($("#yas-birimi"), v => {
	state.yasBirimi = v;
	$("#yas").placeholder = v === "ay" ? "örn. 18" : "örn. 5";
});
bindSegmented($("#endikasyon"), v => { state.endikasyon = v; });

$$("#drug-picker .drug").forEach(btn => btn.addEventListener("click", () => {
	$$("#drug-picker .drug").forEach(b => b.classList.toggle("active", b === btn));
	state.ilac = btn.dataset.value;
	$("#endikasyon-field").hidden = state.ilac !== "amoxicillin";
}));

function showFormError(msg, field) {
	const box = $("#calc-error");
	box.textContent = msg;
	box.hidden = !msg;
	$$("#calc-form input").forEach(i => i.classList.remove("invalid"));
	if (field) { field.classList.add("invalid"); field.focus(); }
}

const LOADING_STEPS = ["Hasta bilgileri doğrulanıyor…", "Python kurallarıyla doz hesaplanıyor…", "Akademik kaynaklar taranıyor…", "TİTCK KÜB ile karşılaştırılıyor…", "Açıklama hazırlanıyor…"];

function skeleton() {
	return `<div class="card skeleton">
		<div class="loading-note"><span class="spinner"></span><span id="loading-step">${LOADING_STEPS[0]}</span></div>
		<div class="sk w40"></div>
		<div class="stats"><div class="sk lg"></div><div class="sk lg"></div><div class="sk lg"></div></div>
		<div class="sk w80"></div><div class="sk"></div><div class="sk w60"></div>
	</div>`;
}

$("#calc-form").addEventListener("submit", async (e) => {
	e.preventDefault();
	const yasEl = $("#yas"), kiloEl = $("#kilo");
	const yas = parseFloat(String(yasEl.value).replace(",", "."));
	const kilo = parseFloat(String(kiloEl.value).replace(",", "."));
	const maxYas = state.yasBirimi === "ay" ? 215 : 17;

	if (isNaN(yas) || yas < 0 || yas > maxYas) return showFormError(`Yaş 0–${maxYas} ${state.yasBirimi === "ay" ? "ay" : "yıl"} arasında olmalıdır.`, yasEl);
	if (isNaN(kilo) || kilo <= 0 || kilo > 150) return showFormError("Kilo 0–150 kg arasında olmalıdır.", kiloEl);
	if (!state.ilac) return showFormError("Lütfen bir ilaç seçin.");
	if (state.ilac === "amoxicillin" && !state.endikasyon) return showFormError("Amoksisilin için endikasyon seçin.");
	showFormError("");

	const btn = $("#calc-btn");
	const out = $("#sonuc");
	btn.disabled = true;
	btn.classList.add("loading");
	out.innerHTML = skeleton();

	let step = 0;
	const timer = setInterval(() => {
		step = Math.min(step + 1, LOADING_STEPS.length - 1);
		const el = $("#loading-step");
		if (el) el.textContent = LOADING_STEPS[step];
	}, 1800);

	try {
		const data = await postJSON("/hesapla", {
			yas, kilo,
			yas_birimi: state.yasBirimi,
			ilac: state.ilac,
			endikasyon: state.endikasyon,
		});
		out.innerHTML = renderResponse(data);
	} catch (err) {
		out.innerHTML = alertBox("danger", `<p>${esc(err.message)}</p>`, "Hata");
	} finally {
		clearInterval(timer);
		btn.disabled = false;
		btn.classList.remove("loading");
		if (window.innerWidth <= 900) out.scrollIntoView({ behavior: "smooth", block: "start" });
	}
});

/* ---------------- Sohbet ---------------- */
const chatLog = $("#chat-log");
const chatInput = $("#soru");
const sendBtn = $("#send-btn");
const welcomeHTML = $("#chat-welcome").outerHTML;

function addMessage(role, html) {
	$("#chat-welcome")?.remove();
	const el = document.createElement("div");
	el.className = `msg ${role}`;
	el.innerHTML = `<div class="avatar">${role === "user" ? "🧑" : "🩺"}</div><div class="bubble">${html}</div>`;
	chatLog.appendChild(el);
	chatLog.scrollTop = chatLog.scrollHeight;
	return el;
}

function autoGrow() {
	chatInput.style.height = "auto";
	chatInput.style.height = Math.min(chatInput.scrollHeight, 180) + "px";
}

async function soruSor(text) {
	const soru = (text ?? chatInput.value).trim();
	if (!soru || sendBtn.disabled) return;

	chatInput.value = "";
	autoGrow();
	addMessage("user", esc(soru));
	const pending = addMessage("bot", `<div class="typing"><span></span><span></span><span></span></div>`);
	sendBtn.disabled = true;

	try {
		const data = await postJSON("/soru", { soru });
		$(".bubble", pending).innerHTML = renderResponse(data);
	} catch (err) {
		$(".bubble", pending).innerHTML = alertBox("danger", `<p>${esc(err.message)}</p>`, "Hata");
	} finally {
		sendBtn.disabled = false;
		chatInput.focus();
		chatLog.scrollTo({ top: pending.offsetTop - 12, behavior: "smooth" });
	}
}

$("#chat-form").addEventListener("submit", (e) => { e.preventDefault(); soruSor(); });

chatInput.addEventListener("input", autoGrow);
chatInput.addEventListener("keydown", (e) => {
	if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
		e.preventDefault();
		soruSor();
	}
});

chatLog.addEventListener("click", (e) => {
	const chip = e.target.closest(".chip");
	if (chip) soruSor(chip.textContent);
});

$("#chat-clear").addEventListener("click", () => {
	chatLog.innerHTML = welcomeHTML;
});