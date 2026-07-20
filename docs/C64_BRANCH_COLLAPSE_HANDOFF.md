# ARDK all-branch reconciliation record

**Prepared:** 2026-07-19  
**Completed:** 2026-07-20
**Repository:** `D:\Code\RetroDev\ardk`  
**Task owner:** local Codex reconciliation

## Objective

Combine every active ARDK development line into one canonical local branch
without rewriting or pushing history. The current C64 line is not merely a
consumer branch: it already contains material art, palette, screen, sprite,
music, and presentation tooling. Preserve that work while also integrating the
separate art-optimization line recovered from the other PC.

This is private local research. Do not push to `origin`, publish artifacts, or
copy Zelda ROM/source material into ARDK.

## Observed graph before reconciliation

- `feat/premade-sprite-converter` is checked out at `b40b328` and contains the
  complete C64 feature line: palette, charset, layered sprites, SID score,
  role-aware screen bakeoff, and premade-sprite work.
- `codex/c64-screen-bakeoff` is also at `b40b328` in worktree
  `D:\Code\RetroDev\ardk-color-bakeoff`; it is currently a duplicate ref.
- `codex/c64-palette` is at `4c86e7e` in worktree
  `D:\Code\RetroDev\work\ardk-c64`; it is an ancestor of the complete C64
  line.
- `origin/codex/art-optimization-contract` was fetched at `e6f9c40`. It
  diverges from the same `6b28b90` base and contributes the scene/art optimizer,
  system/game/scene profiles, integration plan, palette-intelligence roadmap,
  and optimizer contracts. It predates the C64 work but was not merged into
  the C64 branch.
- The other-PC work was confirmed to be this up-to-date remote
  `codex/art-optimization-contract` line; no additional unique remote branch
  was found after `git fetch origin --prune --tags`.
- The first collapse attempt fast-forwarded local `master` through the C64 line
  and added documentation, leaving it at `130f82e`. This is a reversible
  holding state, not the final all-branch reconciliation.
- Local safety tag `c64-collapse-safety-b40b328` retains the complete tested
  C64 feature checkpoint at `b40b328`.
- The local ARDK worktrees were clean when this handoff was prepared.

Verify all of the above with `git status`, `git branch -avv`, `git log`,
`git worktree list`, and `git rev-list` before changing refs.

## Pause resolved

The pause was lifted only after the live remote fetch identified and preserved
the other-PC art tip. Existing worktrees and safety tags remain deliberate
preservation points; cleanup is still deferred.

## Reconciliation performed

1. Fetched all remote refs and tags without pushing, rebasing, squashing, or
   rewriting either line.
2. Preserved the pre-merge C64 state with
   `ardk-pre-all-branch-merge-f47cd6d` and the art tip with
   `ardk-art-optimization-e6f9c40`; the earlier
   `c64-collapse-safety-b40b328` tag remains intact.
3. Verified that `origin/feat/premade-sprite-converter` is already an ancestor
   of the complete C64 line. `origin/master` is the shared historical base.
4. Merged `origin/codex/art-optimization-contract` into `master` with ordinary
   merge commit `b827c18`. The merge was conflict-free and retained both full
   histories.
5. Completed the semantic package integration by adding the art profile types
   to `tools.pipeline.__all__`; the optimizer itself remains lazily imported so
   its module CLI runs without preload warnings.
6. Added integration coverage for the art public API, profile contracts, scene
   manifest paths, deterministic sample analysis, and proof that dry-run
   analysis leaves source assets byte-identical.
7. Updated this record, the art handoff, and `CHANGELOG.md`. No Zelda source,
   ROM, or generated game asset was added to ARDK.

## Verification

- Art modules compile and the documented sample scene CLI reports three assets
  with palette pressure as expected.
- Focused art optimizer integration: `3 passed`.
- Focused C64 backend/layered-sprite/music/screen suite: `113 passed`.
- Canonical non-interactive suite (`tools/pipeline/tests`, `tools/tests`, and
  `tools/test_premade_to_sgdk.py`): `445 passed, 1 skipped`.
- A raw repository-wide `pytest` collection remains inappropriate because
  historical interactive scripts import optional GUI/PixelLab dependencies
  (`pyautogui`, `pixellab`) and touch a live PixelLab lock file. Those scripts
  are not part of the canonical non-interactive test suite.
- No commit was rewritten or pushed.

## Retained cleanup

- `D:\Code\RetroDev\ardk-color-bakeoff` remains on duplicate preservation ref
  `codex/c64-screen-bakeoff` at `b40b328`.
- `D:\Code\RetroDev\work\ardk-c64` remains on ancestor ref
  `codex/c64-palette` at `4c86e7e`.
- `origin/legacy-pre-split` is a historical pre-split game repository, not an
  active ARDK tooling line, and was deliberately not merged.
- Removing either worktree or duplicate branch is deferred until the user asks
  for cleanup; the safety tags and merged history make that optional.

## Zelda C64 consumers

The Zelda C64 port currently pins ARDK behavior through commit hashes in
`D:\Code\RetroDev\zelda-c64-cleanroom\docs\REFERENCES.md` and its ignored
generated handoffs. This collapse must preserve those commits and does not
authorize regenerating Zelda assets or changing the C64 runtime. Any such work
belongs in a separate follow-up after the branch graph is stable.
