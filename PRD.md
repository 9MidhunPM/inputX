# InputX

*Your intent. Your controls. Your game.*

**Product requirements · v1.1 · 12 December 2026 · Windows 11 x64**

**Product decision** — Build one touchscreen and optional voice interface that can learn a game's controls from the screen. The player sets the goal, decides what to do and can stop immediately. GPT-6 Luna helps interpret the screen and the player's request. A small local controller handles the timing of keypresses.

**Current milestone · AI gameplay first, 12 December 2026.** The private prototype now prioritises a natural-language command bar. Preserve the full accessibility requirements below as the longer-term roadmap. [Status](docs/Status.md) distinguishes measured outcomes from targets.

### Immediate demonstration

In a permitted offline Minecraft Java world, start still on flat, open ground with a distinct tree in view. Select the window and review the editable first-person controls. Arm once. Enter “Walk to that tree” in InputX. Locate it visually, face it, approach in short intervals and stop nearby. Repeat from different starting positions and headings with the same executable. Record observed success, failures and uncertainty separately. No title branches, default key map, fixed coordinates, paths or game integration.

1. Ship a small draggable, collapsible dark command bar with a configurable shortcut, active state and visible emergency Stop. Keep typing inside InputX. Return to the selected window after submission and verify foreground before dispatch.
2. Support direct movement, camera, jump, inventory and Stop by text. Resolve actions through the approved local profile. Use a bounded press when a paired tap is too brief.
3. Use GPT-6 Luna Responses for structured intent, visible target identification, normalised location and a short semantic plan. Use GPT-6 Luna Decisions for bounded checks of visibility, direction, obstruction, approach and stopping. Keep the fast tracking loop on this PC.
4. Align the camera, then approach a visible goal. Recheck after each movement. Correct drift, detect blocked movement and stop on uncertainty. Add a constrained follow-up such as interacting only after this works.

For this workflow, explicit session arming and submitting a command authorise its limited sequence without per-step prompts. Explain and obtain separate permission for selected-window capture and bounded cloud observations. Apply action and command deadlines. Revoke on Stop, unexpected focus change, unsupported view or stale context. No raw key from AI. The earlier per-step experiment still describes the accessibility rail. Defer additional touch, speech, onboarding and dashboard work during this milestone.

## 1. What the player experiences

Imagine a player who understands a spatial puzzle but cannot remember which key undoes a move. They tap the picture of a curved arrow. The game undoes their last move. They switch to a platformer. Their access preferences, control size, communication method and Stop button remain the same. Actions the second game does not offer are absent. If the new game uses a different key for a familiar action, InputX changes the binding, leaving the player's control in its familiar position.

A second player can speak but finds simultaneous mouse and keyboard use tiring. They point at a nearby landmark and ask to move towards it. A preview shows the selected area and offers a short step or guidance. The player can stop at any time. With only the screen to go on, the app cannot see behind obstacles or know how far away the landmark is. It stops and asks when the view is ambiguous.

A third player returns after an interruption. **Where was I?** shows their pinned goal, the last step they marked complete and one possible next step. A sent keypress remains distinct from a completed task. This matters when a game ignores a key or the player changes their mind.

## 2. Who this is for

| Player need | Friction today | Product response | Evidence to collect |
|---|---|---|---|
| Remembering controls across games | A familiar action keeps moving to another key | Keep a stable picture, label and position per action | Successful transfer to an unseen mapping |
| Regaining attention | A long quest log obscures the next choice | Show one player-selected goal and one optional hint | Independent resumption after a short break |
| Communicating without speech | Voice-only commands exclude the player | Pictures, touch, keyboard and switch scanning reach every core action | Entire task with microphone denied |
| Limited reach or coordination | Multi-key combinations and tiny targets | Large targets, short taps and adjustable bounded holds | Missed touches, accidental actions and comfort |
| Learning a new control scheme | Settings screens assume gaming vocabulary | Show the action, its icon, its real binding and a practice surface | Fewer requests for explanations in a second game |

The first testers should be consenting adults, including people who use alternative input methods. Children are a potential audience for an age-appropriate, supervised deployment after accessibility and privacy review. Keep the prototype's child-facing demonstration local with a synthetic scene. Do not infer a disability, age, comprehension or ability from a voice, an error or a pause.

## 3. Why it fits CogniCraft

