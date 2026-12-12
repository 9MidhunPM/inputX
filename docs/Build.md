# Implementation plan for Codex

**Current build.** The existing Windows solution launches the command bar by default. See [AGENTS.md](../AGENTS.md) for current priorities and [Status](Status.md) for evidence. The roadmap below retains the original acceptance goals.

Run the scripts from the repository root. `Verify.ps1` uses a locked restore, validates the project references and native output boundary, then builds and runs the offline tests including the examples. `Publish.ps1` repeats these checks, produces a fresh self-contained folder and ZIP under `artifacts`, and writes SHA-256 manifests. Use a unique package name. The optional interactive receiver script requires an operator and never arms automatically.

```powershell
.\scripts\Verify.ps1
.\scripts\Publish.ps1 -Name local-preview
.\scripts\DeviceChecks.ps1 -RecordResult
```

Where local scripts require a process policy, run the file with `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Verify.ps1`. No persistent configuration change is needed.

## 1. Environment and technology

Use a Windows 11 x64 machine with a touchscreen if available. Run as a standard user. Install the [.NET 10 SDK](https://dotnet.microsoft.com/en-us/download/dotnet/10.0) with Windows desktop support and a Windows SDK compatible with the chosen target. [.NET 10 is an LTS release](https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core). [WPF](https://learn.microsoft.com/en-us/dotnet/desktop/wpf/overview/) is the proposed shell because the application needs Windows input, accessibility, DPI and windowing APIs in one process.

Use the installed stable .NET 10 feature band in `global.json` with patch roll-forward. Record the tested SDK, runtime, OS build, display scale and hardware. Target `net10.0` for portable code and `net10.0-windows10.0.22621.0` for the Windows projects. Set a compatible minimum OS and `UseWPF` for App. Prefer the standard library, `System.Text.Json` and typed `HttpClient`. Pick a maintained, compatible D3D11 wrapper if needed. Record the choice, tested versions, licence and cost of each native dependency. Commit lock files. Do not invent package versions.

### Solution shape to create

| Location | Output |
|---|---|
| `InputX.slnx` | One solution. All buildable projects and tests. |
| `src/InputX.Core` | State reducer, target leases, catalogue, profiles, approval policy and interfaces |
| `src/InputX.AI` | Real and fake Responses transport, embedded model contracts, validation and budgets |
| `src/InputX.Windows` | Win32 interop, capture, touch, DPI, input, hotkey and speech adapter |
| `src/InputX.App` | WPF shell, accessible visual controls, practice surface, local persistence and diagnostics |
| `tests/InputX.Core.Tests` | Deterministic domain, property, profile and failure tests |
| `tests/InputX.AI.Tests` | Response fixtures, schema, redaction and hostile data tests |
| `tests/InputX.Windows.Tests` | Transforms, native layout checks and opt-in device integration |
| `tests/InputX.InputReceiver` | Simple offline Windows target with event counters and high-resolution timing |
| `scripts/` | PowerShell scripts for build, validation, device tests and packaging |
| `artifacts/` | Ignored local build outputs and sanitised measurement exports |

Create a fresh solution in this directory if none exists. With SDK 10, `dotnet new sln -n InputX --format slnx` creates the solution. Scaffold the relevant libraries, WPF app and xUnit test projects, add them to the solution and set references in the direction defined by [Architecture](Architecture.md). Never overwrite existing user code. Keep the app composable through fake ports without a second UI. Use a single set of production mappings and validators.

## 2. Build milestones in order

### M0 · Running, testable skeleton

- Create solution, reproducible restore, QA projects and privacy-friendly ignore rules. Show one clearly marked local practice window with an accessible control and an event counter.
- Define monotonically versioned session snapshots, direct approval versus AI preview and a deterministic test clock. Add a fake output sink with recorded attempts and a fault injector.
- Test launch, duplicate activation, held-key ceiling, target change and a deliberately late result before implementing native delivery.

**Exit.** `--practice` works without a network, capture, secrets, administration or access to a game. A simulated button affects a visible outcome. Live dispatch is impossible in practice.

### M1 · Manual mapping and the first useful interaction

- Build manual action teaching, player preferences, icons, reordering, import review, profile reset and versioning. Implement the JSON validation rules and error states.
- Build the stable rail. Create two anonymous profiles with different inputs to the same intent. Switch between them without moving the player's preferred tile.
- Implement Teach, Guide and Assist, one pinned goal and on-demand Help. Never send a key from Teach or Guide.

**Exit.** A tester can complete the silent practice task, edit a binding and observe a different recorded code after reapproval. Restart restores preferences with live mode off.

### M2 · Real Windows input and isolation

- Implement the registered stop shortcut, real window identity and nonactivating rail before real output. Add a visible disarmed state. Follow [Windows](Windows.md).
- Build an independent Windows receiver with timestamps for raw down/up, repeated keys, foreground transitions and leaked pointers. Expose visual input records only to the tester. Do not use it as a programmatic source of game state.
- Add real input behind explicit arming. Test key and mouse taps, hold release, two same-title windows, delayed callbacks and unexpected process termination. A single leaked input disables live mode for that configuration until fixed.

**Exit.** Demonstrate direct controls in a dedicated, isolated window running the included [Input Lab](../tools/InputLab.html). One physical touch produces one observed key action. Validate emergency stop and focus loss with the separate Windows receiver. Do not count browser automation as Windows proof.

### M3 · Luna-assisted discovery and coaching

- Implement window capture with preview, crop correction and masking, then a cloud request review. Start with mock responses and include a real `gpt-6-luna` adapter with the supplied strict contracts. No live key required for the fake tests.
- Add extraction review with a visible diff, manual correction, no auto-save, a local catalogue and an explicit, player-requested hint. Ensure prompts never reference a specific game.
- Test with new random control layouts and a remapped action. Demonstrate microphone-off completion, a self-chosen puzzle action and local operation after network loss.

**Exit.** P0 is complete only after [Verification](Verification.md) passes its mandatory gates. Record live cloud and hardware checks separately. If either is unavailable, label the build provisional and continue P1.

### M4 · Full access paths

Implement scanning, adjustable timing and keyboard-equivalent navigation, local speech recognition and confirmation, player-correctable aliases, resumable progress, optional read-aloud, tap-to-inspect and contextual controls. Add a screen-based prompt-to-button workflow. Default to a local mapping when confirmed. Reject mismatched visual evidence.

**Exit.** Repeat the same task with audio denied, then with one switch, then with an optional spoken request. A returning player can recover their own goal without losing progress. Test conflicting aliases, spoken Stop, tab focus, narration feedback and a disabled microphone.

### M5 · General point-and-step experiment

Implement the separate, opt-in calibrated view experiment described in Architecture. Start with an open surface, distinct marker and limited horizontal camera movement. Use local visual tracking between stills. Reject an ambiguous view, scene cuts and targets beyond calibration. Recheck every action. No automatic chain.

**Exit.** Record both successful and interrupted trials. If unreliable on a tested window, disable the experimental control there and surface manual alternatives. Do not market general navigation as solved.

### M6 · Handoff build

- Package a standard-user, self-contained Windows x64 folder. Publish a ZIP and SHA-256 hash. Run on a clean machine or Windows account with no developer key.
- Provide an installed-user guide with access paths, calibration, microphone and privacy settings, how to stop, supported capability table, evidence, known issues and uninstall/data removal. Keep legal notices next to redistributed libraries. Do not silently bundle speech models.
- Attach a sanitised report and populate [Status](Status.md). Any partial or untested feature is labelled. Preserve the original requirements for comparison.

## 3. Developer commands once scaffolded

Run PowerShell from the extracted repository root. Never log environment variable values.

```powershell
dotnet --list-sdks
dotnet restore .\InputX.slnx
dotnet build .\InputX.slnx -c Release --no-restore
dotnet test .\InputX.slnx -c Release --no-build
dotnet run --project .\src\InputX.App -- --practice
dotnet publish .\src\InputX.App -c Release -r win-x64 --self-contained true --no-restore -o .\artifacts\win-x64
```

Require deterministic offline tests as the default. Gate physical input behind a separate command and explicit visible arming. The optional live Luna smoke test uses a fabricated control sheet with no personal data. Never let tests discover or drive a random active window. Once packages are locked, add a clean CI restore using `--locked-mode`. Keep CI display-free. Add a local test command with a targeted filter for each failed gate.

### Required scripts

| Script Codex creates | Responsibilities |
|---|---|
| `scripts/Verify.ps1` | Restore, build, test, validate example compatibility, check architectural boundaries and fail on any failed command |
| `scripts/DeviceChecks.ps1` | Open the recorder and the app in disarmed mode, show the manual checklist and record the result with operator consent |
| `scripts/Publish.ps1` | Run verification, publish x64, exclude secrets, test assets and personal profiles, include notices, compress and hash |

## 4. Scope when the demo is close

Prioritise one stable physical touch action, one changed binding and the no-speech flow. A screenshot with a model answer is insufficient. If online inference fails on the boat, choose a previously reviewed profile and demonstrate local remapping. Label that path honestly. Keep speech downloads, navigation and touch-through troubleshooting out of the live pitch until rehearsed. A field demo is not a paid API load test.

## 5. Feature completion

Use the feature checklist in [PRD](../PRD.md) and the matching rows in [Status](Status.md). At M0 create the public interfaces, fixture transports and offline path. At M3 implement both discovery and editable board generation as separate validated operations. At M4 connect the picture, touch, speech and switch workflows to the same preview state. At M5 report the measured scope of movement, and at M6 ship source build instructions, a sanitised test report and private test package. Review [contribution requirements](../CONTRIBUTING.md) before public release.
