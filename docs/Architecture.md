# Architecture and control policy

## One portable controller, several ways to use it

A player's profile answers “How do I prefer to choose?” A control profile answers “Which inputs does this program accept?” A live session answers “Where can I send one approved action right now?” Keep these three lifetimes independent. A saved profile grants no live authority.

A generic player action is a short label plus an optional semantic slot. Slots preserve location and meaning across applications. An unknown action remains a usable custom tile. Keep the actual binding inside the local executor. No language model needs a way to invent an operating system command.

```mermaid
flowchart TD
  Choice["Touch, switch or local speech"] --> UI["Interaction reducer"]
  UI -->|direct tile| Gate["Policy and approval"]
  UI -->|ask for help| Consent["Review crop and request"]
  Capture["Selected window"] --> Consent
  Consent --> Luna["GPT-6 Luna"]
  Luna --> Validate["Validate draft or suggestion"]
  Validate -->|review only| UI
  Profile["Verified profile"] --> Gate
  Gate --> Output["One bounded action"]
  Stop["Local Stop or fault"] -->|cancel and release| Output
  Stop -->|invalidate| Gate
```

### Boundaries

| Assembly | Responsibilities | Must never do |
|---|---|---|
| `InputX.Core` | Domain records, policies, state transitions, validation, input plans, matching and cancellation | Call Win32, HTTP, UI or real time directly |
| `InputX.Windows` | Identity leases, capture, voice device, display transforms, hotkey and input executor | Parse model instructions or select a game strategy |
| `InputX.AI` | Approved payload preparation, Responses API, strict parsing, budgets and failure mapping | Hold an injection handle, read a screen directly or arm output |
| `InputX.App` | Composition, accessible WPF UI, user choices, local data and presentation | Skirt policy by calling native input from a click handler |

Core has no dependency on other assemblies. Windows and AI depend on Core only. App wires them together. Expose only capability-specific interfaces to each call site. The assistant receives `IPlanner` and no input capability. A test substitutes a recording sink and fake clock.

## Session state machine

| State | Entry gate | Allowed transition |
|---|---|---|
| Practice | Startup or explicit sandbox | Simulated effects only. Choose window to enter Setup. |
| Setup | Window chosen, inputs off | Edit profile, review controls and permissions. Switch to Ready after validation. |
| Ready | Verified profile plus eligible lease | Teach or Guide with zero input. Arm Assist only after foreground, hotkey and identity checks. |
| Armed | Player deliberately enabled Assist | Direct approved tile to Executing, a point or request to Preview, or Stop. |
| Preview | One user intent plus its immutable context | Cancel to Armed, clarify without dispatch, or explicitly confirm once. |
| Executing | Approval consumed under executor lock | Return to Armed after full release. A failure routes to Stopped or Fault. |
| Stopped | Local Stop, changed window, lock, stale capture or risk | Discard all previous tokens. Explicit review then Ready. A lost target requires Setup. |
| Fault | Partial native write, release failure or unknown input state | Attempt release, explain the fault, disable dispatch. Return via explicit recovery and a new lease. |

Setup, Teach and Guide may also show **read-only** previews. The presentation of a card never changes authority. Only an armed preview can produce a live approval. A direct tile can approve the visible action in a single gesture. Never let a modal confirmation window steal focus and then silently restore it. An activated panel disarms live control.

### Minimal ports and event records

Use immutable records and cancellation tokens. Keep these roles separate even if the concrete method signatures change.

| Port | Request | Result |
|---|---|---|
| ITargetSession | A selected window, requested capability and cancellation | Read-only lease, capability flags, invalidation event |
| IFrameSource | Current lease and explicit crop | Owned, disposable frame with transform and monotonic time |
| IPlanner | One consent-approved payload | Draft, suggestion or typed failure. No native commands |
| IProfileStore | A versioned, locally validated record | Stored revision, conflict or parse error |
| IApprovalPolicy | Player event, action ID and current session snapshot | One single-use permit or a reason to block |
| IInputExecutor | Consumed permit, locally resolved primitive and cancellation | Observed delivery status and release status. No claim about the game outcome |
| IStopSignal | Touch, registered shortcut or lifecycle event | Immediate generation invalidation and release request |
| ILocalTracker | Two authorised local frames, selected pixel and calibration | Match, ambiguous or lost. No side effects |

