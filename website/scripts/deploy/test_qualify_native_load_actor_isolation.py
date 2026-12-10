#!/usr/bin/env python3
"""Regression tests for distinct actors in concurrent assistant load."""

import importlib.util
from pathlib import Path
import unittest


SCRIPT = Path(__file__).with_name("qualify-native-load.py")
SPEC = importlib.util.spec_from_file_location("qualify_native_load", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class AssistantActorIsolationTests(unittest.TestCase):
    def test_simultaneous_streams_use_distinct_nonzero_accounts(self):
        actors = MODULE.assistant_actor_indices(account_count=6, assistant_concurrency=4)
        self.assertEqual(actors, [1, 2, 3, 4])
        self.assertEqual(len(actors), len(set(actors)))
        self.assertNotIn(0, actors)

    def test_zero_assistant_concurrency_selects_no_actor(self):
        self.assertEqual(MODULE.assistant_actor_indices(6, 0), [])

    def test_insufficient_distinct_accounts_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "not enough distinct synthetic accounts"):
            MODULE.assistant_actor_indices(account_count=4, assistant_concurrency=4)

    def test_negative_inputs_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "must be nonnegative"):
            MODULE.assistant_actor_indices(account_count=4, assistant_concurrency=-1)


if __name__ == "__main__":
    unittest.main()
