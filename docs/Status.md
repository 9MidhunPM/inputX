# InputX build and evidence log

**Private prototype** — The original handoff contained specifications and an independent receiver. Results below distinguish automated checks, direct observations, operator reports and checks that still need a device. Keep each trial tied to the actual binary.

## Immediate gameplay builds

| Build | Local launch from the repository | Observed | Open |
|---|---|---|---|
| Floating bar 27813c5 | `& .\artifacts\command-bar\win-x64\InputX.App.exe` | Inspected the disarmed WPF picker and profile summary. Application DLL SHA-256 `0C267FC144982F2B20FD2E49210E4535AC1DED1AE529F61C1641DC7DC7EC4544`. | Superseded by timed commands. |
| Text actions 44525e2 | `& .\artifacts\text-actions\win-x64\InputX.App.exe` | Release build, 120 tests passed, one opt-in skipped. Inspected the five-action summary with session-only 200 ms and 240 ms presses. Application DLL SHA-256 `57DA2DA1C310D1F2B0115C5F4D14C2ED9A379C5BDBC7B72AA5E826F14107F4D3`. | Real typed gameplay pending. |
| Locate f547e83 | `& .\artifacts\visual-target\win-x64\InputX.App.exe` | 155 offline passes. Client-only cropping, late response and changed view tests. DLL `64E4CD9862041F1FF9B24F8FF24C1DB96C553AD043FA7CB6F8F2C064EA01F412`. | Real target visual localisation untested. |
| Face 26cd750 | `& .\artifacts\look\win-x64\InputX.App.exe` | 171 offline passes. Measured synthetic shifts at different simulated sensitivities. DLL `777603267E041DEC4F6E1A1D73DF5B689B7A5C013F1D64698684080AFDAF571D`. | Actual camera response untested. |
| Approach 5e92f77 | `& .\artifacts\approach\win-x64\InputX.App.exe` | Release build, 177 passes, one opt-in skipped. DLL `11033F2A4DED38520BF2E5D6BA68846C11474DD9CF9834A0FD69F8E8444228F8`. | Java approach, correction and near-stop trials pending. |
| Follow-up 6ba2356 | `& .\artifacts\interactions\win-x64\InputX.App.exe` | Release build, 214 passed, two opt-ins skipped. Opened disarmed with the five reviewed bindings and AI sharing off. DLL `FC2EB2B25329726C577FC9A4A3A294F50A635995D00B29B3C1D95053E42388C1`. | Pending a player-selected, armed trial. |
| Private ZIP 8a385f5 | `& .\artifacts\play\win-x64\InputX.App.exe` | Clean export, locked restore, no warnings or errors, 221 offline passes. SHA-256 for the application DLL `47D9967223C15316C4589109AB339AE91D1F86AD59D0F9F0F713CEEEAC9C2ADB`. | No game or clean-account result for this package. |
| Play vision 4ddde85 | `& .\artifacts\play-vision\win-x64\InputX.App.exe` | Clean export, 243 offline passes, 411 files matched after extraction. Observed Armed and a live visual response declining to move on a pause menu. | Movement outcome pending. |

### Play vision trial, 12 December 2026

Build from 4ddde85. ZIP SHA-256 `EA95A3109116453112210FA99AF7EB9D66E47DD5ABF3AE8E24A4B866FE8FDF76`. Executable `6416DB4BC008243BF7C67383B22EFE955C55FDE6D2CAFE8E208620D736B1B258`. App DLL `222631636AEDAA1138014FF2870936E1D0F4B2B21F8C0B6697EF8C7E982239AE`. Private package created by Publish.ps1 from a clean export, using the local package cache. 153 Core, 53 AI, 37 Windows checks passed. Device and paid checks excluded. Tests included multiple depths, camera bob, two-axis looking, mid-walk correction after turning, loss during correction, inconsistent near judgements, keyboard focus while typing and detailed PNG downsampling.

