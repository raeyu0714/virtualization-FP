import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import demo


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.profile = dict(Awarm=576, Bwarm=1536, Acold=1600)

    def test_cold_changes_only_cache_aware(self):
        for policy, need in [("fixed",1152), ("full-cap",2048),
                             ("adaptive",576), ("cache-aware",1600)]:
            self.assertEqual(demo.reserve(policy, "A", "cold", self.profile), need)

    def test_warm_parity(self):
        for task in "AB":
            for policy in ("adaptive", "cache-aware"):
                self.assertEqual(demo.reserve(policy, task, "warm", self.profile),
                                 self.profile[task+"warm"])

    def test_unknown_uses_cap(self):
        self.assertEqual(demo.reserve("cache-aware", "B", "cold", self.profile), 2048)

    def test_invalid_profile(self):
        for value in (0, -1, 2049, True, "1"):
            with self.assertRaises(ValueError):
                demo.reserve("adaptive", "A", "warm", {"Awarm":value})

    def test_seed_integrity(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            for name in ("seed","cold","A","B"):
                (root/name).mkdir()
            with patch.object(demo,"DATA",root), patch.object(demo,"call",return_value="image"):
                with self.assertRaises(RuntimeError):
                    demo.identity()
                (root/"seed/item").write_text("first")
                before = demo.identity()
                (root/"seed/item").write_text("corrupt")
                self.assertNotEqual(before, demo.identity())
                (root/"cold/item").touch()
                with self.assertRaises(RuntimeError):
                    demo.identity()

    def test_matrix(self):
        self.assertEqual(len(set(demo.MATRIX)), 8)
        self.assertEqual(demo.MATRIX[4:6], [("adaptive","AAAA","cold"),
                                            ("cache-aware","AAAA","cold")])
