"""An earlier published profile version never changes: compare each version before the current one with a recorded checksum."""

from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from generate_artifacts import PROFILE_PATH  # noqa: E402

CURRENT = PROFILE_PATH.parent.name  # the version that generate_artifacts.py writes
PROFILES = PROFILE_PATH.parents[1]
# SHA-256 of profile.json as sdp-0.2.0 published it. Never change a line here.
# Add one when a new version replaces the current one.
FROZEN = {"v0.2": "8dae66e95d5881f215de74440055de2c91ebdc28a65e453d0d3e10843ebe213e"}


def changed_profiles(directory: Path) -> list[str]:
    """Each version whose profile is not the published one, or that has no recorded checksum."""
    versions = {path.name for path in directory.iterdir() if path.is_dir()} - {CURRENT}
    changed = sorted(versions ^ set(FROZEN))
    for version in sorted(versions & set(FROZEN)):
        content = (directory / version / "profile.json").read_bytes()
        if hashlib.sha256(content).hexdigest() != FROZEN[version]:
            changed.append(version)
    return changed


class FrozenProfileTests(unittest.TestCase):
    def test_published_versions_are_unchanged(self) -> None:
        self.assertTrue(FROZEN)
        self.assertEqual([], changed_profiles(PROFILES))

    def test_a_changed_a_missing_and_an_unrecorded_version_are_found(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / "profiles"
            shutil.copytree(PROFILES, copy)
            profile = copy / "v0.2" / "profile.json"
            original = profile.read_text(encoding="utf-8")
            self.assertIn('"minItems": 4', original)
            profile.write_text(original.replace('"minItems": 4', '"minItems": 1', 1), encoding="utf-8")
            self.assertEqual(["v0.2"], changed_profiles(copy))

            shutil.rmtree(copy / "v0.2")
            (copy / "v0.1").mkdir()
            self.assertEqual(["v0.1", "v0.2"], changed_profiles(copy))


if __name__ == "__main__":
    unittest.main()
