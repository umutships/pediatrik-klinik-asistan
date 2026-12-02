from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


class AppStartupTests(unittest.TestCase):
	def test_missing_gemini_key_exits_without_traceback(self):
		app_path = ROOT / "app.py"
		bootstrap = f"""
import runpy
import sys
import types

class MissingKeyProje(types.ModuleType):
    def __getattr__(self, name):
        raise RuntimeError('GEMINI_API_KEY bulunamadı. Proje kökünde .env dosyası oluşturun.')

sys.modules['Proje'] = MissingKeyProje('Proje')
runpy.run_path({str(app_path)!r}, run_name='__main__')
"""
		result = subprocess.run(
			[sys.executable, "-c", bootstrap],
			cwd=ROOT,
			capture_output=True,
			text=True,
			check=False,
		)
		self.assertEqual(result.returncode, 1)
		self.assertIn("GEMINI_API_KEY bulunamadı", result.stderr)
		self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
	unittest.main()
