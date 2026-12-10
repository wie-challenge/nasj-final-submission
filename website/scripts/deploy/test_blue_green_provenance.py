"""Exercise consecutive one-use release claims and replay rejection."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_blue_green_rollback_readiness import bluegreen


class ReleaseProvenanceTests(unittest.TestCase):
    def test_fresh_claims_succeed_and_retired_identity_is_rejected(self):
        with TemporaryDirectory() as directory:
            controller = bluegreen.Controller.__new__(bluegreen.Controller)
            controller.c = {"claims_dir": directory}
            first, second, third = (letter * 40 for letter in "abc")
            digest = "1" * 64
            self.assertTrue(controller.claim_provenance(first, digest, {}))
            state = {"active_slot": "blue", "releases": {"blue": first}}
            self.assertTrue(controller.claim_provenance(second, digest, state))
            state = {"active_slot": "green", "releases": {"blue": first, "green": second}}
            with self.assertRaisesRegex(bluegreen.DeployError, "PROVENANCE_REPLAY_REJECTED"):
                controller.claim_provenance(first, digest, state)
            self.assertTrue(controller.claim_provenance(third, digest, state))
            self.assertEqual({path.name for path in Path(directory).iterdir()}, {first, second, third})
