---
name: release
description: Prepare and publish a release for this repository. Use when the user asks to release, publish, cut a version, or build release installers.
---

# Releasing this repository

Follow the repository's version-driven GitHub Actions release process. The workflow is defined in `../../workflows/release.yml`; contributor instructions are in `../../../README.md`.

## Procedure

1. Inspect the worktree and release state:
   - Run `git status --short --branch`.
   - Read `core/config.py` and find the version in `APP_TITLE`.
   - Check existing tags with `git tag --sort=-version:refname`.
   - Read the top section of `RELEASE_NOTES.md` and `.github/workflows/release.yml`.
   - Confirm the intended feature/fix commits are on `main` or will be included in the release push.
2. Select the next version:
   - Use a patch bump for a narrow fix or compatibility improvement.
   - Use a minor bump for a new user-visible feature; use a major bump only when the project explicitly adopts that convention.
   - Check that the corresponding `vX.Y.Z` tag does not already exist. If the correct bump is unclear, explain the options and ask the user before changing files.
3. Prepare the release:
   - Update only the version in `core/config.py`'s `APP_TITLE`.
   - Add a dated `# 版本说明 (Release Notes) - VX.Y.Z` section at the top of `RELEASE_NOTES.md`, with concise user-facing changes.
   - Run the smallest relevant tests for the changes being released. Report failures; do not hide or bypass them.
4. Review the release diff and worktree. Preserve unrelated user changes. Do not create a tag or GitHub Release manually: the workflow checks the version against remote tags and creates the release and tag after successful builds.
5. Before any remote push, state the target version, branch, included commits, and tests, then obtain explicit user confirmation to push. Do not force-push. A push to `main` starts `.github/workflows/release.yml`; pushing a version whose tag already exists will not create a new release.
6. After the push is authorized, push `main`, monitor the GitHub Actions run with `gh`, and report the run result and Release URL. If the build or release fails, report the concrete failure and do not claim publication succeeded.

When creating a release-preparation commit, use a concise message and include:

`Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>`
