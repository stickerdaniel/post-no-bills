# Post No Bills

[![GitHub Marketplace](https://img.shields.io/github/v/release/stickerdaniel/post-no-bills?label=Marketplace&logo=github&color=24292f)](https://github.com/marketplace/actions/post-no-bills-check) [![CI](https://github.com/stickerdaniel/post-no-bills/actions/workflows/ci.yml/badge.svg)](https://github.com/stickerdaniel/post-no-bills/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Agents write the code, people sign it. Models are disclosed in the PR body.

<br>

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/hero-dark.png">
  <img alt="Left, agent trailers merged, meh: the Contributors list shows 4, stickerdaniel, claude, cursoragent and codex, after commit messages with Co-authored-by trailers for Claude, Cursor Agent and Codex. Right, show your contributors instead: the list shows stickerdaniel, open, vip and perf, and the PR body ends with Implemented with Claude Opus 5.5 (xhigh) and reviewed with GPT-6 Pro (max) in Claude Code via T3 Code." src="docs/hero-light.png" width="800">
</picture>
</p>

Coding agents add `Co-authored-by:` trailers to commits, putting their logos in your Contributors list. Post No Bills blocks that free advertising and requires a one-line model disclosure in the PR body instead. Credit your contributors; disclose your tools.

## What it catches

- **Agent trailers.** A `Co-authored-by` line that names a coding agent.
- **Agent identities.** A commit authored or committed by an agent's address.
- **Hidden text.** Invisible characters and look-alike letters.
- **Model disclosure.** The last line of the PR body names the job, the model and its effort, the tool and the host.

<details>
<summary><strong>Details</strong></summary>

- A trailer in a commit message or the PR body counts. Squash merging can carry it into the default branch.
- An agent's address, such as `noreply@anthropic.com`, counts as author or committer.
- Hidden text covers zero-width spaces, bidi controls, tag characters, private-use characters, and letters from another script that pass for Latin, in the title, body, commit messages, and added lines. Unusual spaces warn by default.
- `renovate[bot]` and `dependabot[bot]` skip the disclosure check. Every other PR needs the line, including an empty body.

</details>

## Usage

Add `.github/workflows/post-no-bills.yml` on your default branch:

```yaml
name: Post No Bills
on:
  pull_request_target:
    types: [opened, synchronize, reopened, edited]
permissions:
  contents: read
concurrency:
  group: ${{ github.workflow }}-${{ github.event.pull_request.number }}
  cancel-in-progress: true
jobs:
  post-no-bills:
    runs-on: ubuntu-latest
    steps:
      - uses: stickerdaniel/post-no-bills@d6c310f1b2c1f30a7f790b82f4a6d670461e17d9 # v4.1.3
```

Make `post-no-bills` a required check. Keep the release SHA pinned and give the job no `if:`: GitHub counts a skipped job as passing.

A public repository on GitHub.com needs an Actions policy that allows `pull_request_target`. Since December 2, 2026, GitHub blocks the event without one, and the run ends in `startup_failure`: "GitHub restricts `pull_request_target` on public repositories by default." Add the policy under **Settings**, **Actions**, **Policies**, or run the script below as a repository admin in a clone. An organization or enterprise policy can still block the event.

<details>
<summary><strong>Admin script</strong></summary>

The script allows `pull_request_target` alone for `.github/workflows/post-no-bills.yml`. Use the path of your workflow file, and add every other event that file has to `allowed_events`.

```bash
gh api -X POST 'repos/{owner}/{repo}/actions/policies' \
  -H 'X-GitHub-Api-Version: 2026-03-10' --input - <<'EOF'
{
  "name": "Allow pull_request_target for Post No Bills",
  "enforcement": "active",
  "conditions": {
    "workflow_path": {"include": [".github/workflows/post-no-bills.yml"], "exclude": []}
  },
  "rules": [
    {"type": "restrict_action_events", "parameters": {"allowed_events": ["pull_request_target"]}}
  ]
}
EOF
```

</details>

The action refuses `pull_request`. Under that event the workflow file and its inputs come from the pull request, so a pull request could turn its own check off.

Add this to your `AGENTS.md` so agents get the disclosure and trailers right before CI runs:

```text
End PR bodies with `<Job> with <model> (<effort>) in <tool> via <host>.`
Repeat `<job> with <model> (<effort>)` joined by `and` for each model that did a job.
Example: `Implemented with Claude Opus 5.5 (xhigh) and reviewed with GPT-6 Pro (max) in Claude Code via [T3 Code](https://t3.codes).`
Effort is the run's reasoning setting. Read it for each model where the run reports it: the host's thread settings (T3 Code: `modelSelection`), launch flags, the environment (`$CLAUDE_EFFORT`), a subagent's definition or a delegate call. Humans are `Human`. Ask for other unknown values.
Keep attribution in that line: before pushing, amend agent `Co-authored-by` trailers out of your commits.
```

## Configuration

Violations fail the check by default; unusual spaces warn. Severity inputs accept `warn` or `off`. `model-attribution` sets the required disclosure detail.

<details>
<summary><strong>Inputs</strong></summary>

| Input | Default | Effect |
| --- | --- | --- |
| `model-attribution` | `host` | `off`, `effort`, `tool` or `host`. |
| `co-author-trailers` | `error` | `error`, `warn` or `off` for agent trailers in commit messages and the PR body. |
| `agent-identities` | `error` | `error`, `warn` or `off` for commits authored or committed by an agent's address. |
| `hidden-unicode` | `error` | `error`, `warn` or `off` for invisible and private-use characters. |
| `unicode-homoglyphs` | `inherit` | `inherit`, `error`, `warn` or `off` for look-alike letters. `inherit` follows `hidden-unicode`. |
| `unicode-unusual-spaces` | `inherit` | `inherit`, `error`, `warn` or `off` for unusual spaces. `inherit` warns unless `hidden-unicode` is `off`. |
| `unicode-exclude-paths` | empty | Paths whose added lines skip the hidden Unicode check. A trailing `/` marks a directory. |
| `allowed-identities` | empty | Addresses that are not agents, as `email:<address>` or `github:<handle>`. |
| `additional-identities` | empty | Addresses that are agents besides the built-in list, in the same form. |
| `additional-binary-extensions` | empty | Extensions that may be binary besides the built-in ones, lowercase without a dot. |
| `additional-attribution-exemptions` | empty | PR author logins exempt from the disclosure check. |

Lists take one entry per line:

```yaml
        with:
          unicode-homoglyphs: warn
          unicode-exclude-paths: |
            tests/fixtures/unicode/
            docs/ja.md
          allowed-identities: |
            github:Copilot
          additional-binary-extensions: |
            wasm
```

Set inputs as literals in the workflow on the default branch, never from pull request content.

- An `email:` selector matches that address, ignoring ASCII case. A `github:` selector matches the handle's noreply address, with or without its numeric ID.
- An unknown input name, an invalid value, a repeated entry, or an address both lists can match fails the run.

</details>

<details>
<summary><strong>Model attribution</strong></summary>

`host` is the default: every job with its model and the model's effort, the tool and the host. `effort` is the minimum: every model needs its reasoning setting as the effort. `Human` needs no effort. `off` turns the check off. A line that passes a stricter level also passes the ones below it.

A name may be an inline link without a title, such as `[T3 Code](https://t3.codes)`; the check reads its name. The link holds no backslash. Its URL starts with `https://` and holds no space, parenthesis, or angle or square bracket.

| Last line of the PR body | `effort` | `tool` | `host` |
| --- | :-: | :-: | :-: |
| `Implemented with Claude Opus 5.5 (xhigh).` | ✓ | ✗ | ✗ |
| `Implemented with Claude Opus 5.5 (xhigh) in Claude Code.` | ✓ | ✓ | ✗ |
| `Implemented with Claude Opus 5.5 (xhigh) in Claude Code via T3 Code.` | ✓ | ✓ | ✓ |
| `Implemented with Claude Opus 5.5 (xhigh) in Claude Code via [T3 Code](https://t3.codes).` | ✓ | ✓ | ✓ |
| `Implemented with Claude Opus 5.5 (xhigh) and reviewed with GPT-6 Pro (max) in Claude Code via T3 Code.` | ✓ | ✓ | ✓ |
| `Planned and implemented with Claude Opus 5.5 (max) in Claude Code via T3 Code.` | ✓ | ✓ | ✓ |
| `Implemented with Claude Opus 5.5 (xhigh) and reviewed with Human in Claude Code via T3 Code.` | ✓ | ✓ | ✓ |
| `Implemented with Claude Opus 5.5 (xhigh) and reviewed with GPT-6 Pro in Claude Code via T3 Code.` | ✗ | ✗ | ✗ |
| `Implemented with Claude Opus 5.5.` | ✗ | ✗ | ✗ |
| `Verified with 35 focused tests. Static checks pass.` | ✗ | ✗ | ✗ |
| `Implemented with Claude Opus 5.5 (xhigh) and GPT-6 Pro (max) in Claude Code.` | ✗ | ✗ | ✗ |
| `Generated with Claude Opus 5.5 for implementation in Claude Code via T3 Code.` | ✗ | ✗ | ✗ |
| `Implemented with Claude Opus 5.5 (xhigh) in Claude Code via [T3 Code].` | ✗ | ✗ | ✗ |

</details>

<details>
<summary><strong>How it works</strong></summary>

The workflow and the pinned action come from the default branch. The action fetches the PR and reads its commits, diff, title, and body as data, without checking out or running anything from the pull request. If a check cannot complete, the run fails.

A Linux or macOS runner needs Python 3.10+ and git 2.31+ on `PATH`. GitHub-hosted Ubuntu runners have both. Windows is not supported.

</details>

## License

MIT. `post_no_bills/hidden.py` comes from [no-ai-marks](https://github.com/mishan/no-ai-marks); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
