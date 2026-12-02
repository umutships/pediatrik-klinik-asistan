"""Acquire only the exact, allow-listed source PDFs in sources.json."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import quote, urlparse

import boto3
import requests
try:
	from pypdf import PdfReader
except ImportError:  # Lets diagnostics and acquisition helpers load before dependencies are installed.
	PdfReader = None
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "sources.json"
PROJECT_DIR = ROOT / "pediatrik_rag"
PMC_BUCKET = "pmc-oa-opendata"
DOWNLOAD_ATTEMPTS = 3
DOWNLOAD_TIMEOUT = (5, 20)
DOWNLOAD_BACKOFF_SECONDS = 1


def load_sources():
	return json.loads(MANIFEST.read_text(encoding="utf-8"))["documents"]


def pdf_validation_error(path: Path, source: dict) -> str | None:
	if not path.is_file():
		return "file is missing"
	if path.stat().st_size < source.get("minimum_size_bytes", 10_000):
		return f"file is smaller than minimum_size_bytes ({source.get('minimum_size_bytes', 10_000)})"
	with path.open("rb") as stream:
		if stream.read(5) != b"%PDF-":
			return "file does not have a PDF signature"
	reader_error = None
	try:
		if PdfReader is None:
			raise RuntimeError("pypdf is not installed")
		reader = PdfReader(str(path))
		text = " ".join((page.extract_text() or "") for page in reader.pages[:3]).casefold()
	except Exception as exc:
		reader_error = f"{type(exc).__name__}: {exc}"
		text = ""
	if not text.strip():
		pdftotext = shutil.which("pdftotext")
		if pdftotext:
			try:
				result = subprocess.run(
					[pdftotext, "-f", "1", "-l", "3", "-layout", str(path), "-"],
					capture_output=True, text=True, timeout=30, check=True,
				)
				text = result.stdout.casefold()
			except Exception as exc:
				return f"PDF content extraction failed (pypdf: {reader_error or 'no text'}; pdftotext: {type(exc).__name__}: {exc})"
		else:
			return f"PDF content extraction failed (pypdf: {reader_error or 'no text'}; pdftotext is not installed)"
	terms = {word.strip(".,:;!?()[]{}\"'").casefold() for word in source["title"].split()}
	terms = {word for word in terms if len(word) > 3}
	words = set(re.findall(r"[\w-]+", text, flags=re.UNICODE))
	match = len(terms & words) / len(terms) if terms else 0
	if not terms or match < 0.45:
		return f"title check failed ({match:.0%} matched; at least 45% required)"
	expected = source.get("sha256")
	if expected:
		digest = hashlib.sha256(path.read_bytes()).hexdigest()
		if digest.lower() != expected.lower():
			return "SHA-256 does not match the manifest"
	return None


def valid_pdf(path: Path, source: dict) -> bool:
	return pdf_validation_error(path, source) is None


def source_url(source: dict) -> str:
	"""Return the direct PMC object path template or official manifest endpoint."""
	if source.get("pmcid"):
		return (f"https://{PMC_BUCKET}.s3.amazonaws.com/{source['pmcid']}.<version>/"
			f"{source['pmcid']}.<version>.pdf (NCBI PMC OA S3; version discovered at download time)")
	return source.get("download_url") or source.get("original_source_url") or "(manifest has no URL)"


def _issue(source: dict, reason: str) -> str:
	destination = PROJECT_DIR / source["filename"]
	return (
		f"{source['id']} — {source['filename']} ({source['title']})\n"
		f"   URL: {source_url(source)}\n"
		f"   Reason: {reason}\n"
		f"   Fix: Check network/DNS and source availability, then retry. If downloading manually, "
		f"use this exact article from its official source, verify its license, and place it at "
		f"{destination}. Do not substitute another article."
	)


def _download_pmc(source: dict, destination: Path) -> bool:
	"""Fetch the exact PMCID entry from NCBI's public OA archive, if present."""
	client = boto3.client("s3", config=Config(
		signature_version=UNSIGNED,
		connect_timeout=DOWNLOAD_TIMEOUT[0],
		read_timeout=DOWNLOAD_TIMEOUT[1],
		retries={"total_max_attempts": 1, "mode": "standard"},
	))
	pmcid = source["pmcid"]
	response = client.list_objects_v2(Bucket=PMC_BUCKET, Prefix=f"{pmcid}.", Delimiter="/")
	prefixes = [item["Prefix"] for item in response.get("CommonPrefixes", [])]
	while response.get("IsTruncated"):
		response = client.list_objects_v2(
			Bucket=PMC_BUCKET, Prefix=f"{pmcid}.", Delimiter="/",
			ContinuationToken=response["NextContinuationToken"],
		)
		prefixes.extend(item["Prefix"] for item in response.get("CommonPrefixes", []))
	if not prefixes:
		raise FileNotFoundError(f"NCBI PMC OA archive returned no package for {pmcid}")
	valid_prefixes = [p for p in prefixes if re.fullmatch(re.escape(pmcid) + r"\.\d+/", p)]
	if not valid_prefixes:
		raise FileNotFoundError(f"NCBI PMC OA archive returned no versioned object prefix for {pmcid}")
	key_prefix = sorted(valid_prefixes, key=lambda value: int(value.rstrip("/").split(".")[-1]), reverse=True)[0]
	response = client.list_objects_v2(Bucket=PMC_BUCKET, Prefix=key_prefix)
	expected = key_prefix + key_prefix.rstrip("/").split("/")[-1] + ".pdf"
	keys = [row["Key"] for row in response.get("Contents", [])]
	key = expected if expected in keys else None
	if not key:
		raise FileNotFoundError(f"NCBI PMC OA package for {pmcid} contains no expected PDF object")
	with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".part", delete=False) as handle:
		tmp = Path(handle.name)
	try:
		object_url = f"https://{PMC_BUCKET}.s3.amazonaws.com/{quote(key, safe='/')}"
		try:
			client.download_file(PMC_BUCKET, key, str(tmp))
		except Exception as exc:
			raise RuntimeError(f"GET {object_url} failed: {exc}") from exc
		validation_error = pdf_validation_error(tmp, source)
		if validation_error:
			raise ValueError(f"downloaded PDF from {object_url} failed validation: {validation_error}")
		os.replace(tmp, destination)
		return True
	finally:
		tmp.unlink(missing_ok=True)


