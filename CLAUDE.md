## Working in this repo

- **Terms**: `CONTEXT.md`. Use its words in code, tests, and replies.
- **Releasing**: `PUBLISERING.md`. `tools/package.py` runs the tests first. After the user publishes, run `python tools/verify_release.py <version>`.
- **Measuring correction quality**: run `python tools/benchmark.py` (or `--quick`). It compares against the saved run in `tools/benchmark_baseline.json`. Save with `--save` after a change you keep. Fetch missing data with `python tools/get_data.py`.
- **Checking the running app**: read `%APPDATA%\AutoKorrektur\status.json`, then `feil.log` beside it. To type real keystrokes, use `python tools/live_test.py`, which types only into its own window.
- **Commits**: a hook in `.githooks/` allows only the `users.noreply.github.com` address. A new clone must run `git config core.hooksPath .githooks`.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for eivtress/AutoCorrect, handled with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
