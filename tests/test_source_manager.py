import tempfile
import unittest
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import requests

import source_manager


class SourceManagerTests(unittest.TestCase):
	def setUp(self):
		self.temp_dir = tempfile.TemporaryDirectory()
		self.addCleanup(self.temp_dir.cleanup)
		self.project_dir = Path(self.temp_dir.name) / "pediatrik_rag"
		self.source = {
			"id": "TEST-01",
			"filename": "paper.pdf",
			"title": "Test article title",
			"download_url": "https://publisher.example/paper.pdf",
			"original_source_url": "https://doi.org/10.0000/test",
			"redistribution": "open_access",
		}

	@patch("source_manager._download_official_url", side_effect=requests.ConnectionError("DNS lookup failed"))
	@patch("source_manager.load_sources")
	def test_download_failure_reports_file_url_reason_and_fix(self, load_sources, download):
		load_sources.return_value = [self.source]
		with patch.object(source_manager, "PROJECT_DIR", self.project_dir), \
				patch.object(source_manager.time, "sleep") as sleep:
			issues = source_manager.ensure_documents(raise_on_missing=False)
		message = "\n".join(issues)
		self.assertIn("paper.pdf", message)
		self.assertIn(self.source["download_url"], message)
		self.assertIn("DNS lookup failed", message)
		self.assertIn("Check network/DNS", message)
		self.assertIn(str(self.project_dir / "paper.pdf"), message)
		self.assertEqual(download.call_count, source_manager.DOWNLOAD_ATTEMPTS)
		self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2])
		with patch.object(source_manager, "PROJECT_DIR", self.project_dir), \
				patch.object(source_manager.time, "sleep"):
			with self.assertRaises(RuntimeError) as raised:
				source_manager.ensure_documents()
		self.assertIn("paper.pdf", str(raised.exception))
		self.assertIn(self.source["download_url"], str(raised.exception))
		self.assertIn("DNS lookup failed", str(raised.exception))

	@patch("source_manager.load_sources")
	def test_academic_download_failures_warn_once_and_clinical_is_required(self, load_sources):
		academic = {**self.source, "id": "ACAD-02"}
		clinical = {**self.source, "id": "CLIN-01", "filename": "clinical.pdf"}
		load_sources.return_value = [academic, clinical]
		clinical_path = self.project_dir / clinical["filename"]
		clinical_path.parent.mkdir(parents=True)
		clinical_path.write_bytes(b"cached clinical PDF")
		with patch.object(source_manager, "PROJECT_DIR", self.project_dir), \
				patch.object(source_manager, "valid_pdf", side_effect=lambda path, source: source["id"] == "CLIN-01"), \
				patch("source_manager._download_official_url", side_effect=requests.ConnectionError("temporary network error")), \
				patch.object(source_manager.time, "sleep"), \
				patch("builtins.print") as print_mock:
			issues = source_manager.ensure_documents()
		self.assertEqual(len(issues), 1)
		self.assertTrue(issues[0].startswith("ACAD-02"))
		self.assertEqual(print_mock.call_count, 1)
		self.assertIn("temporary network error", " ".join(str(arg) for arg in print_mock.call_args.args))

	@patch("source_manager.load_sources", return_value=[{"id": "CLIN-09", **{
		"filename": "required.pdf", "title": "Required clinical source", "download_url": "https://publisher.example/required.pdf",
		"redistribution": "open_access"}}])
	def test_missing_clinical_source_remains_a_hard_error(self, load_sources):
		with patch.object(source_manager, "PROJECT_DIR", self.project_dir), \
				patch("source_manager._download_official_url", side_effect=requests.ConnectionError("DNS unavailable")), \
				patch.object(source_manager.time, "sleep"):
			with self.assertRaises(RuntimeError) as raised:
				source_manager.ensure_documents()
		self.assertIn("CLIN-09", str(raised.exception))
		self.assertIn("DNS unavailable", str(raised.exception))

	def test_pmc_source_url_identifies_archive_endpoint_and_pmcid(self):
		url = source_manager.source_url({"pmcid": "PMC123456"})
		self.assertIn("https://pmc-oa-opendata.s3.amazonaws.com/", url)
		self.assertIn("PMC123456.<version>/PMC123456.<version>.pdf", url)
		self.assertIn("PMC123456", url)

	def test_pmc_object_key_uses_versioned_current_layout(self):
		self.project_dir.mkdir(parents=True, exist_ok=True)
		class Client:
			def list_objects_v2(self, **kwargs):
				if kwargs.get("Delimiter"):
					return {"CommonPrefixes": [{"Prefix": "PMC123456.2/"}, {"Prefix": "PMC123456.10/"}]}
				return {"Contents": [{"Key": "PMC123456.10/PMC123456.10.pdf"}]}
			def download_file(self, bucket, key, path):
				Path(path).write_bytes(b"temporary pdf")
		with patch("source_manager.boto3.client", return_value=Client()), \
				patch("source_manager.pdf_validation_error", return_value=None), \
				patch("source_manager.os.replace") as replace:
			source_manager._download_pmc({"pmcid": "PMC123456"}, self.project_dir / "paper.pdf")
		replace.assert_called_once()

	def test_valid_and_corrupt_pdf_are_distinguished(self):
		self.project_dir.mkdir(parents=True, exist_ok=True)
		valid = self.project_dir / "ok.pdf"
		valid.write_bytes(b"%PDF-" + b"x" * 100)
		corrupt = self.project_dir / "bad.pdf"
		corrupt.write_bytes(b"not a pdf" + b"x" * 100)
		source = {**self.source, "minimum_size_bytes": 10}
		with patch("source_manager.PdfReader", side_effect=ValueError("bad font table")), \
				patch("source_manager.shutil.which", return_value="pdftotext"), \
				patch("source_manager.subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout="Test article title", stderr="")):
			self.assertIsNone(source_manager.pdf_validation_error(valid, source))
			self.assertIn("PDF signature", source_manager.pdf_validation_error(corrupt, source))
		with patch("source_manager.PdfReader", side_effect=ValueError("bad font table")), \
				patch("source_manager.shutil.which", return_value="pdftotext"), \
				patch("source_manager.subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout="unrelated document", stderr="")):
			self.assertIn("title check failed", source_manager.pdf_validation_error(valid, source))

	@patch("source_manager.load_sources")
	def test_valid_cached_pdf_is_never_downloaded_again(self, load_sources):
		load_sources.return_value = [self.source]
		destination = self.project_dir / self.source["filename"]
		destination.parent.mkdir(parents=True)
		destination.write_bytes(b"cached")
		with patch.object(source_manager, "PROJECT_DIR", self.project_dir), \
				patch.object(source_manager, "valid_pdf", return_value=True), \
				patch.object(source_manager, "_download_official_url") as download:
			self.assertEqual(source_manager.ensure_documents(), [])
			self.assertEqual(source_manager.ensure_documents(), [])
		download.assert_not_called()

	@patch("source_manager.load_sources")
	def test_unverified_endpoint_is_not_downloaded_automatically(self, load_sources):
		load_sources.return_value = [{**self.source, "automatic_download": False}]
		with patch.object(source_manager, "PROJECT_DIR", self.project_dir), \
				patch.object(source_manager, "_download_official_url") as download:
			issues = source_manager.ensure_documents(raise_on_missing=False)
		self.assertIn("automatic download is disabled", issues[0])
		self.assertIn(self.source["download_url"], issues[0])
		download.assert_not_called()

	def test_acad07_official_acquisition_and_manifest_consistency(self):
		manifest = json.loads(source_manager.MANIFEST.read_text(encoding="utf-8"))
		documents = manifest["documents"]
		self.assertEqual(len(documents), 15)
		ids = [doc["id"] for doc in documents]
		self.assertEqual(len(set(ids)), 15)
		acad07 = next(doc for doc in documents if doc["id"] == "ACAD-07")
		self.assertTrue(acad07["automatic_download"])
		self.assertEqual(acad07["doi"], "10.1371/journal.pdig.0000877")
		self.assertIn("Creative Commons Attribution", acad07["license"])
		self.assertIn("Amugongo", acad07["attribution"])
		self.assertTrue(acad07["download_url"].startswith("https://journals.plos.org/"))
		expected = {
			"CLIN-01": "10.1007/s00431-023-05366-6",
			"CLIN-02": "10.3346/jkms.2012.27.8.835",
			"CLIN-05": "10.3390/ph16081178",
			"CLIN-06": "10.1007/s40122-015-0040-z",
		}
		for source_id, doi in expected.items():
			doc = next(doc for doc in documents if doc["id"] == source_id)
			self.assertEqual(doc["doi"], doi)
			self.assertEqual(doc["original_source_url"], "https://doi.org/" + doi)


if __name__ == "__main__":
	unittest.main()