Implement a direct action as a press plus release. For a player-held tile, release on lift before the deadline. For a timed pulse explicitly labelled with its duration, release at that duration or on cancellation. The latter allows a player who cannot sustain a press to issue the same bounded input. An imported profile cannot designate its own trigger as Stop.

### Race-resistant dispatch

Use a single writer for the live state plus a separate urgent stop signalling path. Model work, speech and capture are cancellable workers. Do not hold locks during inference, UI work, capture, sleeping or I/O.

1. At the beginning of a choice, take a snapshot containing the controller generation, session ID, target lease, profile revision, action catalogue revision, layout revision, observed frame ID when relevant, point and request ID. Track age on a monotonic clock. Keep these identifiers local.
2. Only the newest pending request may deliver a result. Validate the shape and semantics. Discard the response on cancellation or on any context mismatch. No background task may call the executor.
3. On user approval, issue a one-use in-process token bound to that exact snapshot, selected action and input modality. Consume under the execution lock, expire after 500 ms, refuse re-entry, coalesce touch promotion and reject all other concurrent actions. The user can spend as long as needed deciding before a token is issued.
4. For a scene-dependent action take a fresh local observation, at most 250 ms old. Compare its target region, transform and view to the approved observation. Reject scene cuts, moved subjects or uncertain matches. Retain the goal and ask for a new look. Direct fixed tiles require no image. Explicitly consented setup captures can take longer to review because they create drafts only.
5. Check target viability, armed generation, hotkey readiness, foreground, binding, no disallowed modifiers, no collision and physical state at dispatch. The executor independently repeats native checks just before the down event. Abort if any differ. Keep live latency and model latency separate.
6. Record only the issued action, delivery result and local elapsed time. Progress requires the player's own confirmation. Stop wins over every stage. The system input stream cannot offer absolute per-window delivery guarantees, even with careful checks. See [Windows](Windows.md).

## Storage and data contracts

