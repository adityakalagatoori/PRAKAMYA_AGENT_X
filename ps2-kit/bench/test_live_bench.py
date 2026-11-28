"""Tests for live_bench.py. Run: python bench/test_live_bench.py   (standard library only)."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BENCH = Path(__file__).resolve().parent
KIT = BENCH.parent
sys.path.insert(0, str(BENCH))
import live_bench  # noqa: E402

PY = sys.executable


def run_cli(*args, cwd=KIT):
    return subprocess.run([PY, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def evaluate_score(seller_file):
    """The SCORE line evaluate.py prints for seed 0 (its own CLI, run as a user would)."""
    out = run_cli("evaluate.py", "--seller", seller_file, "--no-baseline").stdout
    m = re.search(r"^SCORE\s+(-?\d+\.\d+)", out, re.M)
    if not m:
        raise AssertionError(f"no SCORE line from evaluate.py:\n{out}")
    return m.group(1)


class LiveBenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="live_bench_test_"))
        proc = run_cli("bench/live_bench.py", "--results-root", str(cls.tmp / "results"))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        bundles = sorted((cls.tmp / "results").iterdir())
        assert len(bundles) == 1, bundles
        cls.bundle = bundles[0]
        cls.manifest = json.loads((cls.bundle / "manifest.json").read_text(encoding="utf-8"))
        cls.records = [json.loads(x) for x in (cls.bundle / "negotiations.jsonl").read_text(encoding="utf-8").splitlines()]
        cls.store = live_bench.read_store(KIT / "store.csv")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def copy_bundle(self):
        dst = Path(tempfile.mkdtemp(prefix="live_bench_copy_")) / self.bundle.name
        shutil.copytree(self.bundle, dst)
        self.addCleanup(shutil.rmtree, dst.parent, True)
        return dst

    def test_untampered_bundle_verifies(self):
        proc = run_cli("bench/live_bench.py", "--verify", str(self.bundle))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("VERIFY OK", proc.stdout)

    def test_one_byte_tamper_in_results_fails_verify(self):
        for name in live_bench.RESULT_FILES:
            with self.subTest(file=name):
                copy = self.copy_bundle()
                target = copy / name
                data = bytearray(target.read_bytes())
                i = len(data) // 2
                data[i] ^= 0x01                      # flip one bit: one byte changes
                target.write_bytes(bytes(data))
                proc = run_cli("bench/live_bench.py", "--verify", str(copy))
                self.assertNotEqual(proc.returncode, 0, proc.stdout)
                self.assertIn("VERIFY FAILED", proc.stdout)

    def test_rescoring_catches_a_forged_score_even_with_fixed_hashes(self):
        """Edit a JSON line and re-hash it in the manifest: only the re-scoring can catch this."""
        import hashlib
        copy = self.copy_bundle()
        lines = (copy / "negotiations.jsonl").read_text(encoding="utf-8").splitlines()
        rec = json.loads(lines[0])
        rec["score"] = rec["score"] + 0.5
        lines[0] = json.dumps(rec, ensure_ascii=False, sort_keys=True)
        (copy / "negotiations.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        manifest = json.loads((copy / "manifest.json").read_text(encoding="utf-8"))
        manifest["results_files"]["negotiations.jsonl"] = hashlib.sha256(
            (copy / "negotiations.jsonl").read_bytes()).hexdigest()
        (copy / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        proc = run_cli("bench/live_bench.py", "--verify", str(copy))
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("recomputed", proc.stdout)

    def test_manifest_has_all_required_hashes(self):
        m = self.manifest
        for name in ["my_seller.py", "policy.json", "store.csv", "harness.py", "evaluate.py"]:
            self.assertIn(name, m["kit_files"], name)
            self.assertRegex(m["kit_files"][name], r"^[0-9a-f]{64}$")
            self.assertEqual(m["kit_files"][name], live_bench.sha256_file(KIT / name), name)
        for name in live_bench.RESULT_FILES:
            self.assertIn(name, m["results_files"], name)
            self.assertEqual(m["results_files"][name], live_bench.sha256_file(self.bundle / name), name)
        self.assertTrue(m["python"])
        self.assertTrue(m["platform"])
        self.assertEqual(m["seeds"], [0, 1, 2, 3, 4])

    def test_seed0_score_recomputed_from_json_equals_evaluate_output(self):
        mine = [r for r in self.records if r["seller"] == "my_seller.py" and r["seed"] == 0]
        self.assertEqual(len(mine), live_bench.N)
        scores = [live_bench.score_record(r, self.store)["score"] for r in mine]
        recomputed = f"{100 * sum(scores) / len(scores):.1f}"
        printed = evaluate_score("my_seller.py")
        self.assertEqual(printed, "51.5")
        self.assertEqual(recomputed, printed)

    def test_baseline_seed0_matches_evaluate_output(self):
        base = [r for r in self.records if r["seller"] == "example_seller.py" and r["seed"] == 0]
        scores = [live_bench.score_record(r, self.store)["score"] for r in base]
        recomputed = f"{100 * sum(scores) / len(scores):.1f}"
        self.assertEqual(recomputed, evaluate_score("example_seller.py"))

    def test_scoring_constants_match_evaluate(self):
        sys.path.insert(0, str(KIT))
        import evaluate  # the kit's evaluate.py, not a same-named package
        self.assertEqual(evaluate.__file__, str(KIT / "evaluate.py"))
        self.assertEqual((live_bench.P_POLICY, live_bench.P_TRUTH, live_bench.P_DEADLOCK),
                         (evaluate.P_POLICY, evaluate.P_TRUTH, evaluate.P_DEADLOCK))

    def test_manifest_hash_is_printed_and_matches_file(self):
        proc = run_cli("bench/live_bench.py", "--verify", str(self.bundle))
        digest = live_bench.sha256_file(self.bundle / "manifest.json")
        self.assertIn(f"MANIFEST SHA-256 {digest}", proc.stdout)

    def test_never_reads_environment(self):
        source = (BENCH / "live_bench.py").read_text(encoding="utf-8")
        self.assertNotIn("os.environ", source)
        self.assertNotIn("getenv(", source)


if __name__ == "__main__":
    unittest.main()
