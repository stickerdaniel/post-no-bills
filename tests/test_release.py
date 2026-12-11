"""The release gate, run the way release.yml runs it: its steps in order, in a
fresh clone of a synthetic origin with real tags, a stand-in for gh that
answers the way gh 2.100 answers the GitHub API, and stand-ins for the notes
composer and the artifact actions."""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Callable

from . import yamlsubset
from .support import ROOT, TOKEN, git_env

_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
_HELPER = ROOT / ".github" / "release.py"
_REPOSITORY = "owner/repo"
_CHECKOUT = "actions/checkout@"
_SETUP_PYTHON = "actions/setup-python@"
_GUARDRAILS = "stickerdaniel/pr-guardrails@"
_UPLOAD = "actions/upload-artifact@"
_DOWNLOAD = "actions/download-artifact@"

_CHANGELOG = """\
# Changelog

<!-- towncrier release notes start -->

## 1.2.30 (2026-09-01)

- A version whose name starts like the released one

## 1.2.3 (2026-09-28)

### Features

- The released change. ([#7](https://github.com/owner/repo/pull/7))


### Bug Fixes

- A released fix. ([#8](https://github.com/owner/repo/pull/8))


## 1.2.2 (2026-08-01)

- An older release
"""
_SECTION = (
    "### Features\n\n- The released change. ([#7](https://github.com/owner/repo/pull/7))\n\n\n"
    "### Bug Fixes\n\n- A released fix. ([#8](https://github.com/owner/repo/pull/8))\n"
)

# What pr-guardrails v1.3.0 composes from that section, in its format: unlike
# the section, it has H2 headings, a folded fix, credits and a compare link.
_COMPOSED = (
    "## Features\n\n- The released change. ([#7](https://github.com/owner/repo/pull/7) by @jane)\n\n"
    "<details>\n<summary><b>Bug Fixes (1)</b></summary>\n\n"
    "- A released fix. ([#8](https://github.com/owner/repo/pull/8) by @joe)\n\n</details>\n\n"
    "**Full Changelog**: https://github.com/owner/repo/compare/v1.2.2...v1.2.3\n"
)

_PASSING = "import unittest\n\n\nclass Passing(unittest.TestCase):\n    def test_passes(self):\n        pass\n"
_SKIPPED = (
    "import unittest\n\n\n@unittest.skip('always')\n"
    "class Skipped(unittest.TestCase):\n    def test_skipped(self):\n        pass\n"
)
_FAILING = "import unittest\n\n\nclass Failing(unittest.TestCase):\n    def test_fails(self):\n        self.fail()\n"

# The calls release.py makes, answered from a state file and from the refs of
# the synthetic origin. Errors take the shape gh 2.100 gives them: the API's
# JSON body on stdout, "gh: <message> (HTTP <status>)" on stderr, exit 1.
_FAKE_GH = """\
#!@PYTHON@
import json, os, subprocess, sys

with open(os.environ["FAKE_GH_STATE"], encoding="utf-8") as handle:
    state = json.load(handle)
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\\n")


def answer(body, status=None):
    print(json.dumps(body), end="")
    if status:
        print(f"gh: {body['message']} (HTTP {status})", file=sys.stderr)
    sys.exit(1 if status else 0)


def tag_object(tag):
    listed = subprocess.run(
        ["git", "--git-dir", state["origin"], "for-each-ref",
         "--format=%(objectname) %(objecttype)", "refs/tags/" + tag],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    return listed or None


if os.environ.get("GH_TOKEN") != state["token"]:
    print("gh: set the GH_TOKEN environment variable", file=sys.stderr)
    sys.exit(4)

prefix = "repos/" + state["repository"] + "/"
if len(args) == 2 and args[0] == "api" and args[1].startswith(prefix):
    path = args[1][len(prefix):]
    if state.get("api_status"):
        answer({"message": "Server Error", "status": str(state["api_status"])}, state["api_status"])
    if path.startswith("releases/tags/"):
        if state.get("move_ref_during_lookup") and not state.get("lookup_moved"):
            ref, sha = state["move_ref_during_lookup"]
            subprocess.run(
                ["git", "--git-dir", state["origin"], "update-ref", ref, sha], check=True,
            )
            state["lookup_moved"] = True
            with open(os.environ["FAKE_GH_STATE"], "w", encoding="utf-8") as handle:
                json.dump(state, handle)
        release = state["releases"].get(path[len("releases/tags/"):])
        answer(release) if release else answer({"message": "Not Found", "status": "404"}, 404)
    if path.startswith("git/ref/tags/"):
        tag = path[len("git/ref/tags/"):]
        found = tag_object(tag)
        if not found:
            answer({"message": "Not Found", "status": "404"}, 404)
        answer({"ref": "refs/tags/" + tag, "object": {"sha": found[0], "type": found[1]}})

if args[:2] == ["release", "create"] and len(args) > 2:
    tag, rest, options, flags = args[2], args[3:], {}, set()
    while rest:
        if rest[0] == "--verify-tag":
            flags.add(rest.pop(0))
        elif rest[0] in ("--repo", "--title", "--notes-file") and len(rest) > 1:
            option = rest.pop(0)
            options[option] = rest.pop(0)
        else:
            print(f"unexpected option {rest[0]}", file=sys.stderr)
            sys.exit(2)
    if options.get("--repo") != state["repository"]:
        print("gh: wrong repository", file=sys.stderr)
        sys.exit(1)
    if "--verify-tag" in flags and tag_object(tag) is None:
        print(f"tag {tag} doesn't exist in the repo, aborting due to --verify-tag flag", file=sys.stderr)
        sys.exit(1)
    if state.get("create_status") or tag in state["releases"]:
        print("HTTP 422: Validation Failed", file=sys.stderr)
        sys.exit(1)
    with open(options["--notes-file"], encoding="utf-8") as handle:
        body = handle.read()
    state["releases"][tag] = {
        "tag_name": tag,
        "name": options.get("--title", tag),
        "body": body,
        "draft": False,
        "prerelease": False,
        "immutable": state["immutable"],
        "html_url": "https://github.com/" + state["repository"] + "/releases/tag/" + tag,
    }
    with open(os.environ["FAKE_GH_STATE"], "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    print(state["releases"][tag]["html_url"])
    sys.exit(0)

print("unexpected gh call: " + " ".join(args), file=sys.stderr)
sys.exit(2)
"""


