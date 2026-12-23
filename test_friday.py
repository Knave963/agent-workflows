import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from friday import GroupAssistant


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.bot = GroupAssistant({"A": "reviewer", "B": "reviewer"})
        self.item = self.bot.propose("A", "demo", "Change the heading", now=10)

    def test_separate_context(self):
        self.assertTrue(self.bot.report("A", "Mon", "alpha"))
        self.assertTrue(self.bot.report("B", "Mon", "beta"))
        self.assertFalse(self.bot.report("A", "Mon", "replacement"))
        self.assertEqual("alpha", self.bot.follow_up("A", "Mon"))
        self.assertEqual("beta", self.bot.follow_up("B", "Mon"))

    def test_cross_group(self):
        with self.assertRaises(PermissionError):
            self.bot.confirm("B", "reviewer", self.item, now=20)

    def test_wrong_reviewer_or_changed_text(self):
        with self.assertRaises(PermissionError):
            self.bot.confirm("A", "visitor", self.item, now=20)
        with self.assertRaises(PermissionError):
            self.bot.confirm("A", "reviewer", replace(self.item, title="Different"), now=20)

    def test_deadline(self):
        self.assertEqual("expired", self.bot.confirm("A", "reviewer", self.item, now=310))
        with self.assertRaises(PermissionError):
            self.bot.confirm("A", "reviewer", self.item, now=311)

    def test_concurrent_confirmation(self):
        def try_once(_):
            try:
                return self.bot.confirm("A", "reviewer", self.item, now=15)
            except PermissionError:
                return "blocked"

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(try_once, range(10)))
        self.assertEqual(1, results.count("confirmed"))
        self.assertEqual(9, results.count("blocked"))
