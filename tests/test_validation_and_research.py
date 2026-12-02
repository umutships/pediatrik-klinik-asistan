import ast
import hashlib
import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / "Proje.py").read_text(encoding="utf-8"))


def named_nodes(names):
	result = []
	for node in TREE.body:
		if isinstance(node, ast.FunctionDef) and node.name in names:
			result.append(node)
		elif isinstance(node, ast.Assign) and any(
			isinstance(target, ast.Name) and target.id in names for target in node.targets
		):
			result.append(node)
	return result


class ValidationAndResearchTests(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		names = {
			"WEIGHT_RE", "AGE_RE", "PLAUSIBLE_WEIGHT_KG", "ascii_fold_turkish",
			"_num", "extract_numbers_from_text", "validate_parsed",
			"embedding_cache_key", "academic_research_response", "join_markdown_sections",
		}
		namespace = {
			"re": re, "hashlib": hashlib, "json": json,
			"EMBED_MODEL": "test-embedding-model",
		}
		exec(compile(ast.Module(body=named_nodes(names), type_ignores=[]), "Proje.py", "exec"), namespace)
		cls.validate_parsed = staticmethod(namespace["validate_parsed"])
		cls.embedding_cache_key = staticmethod(namespace["embedding_cache_key"])
		cls.research_function = namespace["academic_research_response"]
		cls.join_markdown_sections = staticmethod(namespace["join_markdown_sections"])

	def test_structured_form_suppresses_only_completion_messages(self):
		parsed, form_warnings, errors = self.validate_parsed(
			{"weight_kg": None, "age_months": None},
			"5 yaşında 15 kg çocuk için parasetamol dozu",
			report_completion_warnings=False,
		)
		self.assertEqual(errors, [])
		self.assertEqual(form_warnings, [])
		self.assertEqual(parsed["weight_kg"], 15)
		self.assertEqual(parsed["age_months"], 60)

	def test_free_text_keeps_completion_messages(self):
		_, warnings, errors = self.validate_parsed(
			{"weight_kg": None, "age_months": None},
			"5 yaşında 15 kg çocuk için parasetamol dozu",
		)
		self.assertEqual(errors, [])
		self.assertTrue(any("Kilo metinden tamamlandı" in warning for warning in warnings))
		self.assertTrue(any("Yaş metinden tamamlandı" in warning for warning in warnings))

	def test_structured_mode_keeps_mismatch_checks(self):
		parsed, warnings, errors = self.validate_parsed(
			{"weight_kg": 14, "age_months": 60},
			"5 yaşında 15 kg çocuk için parasetamol dozu",
			report_completion_warnings=False,
		)
		self.assertEqual(errors, [])
		self.assertEqual(parsed["weight_kg"], 15)
		self.assertTrue(any("Gemini 14 kg" in warning for warning in warnings))

	def test_agent_only_suppresses_completion_notices_for_structured_doses(self):
		agent = next(node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name == "academic_pediatric_agent")
		call = next(node for node in ast.walk(agent) if isinstance(node, ast.Call) and ast.unparse(node.func) == "validate_parsed")
		mode = next(keyword.value for keyword in call.keywords if keyword.arg == "report_completion_warnings")
		self.assertEqual(ast.unparse(mode), "structured_dose is None")

	def test_embedding_cache_key_changes_with_corpus_content(self):
		one = [{"id": "ACAD-01", "text": "research corpus"}]
		self.assertEqual(self.embedding_cache_key(one), self.embedding_cache_key(one))
		self.assertNotEqual(self.embedding_cache_key(one), self.embedding_cache_key(one + [
			{"id": "ACAD-04", "text": "additional corpus content"},
		]))
		self.assertNotEqual(self.embedding_cache_key(one), self.embedding_cache_key([
			{"id": "ACAD-01", "text": "different corpus"},
		]))

	def test_python_dose_response_uses_a_markdown_block_boundary(self):
		answer = self.join_markdown_sections(
			"Gemini açıklaması [2].",
			"=== TİTCK KÜB KARŞILAŞTIRMASI ===",
			"=== AKADEMİK YAN ETKİ ve AŞIRI KULLANIM BİLGİSİ ===",
		)
		self.assertIn("[2].\n\n=== TİTCK", answer)
		self.assertIn("=== TİTCK KÜB KARŞILAŞTIRMASI ===\n\n=== AKADEMİK", answer)

	def test_research_without_academic_pdf_returns_clear_response_without_gemini(self):
		namespace = {
			"ai_docs": [],
			"DISCLAIMER": "test disclaimer",
			"ACADEMIC_SOURCE_ISSUES": ["ACAD-03 — package missing"],
			"ai_search": lambda *args, **kwargs: self.fail("search should not run without documents"),
			"answer_research_with_gemini": lambda *args, **kwargs: self.fail("Gemini should not run without documents"),
		}
		exec(compile(ast.Module(body=[next(
			node for node in TREE.body if isinstance(node, ast.FunctionDef)
			and node.name == "academic_research_response"
		)], type_ignores=[]), "Proje.py", "exec"), namespace)
		result = namespace["academic_research_response"]("RAG", parsed={"intent": "research"})
		self.assertFalse(result["ok"])
		self.assertIn("kullanılabilir ACAD PDF kaynağı yok", result["answer"])
		self.assertEqual(result["evidence"], [])

	def test_partial_academic_corpus_adds_limitation_note(self):
		namespace = {
			"ai_docs": [{"id": "ACAD-01", "text": "available"}],
			"DISCLAIMER": "test disclaimer",
			"ACADEMIC_SOURCE_ISSUES": ["ACAD-03 — package missing"],
			"ai_search": lambda *args, **kwargs: [{"id": "ACAD-01"}],
			"answer_research_with_gemini": lambda question, hits: "Research answer",
		}
		exec(compile(ast.Module(body=[next(
			node for node in TREE.body if isinstance(node, ast.FunctionDef)
			and node.name == "academic_research_response"
		)], type_ignores=[]), "Proje.py", "exec"), namespace)
		result = namespace["academic_research_response"]("RAG")
		self.assertTrue(result["ok"])
		self.assertIn("Bazı araştırma kaynakları yüklenemediği için yanıt sınırlı kaynakla üretildi", result["answer"])


if __name__ == "__main__":
	unittest.main()
