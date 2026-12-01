"""Pure dose-presentation and API guards; contains no clinical dose rules."""

from copy import deepcopy
import math


PRODUCT_CONFLICT_MESSAGE = (
	"PMC hesabı ile uygulanabilir TİTCK KÜB/KT sınırı uzlaştırılamadı. "
	"Ürün ve formülasyon bilgisi olmadığı için otomatik doz sonucu verilmedi; "
	"ilgili ürünün güncel KÜB/KT belgesi bir sağlık profesyoneli tarafından doğrulanmalıdır."
)


def validate_dose_request(data):
	"""Validate calculator fields without importing Flask or the clinical agent."""
	if not isinstance(data, dict):
		return None, "Geçerli bir JSON nesnesi gerekli."

	missing = [key for key in ("yas", "kilo", "ilac") if key not in data]
	if missing:
		return None, "Eksik alan(lar): " + ", ".join(missing)

	try:
		age_years = float(data["yas"])
		weight_kg = float(data["kilo"])
	except (TypeError, ValueError):
		return None, "Yaş ve kilo sayısal değer olmalıdır."

	if not math.isfinite(age_years) or age_years < 0 or age_years >= 18:
		return None, "Yaş 0 ile 18 yaş arasında olmalıdır; 18 yaş dahil değildir."
	if not math.isfinite(weight_kg) or weight_kg < 1.5 or weight_kg > 150:
		return None, "Kilo 1,5 ile 150 kg arasında olmalıdır."

	drug = data["ilac"]
	if not isinstance(drug, str) or not drug.strip():
		return None, "İlaç seçin. Desteklenen seçenekler: parasetamol, ibuprofen veya amoksisilin."
	drug_aliases = {
		"paracetamol": "paracetamol", "parasetamol": "paracetamol",
		"ibuprofen": "ibuprofen",
		"amoxicillin": "amoxicillin", "amoksisilin": "amoxicillin",
	}
	drug = drug_aliases.get(drug.strip().lower())
	if not drug:
		return None, "Desteklenmeyen ilaç. Parasetamol, ibuprofen veya amoksisilin seçin."

	indication = data.get("endikasyon")
	if indication is not None:
		if not isinstance(indication, str):
			return None, "Endikasyon seçimi geçersiz."
		indication = indication.strip().lower()
		if not indication:
			indication = None
		else:
			indication_aliases = {"cap": "cap", "pnömoni": "cap", "pnomoni": "cap",
				"aom": "aom", "akut otitis media": "aom", "akut otitis media (aom)": "aom"}
			indication = indication_aliases.get(indication)
			if indication is None:
				return None, "Desteklenmeyen endikasyon. Amoksisilin için Pnömoni (CAP) veya Akut Otitis Media (AOM) seçin."
	if drug == "amoxicillin" and indication is None:
		return None, "Amoksisilin doz hesabı için endikasyon seçin: Pnömoni (CAP) veya Akut Otitis Media (AOM)."
	if drug != "amoxicillin" and indication is not None:
		return None, "Endikasyon seçimi yalnızca amoksisilin için kullanılabilir."

	return {"yas": age_years, "kilo": weight_kg, "ilac": drug, "endikasyon": indication}, None


def _number(value):
	try:
		value = float(value)
		return value if math.isfinite(value) else None
	except (TypeError, ValueError):
		return None


def _near(actual, expected, tolerance=0.02):
	actual = _number(actual)
	return actual is not None and abs(actual - expected) <= tolerance


