# InputX build and evidence log

**Starting state** — Specification package only. Windows application, native input, Luna integration and hardware validation remain to be built by Codex. The HTML lab is a standalone input receiver. Its presence is not evidence of InputX compatibility.

## Milestones

| Milestone | Status | Evidence / next check |
|---|---|---|
| M0 skeleton | Implemented | 2026-12-12 release build on Windows x64 10.0.26300 with SDK 10.0.405 and Desktop runtime 10.0.16. Locked restore of eight projects succeeded. 27 Core tests passed including 1,000 deterministic sessions. Launched the practice executable and observed one UI activation advance 21 to 22. This was software input to the practice pad only. Physical touch untested. |
| M1 teaching | Manual editor built | 29 Core tests pass. TeachingTests cover simulated remapping, revoked trust, rehearsal and cross-profile role order. Physical interaction and saved preference restart checks pending. |
| M2 Windows | First build for operator | Release passed 29 Core and 14 Windows tests with no real sends. Empty AI suite at this milestone. Handed off a self-contained x64 build with local manual teaching and nonactivating rail. Device acceptance remains open. |
| M3 Luna | Adapter checks passed | 25 offline tests of Responses, contracts, privacy and failure handling. No account request. Five projection, frame and masking checks passed. Live discovery untested. |
| M4 alternative inputs | Pending | Switch, speech, silent path and memory |
| M5 point and step | Pending | Calibration, tracking loss and safe halt |
| M6 publishing | Pending | SHA-256, clean account and notices |

## Run record to copy for each build

### First handoff, 2026-12-12 04:48 UTC

Run `& .\artifacts\first\win-x64\InputX.App.exe` or add `--practice`. SHA-256 of InputX.App.dll is `64F8DE3180FF847A433AE8661C78C630ECDD30A0B921D343F897B465426DCFFF`. Rebuild with `dotnet publish src/InputX.App -c Release -r win-x64 --self-contained true -o artifacts/first/win-x64` from this revision. Do not replace binaries during a trial.

The independent Lab was launched in an isolated app window. Desktop interaction stopped at the operator's Escape key. No input was sent to an external window. No observed receiver counts, touch/DPI checks, live Stop result, or game outcome yet. Use the manual sequence in [Minecraft-First](../Minecraft-First.md) and [Verification](Verification.md). The first approval screen records locally, then the user explicitly arms while the receiver is foreground. Upon a successful first trial select Worked. A negative answer revokes that control. Do not advance past any failed gate.

Record UTC time, commit, build hash, configuration, processor architecture, OS and scale, target version, window mode and planned checks. Use **pass**, **fail**, **blocked** or **untested** per capability. Attach short redacted evidence and state the reason for any gap. Keep test titles in QA records only.

| Target alias | Controls learned | Local keys | Touch | Stop | Switch | Hint | Point and step | Evidence |
|---|---|---|---|---|---|---|---|---|
| Offline lab | Two visible directions reviewed by hand | Attribution unverified | Untested | Disarmed after focus change | Untested | Untested | Untested | The PC displayed the isolated receiver and two reviewed tiles. At 05:03 UTC the event monitor showed 6 downs, 6 ups, 0 repeats, 0 held, 0 touch downs, 1 mouse down and 0 pen downs. No established input source or tap denominator. This is not a clean delivery test. |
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
