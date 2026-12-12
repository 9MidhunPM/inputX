# InputX build and evidence log

**Starting state** — Specification package only. Windows application, native input, Luna integration and hardware validation remain to be built by Codex. The HTML lab is a standalone input receiver. Its presence is not evidence of InputX compatibility.

## Milestones

| Milestone | Status | Evidence / next check |
|---|---|---|
| M0 skeleton | Implemented | 2026-12-12 release build on Windows x64 10.0.26300 with SDK 10.0.405 and Desktop runtime 10.0.16. Locked restore of eight projects succeeded. 27 Core tests passed including 1,000 deterministic sessions. Launched the practice executable and observed one UI activation advance 21 to 22. This was software input to the practice pad only. Physical touch untested. |
| M1 teaching | Manual editor built | 29 Core tests pass. TeachingTests cover simulated remapping, revoked trust, rehearsal and cross-profile role order. Physical interaction and saved preference restart checks pending. |
| M2 Windows | Pending | Device checks, Stop, repeat and leakage |
| M3 Luna | Pending | Mock, opt-in live run and P0 report |
| M4 alternative inputs | Pending | Switch, speech, silent path and memory |
| M5 point and step | Pending | Calibration, tracking loss and safe halt |
| M6 publishing | Pending | SHA-256, clean account and notices |

## Run record to copy for each build

Record UTC time, commit, build hash, configuration, processor architecture, OS and scale, target version, window mode and planned checks. Use **pass**, **fail**, **blocked** or **untested** per capability. Attach short redacted evidence and state the reason for any gap. Keep test titles in QA records only.

| Target alias | Controls learned | Local keys | Touch | Stop | Switch | Hint | Point and step | Evidence |
|---|---|---|---|---|---|---|---|---|
| Offline lab | Untested | Untested | Untested | Untested | Untested | Untested | Untested | Pending |
| Primary app | Untested | Untested | Untested | Untested | Untested | Untested | Untested | Pending |
| Withheld app | Untested | Untested | Untested | Untested | Untested | Untested | Untested | Pending |

Include counts for touch commitments, received downs, received ups, repeats, leaks, misfires, recognition rows, invalidated requests and failures. Include local and model timing separately. Keep the original denominator. Describe what still fails, exact commands used and the next action. Never include a key, recording or personal screenshot.

## Feature evidence

Update each row independently. Supply an observation, test name, build hash or reason for deferral.

| ID | Capability | Target | Status | Evidence |
|---|---|---|---|---|
| F01 | Natural-language game control | M4 | Untested | Pending |
| F02 | Automatic keybinding discovery | M3 | Untested | Pending |
| F03 | AI-generated touchscreen controls | M3 | Untested | Pending |
| F04 | Touch an object to interact | M4–5 | Untested | Pending |
| F05 | Context-aware suggestions | M3–4 | Untested | Pending |
| F06 | Picture-based communication | M1, M4 | Untested | Pending |
| F07 | Cognitive assistance | M1, M3 | Untested | Pending |
| F08 | Session memory | M4 | Untested | Pending |
| F09 | Progressive learning support | M4 | Untested | Pending |
| F10 | Cross-game compatibility | M2, M6 | Untested | Pending |
| F11 | Open-source architecture | M0, M6 | Untested | Pending |
