# User-manual screenshot robot

`capture.js` logs into the Desk headlessly (Playwright) and captures every screen
referenced by `docs/USER_MANUAL.md` into `docs/images/`. Re-run it after UI changes
so the manual's screenshots never go stale.

## Prerequisites (one-time per machine)

1. Node 18+ and Playwright (`npx playwright --version`).
2. The Chromium binary: `npx playwright install chromium`.
3. If launch fails with missing shared libraries, either
   `sudo npx playwright install-deps chromium`, or (no sudo) download the missing
   packages with `apt-get download <pkg>...`, extract them with
   `dpkg-deb -x <deb> <dir>` and export
   `LD_LIBRARY_PATH=<dir>/usr/lib/x86_64-linux-gnu`.

## The screenshot account

Dedicated user **screenshots@quarkcs.com** (System User, no e-mail). Roles: the
operator set (Manufacturing/Stock/QC/QP/RA/QA/Logistics/Production Manager/…)
plus **MED HR** and **Item Manager** — on this site those two are the only roles
with read/report access to Batch — plus System Manager for the Medo Settings shot.
Reset its password with `bench --site <site> set-password screenshots@quarkcs.com`
when needed; it is intentionally not stored in the repo.

## Run

```bash
cd apps/medo_compliance/docs/screenshots
SHOT_PASS='<password>' node capture.js            # all shots
SHOT_ONLY=15-dispensing-queue,17-weighing-console \
SHOT_PASS='<password>' node capture.js            # a subset
```

Optional env: `SHOT_BASE` (default `http://medochemie.quarkcyber.systems`),
`SHOT_USER`, and `NODE_PATH` if playwright isn't resolvable from this directory.

## Notes

- The robot only VIEWS pages — it never submits documents or clicks workflow actions.
- Exemplar record names (which WO, BOM, batch…) live in the `R` constant at the top
  of `capture.js`; update them if those records are deleted or better examples exist.
- Viewport 1440×900 at 2× scale, light theme.
- Hard-to-stage states (live stable scale weight, narcotic second-signature dialog,
  e-signature password prompt) are best captured by hand and dropped into
  `docs/images/` alongside the robot's shots.
