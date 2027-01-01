---
name: Bug Report
about: Report a bug, rendering mismatch, or sync issue
labels: bug
---

## Summary
A concise description of what happened.

## Steps to Reproduce
1. ...
2. ...

## Expected Behavior
What you expected to see.

## Environment
- XNotes Desktop version: `xnotes-desktop --version`
- OS / Distro & Desktop Environment:
- Launch mode: GTK3/WebKit2 or `--browser`
- Diagnostics (from Private Cloud modal): `cairo`, `pdftoppm`, `rsvg_convert`
- Document type: `.xnote` / `.xcanvas` / `.xtemplate` / plain `.pdf` / XNotes PDF

## Logs / Screenshots
Attach any relevant output from `journalctl --user -u xnotes-syncd -n 50` (remove personal paths/IPs first).
