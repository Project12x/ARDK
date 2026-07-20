# C64 ARDK branch-collapse handoff

**Prepared:** 2026-07-19  
**Repository:** `D:\Code\RetroDev\ardk`  
**Task owner:** parallel reconciliation agent

## Objective

Collapse the local C64 ARDK work into one canonical local branch without
rewriting or pushing history. Preserve every C64 pipeline commit, make the
canonical branch easy for the Zelda C64 port to consume, and leave a precise
record of any redundant branch/worktree cleanup.

This is private local research. Do not push to `origin`, publish artifacts, or
copy Zelda ROM/source material into ARDK.

## Observed starting graph

- `feat/premade-sprite-converter` is checked out at `b40b328` and contains the
  complete C64 feature line: palette, charset, layered sprites, SID score,
  role-aware screen bakeoff, and premade-sprite work.
- `codex/c64-screen-bakeoff` is also at `b40b328` in worktree
  `D:\Code\RetroDev\ardk-color-bakeoff`; it is currently a duplicate ref.
- `codex/c64-palette` is at `4c86e7e` in worktree
  `D:\Code\RetroDev\work\ardk-c64`; it is an ancestor of the complete C64
  line.
- `master` is at `6b28b90` and is 20 commits behind
  `feat/premade-sprite-converter`.
- The local ARDK worktrees were clean when this handoff was prepared.

Verify all of the above with `git status`, `git branch -avv`, `git log`,
`git worktree list`, and `git rev-list` before changing refs.

## Required reconciliation

1. Read `CLAUDE.md`, `README.md`, `CHANGELOG.md`,
   `docs/C64_LAYERED_SPRITES.md`, `docs/C64_MULTICOLOR_SCREENS.md`, and
   `docs/C64_SID_MUSIC.md`.
2. Create a local safety ref/tag at the complete C64 commit before moving any
   branch pointer. The tag must remain local and must not be pushed.
3. Make `master` the canonical branch by fast-forwarding it to the complete
   C64 line. Do not squash, rebase, or rewrite the existing commits.
4. Confirm that `master`, `feat/premade-sprite-converter`, and
   `codex/c64-screen-bakeoff` resolve to the intended complete commit before
   considering cleanup.
5. The duplicate branch/worktree may be removed only if it is clean and the
   safety tag plus canonical `master` retain the same history. The older
   `codex/c64-palette` worktree should be removed only after confirming it has
   no uncommitted files. If cleanup is deferred, record exact commands and why.
6. Update `CHANGELOG.md` with the canonical-branch decision and the retained
   safety tag. Do not add private source, ROM, generated Zelda assets, or
   absolute machine-specific outputs beyond the branch/worktree provenance
   already recorded here.
7. Run the focused C64 ARDK pipeline tests after the graph is stable. Record
   the exact command and result in the completion note; a dependency failure
   must be reported rather than hidden.

## Acceptance

- One local canonical `master` contains the full C64 feature history.
- No commit is lost, rewritten, or pushed.
- The working tree and all retained worktrees are clean.
- The duplicate-ref/worktree decision is documented.
- Focused C64 pipeline tests pass, or their exact blocking failure is recorded.
- Completion includes the final branch graph, safety tag, test result, and any
  cleanup still requiring explicit user approval.

## Zelda C64 consumers

The Zelda C64 port currently pins ARDK behavior through commit hashes in
`D:\Code\RetroDev\zelda-c64-cleanroom\docs\REFERENCES.md` and its ignored
generated handoffs. This collapse must preserve those commits and does not
authorize regenerating Zelda assets or changing the C64 runtime. Any such work
belongs in a separate follow-up after the branch graph is stable.