Use versioned JSON in `%LOCALAPPDATA%\InputX\` under the current user's permissions. Write validated temporary files in the same folder and replace atomically. Quarantine corrupt files, report unsupported versions, recover without arming and never repair them by silently changing keys. No database or service is required.

| Record | Persistence | Fields and invariants |
|---|---|---|
| Preferences | Local | Version, chosen input modes, contrast, scale, docking, scan interval and ordering of semantic slots. No diagnosis. |
| Control profile | Local by explicit save | See [profile schema](../contracts/profile.schema.json). Generated ID, user label, revision, actions and source. Recheck the user's current keyboard layout. |
| Session | Memory only | Unique target lease, app status, player goal, action history, cancellation generation and optional last image. Zero captures when local manual mode is selected. |
| Resume card | Optional local | Goal, last player-verified step, one next choice, timestamp, profile reference. No binding, screenshot or authority. Clear on request. |
| Diagnostic evidence | Explicit export | App build, OS family, scale, mode, anonymous counters, durations, fault codes and untested capabilities. No titles, paths, transcripts, raw prompts or images. |

### Profile rules beyond JSON Schema

- Validate against [the profile contract](../contracts/profile.schema.json) and apply semantic checks. Cap input at 64 KiB UTF-8, reject duplicate object keys, malformed encoding, comments, extra fields, unsupported versions and non-finite numbers. Limit depth to 12.
- Require unique IDs and action labels within a profile after trimming, Unicode normalisation and case folding. Treat aliases as exact phrases after normalising case and whitespace. Reject colliding aliases, reserved Stop phrases and conflicting physical bindings. If separate contexts share a key, support distinct explicitly selected profiles. No invisible automatic context switch.
- Non-custom slots are unique. Set unknown actions to `custom`. Store a built-in icon token chosen by the player, never a file path, script or remote URL. Unsupported icons render a neutral placeholder. Treat strings as plain text. Refuse control characters, misleading bidirectional overrides, empty labels and overlong fields.
- `tap` means `duration_ms = 0` and a paired event. `hold` means 50–750 ms and a keyboard code. Mouse buttons are taps only. Allow only codes listed in the contract, and further narrow them when conflicting with reserved controls. Never parse OS hotkeys or execute strings. Physical scan code and layout metadata are local calibration details. Revalidate after layout change.
- An approval means the person has checked the label and key. Verify capability with a supervised test in Assist. If it fails, revoke that capability. Import resets **all** verified flags and assigns a new profile ID. A changed mapping invalidates its verification and all pending work. Any profile revision change requires review and explicit re-arm.
- Keep `examples/` as non-executable test data. The local trusted store must not treat an arbitrary user-edited JSON file as authority. At each new session show the active bindings and require confirmation regardless of stored flags.

## Learning and using controls

1. The player opens a settings page or reference screen. Use a single crop with text large enough to read. A player may enter every binding manually.
2. Luna proposes literal rows and uncertainty. Parse labels and key names locally into candidate actions. Use a language-neutral slot list and a user-selectable synonym glossary for common words, independent of executable. Unknown words become custom actions. Never infer an unseen binding.
3. Show each source row alongside the proposed mapping. Reject unsupported chords, distinguish duplicate rows from conflicting ones and let the player disable ambiguous entries. Keep changes in a draft until explicit approval. Show a diff on re-scan.
4. A new target reuses only personal preferences. The player chooses a saved profile or learns a new one. Test mappings before unattended-looking interactions can be mistaken for successful delivery.
5. For an on-screen prompt the player taps, capture its visible area. If its verb and key match the verified binding, show the equivalent tile. If they disagree, present a correction screen. In the absence of a prompt, present known tiles. Do not invent object-specific commands.

## Point-and-step experiment

A screen coordinate identifies a line of sight. It cannot tell you a precise destination, path cost, depth or whether there is a hole between the player and the target. Use two opt-in strategies based on the player's calibration choices.

**Native pointer.** Only when the player has verified that a click moves in this view, map the selection to a fresh visible target. Validate client bounds and foreground occlusion. Show one confirmation for pointer positioning and the approved tap as one atomic user intent. Do not move if target coordinates are stale or cursor confinement prevents verification. Do not use this strategy on a relative-look camera.

**Relative camera.** In a safe empty practice area, teach the orientation of the forward key and calibrate a tiny horizontal pointer change. Require the player's confirmation that the view responded as expected. Keep the first experiment horizontal and limited to a nearby, high-contrast marker on open ground.

- Maintain a small local image patch around the selected point. Track it using normalised template matching or local optical flow within a bounded search window. Begin with a conservative matching threshold and second-best separation. Reject repeated textures, heavy occlusion or a changed viewport. Tune on held-out clips and record error rates.
- If the selection is off centre, preview a small signed horizontal adjustment. Clamp it to the lesser of the user's calibrated unit and 5% of the visible width equivalent. Do not directly move to a screen coordinate in relative mode.
- Once aligned within a configurable centre band, offer one 100–250 ms forward pulse. A confirmation authorises one adjustment **or** one pulse. Stop, acquire a new frame and re-evaluate. Never chain both on a single approval.
- Compare marker displacement or scale with the expected direction. If evidence is weak, the view is different or progress is absent, offer manual directions. Ask “Did you get there?” rather than announcing arrival based on apparent size. No background retries, autonomous traversal or obstacle guarantees.
- For the initial build, make the full tap-to-destination flow a **guided sequence** of proposed steps. Selecting a point pins a temporary destination. After each step show Continue, Adjust and Stop while preserving the selected landmark if tracking is reliable. Keep an explicit route budget of eight choices or a changed scene before asking the player to select the target again. Never ask a user to race a countdown. A later opt-in continuous route planner would need separate evidence, bounded cancellation rules and a new review. Keep the experiment disabled by default. Always include direct directions as a fallback.

## Degraded operation

| Failure | Behaviour |
|---|---|
| No credential, no network, quota, slow AI | Preserve learned direct controls and local reminders. No silent cloud retry. |
| Missing speech model or microphone | Continue with pictures, touch and switch. |
| No safe input, conflict with hotkey or unsupported foreground | Offer practice or read-only coaching. Explain how to fix the conflict. |
| Capture blocked, window resized or tracking lost | Stop the affected live interaction. Manual controls can resume only after explicit review with capture off. |
| Unsupported control or control text not visible | Manual teaching. Never guess a default from the title. |
| Lost target during a hold | Stop and release owned inputs immediately. Do not auto-attach. |
