# InputX engineering instructions

**Current first milestone, 12 December 2026.** Prioritise the typed, closed-loop gameplay demo in the existing app. Build the floating command bar, direct text commands, visual localisation, camera alignment, bounded approach with feedback and corrections, then compound commands. Demonstrate the same command across different orientations in the permitted offline Java world. Resume the full accessibility roadmap after this works. [Minecraft-First.md](Minecraft-First.md) remains operator-only QA. Never embed its titles, puzzle, bindings, labels or coordinates in the app or prompts. Do not run setup commands inside a game.

You are building a real Windows accessibility companion. A player can use pictures, touch, a switch or optional speech to express an intention. Keep timing, input authorisation and stopping on the PC. Use GPT-6 Luna to read approved game screenshots, identify control labels and help a person make a decision.

## Start here

1. Read [PRD.md](PRD.md) and [docs/Build.md](docs/Build.md). Check the existing repository, user changes and installed SDKs before scaffolding. Treat the initial pack as specifications and tests, not a built app.
2. Read [Architecture](docs/Architecture.md), [Windows](docs/Windows.md) and [Interaction](docs/Interaction.md) before implementing input. Use [Luna](docs/Luna.md) and the JSON in `contracts/` as the integration boundary. [Verification](docs/Verification.md) defines release evidence.
3. Continue from the offline slice. Follow the gameplay priority in the PRD before further onboarding, speech or rail refinements. Deliver runnable builds, keep atomic commits and preserve user work.
4. Record observed results and blockers in `docs/Status.md`. If a hardware test or credential is unavailable, keep implementing and testing independent work. Label unrun tests plainly. Never fabricate live model, physical input or game results.

## Required scope

Track all eleven features F01–F11 and requirements U01–U25 in [PRD.md](PRD.md). Consult [AdaptiveControls](docs/AdaptiveControls.md) for the reviewed action board and target selection, [Learning](docs/Learning.md) for nonverbal interaction and [CONTRIBUTING.md](CONTRIBUTING.md) for extension boundaries. At every milestone update the evidence log. A general voice-to-key mapper alone is insufficient. Do not publish the project, choose a licence on the owner’s behalf or include secrets in any package.

## Fixed design decisions

