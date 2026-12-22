## About this repository

This is a fork of [iamprivacy/Waves](https://github.com/iamprivacy/Waves). It is Windows-only: it publishes its own Windows releases at <https://github.com/soundtrackgeek/Waves_JT/releases>, and the app updates itself from there.

## Development Workflow

**IMPORTANT**: After any code change, bug fix, or feature addition/removal, you MUST complete all of these steps:

1. **Update README.md** if the change affects:
   - Usage examples or commands
   - Installation instructions
   - Configuration options
   - Available features

2. **Bump the version** following semantic versioning (MAJOR.MINOR.PATCH), to the same plain `X.Y.Z` number in both files:
   - `__version__` in `waves/waves_ui/__init__.py` (the version the app and the updater use)
   - `version` in `pyproject.toml`

3. **Update CHANGELOG.md**:
   - Add a new section at the top of the releases: `## 🗂️ vX.Y.Z (YYYY-MM-DD)`
   - Add entries under the appropriate headings, always in this order: Added, Changed, Fixed, Removed
   - Keep each bullet on one line and write it for end users: this section becomes the GitHub Release notes

4. **Commit and push changes**:
   - Use `git add` to stage all modified files (README.md, CHANGELOG.md, the version files and code files)
   - Create a descriptive commit message following the existing style
   - Push to `main` with `git push`

5. **Confirm the release** (see below). The work is not finished until the release is published with the installer attached.

Changes that do not affect the app (documentation, `AGENTS.md`, comments, tests) need no version bump. Pushing them publishes nothing.

## RELEASE Workflow

Pushing a new version number to `main` **is** the release. `.github/workflows/release.yml` then:

1. **check**: compares the version with the published releases and stops if it is already released. Otherwise it checks that the two version numbers match, the changelog section exists, the version is newer than the latest release, and the signing key matches the app.
2. **test** (Linux): runs the updater and release tests.
3. **build** (Windows, at the same time): builds the app with Nuitka, packages the zip and the installer, then installs, launches and uninstalls the app.
4. **publish**: signs the checksums, uploads everything to a draft, and makes the release public.

Every release must contain these files:

| File | Purpose |
| --- | --- |
| `waves_windows-x64_setup.exe` | The installer people download |
| `waves_windows-x64.zip` | What the in-app updater downloads; also the portable version |
| `SHA256SUMS`, `SHA256SUMS.sig` | Signed checksums; the updater refuses a release without them |

### Confirm a release

```bash
gh run list -R soundtrackgeek/Waves_JT --workflow release.yml --limit 1
gh run watch <run-id> -R soundtrackgeek/Waves_JT --exit-status
gh release view vX.Y.Z -R soundtrackgeek/Waves_JT --json isDraft,assets --jq '.isDraft, .assets[].name'
```

`isDraft` must be `false` and all four files must be listed.

The build keeps its compiled C files in the GitHub Actions cache (`clcache-…`), so only changed files are compiled again. The first build after 7 days without one is a full build and takes longer. Deleting the cache is always safe.

### If a release fails

- Read the failure with `gh run view <run-id> -R soundtrackgeek/Waves_JT --log-failed`.
- Nothing has been published, so fix the problem and push again with the same version number.
- After a temporary failure (network, runner), start it again: `gh workflow run release.yml -R soundtrackgeek/Waves_JT`.
- To build and test without publishing, add `-f publish=false`. The files are kept as a workflow artifact.
- Never replace the files of a published release. Publish a new PATCH version instead.

### Rules that keep updates working

- **Do not create release tags or releases by hand.** The workflow creates both.
- **Do not push a change to `.github/workflows` while a release is running.** GitHub then refuses to publish that release (`403 Resource not accessible by integration`). The push starts a new run that releases the same version.
- **Never commit the signing key.** The private key is the repository secret `WAVES_SIGNING_KEY`; its public half is `UPDATE_PUBLIC_KEY` in `waves/waves_ui/signing.py`. If either is changed alone, every installed copy refuses all updates.
- **Keep `REPO` in `waves/waves_ui/updater.py`** set to `soundtrackgeek/Waves_JT`.
- **Do not rename the release files.** Installed copies choose their update by file name.
- **Do not change `AppId`** in `packaging/windows/waves.iss`, and keep the installer per-user: the updater cannot replace files in `Program Files`.

### Merging from upstream

An upstream merge usually conflicts in the version files, `CHANGELOG.md`, `REPO`, `UPDATE_PUBLIC_KEY` and the public key in `README.md`. Keep this fork's values. Leave out upstream's macOS and Linux build files (`release-or-test-build.yml`, `tools/appimage`, `tools/build_appimage.sh`, `tools/bundle_xcb_libs.sh`). Leave out the donation note and button too (`supportNoteGate` in `Main.qml`, `NoteShield.qml`, `CoffeeButton.qml` and their tests; `noteUp` stays `false`). Then choose a new version higher than this fork's latest release.
