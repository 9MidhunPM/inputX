# InputX

**InputX is a private Windows 11 x64 accessibility prototype for offline single-player games.** The current milestone is a floating command bar. Type an intention, see what the model identified and stop at any point. The local controller checks the foreground window before sending each bounded action. The [evidence log](docs/Status.md) separates real trials from generated scenes.

## Start on Windows

Open `InputX.App.exe` from the extracted win-x64 folder. From source, use PowerShell at the repository root with the .NET 10 SDK.

```powershell
dotnet restore .\InputX.slnx --locked-mode
dotnet build .\InputX.slnx -c Release --no-restore
dotnet test .\InputX.slnx -c Release --no-build
dotnet run --project .\src\InputX.App -c Release --no-build
```

1. Start on safe, flat ground in a permitted windowed offline world. Close other InputX sessions so the Stop shortcut is available. Choose the window and check your controls. **Edit controls** opens the capture and manual teaching tools. Set the forward role to use visual approach.
2. For visual commands, configure your personal account under **Edit controls → Access → Personal cloud access**. Return to **Play**. Enabling AI vision allows up to five views of the selected client per visual command, with the command, action labels and opaque IDs sent to OpenAI. Use a private, sanitised scene. API charges may apply.
3. Confirm the offline session and select **Arm session**. Use **Ctrl+Shift+F8** to open the command bar. Wait for its text field before typing. Enter submits one command and returns focus to the selected game. **Ctrl+Shift+F10** or **Stop** disarms. Both shortcut choices are configurable.
4. Try a reviewed local action, then a visual command such as “Look at that tree” or “Walk to that tree”. Use a single distinct subject. Stop if the game pauses on focus loss, a menu is open or anything unexpected happens. A near stop is a visual estimate. Check the actual result in the game.

Use `--practice` for isolated recording or `--access` for the picture panel, local goals, single-switch and speech options. [Minecraft-First](Minecraft-First.md) and [Input Lab](tools/InputLab.html) are operator-only QA resources. The game trial and withheld application remain open until documented in Status.

## Reading guide

| File | What it answers |
|---|---|
| [PRD.md](PRD.md) | Who benefits, what should ship, 11 features, 25 testable requirements and release criteria |
| [AGENTS.md](AGENTS.md) | Which engineering rules Codex must follow from the first edit |
| [Build](docs/Build.md) | How to create the Windows solution, implement each milestone and package it |
| [Architecture](docs/Architecture.md) | How an approved intent becomes one bounded local action |
| [Adaptive controls](docs/AdaptiveControls.md) | How Luna proposes a touch layout and the player points to a target |
| [Learning and communication](docs/Learning.md) | Picture-based requests, hints, resuming and reducing support |
| [Contributing](CONTRIBUTING.md) | How to extend the open architecture, test offline and prepare a source release |
| [Windows](docs/Windows.md) | How to handle foreground ownership, high-DPI touch, capture and emergency Stop |
| [Luna](docs/Luna.md) | How to use the Responses API, validate JSON, contain cost and handle failure |
| [Interaction](docs/Interaction.md) | How to play without speech and recover from interruptions |
| [Verification](docs/Verification.md) | How to prove a new game works without changing the code |
| [Demo](docs/Demo.md) | A 90-second CogniCraft demo, test candidates and judge questions |
| [Status](docs/Status.md) | Where Codex should record what has actually been tested |
| [Contracts](contracts/) and [examples](examples/) | Machine-readable output structures and positive and negative test inputs |

## What makes the project different

“Universal” describes the architecture. Compatibility is measured per capability. The proof is to freeze the binary, let someone else choose an unseen application, learn its controls from visible information and repeat after changing its keys. A profile is allowed to change. Application code, prompts and packaged configuration stay fixed.

The first target is a Windows touchscreen laptop. C# and WPF keep native touch, window capture, input verification and the safety controls in a single desktop application. GPT-6 Luna is a hosted model used for discrete, approved observations. The local controls remain responsive when the connection is unavailable. No model is required for a verified button press.

The experimental point-and-step workflow can align or advance a small distance on a compatible view. A screenshot has no guaranteed depth or collision data. Full navigation across arbitrary 3D games is a future research task. The design preserves player choice even when high-level automation is technically possible.

## Included developer check

The .NET test suite covers the shipped contracts. The optional `python tools/check_pack.py` also checks the original examples and nine decision cases. Python is not required to run InputX.

The Markdown and contracts are the implementation source of truth. Read [InputX-Brief.pdf](InputX-Brief.pdf) for a five-page introduction to the product and architecture. The agent should keep docs and tests synchronised as the build evolves.
