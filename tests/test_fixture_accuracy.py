"""Fails the build when any sample in tests/fixtures is read worse than before.

Run "python -m tests.fixtures.score" to see the full scorecard.
"""
import unittest

from tests.fixtures import score


class FixtureAccuracyTests(unittest.TestCase):
    def test_no_sample_is_read_worse_than_the_baseline(self):
        scores = score.run()
        print("\n" + score.report(scores))
        crashed = [f"{s.name}: {s.error}" for s in scores if s.error]
        self.assertEqual(crashed, [], "a sample could not be read at all")
        self.assertEqual(score.regressions(scores), [])


if __name__ == "__main__":
    unittest.main()