def validate_dose_candidate(drug, weight_kg, age_months, calculation,
		titck_check, dose_rules, titck_reference):
	"""Check each dose dimension independently and return reasons to withhold output.

	The passed rules are the project's existing PMC/TİTCK data. This function adds
	no clinical thresholds; it only checks calculations against those data and
	blocks cases the existing product-specific comparison marks as conflicting.
	"""
	issues = []
	w = _number(weight_kg)
	age = _number(age_months)
	if w is None or w < 1.5 or w > 150:
		issues.append("Kilo sınırı doğrulanamadı.")
	if age is None or age < 3 or age >= 216:
		issues.append("Yaş sınırı doğrulanamadı.")
	if not isinstance(calculation, dict) or not calculation.get("ok"):
		issues.append("Hesaplama sonucu doğrulanamadı.")
	if issues:
		return issues

	rule = dose_rules.get(drug)
	if drug == "amoxicillin":
		indication = calculation.get("indication") if isinstance(calculation, dict) else None
		rule = dose_rules.get("amoxicillin_cap" if indication == "community_acquired_pneumonia" else "amoxicillin_aom")
	ref = titck_reference.get(drug)
	if not rule or not ref:
		return ["İlaç için hem PMC kuralı hem TİTCK/KÜB karşılaştırması bulunamadı."]
	if ref.get("product_selection_required"):
		issues.append(PRODUCT_CONFLICT_MESSAGE)

	if titck_check:
		if titck_check.get("adjusted"):
			issues.append(PRODUCT_CONFLICT_MESSAGE)
		if titck_check.get("agrees_with_pmc") is False:
			issues.append(PRODUCT_CONFLICT_MESSAGE)
		for warning in titck_check.get("warnings", []):
			if ("bu hasta bu koşulu karşılamıyor" in warning.lower()
					or "kontrendikedir" in warning.lower()
					or "40 kg ve üzeri" in warning
					or warning.startswith("Hesaplanan günlük üst sınır")):
				issues.append(PRODUCT_CONFLICT_MESSAGE)

	if drug in ("paracetamol", "ibuprofen"):
		limits = rule
		dose = calculation.get("single_dose_mg") or {}
		if not _near(dose.get("min"), w * limits["single_mgkg_min"]):
			issues.append("Tek doz alt sınırı PMC kuralıyla eşleşmiyor.")
		if not _near(dose.get("max"), w * limits["single_mgkg_max"]):
			issues.append("Tek doz üst sınırı PMC kuralıyla eşleşmiyor.")
		daily_key = "daily_max_mgkg"
		if not _near(calculation.get("daily_max_mg"), w * limits[daily_key]):
			issues.append("Günlük maksimum PMC kuralıyla eşleşmiyor.")
		interval = calculation.get("interval_hours") or {}
		if (not _near(interval.get("min"), limits["interval_hours_min"])
				or not _near(interval.get("max"), limits["interval_hours_max"])):
			issues.append("Uygulama aralığı PMC kuralıyla eşleşmiyor.")
		if ref.get("max_doses_per_day") is None:
			issues.append("Günlük uygulama sayısı için KÜB üst sınırı bulunamadı.")

	elif drug == "amoxicillin" and calculation.get("indication") == "community_acquired_pneumonia":
		rule = dose_rules["amoxicillin_cap"]
		dose = calculation.get("single_dose_mg") or {}
		if not _near(dose.get("min"), w * rule["single_mgkg_min"]):
			issues.append("Tek doz alt sınırı PMC kuralıyla eşleşmiyor.")
		if not _near(dose.get("max"), w * rule["single_mgkg_max"]):
			issues.append("Tek doz üst sınırı PMC kuralıyla eşleşmiyor.")
		if calculation.get("doses_per_day") != rule["doses_per_day"]:
			issues.append("Günlük uygulama sayısı PMC kuralıyla eşleşmiyor.")
		daily = calculation.get("calculated_daily_mg") or {}
		cap = rule["daily_absolute_max_mg"]
		raw_daily_max = w * rule["single_mgkg_max"] * rule["doses_per_day"]
		daily_max = _number(daily.get("max"))
		if (daily_max is None or daily_max > cap
				or raw_daily_max > cap
				or daily_max > w * titck_reference["amoxicillin"]["daily_mgkg_range_under40kg"][1]):
			issues.append("Günlük maksimum PMC/TİTCK sınırlarıyla doğrulanamadı.")

	elif drug == "amoxicillin" and calculation.get("indication") == "acute_otitis_media":
		rule = dose_rules["amoxicillin_aom"]
		for output_key, rule_min, rule_max in (
			("standard_daily_mg", "standard_daily_mgkg_min", "standard_daily_mgkg_max"),
			("high_daily_mg", "high_daily_mgkg_min", "high_daily_mgkg_max"),
		):
			daily = calculation.get(output_key) or {}
			if not _near(daily.get("min"), w * rule[rule_min]):
				issues.append("Günlük doz alt sınırı PMC kuralıyla eşleşmiyor.")
			if not _near(daily.get("max"), w * rule[rule_max]):
				issues.append("Günlük doz üst sınırı PMC kuralıyla eşleşmiyor.")
		if weight_kg < 40:
			titck_max = w * titck_reference["amoxicillin"]["daily_mgkg_range_under40kg"][1]
			high = (calculation.get("high_daily_mg") or {}).get("max")
			if _number(high) is None or high > titck_max:
				issues.append("Günlük maksimum TİTCK/KÜB sınırıyla doğrulanamadı.")
	else:
		issues.append("Endikasyon ve hesaplama türü eşleşmiyor.")

	return list(dict.fromkeys(issues))


def guard_dose_api_response(payload, dose_rules, titck_reference):
	"""Re-check agent output at the API boundary and strip blocked numeric results."""
	result = deepcopy(payload)
	if not isinstance(result, dict) or result.get("intent") != "dose":
		return result

	items = result.get("results")
	if not isinstance(items, list):
		calculation = result.get("calculation")
		if not calculation:
			return result
		items = [{
			"drug": (result.get("parsed") or {}).get("drug"),
			"ok": True,
			"calculation": calculation,
			"titck_check": result.get("titck_check"),
			"answer": result.get("answer"),
			"evidence": result.get("evidence", []),
			"safety_profile": result.get("safety_profile"),
		}]

	checked = []
	for item in items:
		item = deepcopy(item)
		if item.get("ok"):
			parsed = result.get("parsed") or {}
			reasons = validate_dose_candidate(
				item.get("drug"), parsed.get("weight_kg"), parsed.get("age_months"),
				item.get("calculation"), item.get("titck_check"), dose_rules, titck_reference,
			)
			if reasons:
				item.update({"ok": False, "blocked": True, "error": PRODUCT_CONFLICT_MESSAGE,
					"safety_warnings": reasons, "calculation": None,
					"reference_sources": (item.get("titck_check") or {}).get("sources", [])})
				for key in ("titck_check", "answer", "explanation", "evidence", "safety_profile", "safety_evidence"):
					item.pop(key, None)
		checked.append(item)

	result["results"] = checked
	approved = [item for item in checked if item.get("ok") and item.get("calculation")]
	blocked = [item for item in checked if item.get("blocked")]
	if approved:
		first = approved[0]
		result["ok"] = True
		result["calculation"] = first.get("calculation")
		result["titck_check"] = first.get("titck_check")
		result["evidence"] = first.get("evidence", [])
		result["safety_profile"] = first.get("safety_profile")
		parts = [item.get("answer", "") for item in approved if item.get("answer")]
		parts.extend("⚠️ " + item["error"] for item in blocked)
		if parts:
			result["answer"] = "\n\n".join(parts)
		return result

	if blocked:
		result["ok"] = False
		result["calculation"] = None
		for key in ("titck_check", "evidence", "safety_profile", "safety_evidence"):
			result.pop(key, None)
		result["error"] = " ".join(dict.fromkeys(item["error"] for item in blocked))
		result["answer"] = "\n\n".join("⚠️ " + item["error"] for item in blocked)
	return result
