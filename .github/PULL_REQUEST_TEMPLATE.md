## Summary
-

## Checklist
- [ ] Preserves strict read-only mirror semantics (no writes back to source device or `notes_dir` metadata)
- [ ] No personal paths, IPs, tokens, `.db` files, or sample private notes added
- [ ] `python3 -m unittest discover -s tests -v` passes
- [ ] `node --check xnotes_app/ui/renderer.js xnotes_app/ui/app.js` passes (if UI changed)
- [ ] Documentation updated if CLI flags, API routes, or behavior changed
