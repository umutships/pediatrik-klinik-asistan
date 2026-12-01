import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from configuration import load_project_environment, require_gemini_api_key


class ConfigurationTests(unittest.TestCase):
	def test_project_env_file_is_loaded(self):
		with tempfile.TemporaryDirectory() as directory:
			Path(directory, ".env").write_text("GEMINI_API_KEY=test-secret\n", encoding="utf-8")
			with patch.dict(os.environ, {}, clear=True):
				load_project_environment(Path(directory))
				self.assertEqual(require_gemini_api_key(), "test-secret")

	def test_missing_api_key_has_actionable_error(self):
		with patch.dict(os.environ, {}, clear=True):
			with self.assertRaisesRegex(RuntimeError, r"GEMINI_API_KEY.*\.env.example"):
				require_gemini_api_key()


if __name__ == "__main__":
	unittest.main()
