import hashlib
import pathlib
import re
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class ElasticTests(unittest.TestCase):
    def test_patch_manifest(self):
        script = (ROOT / "scripts/apply-elastic.ps1").read_text(encoding="utf-8")
        hashes = re.findall(r"'(elastic-.*?\.patch)' = '([A-F0-9]{64})'", script)
        files = sorted((ROOT / "patches/elastic").glob("*.patch"))
        self.assertEqual([name for name, _ in hashes], [p.name for p in files])
        self.assertEqual(len(files), 6)
        for path, (_, digest) in zip(files, hashes):
            data = path.read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest().upper(), digest)
            self.assertNotIn(b"GIT binary patch", data)
            self.assertNotIn(b"nvml.h b/", data)
        build = (ROOT / "scripts/build.ps1").read_text(encoding="utf-8")
        self.assertIn("apply-elastic.ps1", build)

    def test_probe_no_real_inputs(self):
        code = (ROOT / "scripts/elastic_probe.py").read_text(encoding="utf-8")
        compile(code, "elastic_probe.py", "exec")
        self.assertEqual(re.findall(r"https?://[^/:]+", code), ["http://127.0.0.1"])
