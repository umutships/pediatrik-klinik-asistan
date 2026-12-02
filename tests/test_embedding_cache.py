import ast
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np


def load_build_embeddings():
	tree = ast.parse(Path("Proje.py").read_text(encoding="utf-8"))
	functions = [
		node for node in tree.body
		if isinstance(node, ast.FunctionDef) and node.name in {"build_embeddings", "embedding_cache_key"}
	]
	module = ast.Module(body=functions, type_ignores=[])
	return compile(module, "Proje.py", "exec")


class EmbeddingCacheTests(unittest.TestCase):
	def test_unwritable_cache_directory_continues_without_cache(self):
		class Embedder:
			def encode(self, texts, **kwargs):
				return np.ones((len(texts), 384), dtype="float32")

		project_dir = Path.cwd() / "pediatrik_rag"
		cache_dir = project_dir / ".cache" / "embeddings"
		namespace = {
			"hashlib": hashlib,
			"json": json,
			"np": np,
			"os": os,
			"EMBED_MODEL": "test-model",
			"PROJECT_DIR": project_dir,
			"embedder": Embedder(),
		}
		exec(load_build_embeddings(), namespace)
		original_mkdir = Path.mkdir

		def fail_cache_mkdir(path, *args, **kwargs):
			if path == cache_dir:
				raise PermissionError("permission denied")
				return None
			return original_mkdir(path, *args, **kwargs)

		output = io.StringIO()
		with patch.object(Path, "mkdir", fail_cache_mkdir), contextlib.redirect_stdout(output):
			result = namespace["build_embeddings"]([{"id": "doc-1", "text": "sample"}])

		self.assertEqual(result.shape, (1, 384))
		self.assertIn("önbelleksiz devam ediliyor", output.getvalue())


if __name__ == "__main__":
	unittest.main()
