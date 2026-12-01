import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


def load_app_module():
	project_stub = types.ModuleType("Proje")
	project_stub.academic_pediatric_agent = lambda *args, **kwargs: {"ok": True, "answer": "test"}
	project_stub.guard_api_response = lambda payload: payload
	module_name = "_pediatric_test_app"
	spec = importlib.util.spec_from_file_location(module_name, Path(__file__).resolve().parents[1] / "app.py")
	module = importlib.util.module_from_spec(spec)
	with patch.dict(sys.modules, {"Proje": project_stub, module_name: module}):
		spec.loader.exec_module(module)
	return module


class WebAppTests(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app_module = load_app_module()
		cls.app_module.app.config.update(TESTING=True)

	def setUp(self):
		self.client = self.app_module.app.test_client()

	def assert_bad_request(self, response):
		self.assertEqual(response.status_code, 400)
		self.assertEqual(set(response.get_json()), {"error"})

	def test_calculator_rejects_missing_json_and_required_fields(self):
		self.assert_bad_request(self.client.post("/hesapla"))
		self.assert_bad_request(self.client.post("/hesapla", json={"yas": 4, "kilo": 18}))

	def test_calculator_rejects_non_numeric_or_non_positive_age_and_weight(self):
		for payload in (
			{"yas": "dört", "kilo": 18, "ilac": "ibuprofen"},
			{"yas": 0, "kilo": 18, "ilac": "ibuprofen"},
			{"yas": 4, "kilo": 0, "ilac": "ibuprofen"},
		):
			with self.subTest(payload=payload):
				self.assert_bad_request(self.client.post("/hesapla", json=payload))

	def test_question_route_rejects_missing_json_and_required_question(self):
		self.assert_bad_request(self.client.post("/soru"))
		self.assert_bad_request(self.client.post("/soru", json={}))
		self.assert_bad_request(self.client.post("/soru", json={"soru": "  "}))

	def test_debug_is_disabled_unless_flask_debug_is_one(self):
		for value, expected in ((None, False), ("0", False), ("true", False), ("1", True)):
			with self.subTest(value=value):
				if value is None:
					with patch.dict("os.environ", {}, clear=True):
						self.assertEqual(self.app_module.debug_enabled(), expected)
				else:
					with patch.dict("os.environ", {"FLASK_DEBUG": value}, clear=True):
						self.assertEqual(self.app_module.debug_enabled(), expected)


if __name__ == "__main__":
	unittest.main()
