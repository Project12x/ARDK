# ARDK all-branch reconciliation handoff

**Prepared:** 2026-07-19  
**Repository:** `D:\Code\RetroDev\ardk`  
**Task owner:** parallel reconciliation agent

## Objective

Combine every active ARDK development line into one canonical local branch
without rewriting or pushing history. The current C64 line is not merely a
consumer branch: it already contains material art, palette, screen, sprite,
music, and presentation tooling. Preserve that work while also integrating the
separate art-optimization line and the additional branch being recovered from
another PC.

This is private local research. Do not push to `origin`, publish artifacts, or
copy Zelda ROM/source material into ARDK.

## Observed graph and paused state

- `feat/premade-sprite-converter` is checked out at `b40b328` and contains the
  complete C64 feature line: palette, charset, layered sprites, SID score,
  role-aware screen bakeoff, and premade-sprite work.
- `codex/c64-screen-bakeoff` is also at `b40b328` in worktree
  `D:\Code\RetroDev\ardk-color-bakeoff`; it is currently a duplicate ref.
- `codex/c64-palette` is at `4c86e7e` in worktree
  `D:\Code\RetroDev\work\ardk-c64`; it is an ancestor of the complete C64
  line.
- `origin/codex/art-optimization-contract` is locally known at `e6f9c40`. It
  diverges from the same `6b28b90` base and contributes the scene/art optimizer,
  system/game/scene profiles, integration plan, palette-intelligence roadmap,
  and optimizer contracts. It predates the C64 work but was not merged into
  the C64 branch.
- A further ARDK branch from another PC is still being recovered. Its ref and
  SHA are not yet known. Do not infer that `e6f9c40` is necessarily its final
  state.
- The first collapse attempt fast-forwarded local `master` through the C64 line
  and added documentation, leaving it at `130f82e`. This is a reversible
  holding state, not the final all-branch reconciliation.
- Local safety tag `c64-collapse-safety-b40b328` retains the complete tested
  C64 feature checkpoint at `b40b328`.
- The local ARDK worktrees were clean when this handoff was prepared.

Verify all of the above with `git status`, `git branch -avv`, `git log`,
`git worktree list`, and `git rev-list` before changing refs.

## Mandatory pause

Do not merge, delete branches, remove worktrees, or call the current `master`
final until the other-PC branch has been retrieved and assigned a durable local
ref. The existing worktrees and safety tag are deliberate preservation points.

## Required reconciliation after retrieval

1. Read `CLAUDE.md`, `README.md`, `CHANGELOG.md`,
   `docs/C64_LAYERED_SPRITES.md`, `docs/C64_MULTICOLOR_SCREENS.md`, and
   `docs/C64_SID_MUSIC.md`.
2. Import the recovered other-PC branch as a named local ref without rebasing,
   squashing, or moving it. Record its SHA, upstream relationship, worktree
   status, and unique commits/files.
3. Compare all development lines from their actual merge bases:
   the C64 feature line, `codex/art-optimization-contract`, the recovered
   other-PC line, and any newer remote refs. Treat features on every line as
   candidates for preservation rather than choosing one branch wholesale.
4. Create local safety refs for every unique tip before moving a canonical
   pointer. All safety refs remain local and must not be pushed.
5. Reconcile the code into `master` with ordinary merges or carefully reviewed
   adaptations. Preserve the C64 line's palette/charset/role-screen/layered-
   sprite/SID work and the art branch's scene optimizer/profile contracts.
   `tools/pipeline/__init__.py` is already known to have changes on both lines
   and must receive a semantic integration rather than an ours/theirs choice.
6. Confirm that the merged tree exposes and tests every retained public entry
   point before considering cleanup.
7. The duplicate branch/worktree may be removed only if it is clean and the
   safety tag plus canonical `master` retain the same history. The older
   `codex/c64-palette` worktree should be removed only after confirming it has
   no uncommitted files. If cleanup is deferred, record exact commands and why.
8. Update `CHANGELOG.md` with the canonical-branch decision and the retained
   safety tag. Do not add private source, ROM, generated Zelda assets, or
   absolute machine-specific outputs beyond the branch/worktree provenance
   already recorded here.
9. Run both the focused C64 pipeline tests and the art/scene optimizer tests
   after the graph is stable, followed by the complete ARDK test suite. Record
   exact commands and results; a dependency failure must be reported rather
   than hidden.

## Acceptance

- One local canonical `master` contains the full C64 feature history, the
  art/scene optimizer history, and every unique retained change from the
  recovered other-PC branch.
- No commit is lost, rewritten, or pushed.
- The working tree and all retained worktrees are clean.
- The duplicate-ref/worktree decision is documented.
- Focused C64 and art/scene tests plus the complete ARDK suite pass, or their
  exact blocking failures are recorded.
- Completion includes the final branch graph, safety tag, test result, and any
  cleanup still requiring explicit user approval.

## Zelda C64 consumers

The Zelda C64 port currently pins ARDK behavior through commit hashes in
`D:\Code\RetroDev\zelda-c64-cleanroom\docs\REFERENCES.md` and its ignored
generated handoffs. This collapse must preserve those commits and does not
authorize regenerating Zelda assets or changing the C64 runtime. Any such work
belongs in a separate follow-up after the branch graph is stable.