The [software track](https://techxcognicraft.vercel.app/) asks for assistive technology that supports learning, attention, memory and problem-solving for neurodivergent people. InputX puts the current task and controls in view, offers hints on request and gives the player time to make a choice. In a puzzle, deciding which box to move is still the player's job. These are practical design responses to memory and sequencing demands. Improved cognition, diagnosis and treatment are outside the claims of this project.

The strongest demonstration is a player completing a new task with the microphone disabled, switching games, and recognising the same controls despite different keybindings. Measure what the player could do independently. A rapid AI solution to the puzzle would measure the wrong thing.

## 4. What universal means

**One executable, one schema, zero shipped title-specific behaviours.** Compatibility is capability-based. Any supported window may be selected by the player. No recognition of a game name is needed to start. The name of a program may be displayed to help the player choose it. The selected process and window identify where input is permitted. Neither may select a strategy.

| Capability | Required evidence | Honest fallback |
|---|---|---|
| Explain | The player supplies a goal or consents to a readable frame | Show local notes, provide manual capture correction |
| Direct controls | Player confirms a binding and verifies a test action | Practice or coach mode if delivery fails |
| Context suggestions | Visible evidence, fresh target and matching approved action | Show normal controls or ask which action |
| Point and step | A calibrated view, an approved motion control and stable local tracking | Point-only preview or manual directions |
| New game | New mapping captured or taught without changing the build | Declare missing capabilities explicitly |

Stored profiles are editable user data created at runtime. Never ship a table of known games, title-specific prompts, hand-drawn hotbar rectangles, predetermined object positions or a built-in key map for any game. Do not ask a model to guess defaults from a title. A model may recognise a scene but must base each binding on observed text or direct teaching. Record unrecognised actions as custom labels.

## 5. Delivery priorities

- **P0 · First working demo.** Touch control without speech, supported keyboard and mouse actions, single-window safety, per-player preferences, Luna-assisted binding discovery, manual teaching, visual step reminders, a context hint, a local fallback and the unseen-mapping test.
- **P1 · Complete v1.** Local optional speech, hands-free confirmation for low-risk actions, switch scanning, full session recovery, tap-to-select visible objects, contextual prompt controls and a bounded point-and-step experiment. Include P1 in the build. If no hardware is available, mark its device checks outstanding.
- **P2 · Research.** Multi-leg routes, continuous camera navigation, head control, eye tracking, multilingual command packs, hardware-specific input devices and developer integrations. Validate each separately. No unattended agents, indefinite held keys, background control or automatic puzzle solving.

A short hackathon sprint should prioritise a working P0 and one reliable P1 interaction. Do not describe a demonstration as the completed v1 unless all release gates pass.

## 5A. Feature checklist for v1

The eleven rows are the scope of the complete product. A milestone is a target, never a claim that a feature already works. The offline first demo is a subset.

| ID | Feature | Build | Requirements | Demonstration or test |
|---|---|---|---|---|
| F01 | **Natural-language game control** | M4 | U12, U17 | Two different phrases for the same intent resolve to the same approved action. Ambiguous phrases ask for clarification. Speech is optional. |
| F02 | **Automatic keybinding discovery** | M3 | U03–U06 | Change a visible binding and capture the page again. Show the precise change and require player review before it takes effect. |
| F03 | **AI-generated touchscreen controls** | M3 | U03, U07, U21 | Start with a blank profile. Use Luna’s recognised action labels and proposed intent slots to build an editable board. Accept unique approved actions only. |
| F04 | **Touch an object to interact** | M4–5 | U11, U18, U22 | Tap an object, see a marker and a relevant, verified action. Confirm once. If the target moves, the old choice cannot send input. |
| F05 | **Context-aware suggestions** | M3–4 | U11, U17 | Request help in two different scenes. Show a relevant suggestion or abstain. Never relocate a pinned tile. |
| F06 | **Picture-based communication** | M1, M4 | U07, U13, U23 | Choose a target, action, help or cancellation using pictures with the mic off. Repeat through switch scanning. |
| F07 | **Cognitive assistance** | M1, M3 | U09–U10 | Break a player-selected goal into short reminders. Show one optional clue at a time without deciding the answer. |
| F08 | **Session memory** | M4 | U14 | Restart disarmed. Recover only the approved goal and progress. Forget the card, relaunch and verify it is absent. |
| F09 | **Progressive learning support** | M4 | U09, U24 | Choose full guidance, then fewer hints, then independent controls. Restore help without losing the goal. |
| F10 | **Cross-game compatibility** | M2, M6 | U20 | Freeze the binary. Use the same familiar picture in two unrelated applications with different bindings. Include a withheld target. |
| F11 | **Open-source architecture** | M0, M6 | U25 | Build from a fresh checkout, run offline tests and replace the planner with a fake via its public interface. Review licensing and redistribution before publishing. |

## 6. Functional requirements

### A. Onboard and learn controls

| ID | Priority | Required behaviour and acceptance |
|---|---|---|
| U01 | P0 | First launch starts in local practice with microphone, input delivery, cloud assistance and capture off. Show what each optional permission does. A user can decline audio and cloud and finish the tutorial. |
| U02 | P0 | Let the user select exactly one visible, non-elevated game window. Show the chosen window, active mode and capture state. Do not send any input during setup. Require a separate action to arm. |
| U03 | P0 | Offer **Read controls** and **Teach a button**. For discovery the player opens the game's bindings screen, reviews a cropped preview and approves sending it. Support multiple pages, duplicates, unknown controls and review before saving. Each row displays its source and can be corrected, skipped or removed. |
| U04 | P0 | Manual teaching lets a person choose an action label, icon and key or mouse button from a bounded local picker. Avoid global keyboard logging. Support multiple actions with custom labels, selectable groups, preferred order and accessible labels. |
| U05 | P0 | Save mappings separately from player preferences. Profiles are explicitly selected, editable, exportable, deletable and importable as validated data. Reset any imported approvals. Reconfirm changed actions after rebinding. A profile from one window must never arm a new target automatically. |
| U06 | P0 | Run a supervised practice action after binding review. Show what would be emitted, then let the player try one action in the intended game. Ask if it worked. If the user says no, remain in practice for that capability and offer correction. |

### B. Play without memorising keys

| ID | Priority | Required behaviour and acceptance |
|---|---|---|
| U07 | P0 | Show 2–4 primary actions when available, stable positions, picture plus short label, More as needed, persistent Stop, Back and Help. Default target at least 56 by 56 device-independent pixels with 12 device-independent pixels of spacing. Allow a single action when only one exists. |
| U08 | P0 | A deliberate tile tap issues one approved action when armed. Suppress duplicate mouse promotion. Holds release on touch-up, lost capture or 750 ms maximum, whichever is first. Never repeat automatically. A short button tap works without network. |
| U09 | P0 | **Teach** explains a mapping, **Guide** highlights one choice and **Assist** permits a deliberate action. Teach and Guide never send input. The player can change mode or turn hints off without losing preferences. |
| U10 | P0 | Provide goal pinning and a one-step reminder. Record only player-confirmed completion. If the player asks for a hint, use the goal and optionally an approved screen crop. A stale hint cannot trigger an action. |
| U11 | P1 | Selecting a point gives a visible marker, zoomed region and up to three relevant options using confirmed controls. Recognise a visible prompt only when it agrees with the binding. Keep suggestions separate from fixed controls. On conflict ask the player to check the binding. |
| U12 | P1 | Local speech is opt-in, visibly active, bounded and replaceable by touch. Resolve local aliases first. For free-form commands show a preview of the approved transcript text before any cloud use. Offer a large confirm tile, configured switch or distinct local voice confirmation. A spoken request alone cannot dispatch a model suggestion. |
| U13 | P1 | Enable adjustable single-switch scanning for all core controls, target selection via stepwise grid, confirmation, cancellation, help and recovery. A player can complete a task without simultaneous presses, speech or a drag. |
| U14 | P1 | Persist a minimal resume card only with permission. Show goal, last verified step, unfinished suggestion and next choice. Restore into review with zero active input. Allow editing, deleting and declining storage. |

### C. Reliability, autonomy and the navigation experiment

| ID | Priority | Required behaviour and acceptance |
|---|---|---|
| U15 | P0 | Emergency Stop is local. The touch control and a configurable registered shortcut cancel work, revoke permissions for pending actions and release all synthetic inputs owned by the app. Test during a hold and a delayed model reply. |
| U16 | P0 | Focus loss, target exit, resize, display change, session lock or mismatched process identity disarms input. No deliberate sends to another app. Re-arm explicitly. Detect unknown or stuck input state and present recovery. |
| U17 | P0 | Rate-limit and validate every model response. No execution of scripts, key codes invented by the model or instructions embedded in captured content. One request per user intent, no automatic image stream. On failure keep local controls available when safe. |
| U18 | P1 | A selected destination can request **One step**. Calibrate horizontal look and forward motion manually in a safe scene. Show the proposed alignment or short forward pulse. Execute one bounded primitive per confirmation and reobserve locally. Offer another step only on visible progress. No coordinate-to-world guarantees. |
| U19 | P0 | Expose a diagnostics view with local capability results, supported input types, last blocked reason and measured timings. Export sanitised test evidence by explicit action. No player text or images in logs. |
| U20 | P0 | Use exactly the same build and production code path on two independent applications, including one withheld until the binary is frozen. Change at least one key and the controls layout after the first run. Only user profile data may change. |

### D. Complete product requirements

| ID | Priority | Required behaviour and acceptance |
|---|---|---|
| U21 | P0 | Generate a proposed touch board from the reviewed controls crop. Luna proposes meanings, the PC selects icons and accessible dimensions, and the player verifies each tile. Support manual creation without AI. |
| U22 | P1 | Let the player identify an on-screen object through touch or scanning. Pair the marked region with a confirmed action. Show whether this view supports a verified click, requires manual aim or permits a short assisted step. Never claim an interaction happened solely because an input was sent. |
| U23 | P1 | Allow picture-only composition of a target and action, including Change, Help, Cancel and Stop. Revalidate during confirmation. No reading or speaking required for the rehearsed path. |
| U24 | P1 | Let players reduce or increase reminders at will, keep their chosen access method and retain the ability to ask for help in any mode. No automatic scoring or difficulty change. |
| U25 | P0/P1 | Keep public core interfaces independent of Windows and the provider. Include offline examples, test fakes, build instructions and a dependency notice inventory. Complete the licence decision before public distribution. |

See [Adaptive controls](docs/AdaptiveControls.md), [Learning and communication](docs/Learning.md) and [CONTRIBUTING.md](CONTRIBUTING.md) for implementation detail.

## 7. End-to-end scenarios

**The microphone stays off.** The player selects a window, learns four directional actions and an interaction, then chooses a goal represented by a picture. The app shows the chosen destination and current step. The player decides the route, uses direction tiles and confirms interaction. After an interruption, the player returns to the goal card and can continue without a spoken answer. A parent, teacher or friend may help during setup, but the core loop must be available to the player alone.

**A new game changes the controls.** The previous window loses focus. Input stops before the new profile is chosen. The player opens the controls page, captures only that page and reviews Luna's suggestions. The visual location of a familiar action remains stable. If a label is ambiguous, the player chooses it manually. A remapped action uses the updated key on the next confirmed attempt.

**Point at a destination.** Touch selection consumes the tap. The app marks the exact selection and shows a short description. If the game has a user-verified native point-to-move control, offer that as a single confirmed action. Otherwise use the bounded experiment in [Architecture](docs/Architecture.md). Do not treat a tap on a 3D image as precise world coordinates.

**The network disappears.** A choice already approved by the player continues to work locally. An outstanding request expires, its preview becomes non-executable and Help displays saved notes or manual choices. The operator can turn cloud features off in one action.

## 8. Acceptance and evidence

Targets below are goals for the designated Windows test device. Publish measurements, failed cases and sample counts. Never convert them to marketing claims before testing.

| Measure | Proposed gate |
|---|---|
| Input integrity | 100 deliberate taps per tested configuration, zero duplicate deliveries, zero underlying clicks and zero unexpected actions |
| Stop | p95 ≤100 ms from local Stop event to attempted releases under load, every held key checked at the receiver. A missed release blocks live input release. |
| Local response | p95 ≤80 ms from committed local tap to receiver key-down over 100 trials, report render delay separately |
| Isolation | Zero new actions after target change, cancellation, expired request, replay or invalid model data across the test matrix |
| Discovery | On 10 fresh 6-row layouts, ≥90% of visible rows correctly proposed before edits, ≥95% precision, all active mappings player-confirmed |
| Nonspeaking path | Complete selection, action, help, stop and recovery with audio denied. Repeat with scanning in v1. |
| Portability | Same binary on the lab and two previously independent applications, one withheld. Record unsupported features individually. |
| Cognitive usability | Report independent completion, requests for help, wrong actions, resumption and comfort. No score derived from disability, speech or speed. |

## 9. Scope exclusions and design risks

Windows 11 x64 in windowed or borderless mode is the first platform. The player explicitly chooses an offline single-player session with permitted input tools. Unsupported cases include protected or elevated processes, remote control, online competitive play, purchases, chat, credential fields and system administration. No game modification, anti-cheat workaround, memory inspection, global key capture or model-directed shell.

Some games ignore synthetic input, restrict capture or confine the cursor. A flat image can hide depth, collisions and changes of state. A model can read a label incorrectly. These are expected failure paths. The user should get an explanation and a route back to working local controls, never a hidden retry loop.

## 10. Implementation and sign-off

Use [AGENTS.md](AGENTS.md) for implementation rules, [Build](docs/Build.md) for sequencing, [Verification](docs/Verification.md) for gates and [Demo](docs/Demo.md) for the presentation. Include a Windows package, controls guide, redacted test report and remaining limitations with the eventual release. This specification package contains planning documents and test assets only.
