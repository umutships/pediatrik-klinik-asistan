import ast
from pathlib import Path
import unittest


TREE = ast.parse(Path("Proje.py").read_text(encoding="utf-8"))


def function_node(name):
	return next(node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name == name)


class ExposureContractTests(unittest.TestCase):
	def test_real_exposure_guard_is_first_in_agent_flow(self):
		node = function_node("academic_pediatric_agent")
		first = node.body[0]
		self.assertIsInstance(first, ast.If)
		self.assertIsInstance(first.test, ast.Call)
		self.assertEqual(ast.unparse(first.test.func), "suspected_real_exposure")
		calls = [ast.unparse(item.func) for item in ast.walk(node) if isinstance(item, ast.Call)]
		self.assertLess(calls.index("suspected_real_exposure"), calls.index("parse_intent_with_gemini"))

	def test_exposure_warning_keeps_114_112_and_no_induced_vomiting(self):
		warning_assignment = next(
			node for node in TREE.body
			if isinstance(node, ast.Assign)
			and any(isinstance(target, ast.Name) and target.id == "EXPOSURE_WARNING" for target in node.targets)
		)
		warning = ast.literal_eval(warning_assignment.value)
		self.assertIn("114", warning)
		self.assertIn("112", warning)
		self.assertIn("Kusturmaya çalışmayın", warning)
		self.assertNotIn("kusturun", warning.lower())

	def test_web_routes_validate_inputs_and_guard_api_payload(self):
		app_source = Path("app.py").read_text(encoding="utf-8")
		self.assertIn("validate_dose_request(request.get_json(silent=True))", app_source)
		self.assertIn("jsonify(guard_api_response(sonuc))", app_source)
		self.assertIn("jsonify(guard_api_response(cevap))", app_source)
		self.assertIn('structured_dose={"drug": ilac, "indication": endikasyon}', app_source)

	def test_dose_form_separates_drug_and_amoxicillin_indication(self):
		template = Path("templates/index.html").read_text(encoding="utf-8")
		script = Path("static/script.js").read_text(encoding="utf-8")
		self.assertIn('id="ilac"', template)
		self.assertIn('id="endikasyon"', template)
		self.assertIn('value="cap">Pnömoni (CAP)', template)
		self.assertIn('value="aom">Akut Otitis Media (AOM)', template)
		self.assertIn('group.hidden = !required', script)
		self.assertIn('Amoksisilin için doz hesabı yapmadan önce', script)


if __name__ == "__main__":
	unittest.main()
