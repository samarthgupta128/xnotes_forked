# Contributing to XNotes Desktop

Thank you for helping improve XNotes Desktop!

## Development Setup

```bash
git clone <your-repo-url>
cd xnotes-desktop
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,export,pdf]"   # optional extras
```

Run the app against a throwaway test folder:

```bash
mkdir -p /tmp/xnotes-dev-notes /tmp/xnotes-dev-data
./xnotes-linux --notes-dir /tmp/xnotes-dev-notes --data-dir /tmp/xnotes-dev-data --bind 127.0.0.1 --port 8429
```

## Running Checks

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q xnotes_app xnotes_sync tests
```

If `node` or `deno` is installed:

```bash
node --check xnotes_app/ui/renderer.js
node --check xnotes_app/ui/app.js
```

## Core Invariants (Please Preserve)

1. **Strict read-only mirror**: Never add UI buttons or endpoints that mutate user notes inside `notes_dir`. `SyncClient` must default to `read_only=True` when used by the desktop backend.
2. **Keep `notes_dir` clean**: Store caches, thumbnails, SQLite databases, and `local_state.json` exclusively under `data_dir` (`XDG_DATA_HOME/xnotes-desktop`).
3. **Zero `eval()` / `new Function()`**: Template expressions must run through the safe recursive-descent parsers (`_ExprParser` in Python and `evalTemplateExpr` in JS).
4. **Pure-stdlib sync core**: Keep `xnotes_sync/` free of mandatory third-party dependencies.
5. **Clockwise stroke winding**: Every subpath emitted in `fillDiskRibbon` / `_fill_disk_ribbon_cairo` must use strictly clockwise (`+1`) winding in screen coordinates (`x` right, `y` down) so overlapping quads and discs never cancel under nonzero fill.
6. **No personal data**: Never commit `.xnote`, `.xcanvas`, `.pdf`, `.db`, personal paths, IPs, or tokens.

## Submitting a Pull Request

1. Fork and create a feature branch (`git checkout -b feat/short-name`).
2. Keep changes focused and add/update tests in `tests/`.
3. Verify `tests/test_release_suite.py` passes locally.
4. Open a PR using the template.
