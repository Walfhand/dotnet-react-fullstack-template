"""Offline release tests with a temporary Git origin and simulated GitHub jobs."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

import release
from release import git

REPO = "example/shop"
TAG = "v0.1.0-rc.1"
VERSION = "v0.1.0"
TARGET = "deploy/production"


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        git("init", "--bare", "-q", "remote.git")
        git("init", "-q", "-b", "main", "parent")
        os.chdir("parent")
        git("remote", "add", "origin", "../remote.git")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Test")
        compose = Path(release.COMPOSE)
        compose.write_text("services:\n")
        for i, part in enumerate(release.PARTS):
            path = "src/" + part
            git("config", "-f", ".gitmodules", "submodule." + path + ".url",
                f"https://github.com/{REPO}.{part}.git")
            git("update-index", "--add", "--cacheinfo", "160000", str(i+1)*40, path)
            key = part.upper() + "_IMAGE"
            with compose.open("a") as f:
                print(f"  {part}:\n    image: ${{{key}:?Set {key}}}", file=f)
        git("add", release.COMPOSE, ".gitmodules")
        git("commit", "-qm", "parent")
        git("push", "-q", "origin", "main")
        self.sha = git("rev-parse", "HEAD")
        git("tag", TAG)
        git("tag", VERSION)
        git("checkout", "-q", "--detach", TAG)
        self.pins = release.components(REPO)
        self.run = {"head_sha": self.sha, "head_branch": TAG, "status": "completed", "event": "push",
                    "conclusion": "success", "path": ".github/workflows/release.yml"}
        self.env = patch.dict(os.environ, GITHUB_RUN_ID="42")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.data = {"tag": TAG, "commit": self.sha, "run": 42}
        for part, (child, revision) in self.pins.items():
            self.data[part] = {"commit": revision, "image": "ghcr.io/" + child + "@sha256:" + "a"*64}
        Path(release.MANIFEST).write_text(json.dumps(self.data))

    def publish(self):
        self.deployed = release.publish(TAG, self.sha, self.pins)
        git("checkout", "-q", "--detach", VERSION)

    def promote(self):
        original = release.run

        def stub(cmd, *args):
            if cmd != "gh":
                return original(cmd, *args)
            if "/jobs?" in args[-1]:
                return json.dumps({"jobs": [{"name": "Verified " + self.deployed, "conclusion": "success"}]})
            return json.dumps(self.run)

        with patch.object(release, "run", stub):
            release.promote(REPO, VERSION, self.sha, self.pins, TARGET)

    def test_manual_check_only_reads_pinned_images_on_main(self):
        Path(release.MANIFEST).unlink()
        env = dict(GITHUB_REPOSITORY=REPO, GITHUB_SHA=self.sha,
                   GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main")
        with patch.dict(os.environ, env), patch.object(release, "resolve") as resolve:
            for key, bad in [("GITHUB_REF", "refs/heads/topic"), ("GITHUB_SHA", "9"*40),
                             ("GITHUB_EVENT_NAME", "pull_request")]:
                with patch.dict(os.environ, {key: bad}), self.assertRaises(ValueError):
                    release.main("verify-images")
            resolve.assert_not_called()
            resolve.side_effect = [self.data[part]["image"] for part in self.pins]
            release.main("verify-images")
            self.assertEqual(resolve.call_args_list,
                             [call(child, sha, retries=0) for child, sha in self.pins.values()])
        self.assertFalse(Path(release.MANIFEST).exists())
        self.assertEqual(Path(release.COMPOSE).read_text().strip(), git("show", "HEAD:" + release.COMPOSE))

    def test_check_provenance_digest_and_missing_image(self):
        child, sha = self.pins["backend"]
        ref = f"ghcr.io/{child}:sha-{sha}"
        digest = self.data["backend"]["image"]
        labels = {"org.opencontainers.image.source": "https://github.com/" + child,
                  "org.opencontainers.image.revision": sha}
        image = {"Config": {"Labels": labels}, "RepoDigests": [digest]}
        with patch("release.subprocess.run") as pull, patch.object(release, "run") as inspect:
            pull.return_value.returncode = 0
            inspect.side_effect = lambda *args: json.dumps([image])
            self.assertEqual(release.resolve(child, sha), digest)
            pull.assert_called_once_with(["docker", "pull", "--quiet", ref])
            inspect.assert_called_once_with("docker", "image", "inspect", ref)
            for key in labels:
                with patch.dict(labels, {key: "wrong"}), self.assertRaisesRegex(ValueError, "provenance"):
                    release.resolve(child, sha)
            for bad in [digest[:-1], self.data["client"]["image"]]:
                with patch.dict(image, RepoDigests=[bad]), self.assertRaisesRegex(ValueError, "digest"):
                    release.resolve(child, sha)
            pull.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError, "Missing"), patch("release.time.sleep") as sleep:
                release.resolve(child, sha, retries=0)
            sleep.assert_not_called()

    def test_owner_pat_alone_cannot_approve_production(self):
        key = Path("../test-signing-key").resolve()
        release.run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key))
        public = Path(str(key) + ".pub").read_text()
        with patch.dict(os.environ, PRODUCTION_SIGNING_KEY=public):
            with self.assertRaises(ValueError):
                release.verify_approval(VERSION, self.sha)
            git("-c", "gpg.format=ssh", "-c", "user.signingkey=" + str(key),
                "tag", "-s", "-m", "Approved", "v0.2.0")
            release.verify_approval("v0.2.0", self.sha)
            git("update-ref", "refs/tags/v0.3.0", git("rev-parse", "refs/tags/v0.2.0"))
            with self.assertRaises(ValueError):
                release.verify_approval("v0.3.0", self.sha)
        with patch.dict(os.environ, PRODUCTION_SIGNING_KEY=""):
            with self.assertRaises(ValueError):
                release.verify_approval("v0.2.0", self.sha)

    def test_promote_same_digests_and_retry(self):
        release.validate_tag(TAG, self.sha, release.RC)
        self.publish()
        expected = git("show", self.deployed + ":" + release.COMPOSE)
        self.assertEqual(expected.count("@sha256:"), 2)
        self.assertNotIn("_IMAGE", expected)
        self.promote()
        self.promote()
        self.assertEqual(git("show", "origin/" + TARGET + ":docker-compose.yml"), expected)
        self.assertEqual(git("show", "-s", "--format=%P", self.deployed), self.sha)

    def test_wrong_version_or_source(self):
        for tag in [VERSION, "v01.0.0-rc.2", "v1.0.0-rc.0", "v1.0.0-rc.1/other"]:
            with self.assertRaises(ValueError):
                release.validate_tag(tag, self.sha, release.RC)
        for key, bad in [("image", "ghcr.io/example/shop.backend:latest"),
                         ("image", self.data["client"]["image"]), ("commit", "8"*40)]:
            with patch.dict(self.data["backend"], {key: bad}), self.assertRaises(ValueError):
                release.render(self.data, TAG, self.sha, self.pins)

    def test_deny_failed_or_unrelated_workflow_and_changed_commit(self):
        self.publish()
        for key, bad in [("head_sha", "3"*40), ("conclusion", "failure"), ("path", "other"),
                         ("head_branch", VERSION), ("event", "pull_request")]:
            with patch.dict(self.run, {key: bad}), self.assertRaises(ValueError):
                self.promote()
        self.deployed = "3"*40
        with self.assertRaises(ValueError):
            self.promote()
        self.assertFalse(git("branch", "-r", "--list", "origin/" + TARGET))

    def test_newer_candidate_cannot_be_bypassed(self):
        self.publish()
        git("tag", "v0.1.0-rc.2")
        git("commit", "--allow-empty", "-qm", "new revision")
        git("tag", "v0.1.0-rc.10")
        git("checkout", "-q", "--detach", VERSION)
        with self.assertRaises(ValueError):
            self.promote()


if __name__ == "__main__":
    unittest.main()
