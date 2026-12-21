"""Release a pair of existing GHCR images. Never check out child repositories."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

VERSION = r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
RC = VERSION + r"-rc\.[1-9][0-9]*"
COMPOSE = "docker-compose.staging.yml"
MANIFEST = "release.json"
PARTS = ("backend", "client")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def git(*args):
    return run("git", *args)


def components(repo):
    owner, name = repo.lower().split("/")
    pins = {}
    for part in PARTS:
        path = "src/" + part
        mode, kind, sha, _ = git("ls-tree", "HEAD", path).split()
        require((mode, kind) == ("160000", "commit"), f"Invalid gitlink {path}")
        url = git("config", "-f", ".gitmodules", "--get", f"submodule.{path}.url").lower()
        if url.startswith("../"):
            url = f"https://github.com/{owner}/" + url[3:]
        child = f"{owner}/{name}.{part}"
        if name == "dotnet-react-fullstack-template":
            child = owner + "/" + {"backend": "dotnet-modular-monolith-template",
                                  "client": "react-vite-frontend-template"}[part]
        require(url == f"https://github.com/{child}.git", f"Unexpected source for {path}")
        pins[part] = (child, sha)
    return pins


def valid_digest(child, image):
    return re.fullmatch(re.escape("ghcr.io/" + child) + r"@sha256:[0-9a-f]{64}", image)


def resolve(child, sha, *, retries=30):
    package = "ghcr.io/" + child
    ref = f"{package}:sha-{sha}"
    # A tag can follow the merge before the child's image push finishes.
    for attempt in range(retries + 1):
        if subprocess.run(["docker", "pull", "--quiet", ref]).returncode == 0:
            break
        require(attempt < retries, f"Missing {ref}. Check the child workflow and GHCR read access")
        time.sleep(20)
    image = json.loads(run("docker", "image", "inspect", ref))[0]
    labels = image["Config"]["Labels"]
    require(labels["org.opencontainers.image.revision"] == sha and
            labels["org.opencontainers.image.source"].lower() == "https://github.com/" + child,
            f"Wrong image provenance for {ref}")
    digest = next((d for d in image["RepoDigests"] if valid_digest(child, d)), None)
    require(digest, f"Missing image digest for {ref}")
    return digest


def render(data, tag, sha, pins):
    require(data["tag"] == tag and data["commit"] == sha and
            re.fullmatch(RC, tag) and type(data["run"]) is int and data["run"] > 0,
            "Release candidate does not match the requested tag and commit")
    text = git("show", "HEAD:" + COMPOSE) + "\n"
    for part, (child, commit) in pins.items():
        entry = data[part]
        require(entry["commit"] == commit and valid_digest(child, entry["image"]),
            f"Invalid digest or revision for {part}")
        token = "${" + part.upper() + "_IMAGE:?Set " + part.upper() + "_IMAGE}"
        require(text.count(token) == 1, f"Expected one {token}")
        text = text.replace(token, entry["image"])
    return text


def validate_tag(tag, sha, pattern):
    require(re.fullmatch(pattern, tag), "Expected vX.Y.Z-rc.N or vX.Y.Z")
    require(git("rev-parse", "refs/tags/" + tag + "^{commit}") == sha == git("rev-parse", "HEAD"),
            "Tag no longer points at this checkout")
    git("merge-base", "--is-ancestor", sha, "refs/remotes/origin/main")


def verify_approval(tag, sha):
    # The Factory PAT and the human releasing the app can share a GitHub login.
    key = os.environ.get("PRODUCTION_SIGNING_KEY", "").strip()
    require(re.fullmatch(r"(?:ssh-ed25519|sk-ssh-ed25519@openssh.com|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)) [A-Za-z0-9+/]+=*(?: [^\r\n]*)?", key),
            "Set PRODUCTION_SIGNING_KEY to the human release signer's SSH public key")
    ref = "refs/tags/" + tag
    require(git("cat-file", "-t", ref) == "tag" and
            git("cat-file", "-p", ref).startswith(f"object {sha}\ntype commit\ntag {tag}\n") and
            git("cat-file", "-p", ref).endswith("-----END SSH SIGNATURE-----"),
            "Expected a signed annotated tag for this exact version and commit")
    with tempfile.TemporaryDirectory() as temp:
        allowed = Path(temp, "signers")
        allowed.write_text('release namespaces="git" ' + key + "\n")
        git("-c", "gpg.format=ssh", "-c", "gpg.ssh.allowedSignersFile=" + str(allowed),
            "verify-tag", ref)


def publish(tag, sha, pins):
    data = json.loads(Path(MANIFEST).read_text())
    require(data["run"] == int(os.environ["GITHUB_RUN_ID"]), "Unexpected source workflow")
    text = render(data, tag, sha, pins)
    branch = "deploy/" + tag
    existing = "refs/remotes/origin/" + branch
    if git("branch", "-r", "--list", "origin/" + branch):
        require(json.loads(git("show", existing + ":" + MANIFEST)) == data and
                git("show", existing + ":" + COMPOSE) == text.strip() and
                git("show", "-s", "--format=%P", existing) == sha,
                "This RC has already been published with different inputs")
        git("diff", "--quiet", sha, existing, "--", ".", ":(exclude)" + MANIFEST, ":(exclude)" + COMPOSE)
        return git("rev-parse", existing)
    Path(COMPOSE).write_text(text)
    git("add", "--", MANIFEST, COMPOSE)
    git("commit", "-m", "Pin images tested for " + tag)
    git("push", "origin", "HEAD:refs/heads/" + branch)
    return git("rev-parse", "HEAD")


def promote(repo, version, sha, pins, target):
    candidates = [t for t in git("tag", "--list", version + "-rc.*").splitlines()
                  if re.fullmatch(RC, t)]
    require(candidates, "No release candidate for this version")
    tag = max(candidates, key=lambda t: int(t.split(".")[-1]))
    validate_tag(tag, sha, RC)
    branch = "refs/remotes/origin/deploy/" + tag
    require(git("show", "-s", "--format=%P", branch) == sha, "Unexpected RC parent")
    data = json.loads(git("show", branch + ":" + MANIFEST))
    text = render(data, tag, sha, pins)
    require(git("show", branch + ":" + COMPOSE) == text.strip(), "Changed RC Compose")
    check = json.loads(run("gh", "api", f"repos/{repo}/actions/runs/{data['run']}"))
    require(check["head_sha"] == sha and check["head_branch"] == tag and
            check["event"] == "push" and check["path"] == ".github/workflows/release.yml" and
            check["status"] == "completed" and check["conclusion"] == "success",
            "The exact release candidate must pass the release workflow")
    jobs = json.loads(run("gh", "api", f"repos/{repo}/actions/runs/{data['run']}/jobs?per_page=100"))
    proof = "Verified " + git("rev-parse", branch)
    require(any(j["name"] == proof and j["conclusion"] == "success" for j in jobs["jobs"]),
            "RC branch moved after the tested release was published")
    # Use only the tagged tree plus the validated manifest and rendered Compose.
    # Preserve the deployment branch history even though RC commits are siblings.
    previous = "refs/remotes/origin/" + target
    parents = ["-p", sha]
    if git("branch", "-r", "--list", "origin/" + target):
        old = git("rev-parse", previous)
        if git("ls-tree", old, MANIFEST):
            deployed = json.loads(git("show", old + ":" + MANIFEST))
            if deployed == data:
                return
            def numbers(v):
                return tuple(map(int, v.split("-")[0][1:].split(".")))
            require(numbers(version) > numbers(deployed["tag"]), "Refusing an older or replaced release")
        if old != sha:
            parents += ["-p", old]
    Path(COMPOSE).write_text(text)
    Path("docker-compose.yml").write_text(text)
    Path(MANIFEST).write_text(json.dumps(data, indent=2) + "\n")
    git("add", "--", MANIFEST, COMPOSE, "docker-compose.yml")
    commit = git("commit-tree", git("write-tree"), *parents, "-m", f"Promote {tag} as {version}")
    git("push", "origin", commit + ":refs/heads/" + target)


def main(action):
    repo = os.environ["GITHUB_REPOSITORY"]
    pins = components(repo)
    if action == "check":
        return
    sha = os.environ["GITHUB_SHA"]
    if action == "verify-images":
        require(os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch" and
                os.environ["GITHUB_REF"] == "refs/heads/main" and git("rev-parse", "HEAD") == sha,
                "Image checks require the dispatched main commit")
        for child, revision in pins.values():
            print(f"{revision} -> {resolve(child, revision, retries=0)}")
        return
    tag = os.environ["GITHUB_REF_NAME"]
    validate_tag(tag, sha, VERSION if action == "promote" else RC)
    if action == "prepare":
        data = {"tag": tag, "commit": sha, "run": int(os.environ["GITHUB_RUN_ID"])}
        for part, (child, revision) in pins.items():
            data[part] = {"commit": revision, "image": resolve(child, revision)}
        Path(COMPOSE).write_text(render(data, tag, sha, pins))
        Path(MANIFEST).write_text(json.dumps(data, indent=2) + "\n")
        print(Path(MANIFEST).read_text())
        return
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    if action == "publish":
        deployment = publish(tag, sha, pins)
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("deployment=" + deployment, file=out)
    elif action == "promote":
        verify_approval(tag, sha)
        promote(repo, tag, sha, pins, os.environ["PRODUCTION_BRANCH"])
    else:
        raise ValueError("Invalid operation")


if __name__ == "__main__":
    main(sys.argv[1])
