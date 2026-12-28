# Changelog

All notable changes to this project are documented in this file.

This project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Sections after 4.1.3 come from the fragments in [changelog.d](../changelog.d); 4.1.3 and earlier follow [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

<!-- towncrier release notes start -->

## 4.2.0 (2026-12-28)

### Features

- AVIF images and MVT map tiles are built-in binary formats and need no extra input. ([#61](https://github.com/stickerdaniel/post-no-bills/pull/61))


## [4.1.3] - 2026-12-10

### Fixed

- When `refs/pull/<number>/head` still names an older commit, the action fetches the head branch of a same-repository pull request and checks the event's head commit if the branch names it, instead of failing with `head moved since the event`

## [4.1.2] - 2026-12-01

### Fixed

- The action tries the event's head commit by its SHA from the base repository when GitHub has not created the pull request's `refs/pull/<number>/head` ref, instead of failing with `couldn't find remote ref`

## [4.1.1] - 2026-11-22

### Changed

- A missing effort fails with a request for the model's reasoning setting, such as `(high)`, instead of a pointer to `(effort unknown)`. Any effort text still passes

## [4.1.0] - 2026-11-09

### Added

- A name in the disclosure line may be an inline link to an `https://` URL, which the check reads as its name, such as `via [T3 Code](https://app.t3.codes/threads/...)`. A bracket without a URL, an image, a link with a backslash, and a URL with a space, parenthesis, or angle or square bracket still fail as a placeholder

## [4.0.0] - 2026-10-22

### Changed

- The model disclosure is verb-first and names each model's reasoning effort: `<Job> with <model> (<effort>) in <tool> via <host>.`, for example `Implemented with Claude Opus 5.5 (xhigh) and reviewed with GPT-6 Pro (max) in Claude Code via T3 Code.` Jobs that share a model are joined by `and`, as in `Planned and implemented with ...`. `with` is now a separator word and `for` is free text. The line always ends with a period
- `model-attribution` takes `off`, `effort`, `tool` or `host`, default `host`. The `model` and `job` levels are removed and fail the run like any unknown value
- Every level requires an effort on every model except `Human`; write `effort unknown` when nothing states it. Old lines without an effort, such as `Generated with Claude Opus 5.5 for implementation in Claude Code via T3 Code.`, fail at every level
- The README's `AGENTS.md` snippet also asks agents to amend agent `Co-authored-by` trailers out of their commits before pushing

## [3.1.0] - 2026-10-07

### Added

- GitHub Marketplace metadata: the listing name `Post No Bills Check` and a white `slash` icon on dark gray

### Changed

- The action's display name is `Post No Bills Check`, because a Marketplace name cannot match an existing GitHub organization. The repository, the `post-no-bills` log prefix, inputs, defaults, and rules are unchanged
- The README gives an `AGENTS.md` snippet so that agents write the model disclosure before CI runs

## [3.0.0] - 2026-10-05

### Changed

- `require-model-attribution` is replaced by `model-attribution`: `off`, `model`, `job`, `tool` or `host`, default `host`. The final attribution line uses a stricter grammar, where `for`, `in`, `and` and `via` separate the fields and cannot appear inside a name, and every model has a job or none does

## Before 3.0.0

Versions 1.0.0 to 2.2.0 were early releases and are no longer published. Their commits stay in the history of `main`. Before 2.2.0 the repository was `stickerdaniel/agent-guardrails`; `uses:` references to that name do not resolve.

[4.1.3]: https://github.com/stickerdaniel/post-no-bills/compare/v4.1.2...v4.1.3
[4.1.2]: https://github.com/stickerdaniel/post-no-bills/compare/v4.1.1...v4.1.2
[4.1.1]: https://github.com/stickerdaniel/post-no-bills/compare/v4.1.0...v4.1.1
[4.1.0]: https://github.com/stickerdaniel/post-no-bills/compare/v4.0.0...v4.1.0
[4.0.0]: https://github.com/stickerdaniel/post-no-bills/compare/v3.1.0...v4.0.0
[3.1.0]: https://github.com/stickerdaniel/post-no-bills/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/stickerdaniel/post-no-bills/releases/tag/v3.0.0
