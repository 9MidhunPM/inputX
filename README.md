# InputX

**Start with [Minecraft-First.md](Minecraft-First.md).** Its prompt takes priority for this build. Minecraft Java is the first game to test. All mappings must come from the user’s visible settings or manual teaching. Check the lab first. The PDF explains the product, technical choices and validation plan.

**A Windows companion that lets a player carry familiar controls into an unfamiliar game.**

The player opens a game's control settings. InputX reads the visible mappings through an approved screenshot or learns them manually. It builds large, stable picture buttons. The player can then tap, select with a switch or optionally speak. A local controller translates approved actions into ordinary key or mouse input. Help can show the current goal, the last confirmed step and a single suggestion.

This is a **Codex handoff**, with a runnable test fixture and offline contract tests. The native Windows application has not been built yet. Compatibility, timing and accessibility outcomes are targets for testing.

## Start on Windows

1. Extract the whole archive. Open the folder that directly contains [AGENTS.md](AGENTS.md) in Codex. Keep the subdirectories alongside it.
2. Use the prompt in the guide, also copied in [START-CODEX.md](START-CODEX.md), in a fresh session. The agent should create the solution in this folder. [How Codex loads project instructions](https://learn.chatgpt.com/docs/agent-configuration/agents-md).
3. Double-click [tools/InputLab.html](tools/InputLab.html) to try the offline test target now. Read the visible letters and use them to move the circle onto the diamond and activate it. Shuffle changes the test. The file never controls other windows.
4. When the solution exists, follow [Build](docs/Build.md). Start in practice with no credentials. Provide your own API access securely only when you want to test the optional hosted model. Never store an API key in these documents or source files.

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

Run `python tools/check_pack.py` with Python 3.10 or later to check the example files and nine decision cases. No network or external packages are required. Python is not a runtime dependency for the planned Windows app.

The Markdown and contracts are the implementation source of truth. Read [InputX-Brief.pdf](InputX-Brief.pdf) for a five-page introduction to the product and architecture. The agent should keep docs and tests synchronised as the build evolves.