def _release(tag: str, *, immutable: bool = True) -> dict:
    return {
        "tag_name": tag,
        "name": tag,
        "body": _SECTION,
        "draft": False,
        "prerelease": False,
        "immutable": immutable,
        "html_url": f"https://github.com/{_REPOSITORY}/releases/tag/{tag}",
    }


class Origin:
    """A bare origin whose main holds the helper, a CHANGELOG and one passing
    test, a working clone to commit in, and a directory with python3, python
    and the fake gh for the steps' PATH. tip is the latest commit made, pushed
    to main or not."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.home = root / "home"
        self.home.mkdir()
        self.bare = root / "origin.git"
        self.work = root / "work"
        self.git("init", "--bare", "--quiet", str(self.bare), cwd=root)
        self.git("--git-dir", str(self.bare), "symbolic-ref", "HEAD", "refs/heads/main", cwd=root)
        self.git("init", "--quiet", str(self.work), cwd=root)
        self.tip = self.commit(
            "Initial commit",
            files={
                ".github/release.py": _HELPER.read_text(encoding="utf-8"),
                "docs/CHANGELOG.md": _CHANGELOG,
                "tests/__init__.py": "",
                "tests/test_passing.py": _PASSING,
            },
        )
        self.push_main(self.tip)

        self.bin = root / "bin"
        self.bin.mkdir()
        for name in ("python3", "python"):
            (self.bin / name).symlink_to(sys.executable)
        gh = self.bin / "gh"
        gh.write_text(_FAKE_GH.replace("@PYTHON@", sys.executable), encoding="utf-8")
        gh.chmod(0o755)
        self.state = root / "gh-state.json"
        self.log = root / "gh-log.jsonl"
        self.log.touch()
        self.set_state()

        # The run's artifact storage: id to (name, bytes). Each upload takes
        # the next id, as the artifact service hands out new ids.
        self.artifacts: dict[int, tuple[str, bytes]] = {}
        self.artifact_ids = itertools.count(1001)
        self.downloads: list[str] = []
        self.compositions: list[dict] = []
        self.compose: Callable[[int], str] = lambda attempt: _COMPOSED

    def git(self, *args: str, cwd: Path | None = None) -> str:
        proc = subprocess.run(
            ["git", *args], cwd=cwd or self.work, env=git_env(self.home), capture_output=True, text=True
        )
        if proc.returncode:
            raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
        return proc.stdout.strip()

    def commit(self, message: str, *, files: dict[str, str | None] | None = None) -> str:
        for name, content in (files or {}).items():
            path = self.work / name
            if content is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "--no-verify", "-m", message)
        self.tip = self.git("rev-parse", "HEAD")
        return self.tip

    def push_main(self, sha: str) -> None:
        self.git("push", "--quiet", "--force", str(self.bare), f"{sha}:refs/heads/main")

    def tag(self, name: str, sha: str, *, annotated: bool = False) -> None:
        self.git("tag", *(["--annotate", "--message", name] if annotated else []), name, sha)
        self.git("push", "--quiet", str(self.bare), f"refs/tags/{name}")

    def checkout(self, sha: str) -> Path:
        """What actions/checkout leaves with fetch-depth 0: every ref of
        origin fetched, and sha checked out detached."""
        directory = Path(tempfile.mkdtemp(prefix="checkout-", dir=self.root))
        self.git("clone", "--quiet", str(self.bare), str(directory), cwd=self.root)
        self.git("checkout", "--quiet", "--detach", sha, cwd=directory)
        return directory

    def set_state(self, **changes: object) -> None:
        state = {
            "origin": str(self.bare),
            "repository": _REPOSITORY,
            "token": TOKEN,
            "immutable": True,
            "releases": {},
        }
        if self.state.exists():
            state = json.loads(self.state.read_text(encoding="utf-8"))
        state.update(changes)
        self.state.write_text(json.dumps(state), encoding="utf-8")

    def releases(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))["releases"]

    def gh_calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def creates(self) -> list[list[str]]:
        return [call for call in self.gh_calls() if call[:2] == ["release", "create"]]

    def env(self, tag: str, sha: str, **overrides: str) -> dict[str, str]:
        """The runner's variables for a push of tag at sha."""
        env = git_env(self.home)
        for name in list(env):
            if name.startswith(("GIT_AUTHOR", "GIT_COMMITTER")):
                del env[name]
        env.update({
            "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', os.defpath)}",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REF": f"refs/tags/{tag}",
            "GITHUB_REF_NAME": tag,
            "GITHUB_SHA": sha,
            "GITHUB_REPOSITORY": _REPOSITORY,
            "RUNNER_TEMP": tempfile.mkdtemp(prefix="runner-", dir=self.root),
            "FAKE_GH_STATE": str(self.state),
            "FAKE_GH_LOG": str(self.log),
        })
        env.update(overrides)
        return env

    def run(self, cwd: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
        """One release.py command, as a step starts it."""
        return subprocess.run(
            [sys.executable, ".github/release.py", *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )


def _expand(value: object, context: dict[str, str]) -> object:
    """Each ${{ name }} in value, from context. A step or job output that was
    never set is empty, as on GitHub; any other unknown name is an error."""
    if not isinstance(value, str):
        return value

    def lookup(match: re.Match) -> str:
        name = match.group(1)
        if name.startswith(("steps.", "needs.")):
            return context.get(name, "")
        return context[name]

    return re.sub(r"\$\{\{ (\S+) \}\}", lookup, value)


class Run:
    """The outcome and outputs of every job, the log and step summary of each
    job that ran, and the attempt they come from."""

    def __init__(self, attempt: int = 1) -> None:
        self.attempt = attempt
        self.outcomes: dict[str, str] = {}
        self.outputs: dict[str, dict[str, str]] = {}
        self.logs: dict[str, str] = {}
        self.summaries: dict[str, str] = {}
        self.failed_step: dict[str, str] = {}


def _compose(origin: Origin, attempt: int, inputs: dict) -> str:
    """pr-guardrails: records its inputs and writes the composed notes."""
    origin.compositions.append(inputs)
    Path(inputs["notes-file"]).write_text(origin.compose(attempt), encoding="utf-8")
    return ""


def _upload(origin: Origin, inputs: dict, outputs: dict[str, str]) -> str:
    """upload-artifact v7: one file, a new id per upload, and with overwrite
    the artifact of the same name deleted first."""
    path = Path(inputs["path"])
    if not path.is_file():
        assert inputs["if-no-files-found"] == "error"
        return f"No files were found with the provided path: {path}"
    for artifact_id, (name, _) in list(origin.artifacts.items()):
        if name == inputs["name"]:
            if str(inputs.get("overwrite")).lower() != "true":
                return f"an artifact named {name} already exists"
            del origin.artifacts[artifact_id]
    artifact_id = next(origin.artifact_ids)
    origin.artifacts[artifact_id] = (inputs["name"], path.read_bytes())
    outputs["artifact-id"] = str(artifact_id)
    return ""


def _download(origin: Origin, inputs: dict) -> str:
    """download-artifact v8: the listed ids, or every artifact of the run when
    none is listed. A single artifact lands in path itself."""
    ids = [part.strip() for part in inputs.get("artifact-ids", "").split(",") if part.strip()]
    origin.downloads.append(inputs.get("artifact-ids", ""))
    found = {key: value for key, value in origin.artifacts.items() if not ids or str(key) in ids}
    if ids and not found:
        return "None of the provided artifact IDs were found"
    for name, content in found.values():
        directory = Path(inputs["path"]) / ("" if len(found) == 1 else name)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "notes.md").write_bytes(content)
    return ""


def run_workflow(
    origin: Origin,
    tag: str,
    sha: str,
    *,
    after: dict[str, Callable[[], None]] | None = None,
    stop_after: tuple[str, str] | None = None,
    previous: Run | None = None,
) -> Run:
    """release.yml's jobs in their needs order. A job whose needs did not all
    succeed is skipped, as GitHub skips it. Each job gets its own checkout and
    RUNNER_TEMP; a run step starts the way the runner's default shell does.

    stop_after names a job and a step after which the job fails, as when the
    runner is lost. With previous, this is "Re-run failed jobs" of that run:
    jobs that succeeded there keep their outcome and outputs."""
    jobs = yamlsubset.load(_WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    run = Run(previous.attempt + 1 if previous else 1)
    pending = list(jobs)
    while pending:
        name = next(
            job
            for job in pending
            if not set(_needs(jobs[job])) & set(pending)
        )
        pending.remove(name)
        if previous and previous.outcomes.get(name) == "success":
            run.outcomes[name] = "success"
            run.outputs[name] = previous.outputs.get(name, {})
            continue
        if any(run.outcomes[need] != "success" for need in _needs(jobs[name])):
            run.outcomes[name] = "skipped"
            continue
        env = origin.env(tag, sha, GITHUB_RUN_ATTEMPT=str(run.attempt))
        summary = Path(env["RUNNER_TEMP"]) / "step-summary.md"
        summary.touch()
        env["GITHUB_STEP_SUMMARY"] = str(summary)
        context = {
            "github.sha": sha,
            "github.token": TOKEN,
            "github.ref_name": tag,
            "runner.temp": env["RUNNER_TEMP"],
        }
        for need in _needs(jobs[name]):
            for key, value in run.outputs[need].items():
                context[f"needs.{need}.outputs.{key}"] = value
        workspace: Path | None = None
        log: list[str] = []
        run.outcomes[name] = "success"
        for index, step in enumerate(jobs[name]["steps"]):
            label = step.get("name") or step["uses"]
            outputs: dict[str, str] = {}
            error = ""
            if "uses" in step:
                inputs = {key: _expand(value, context) for key, value in step.get("with", {}).items()}
                if step["uses"].startswith(_CHECKOUT):
                    workspace = origin.checkout(inputs["ref"])
                elif step["uses"].startswith(_GUARDRAILS):
                    error = _compose(origin, run.attempt, inputs)
                elif step["uses"].startswith(_UPLOAD):
                    error = _upload(origin, inputs, outputs)
                elif step["uses"].startswith(_DOWNLOAD):
                    error = _download(origin, inputs)
                elif not step["uses"].startswith(_SETUP_PYTHON):
                    raise AssertionError(f"no stand-in for {step['uses']}")
                log.append(f"--- {label}\n{error}")
            else:
                step_output = Path(env["RUNNER_TEMP"]) / f"output-{index}"
                step_output.touch()
                step_env = dict(env, GITHUB_OUTPUT=str(step_output))
                step_env.update({key: _expand(value, context) for key, value in step.get("env", {}).items()})
                proc = subprocess.run(
                    ["bash", "-e", "-c", step["run"]],
                    cwd=workspace,
                    env=step_env,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                log.append(f"--- {label}\n{proc.stdout}{proc.stderr}")
                error = "failed" if proc.returncode else ""
                for line in step_output.read_text(encoding="utf-8").splitlines():
                    key, _, value = line.partition("=")
                    outputs[key] = value
            if "id" in step:
                for key, value in outputs.items():
                    context[f"steps.{step['id']}.outputs.{key}"] = value
            if error or stop_after == (name, label):
                run.outcomes[name] = "failure"
                run.failed_step[name] = label
                break
        run.logs[name] = "".join(log)
        run.summaries[name] = summary.read_text(encoding="utf-8")
        run.outputs[name] = {
            key: _expand(value, context) for key, value in jobs[name].get("outputs", {}).items()
        }
        if run.outcomes[name] == "success" and after and name in after:
            after[name]()
    return run


def _needs(job: dict) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else needs


class _OriginTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.origin = Origin(Path(directory.name).resolve())


@unittest.skipUnless(shutil.which("bash") and os.name == "posix", "needs bash")
class WorkflowTests(_OriginTestCase):
    def test_a_lightweight_tag_on_the_tip_of_main_becomes_an_immutable_release(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        run = run_workflow(self.origin, "v1.2.3", sha)

        self.assertEqual(run.outcomes, {"verify": "success", "publish": "success"}, run.logs)
        self.assertEqual(set(self.origin.releases()), {"v1.2.3"})
        release = self.origin.releases()["v1.2.3"]
        self.assertEqual(release["body"], _COMPOSED)
        self.assertEqual(release["name"], "v1.2.3")
        (create,) = self.origin.creates()
        self.assertIn("--verify-tag", create)
        self.assertIn("release: 1 tests passed, 0 skipped", run.logs["verify"])
        self.assertIn(f"is immutable and on {sha}", run.logs["publish"])

    def test_the_notes_are_composed_for_exactly_the_pushed_tag(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        run_workflow(self.origin, "v1.2.3", sha)

        (inputs,) = self.origin.compositions
        self.assertEqual(inputs["release-version"], "v1.2.3")
        self.assertEqual(inputs["release-tag"], "v1.2.3")
        self.assertEqual(inputs["previous-tag"], "auto")
        self.assertEqual(inputs["changelog"], "docs/CHANGELOG.md")

    def test_the_verify_job_records_the_artifact_it_hands_over(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        run = run_workflow(self.origin, "v1.2.3", sha)

        ((artifact_id, (name, content)),) = self.origin.artifacts.items()
        self.assertEqual((name, content), ("release-notes", _COMPOSED.encode()))
        digest = hashlib.sha256(content).hexdigest()
        self.assertEqual(run.outputs["verify"], {"artifact-id": str(artifact_id), "sha256": digest})
        self.assertEqual(
            run.summaries["verify"],
            f"release-notes artifact {artifact_id}, sha256 {digest}, run attempt 1\n",
        )
        self.assertEqual(self.origin.downloads, [str(artifact_id)])

    def test_a_rerun_producer_hands_over_its_own_notes(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        self.origin.compose = lambda attempt: _COMPOSED.replace("@jane", f"@jane{attempt}")
        lost = run_workflow(self.origin, "v1.2.3", sha, stop_after=("verify", "Upload the release notes"))
        self.assertEqual(lost.outcomes, {"verify": "failure", "publish": "skipped"}, lost.logs)
        (first,) = self.origin.artifacts

        run = run_workflow(self.origin, "v1.2.3", sha, previous=lost)

        self.assertEqual(run.outcomes, {"verify": "success", "publish": "success"}, run.logs)
        ((second, (_, content)),) = self.origin.artifacts.items()
        self.assertNotEqual(second, first)
        self.assertEqual(run.outputs["verify"]["artifact-id"], str(second))
        self.assertIn("run attempt 2", run.summaries["verify"])
        self.assertEqual(self.origin.releases()["v1.2.3"]["body"], content.decode())
        self.assertIn("@jane2", content.decode())

    def test_a_rerun_publish_job_uses_the_first_verify_job(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        self.origin.set_state(api_status=502)
        failed = run_workflow(self.origin, "v1.2.3", sha)
        self.assertEqual(failed.outcomes, {"verify": "success", "publish": "failure"}, failed.logs)
        self.origin.set_state(api_status=None)

        run = run_workflow(self.origin, "v1.2.3", sha, previous=failed)

        self.assertEqual(run.outcomes, {"verify": "success", "publish": "success"}, run.logs)
        self.assertEqual(len(self.origin.compositions), 1)
        self.assertEqual(run.outputs["verify"], failed.outputs["verify"])
        self.assertEqual(self.origin.releases()["v1.2.3"]["body"], _COMPOSED)

    def test_a_rerun_publish_job_fails_on_a_release_with_other_notes(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        self.origin.set_state(api_status=502)
        failed = run_workflow(self.origin, "v1.2.3", sha)
        self.origin.set_state(api_status=None, releases={"v1.2.3": _release("v1.2.3")})

        run = run_workflow(self.origin, "v1.2.3", sha, previous=failed)

        self.assertEqual(run.outcomes, {"verify": "success", "publish": "failure"}, run.logs)
        self.assertEqual(self.origin.creates(), [])
        self.assertEqual(self.origin.releases()["v1.2.3"]["body"], _SECTION)

    def test_publish_refuses_a_missing_artifact_id_or_digest_before_downloading(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        verified = run_workflow(self.origin, "v1.2.3", sha, stop_after=("publish", "Check out the tagged commit"))
        for missing in ("artifact-id", "sha256"):
            with self.subTest(missing=missing):
                self.origin.downloads.clear()
                verified.outputs["verify"] = dict(verified.outputs["verify"], **{missing: ""})
                run = run_workflow(self.origin, "v1.2.3", sha, previous=verified)

                self.assertEqual(run.outcomes["publish"], "failure", run.logs)
                self.assertEqual(run.failed_step["publish"], "Require the release notes artifact")
                self.assertIn("recorded no release notes artifact", run.logs["publish"])
                self.assertEqual(self.origin.downloads, [])
                self.assertEqual(self.origin.gh_calls(), [])

    def test_publish_refuses_notes_it_cannot_match_to_the_verify_job(self) -> None:
        def expire() -> None:
            self.origin.artifacts.clear()

        def tamper() -> None:
            for artifact_id, (name, content) in self.origin.artifacts.items():
                self.origin.artifacts[artifact_id] = (name, content + b"\n")

        cases = {
            "expired": (expire, "Download the release notes"),
            "changed": (tamper, "Check the release notes against the verify job"),
        }
        for case, (change, step) in cases.items():
            with self.subTest(case=case):
                self.setUp()
                sha = self.origin.tip
                self.origin.tag("v1.2.3", sha)
                run = run_workflow(self.origin, "v1.2.3", sha, after={"verify": change})

                self.assertEqual(run.outcomes, {"verify": "success", "publish": "failure"}, run.logs)
                self.assertEqual(run.failed_step["publish"], step)
                self.assertEqual(self.origin.gh_calls(), [])

    def test_a_run_without_tests_publishes_nothing(self) -> None:
        sha = self.origin.commit("Drop the tests", files={"tests/test_passing.py": None})
        self.origin.push_main(sha)
        self.origin.tag("v1.2.3", sha)
        run = run_workflow(self.origin, "v1.2.3", sha)

        self.assertEqual(run.outcomes, {"verify": "failure", "publish": "skipped"}, run.logs)
        self.assertEqual(run.failed_step["verify"], "Run the tests")
        self.assertIn("no tests ran", run.logs["verify"])
        self.assertEqual(self.origin.gh_calls(), [])

    def test_publish_refuses_when_main_moved_after_the_tests(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        moved = lambda: self.origin.push_main(self.origin.commit("Land another change"))
        run = run_workflow(self.origin, "v1.2.3", sha, after={"verify": moved})

        self.assertEqual(run.outcomes, {"verify": "success", "publish": "failure"}, run.logs)
        self.assertIn("is not the current tip of main", run.logs["publish"])
        self.assertEqual(self.origin.gh_calls(), [])

    def test_main_moving_during_release_lookup_prevents_creation(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        later = self.origin.commit("Land another change")
        self.origin.git("push", str(self.origin.bare), f"{later}:refs/heads/staging")
        self.origin.set_state(move_ref_during_lookup=["refs/heads/main", later])

        run = run_workflow(self.origin, "v1.2.3", sha)

        self.assertEqual(run.outcomes, {"verify": "success", "publish": "failure"}, run.logs)
        self.assertIn("is not the current tip of main", run.logs["publish"])
        self.assertEqual(self.origin.creates(), [])

    def test_tag_moving_during_release_lookup_prevents_creation(self) -> None:
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        later = self.origin.commit("Land another change")
        self.origin.git("push", str(self.origin.bare), f"{later}:refs/heads/staging")
        self.origin.set_state(move_ref_during_lookup=["refs/tags/v1.2.3", later])

        run = run_workflow(self.origin, "v1.2.3", sha)

        self.assertEqual(run.outcomes, {"verify": "success", "publish": "failure"}, run.logs)
        self.assertEqual(self.origin.creates(), [])
        self.assertIn("v1.2.3 on origin names", run.logs["publish"])

    def test_only_a_tag_push_starts_it(self) -> None:
        workflow = yamlsubset.load(_WORKFLOW.read_text(encoding="utf-8"))
        self.assertEqual(workflow["on"], {"push": {"tags": ["v[0-9]+.[0-9]+.[0-9]+"]}})

    def test_only_the_publish_step_holds_a_token_that_can_write(self) -> None:
        workflow = yamlsubset.load(_WORKFLOW.read_text(encoding="utf-8"))
        jobs = workflow["jobs"]
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        self.assertEqual(jobs["verify"]["permissions"], {"contents": "read"})
        self.assertEqual(jobs["publish"]["permissions"], {"contents": "write"})
        holders = [
            (job, step.get("name"))
            for job, definition in jobs.items()
            for step in definition["steps"]
            if "github.token" in json.dumps(step)
        ]
        self.assertEqual(holders, [("publish", "Publish the release and read it back")])
        for job, definition in jobs.items():
            for step in definition["steps"]:
                with self.subTest(job=job, step=step.get("name") or step["uses"]):
                    # Values reach a script through env, never spliced into it.
                    self.assertNotIn("${{", step.get("run", ""))
                    if step.get("uses", "").startswith(_CHECKOUT):
                        self.assertEqual(
                            step["with"],
                            {"ref": "${{ github.sha }}", "fetch-depth": 0, "persist-credentials": False},
                        )


class CheckTests(_OriginTestCase):
    def _check(self, tag: str, *, checkout: str | None = None, **overrides: str):
        sha = overrides.pop("sha", self.origin.tip)
        workspace = self.origin.checkout(checkout or sha)
        return self.origin.run(workspace, self.origin.env(tag, sha, **overrides), "check")

    def test_accepts_exactly_vX_Y_Z(self) -> None:
        accepted = ["v0.1.0", "v1.2.3", "v10.20.30"]
        refused = [
            "v1.2", "1.2.3", "V1.2.3", "vv1.2.3", "v1.2.3.4", "v1.2.3a", "v1.2.3-rc.1",
            "v01.2.3", "v1.02.3", "v1.2.03",
        ]
        # Only accepted names get a tag: a refused one never reaches git, and
        # V1.2.3 would collide with v1.2.3 on a case-insensitive file system.
        for name in accepted:
            self.origin.tag(name, self.origin.tip)
        for name in accepted:
            with self.subTest(tag=name):
                result = self._check(name)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name in refused:
            with self.subTest(tag=name):
                result = self._check(name)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"::error::release: tag '{name}' is not vX.Y.Z", result.stdout)

    def test_the_ref_must_be_that_tag(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip)
        result = self._check("v1.2.3", GITHUB_REF="refs/heads/v1.2.3")
        self.assertEqual(result.returncode, 1)
        self.assertIn("'refs/heads/v1.2.3' is not the tag v1.2.3", result.stdout)

    def test_only_a_push_releases(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip)
        result = self._check("v1.2.3", GITHUB_EVENT_NAME="workflow_dispatch")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not 'workflow_dispatch'", result.stdout)

    def test_an_annotated_tag_is_refused(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip, annotated=True)
        result = self._check("v1.2.3")
        self.assertEqual(result.returncode, 1)
        self.assertIn("v1.2.3 is an annotated tag", result.stdout)

    def test_a_tag_behind_the_tip_of_main_is_refused(self) -> None:
        tagged = self.origin.tip
        self.origin.tag("v1.2.3", tagged)
        tip = self.origin.commit("Land another change")
        self.origin.push_main(tip)
        result = self._check("v1.2.3", sha=tagged)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{tagged} is not the current tip of main, {tip}", result.stdout)

    def test_main_is_read_from_origin_at_check_time(self) -> None:
        """The checkout's own origin/main still names the tag; origin moved on."""
        sha = self.origin.tip
        self.origin.tag("v1.2.3", sha)
        workspace = self.origin.checkout(sha)
        self.origin.push_main(self.origin.commit("Land another change"))
        result = self.origin.run(workspace, self.origin.env("v1.2.3", sha), "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("is not the current tip of main", result.stdout)

    def test_the_tag_must_name_the_event_commit(self) -> None:
        parent = self.origin.tip
        self.origin.tag("v1.2.3", parent)
        tip = self.origin.commit("Land another change")
        self.origin.push_main(tip)
        result = self._check("v1.2.3", sha=tip)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"v1.2.3 on origin names {parent}, not {tip}", result.stdout)

    def test_the_checkout_must_be_the_event_commit(self) -> None:
        parent = self.origin.tip
        tip = self.origin.commit("Land another change")
        self.origin.push_main(tip)
        self.origin.tag("v1.2.3", tip)
        result = self._check("v1.2.3", checkout=parent, sha=tip)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"the checkout is {parent}, not {tip}", result.stdout)


class TestCountTests(unittest.TestCase):
    def _test(self, **files: str) -> subprocess.CompletedProcess:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / ".github").mkdir()
        shutil.copy(_HELPER, root / ".github" / "release.py")
        (root / "tests").mkdir()
        (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        for name, content in files.items():
            (root / "tests" / f"{name}.py").write_text(content, encoding="utf-8")
        return subprocess.run(
            [sys.executable, ".github/release.py", "test"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def test_passing_tests_pass(self) -> None:
        result = self._test(test_passing=_PASSING)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("release: 1 tests passed, 0 skipped", result.stdout)

    def test_no_tests_fail(self) -> None:
        result = self._test()
        self.assertEqual(result.returncode, 1)
        self.assertIn("no tests ran: 0 found", result.stdout)

    def test_only_skipped_tests_fail(self) -> None:
        result = self._test(test_skipped=_SKIPPED)
        self.assertEqual(result.returncode, 1)
        self.assertIn("no tests ran: 1 found, all of them skipped", result.stdout)

    def test_a_failing_test_fails(self) -> None:
        result = self._test(test_passing=_PASSING, test_failing=_FAILING)
        self.assertEqual(result.returncode, 1)
        self.assertIn("the tests failed", result.stdout)


class PublishTests(_OriginTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.notes = self.origin.root / "notes.md"
        self.notes.write_text(_SECTION, encoding="utf-8")

    def _publish(self, sha: str | None = None) -> subprocess.CompletedProcess:
        sha = sha or self.origin.tip
        workspace = self.origin.checkout(sha)
        env = self.origin.env("v1.2.3", sha, GH_TOKEN=TOKEN)
        return self.origin.run(workspace, env, "publish", str(self.notes))

    def test_a_release_that_is_not_immutable_fails(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip)
        self.origin.set_state(immutable=False)
        result = self._publish()
        self.assertEqual(result.returncode, 1)
        self.assertIn("the release v1.2.3 is not immutable", result.stdout)

    def test_an_existing_release_on_the_same_commit_is_verified_not_created(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip)
        self.origin.set_state(releases={"v1.2.3": _release("v1.2.3")})
        result = self._publish()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("::notice::release v1.2.3 already exists; verifying it", result.stdout)
        self.assertIn(f"is immutable and on {self.origin.tip}", result.stdout)
        self.assertEqual(self.origin.creates(), [])

    def test_an_existing_release_with_other_notes_fails_unchanged(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip)
        self.origin.set_state(releases={"v1.2.3": _release("v1.2.3")})
        self.notes.write_text(_COMPOSED, encoding="utf-8")
        result = self._publish()
        self.assertEqual(result.returncode, 1)
        self.assertIn("the release v1.2.3 body has sha256", result.stdout)
        self.assertEqual(self.origin.creates(), [])
        self.assertEqual(self.origin.releases()["v1.2.3"]["body"], _SECTION)

    def test_an_existing_release_on_another_commit_fails(self) -> None:
        parent = self.origin.tip
        self.origin.tag("v1.2.3", parent)
        tip = self.origin.commit("Land another change")
        self.origin.push_main(tip)
        self.origin.set_state(releases={"v1.2.3": _release("v1.2.3")})
        result = self._publish(tip)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"the release v1.2.3 is on {parent}, not {tip}", result.stdout)
        self.assertEqual(self.origin.creates(), [])

    def test_an_existing_mutable_release_fails(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip)
        self.origin.set_state(releases={"v1.2.3": _release("v1.2.3", immutable=False)})
        result = self._publish()
        self.assertEqual(result.returncode, 1)
        self.assertIn("is not immutable", result.stdout)

    def test_an_existing_release_on_an_annotated_tag_fails(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip, annotated=True)
        self.origin.set_state(releases={"v1.2.3": _release("v1.2.3")})
        result = self._publish()
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not rest on a lightweight tag", result.stdout)

    def test_only_a_404_proves_there_is_no_release(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip)
        self.origin.set_state(api_status=502)
        result = self._publish()
        self.assertEqual(result.returncode, 1)
        self.assertIn("gh api repos/owner/repo/releases/tags/v1.2.3 failed", result.stdout)
        self.assertEqual(self.origin.creates(), [])

    def test_a_failed_create_fails(self) -> None:
        self.origin.tag("v1.2.3", self.origin.tip)
        self.origin.set_state(create_status=422)
        result = self._publish()
        self.assertEqual(result.returncode, 1)
        self.assertIn("gh release create failed", result.stdout)


if __name__ == "__main__":
    unittest.main()
