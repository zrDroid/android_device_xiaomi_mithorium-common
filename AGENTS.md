# zrDroid land project rules

## Binding project scope

This fork is maintained for **crDroid / Android 17 on Xiaomi Redmi 3S (land), using the downstream Linux 4.19 kernel**.

- land is our only Mi8937 target. Other Mi8937 devices and kernel 4.9 are not supported targets.
- Mi-Thorium upstream compatibility is not a requirement, including for changes to shared device and vendor trees. Upstream projects (including 0xCAFEBABE's AOSP-Mainline) are references, not constraints.
- Evaluate fixes against the actual land/4.19 build and its selected sources, blobs and configuration. Do not spend time on compatibility matrices, tests or defensive branches for unsupported devices or kernels.
- Prefer the simplest correct implementation for this fork. Unused legacy code may be removed when evidence supports the change; this is not a mandate for a broad cleanup or architecture rewrite.
- No mainline migration or new boost experiments. Preserve working hardware paths and the disabled input/interaction boosts unless the owner explicitly changes the scope.

## Working principles

Stability → Correctness → Performance → Features. KISS.

Investigate root causes, use evidence, distinguish confirmed findings from hypotheses, and verify changes proportionately. Do not mask errors with log filters, dummy files, blanket SELinux allowances or speculative patches. Do not change working components without a meaningful reason.

These rules apply to work on land across the device, common, vendor and kernel repositories. Read them before planning, reviewing or delegating land work. Explicit owner instructions take precedence. Build, flash and merge only when authorized.

## Binding Git and upstream rules

The [canonical cross-repository zrDroid Git and upstream rules](https://github.com/zrDroid/android_vendor_crdroid/blob/17.0/AGENTS.md) apply here in addition to this project's rules. Read the canonical document before working on any zrDroid repository, including related vendor, kernel, hardware, platform and build forks. Its scope is Git provenance and integration policy, not new authorization to change devices or branches. Do not import third-party commits via API reconstruction; use native `git cherry-pick -x` preserving authors, author dates and messages. Prefer upstream rebase and Rebase and Merge; keep independently authored changes separate. Explicitly coordinate history rewrites and use only `--force-with-lease`. If authenticated native Git access is unavailable, provide the owner the exact commands instead. No already merged history may be rewritten without express approval.