def _download_official_url(source: dict, destination: Path) -> bool:
	url = source.get("download_url")
	if not url:
		raise ValueError("manifest has no direct PDF download_url")
	allowed = set(source.get("allowed_hosts", []))
	if urlparse(url).hostname not in allowed:
		raise ValueError(f"Non-allow-listed source host: {urlparse(url).hostname}")
	with requests.get(url, stream=True, timeout=DOWNLOAD_TIMEOUT, allow_redirects=True) as response:
		response.raise_for_status()
		if response.url and urlparse(response.url).hostname not in allowed:
			raise ValueError(f"Redirect left the source's official allow-list: {response.url}")
		with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".part", delete=False) as handle:
			tmp = Path(handle.name)
		try:
			with tmp.open("wb") as stream:
				for block in response.iter_content(128 * 1024):
					if block:
						stream.write(block)
			validation_error = pdf_validation_error(tmp, source)
			if validation_error:
				raise ValueError(f"downloaded PDF failed validation: {validation_error}")
			os.replace(tmp, destination)
			return True
		finally:
			tmp.unlink(missing_ok=True)


def _is_retryable_download_error(exc: Exception) -> bool:
	if isinstance(exc, (
		requests.Timeout,
		requests.ConnectionError,
		requests.exceptions.ChunkedEncodingError,
	)):
		return True
	if isinstance(exc, ClientError):
		status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
		return status == 429 or (status is not None and status >= 500)
	if isinstance(exc, BotoCoreError):
		return True
	response = getattr(exc, "response", None)
	status = getattr(response, "status_code", None)
	return status == 429 or (status is not None and status >= 500)


def _download_with_retry(source: dict, destination: Path) -> None:
	last_error = None
	for attempt in range(DOWNLOAD_ATTEMPTS):
		try:
			if source.get("pmcid"):
				_download_pmc(source, destination)
			else:
				_download_official_url(source, destination)
			return
		except Exception as exc:
			last_error = exc
			if attempt + 1 >= DOWNLOAD_ATTEMPTS or not _is_retryable_download_error(exc):
				raise
			time.sleep(DOWNLOAD_BACKOFF_SECONDS * (2 ** attempt))
	if last_error:
		raise last_error


def ensure_documents(raise_on_missing: bool = True) -> list[str]:
	"""Require clinical PDFs; warn and continue when optional academic sources fail."""
	issues = []
	for source in load_sources():
		destination = PROJECT_DIR / source["filename"]
		destination.parent.mkdir(parents=True, exist_ok=True)
		if destination.exists() and valid_pdf(destination, source):
			continue
		if destination.exists():
			reason = pdf_validation_error(destination, source)
			issues.append(_issue(source, f"existing local file failed validation and was preserved: {reason}"))
			continue
		if source.get("automatic_download") is False:
			issues.append(_issue(source, "automatic download is disabled because the manifest says the direct PDF endpoint is not verified"))
			continue
		if source.get("redistribution") not in {"open_access", "public_domain", "permissioned_local_download"}:
			issues.append(_issue(source, f"automatic download is disabled because reuse permission is unclear ({source['permission_note']})"))
			continue
		try:
			_download_with_retry(source, destination)
		except Exception as exc:
			issues.append(_issue(source, f"{type(exc).__name__}: {exc}"))
	if raise_on_missing:
		academic_issues = [item for item in issues if item.split(" — ", 1)[0].startswith("ACAD-")]
		clinical_issues = [item for item in issues if not item.split(" — ", 1)[0].startswith("ACAD-")]
		if academic_issues:
			print("⚠️ Bazı araştırma kaynakları yüklenemedi; eldekilerle devam ediliyor:\n" +
				"\n".join(f" - {item}" for item in academic_issues))
		if clinical_issues:
			detail = "\n".join(f" - {item}" for item in clinical_issues)
			raise RuntimeError("Required clinical source PDFs are unavailable; no substitute was used:\n" + detail)
	return issues
