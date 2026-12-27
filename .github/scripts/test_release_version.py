import unittest

from release_version import Commit, next_version, release_notes


class NextVersion(unittest.TestCase):
    def test_first_release(self):
        self.assertEqual(next_version("", []), "0.1.0")

    def test_patch_for_any_change(self):
        commits = [Commit("feat: add a flag"), Commit("Count results in the memory limit (#27)")]
        self.assertEqual(next_version("0.1.4", commits), "0.1.5")

    def test_minor_for_breaking_change_before_1_0(self):
        self.assertEqual(next_version("0.1.4", [Commit("fix(cli)!: [high] drop --foo")]), "0.2.0")
        self.assertEqual(next_version("0.1.4", [Commit("fix: x", "BREAKING CHANGE: y")]), "0.2.0")

    def test_from_1_0(self):
        self.assertEqual(next_version("1.2.3", [Commit("fix!: x")]), "2.0.0")
        self.assertEqual(next_version("1.2.3", [Commit("feat: x")]), "1.3.0")
        self.assertEqual(next_version("1.2.3", [Commit("docs: x")]), "1.2.4")

    def test_rejects_bad_version(self):
        with self.assertRaises(ValueError):
            next_version("1.2", [])


class Notes(unittest.TestCase):
    def test_groups(self):
        notes = release_notes([
            Commit("feat(rpc): [medium] add a route (#3)"),
            Commit("fix!: [high] change the store format"),
            Commit("fix: [low] build again"),
            Commit("Merge pull request #30 from celestiaorg/branch"),
            Commit("Sign three messages (#26)"),
        ])
        self.assertEqual(notes, "\n".join([
            "### Breaking changes", "", "- change the store format", "",
            "### Features", "", "- **rpc:** add a route (#3)", "",
            "### Fixes", "", "- build again", "",
            "### Other changes", "", "- Sign three messages (#26)", "",
        ]))

    def test_empty(self):
        self.assertEqual(release_notes([]), "No changes.\n")


if __name__ == "__main__":
    unittest.main()