- At 07:06 UTC the operator armed Play. Read only the companion status without changing focus. The live Responses path reported that a pause menu obscured the subject. This is a real abstention, not a movement pass. No direct game observation, physical outcome, Decisions result or measured time from this attempt. The operator can check [Toggle Lost Focus Pause](https://minecraft.wiki/w/Debug_hotkey) before repeating from a visible world. InputX does not toggle game settings.

**Package check at 06:41 UTC.** Exported just build inputs from Git, restored eight projects using the local package cache and ran `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Publish.ps1 -Name play`. The process setting applied to that invocation only. Core 139, AI 47, Windows 35. Device and paid checks excluded. Extracted the ZIP and matched all 411 files to the manifest. ZIP SHA-256 `96310A3CC12FC9CFCD3AFF9A3915964A70296A3EE5A06558566F773CE207564D`. The archive and hash stay under ignored `artifacts/play`. A clean source export uses the same Windows user account.

**Local measurements on 12 December 2026.** Six generated perspective trials passed after refining the last camera correction and adapting pulse duration to measured growth. Earlier trials stopped short due to drift and an exhausted check budget. These trials used an artificial planner and no native dispatch. Tests also covered one requested interaction, upward look or step through a clear entrance, missing bindings, an obstructed entrance and uncertain readiness.

**Windows capture at 06:30 UTC.** The opt-in `CaptureTests` at aff6737 passed on a synthetic WPF window with a separate white panel in front. All four colour changes matched at 144 DPI, including the area underneath the panel. Client size 698 × 364. Still acquisition plus crop took 1364 ms cold, then 92, 59 and 70 ms. The first harness timed out waiting for a content event on an empty test window, corrected by starting on Loaded. No desktop or game imagery, network calls or injected input. Reproduce with `$env:INPUTX_TEST_SURFACE='1'` for `dotnet test tests/InputX.Windows.Tests -c Release --filter FullyQualifiedName~CaptureTests` in an isolated shell.

**Packaged app and shortcuts, 06:42–06:46 UTC.** Launched the extracted Play build and selected the five saved controls. The Java window appeared in the picker. Left it unselected with both checkboxes off and Play disarmed. The `DefaultPlayChordsAreAvailableAndExclusive` opt-in test first failed because Ctrl+Shift+F10 was occupied. The listener worked with alternate chords. Ended only the obsolete visual-preview test process after checking path, PID, start time and build hash. The same test then registered Ctrl+Shift+F10 with Ctrl+Shift+F8, rejected the second listener and released both registrations. This checks Windows registration only. No keys were pressed and there was no game input. Repeat with `INPUTX_CHECK_CHORDS=1` before arming.

**Still unverified.** Check the typed command in the game from left, centre and right on one build. Record target marking, actual camera and forward movement, any correction, stopping distance and both Stop paths independently. The earlier controls-page requests and unsuccessful paired tap are separate observations.

`NavigationTests` uses deterministic camera frames, a fake planner and a recording callback. It tests both horizontal directions and a centred landmark, three approach runs including an induced drift, blocked movement, reversed motion, cancellation and loss. These trials exercised no game, real API or OS input. The visual loop uses one initial Responses localisation and up to four [Decisions](https://developers.openai.com/api/docs/guides/decisions) checks with local tracking between. Stopping near a target is a visual estimate. Verify it in the world.

Use `--access` for the existing rail setup or `--practice` for isolated recording. These preview builds were published with `dotnet publish src/InputX.App -c Release -r win-x64 --self-contained true -p:DebugType=None -p:DebugSymbols=false -o artifacts/<name>/win-x64`. Restore the solution again after publishing.

## Milestones

| Milestone | Status | Evidence / next check |
|---|---|---|
| M0 skeleton | Implemented | 2026-12-12 release build on Windows x64 10.0.26300 with SDK 10.0.405 and Desktop runtime 10.0.16. Locked restore of eight projects succeeded. 27 Core tests passed including 1,000 deterministic sessions. Launched the practice executable and observed one UI activation advance 21 to 22. This was software input to the practice pad only. Physical touch untested. |
| M1 teaching | Manual editor built | 29 Core tests pass. TeachingTests cover simulated remapping, revoked trust, rehearsal and cross-profile role order. Physical interaction and saved preference restart checks pending. |
| M2 Windows | Operator smoke passed | First slice 6b5da15 passed 29 Core and 14 Windows tests with no real sends. Operator confirmed the ten-touch receiver trial and Stop on 2026-12-12. Full device checks remain open. |
| M3 Luna | Live discovery and board smoke passed | 25 offline adapter tests and five projection, frame and masking checks. Two separately approved live requests on the primary target. Hint, remap and full discovery matrix remain open. |
| M4 alternative inputs | Partial | Local speech, scanning, point selection and memory implemented. Device paths unverified. Further work deferred for gameplay. |
| M5 point and step | Partial | Local tracking and command-bar feedback tests passed. Individual guided steps on the rail and actual calibration still open. |
| M6 publishing | Private ZIP | Includes hashes and notices. Clean-account and cross-target checks pending. |

## Run record to copy for each build

### First handoff, 2026-12-12 04:48 UTC

Run `& .\artifacts\first\win-x64\InputX.App.exe` or add `--practice`. SHA-256 of InputX.App.dll is `64F8DE3180FF847A433AE8661C78C630ECDD30A0B921D343F897B465426DCFFF`. Rebuild with `dotnet publish src/InputX.App -c Release -r win-x64 --self-contained true -o artifacts/first/win-x64` from this revision. Do not replace binaries during a trial.

The independent Lab was launched in an isolated app window. Desktop interaction stopped at the operator's Escape key. No input was sent to an external window. No observed receiver counts, touch/DPI checks, live Stop result, or game outcome yet. Use the manual sequence in [Minecraft-First](../Minecraft-First.md) and [Verification](Verification.md). The first approval screen records locally, then the user explicitly arms while the receiver is foreground. Upon a successful first trial select Worked. A negative answer revokes that control. Do not advance past any failed gate.

Record UTC time, commit, build hash, configuration, processor architecture, OS and scale, target version, window mode and planned checks. Use **pass**, **fail**, **blocked** or **untested** per capability. Attach short redacted evidence and state the reason for any gap. Keep test titles in QA records only.

| Target alias | Controls learned | Local keys | Touch | Stop | Switch | Hint | Point and step | Evidence |
|---|---|---|---|---|---|---|---|---|
| Offline lab | Two visible directions reviewed by hand | Operator pass | 10 / 10 operator pass | Operator confirmed disarm | Untested | Untested | Untested | At 05:19 UTC the operator confirmed a separate trial of 10 physical taps, 10 downs, 10 ups, 0 repeats, no leaked pointer events and successful Stop. No timing data. The earlier visible 6-down, 6-up, 1-mouse-down observation at 05:03 has unknown attribution and is excluded. |
| Primary app | Live extraction, one page | First paired tap failed | One operator trial | Untested in game | Untested | Untested | Untested | See the visual preview entry below. |
| Withheld app | Untested | Untested | Untested | Untested | Untested | Untested | Untested | Pending |

Include counts for touch commitments, received downs, received ups, repeats, leaks, misfires, recognition rows, invalidated requests and failures. Include local and model timing separately. Keep the original denominator. Describe what still fails, exact commands used and the next action. Never include a key, recording or personal screenshot.

### Visual preview, 2026-12-12 05:24–05:31 UTC

The operator confirmed a permitted, disposable offline Java single-player session using Lunar Client 26.3 (v2.23.35-2650). This does not verify a stock launcher. Run `& .\artifacts\visual-preview\win-x64\InputX.App.exe`. SHA-256 of InputX.App.dll is `49741C202C969EAD6E5583E3BB33EA8E9F008D3D39A00FAA85AA81FE9A2C6464`. This is a different build from the first Lab smoke.

- Two explicitly authorised local stills of the selected settings window. The first preview was left to configure private account access. One reviewed crop went to GPT-6 Luna through the Responses adapter. All seven visible action and binding pairs matched the observed page before edits. Five were supported, two modifier bindings were left out. This is one hand-selected crop. Ten random layouts, a changed key, a second page, precision on unreadable text and timing remain unmeasured.
- The draft had advanced with one row when setup resumed. The four remaining rows were re-entered in the local editor from the reviewed results with explicit player approval. Five local rehearsals matched. No second upload of that page.
- A separate approved request containing five labels and opaque IDs returned all five roles correctly. The PC chose built-in pictures. The operator-approved configuration was reordered for the first trial, saved on this PC and opened disarmed. No title, path, screenshot, binding or credential was included in that second request. Neither request establishes game input delivery.

At 05:33 UTC the operator reported “Sent” with **no jump** after one physical touch. This is a failed gameplay trial. The proposed 200 ms follow-up was not run before the shift to text commands. Neither a timing explanation nor compatibility has been established.

## Feature evidence

Update each row independently. Supply an observation, test name, build hash or reason for deferral.

| ID | Capability | Target | Status | Evidence |
|---|---|---|---|---|
| F01 | Natural-language game control | M4 | Offline checks | CommandTests, PlayVisionTests and PerspectiveTests. Live gameplay unverified. |
| F02 | Automatic keybinding discovery | M3 | Live smoke | 7/7 visible pairs on one reviewed crop. Remap still needed. |
| F03 | AI-generated touchscreen controls | M3 | Live smoke | 5/5 approved IDs and expected roles in the preview. Reordering and explicit local save observed. |
| F04 | Touch an object to interact | M4–5 | Partial | Point preview and tracking tests. Direct interaction outcome unverified. |
| F05 | Context-aware suggestions | M3–4 | Offline checks | ID validation and confirmation tests. No live suggestion trial. |
| F06 | Picture-based communication | M1, M4 | Partial | Board and scan tests. End-to-end silent trial open. |
| F07 | Cognitive assistance | M1, M3 | Partial | Local goal and one-clue workflow. Live hint trial open. |
| F08 | Session memory | M4 | Offline checks | MemoryTests. Actual resume after relaunch unverified. |
| F09 | Progressive learning support | M4 | Partial | User-controlled reminder levels. User study unrun. |
| F10 | Cross-game compatibility | M2, M6 | Untested | Pending |
| F11 | Open-source architecture | M0, M6 | Partial | Verify.ps1 checks dependency boundaries. Private project, no owner licence decision. |

### Original requirement coverage

| IDs | Evidence and gaps |
|---|---|
| U01, U02 | Default is now disarmed Play. Offline recording is available via `--practice`. Target selection and Stop registration are separate from arming. |
| U03, U04, U05, U06 | One approved extraction, manual entries, reviewed board and local save observed. Import tests passed. First physical game action failed. |
| U07, U08, U09 | Panel and mode checks plus operator Lab smoke. Multi-touch, DPI matrix and loaded releases remain open. |
| U10, U14, U24 | Goal, hints, reminders and opt-in notes implemented. Resume and learning trials pending. |
| U11, U12, U13, U22, U23 | Point, speech, scan and picture paths have partial offline coverage. End-to-end device trials pending. |
| U15, U16, U17 | Automated revocation, ownership, focus, lock, stop, validation and budget checks. Gameplay uses a bounded set of requests per command. Physical interruption matrix open. |
| U18 | Generated-scene calibration and motion tests in Play. Manual rail calibration pending. |
| U19 | Limited result messages and opt-in manual receiver report. Full diagnostics deferred. |
| U20, U21, U25 | First reviewed layout and clean build observed. Withheld window, rebinding, fresh account and licence decision pending. |
