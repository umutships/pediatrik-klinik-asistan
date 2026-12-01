import ast
import json
from pathlib import Path
import unittest

from dose_safety import (
	PRODUCT_CONFLICT_MESSAGE,
	guard_dose_api_response,
	validate_dose_candidate,
	validate_dose_request,
)


def load_rule_dict(name):
	tree = ast.parse(Path("Proje.py").read_text(encoding="utf-8"))
	for node in tree.body:
		if isinstance(node, ast.Assign) and any(
			isinstance(target, ast.Name) and target.id == name for target in node.targets
		):
			return ast.literal_eval(node.value)
	raise AssertionError(f"{name} assignment not found")


DOSE_RULES = load_rule_dict("DOSE_RULES")
TITCK_REFERENCE = load_rule_dict("TITCK_REFERENCE")


class DoseSafetyTests(unittest.TestCase):
	def make_single_dose(self, drug="ibuprofen", weight=25):
		rule = DOSE_RULES[drug]
		return {
			"ok": True,
			"drug": drug,
			"single_dose_mg": {
				"min": weight * rule["single_mgkg_min"],
				"max": weight * rule["single_mgkg_max"],
			},
			"daily_max_mg": weight * rule["daily_max_mgkg"],
			"interval_hours": {
				"min": rule["interval_hours_min"],
				"max": rule["interval_hours_max"],
			},
		}

	def check(self, drug, weight, age, calculation, titck=None):
		return validate_dose_candidate(drug, weight, age, calculation, titck or {
			"adjusted": {}, "agrees_with_pmc": True, "warnings": [],
		}, DOSE_RULES, TITCK_REFERENCE)

	def test_normal_dose_passes_independent_single_daily_and_interval_checks(self):
		calculation = self.make_single_dose()
		self.assertEqual(self.check("ibuprofen", 25, 96, calculation), [])

	def test_weight_and_age_boundaries_block_result(self):
		calculation = self.make_single_dose()
		self.assertTrue(self.check("ibuprofen", 151, 96, calculation))
		self.assertTrue(self.check("ibuprofen", 25, 216, calculation))
		self.assertTrue(self.check("ibuprofen", 25, 2, calculation))

	def test_single_dose_limit_is_checked_independently(self):
		calculation = self.make_single_dose()
		calculation["single_dose_mg"]["max"] += 1
		self.assertTrue(any("Tek doz üst" in issue for issue in self.check("ibuprofen", 25, 96, calculation)))

	def test_daily_maximum_is_checked_independently(self):
		calculation = self.make_single_dose()
		calculation["daily_max_mg"] += 1
		self.assertTrue(any("Günlük maksimum" in issue for issue in self.check("ibuprofen", 25, 96, calculation)))

	def test_interval_is_checked_independently(self):
		calculation = self.make_single_dose()
		calculation["interval_hours"]["min"] = 4
		self.assertTrue(any("Uygulama aralığı" in issue for issue in self.check("ibuprofen", 25, 96, calculation)))

	def test_pmc_and_kub_conflict_blocks_paracetamol_calculation(self):
		weight = 40
		rule = DOSE_RULES["paracetamol"]
		calculation = {
			"ok": True,
			"single_dose_mg": {"min": weight * rule["single_mgkg_min"], "max": weight * rule["single_mgkg_max"]},
			"daily_max_mg": weight * rule["daily_max_mgkg"],
			"interval_hours": {"min": rule["interval_hours_min"], "max": rule["interval_hours_max"]},
		}
		titck = {
			"adjusted": {"single_dose_max_mg": 500, "daily_max_mg": 2000},
			"agrees_with_pmc": False,
			"warnings": ["KÜB source cap conflict"],
		}
		issues = self.check("paracetamol", weight, 120, calculation, titck)
		self.assertTrue(issues)
		self.assertIn(PRODUCT_CONFLICT_MESSAGE, issues)

	def test_unselected_paracetamol_kub_product_is_withheld_even_without_high_weight(self):
		calculation = self.make_single_dose("paracetamol", weight=20)
		issues = self.check("paracetamol", 20, 60, calculation)
		self.assertIn(PRODUCT_CONFLICT_MESSAGE, issues)

	def test_api_boundary_removes_conflicting_dose_values_and_answer(self):
		payload = {
			"ok": True,
			"intent": "dose",
			"parsed": {"drug": "paracetamol", "weight_kg": 40, "age_months": 120},
			"results": [{
				"drug": "paracetamol", "ok": True,
				"calculation": {"single_dose_mg": {"min": 400, "max": 600}, "daily_max_mg": 2400, "ok": True},
				"titck_check": {"adjusted": {"single_dose_max_mg": 500, "daily_max_mg": 2000}, "agrees_with_pmc": False, "warnings": []},
				"answer": "Tek doz 400–600 mg; günlük maksimum 2400 mg",
				"evidence": [{"text": "evidence"}],
			}],
			"calculation": {"single_dose_mg": {"min": 400, "max": 600}, "daily_max_mg": 2400},
			"answer": "Tek doz 400–600 mg; günlük maksimum 2400 mg",
		}
		guarded = guard_dose_api_response(payload, DOSE_RULES, TITCK_REFERENCE)
		self.assertFalse(guarded["ok"])
		self.assertIsNone(guarded["calculation"])
		self.assertIsNone(guarded["results"][0]["calculation"])
		self.assertNotIn("titck_check", guarded["results"][0])
		self.assertNotIn("evidence", guarded["results"][0])
		self.assertNotIn("600", json.dumps(guarded, ensure_ascii=False))
		self.assertIn("ürün ve formülasyon bilgisi olmadığı", guarded["answer"].lower())

	def test_daily_total_above_amoxicillin_absolute_cap_is_blocked_even_if_clamped(self):
		weight = 38
		rule = DOSE_RULES["amoxicillin_cap"]
		calculation = {
			"ok": True,
			"indication": "community_acquired_pneumonia",
			"single_dose_mg": {"min": weight * 40, "max": weight * 45},
			"doses_per_day": 2,
			"calculated_daily_mg": {"min": 3000, "max": 3000},
		}
		self.assertTrue(self.check("amoxicillin", weight, 60, calculation))

	def test_missing_or_invalid_request_fields_are_rejected(self):
		self.assertEqual(validate_dose_request({"yas": 4, "kilo": 18}), (None, "Eksik alan(lar): ilac"))
		self.assertIsNone(validate_dose_request({"yas": 4, "kilo": 18, "ilac": "ibuprofen"})[1])
		self.assertIsNotNone(validate_dose_request({"yas": 18, "kilo": 18, "ilac": "ibuprofen"})[1])
		self.assertIsNotNone(validate_dose_request({"yas": 0, "kilo": 18, "ilac": "ibuprofen"})[1])

	def test_amoxicillin_requires_supported_indication(self):
		base = {"yas": 4, "kilo": 18, "ilac": "amoxicillin"}
		data, error = validate_dose_request(base)
		self.assertIsNone(data)
		self.assertIn("endikasyon seçin", error)
		_, error = validate_dose_request({**base, "endikasyon": ""})
		self.assertIn("endikasyon seçin", error)
		data, error = validate_dose_request({**base, "endikasyon": "cap"})
		self.assertIsNone(error)
		self.assertEqual(data["endikasyon"], "cap")
		data, error = validate_dose_request({**base, "endikasyon": "bronşit"})
		self.assertIsNone(data)
		self.assertIn("Desteklenmeyen endikasyon", error)

	def test_unsupported_drug_and_non_amoxicillin_indication_are_rejected(self):
		_, error = validate_dose_request({"yas": 4, "kilo": 18, "ilac": "azitromisin"})
		self.assertIn("Desteklenmeyen ilaç", error)
		_, error = validate_dose_request({"yas": 4, "kilo": 18, "ilac": "ibuprofen", "endikasyon": "cap"})
		self.assertIn("yalnızca amoksisilin", error)


if __name__ == "__main__":
	unittest.main()
