"""Small environment configuration helpers for application startup."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


def load_project_environment(project_root: Path) -> None:
	load_dotenv(project_root / ".env")


def require_gemini_api_key() -> str:
	value = os.environ.get("GEMINI_API_KEY", "").strip()
	if not value:
		raise RuntimeError(
			"GEMINI_API_KEY bulunamadı. Proje kökünde .env dosyası oluşturup "
			"GEMINI_API_KEY=... ekleyin (bkz. .env.example)."
		)
	return value