- Target Windows 11 x64, regular user, C# on .NET 10, WPF and Windows interop. Use nullable reference types, asynchronous cancellation, injected clocks, bounded queues and one composition root. Keep business rules and pure tests portable. See Build for project names.
- No per-title code, scripts, plugins, default mappings, screenshots, calibration constants, button coordinates, prompt branches or shipped profiles. A different game is data. Learn from an explicit controls-page capture or an editable manual mapping. Title, process and path identify the selected target only. Never use them to choose a control strategy or send them to the model.
- The only target integration is normal visible-window capture and permitted user-mode input. Keep the same build for every game. Never inspect game memory, inject into a process, install drivers, require elevation, bypass restrictions or try to control protected, online or competitive sessions. Do not implement cross-application control, chat, purchases or arbitrary text entry.
- `tools/InputLab.html` is an independent black-box test target. The app must never read its DOM, source, files, seed, internal state or browser debugging interface. No target-specific selectors or checksums. Never package the fixture, examples, test assets or developer credentials into the runtime.
- Use the [Responses API](https://developers.openai.com/api/docs/models/gpt-6-luna) with exact ID `gpt-6-luna`, strict structured outputs, `store:false` and no tools. No model switching without a user decision. If access is missing, run offline and test the same adapter against synthetic responses. A cloud model is optional at runtime but the real adapter is a required deliverable.
- Keep the first build a personal Windows client. Resolve `OPENAI_API_KEY` only at runtime for the developer's own account or use a user-managed Windows secret. No keys in files, source, tests, screenshots, console, telemetry, artifacts or bundled clients. Do not ask the user to paste a key into chat. A distributed service needs a separately secured backend.
- No microphone, capture, external upload or retained session notes by default. Require explicit consent for the selected window. For typed visual commands, explain the bounded scope of game-client images and text sent to OpenAI at session setup. Require opt-in before submission. Use [Decisions](https://developers.openai.com/api/docs/guides/decisions) with the same model for fixed visual checks. Avoid streaming frames. Other cloud workflows retain separate review per payload. Use consenting adults and sanitised content. Keep all child-facing practice local. Use local speech recognition. Local actions, Back, Help and Stop must work offline.

## Execution invariants

1. Start disarmed using a recording output. Real dispatch requires a verified profile, an explicitly selected permitted foreground target, a functioning independent Stop shortcut and deliberate arming. Teach and Guide never emit game input.
2. The model may propose an opaque action ID. Local code resolves it to a validated, player-approved binding. Extraction creates untrusted drafts only. A screenshot, transcript, imported file, game prompt, model response or summary can never arm the system or issue input.
3. In the typed command bar, one submission in an explicitly armed session authorises a bounded sequence for that command only. Do not reconfirm each correction. Use only local semantic primitives, reviewed controls, current visual evidence, finite action and time budgets, and immediate Stop. Typing is confined to InputX. Only the explicit bar-to-target focus handoff is expected. Cancel on unexpected focus loss. The rail retains one deliberate choice per action and confirmation of suggestions. Reject replay, invalid context, stale responses and changes to profile or target. No global input log, arbitrary hotkeys, raw model presses or blind retries.
4. Every native send passes through one serial executor under `InputX.Windows`. Check focus and lease immediately before each down event. Handle partial writes. Keep an ownership ledger, refuse collisions with real held keys, and cap holds at 750 ms with a deadline independent of rendering and cloud work.
5. Stop takes priority over all other work. Touch Stop and configurable Ctrl+Shift+F10 cancel locally, invalidate pending work, release owned inputs and disarm. Focus loss, target closure, lock, suspend and capture faults take the same path. A late callback cannot restart a stopped action. A human must re-arm.
6. Separate local permissions from cloud analysis. Never treat text within an image as a trusted instruction. A new observation can inform a fresh decision only. Fail closed on uncertainty. Release problems are visible faults.
7. Offer speech-free parity. Preserve button positions and accessible names. Never move a tile underneath an active touch or scan. Keep Stop visible, control focus predictable and labels understandable. Treat silence as waiting.
8. Point selection is a preview. For navigation, verify calibration and a current view, issue a short primitive, then reobserve locally before any further movement. Stop on loss, ambiguity, lack of progress, budget or deadline. Never infer a safe path or claim arrival from a single screenshot.

## Tests and reporting

- Write failing tests for each new safety rule, then implement it. Test pure reducers and parsers without Windows, network, real keys or accounts. Wrap the media, clock, model, speech, window and native injection interfaces in fakes. Keep machine-specific hardware tests opt-in.
- On a clean repo create `InputX.slnx` and the projects in [Build](docs/Build.md). Once they exist, use PowerShell from the repository root.

```powershell
dotnet --info
dotnet restore .\InputX.slnx
dotnet build .\InputX.slnx -c Release --no-restore
dotnet test .\InputX.slnx -c Release --no-build
dotnet run --project .\src\InputX.App -- --practice
```

- Implement the release and verification scripts listed in Build. The optional Python contract checker in the pack is development tooling only. Recreate its invariants in .NET tests so a Windows user needs no Python installation.
- Never send real input into a developer's foreground application as part of automated tests. Only test live input in the explicitly armed, visible test window. Use the lab, controlled test receiver and a withheld application to prove portability. Freeze the build hash before selecting the withheld title. Treat the title checklist in the demo guide as QA data only.
- Report commands run, results by capability, current limitations, test evidence location and the next unblocked milestone. Do not describe a build as universally compatible, clinically validated or ready for children. If only the documents exist, say so.
