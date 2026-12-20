## Summary
- What changed and why?

## Camera / hardware impact
- [ ] Does **not** touch U-Boot, `boot`, `mac`, or the bootloader environment
- [ ] Tested on real hardware (camera model / kernel / mode: SD trial or flash) — or host-only change
- [ ] Added/updated an entry in `docs/linux-port/test-queue.md` (with a switch to turn the change off) if it needs camera testing

## Checks
- [ ] No real LAN IPs, MACs, SSIDs, passwords, tokens, or `flash-stock.bin` in the diff or description (use `IPCAM1` / `192.0.2.x` / `192.168.77.x`)
- [ ] Relevant tests pass (`sh tests/docker/local-ci.sh tests` or targeted `python3 -m unittest ...`)
- [ ] Commit messages and trailers match repository guidelines (`AGENTS.md`)

## Notes for reviewers
- Risk, rollback / disable switch, screenshots if UI changed.
