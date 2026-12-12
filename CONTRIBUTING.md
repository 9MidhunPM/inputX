# Contributing to InputX

The intended architecture is open source. This private handoff does not assign a licence or publish a repository. Before distributing the project, have the owner select a licence, add its full text and identify which files it covers. Do not advertise a public open-source release until those steps are complete.

## Build on a clean machine

Use the [Windows build guide](docs/Build.md). A contributor must be able to restore public dependencies, compile, run the offline practice flow and execute fixture tests without a paid account, a game installation, a speech model or a private API key. Include a lock file, tested versions, build instructions and a troubleshooting section. Keep production credentials out of examples.

## Extension rules

| Contribution | Integration point | Required proof |
|---|---|---|
| New input method | Emit a player choice through the same reducer as touch | Cancellation, duplicate and inaccessible-device tests |
| New language or symbol set | Add reviewed local labels, icons and alias collision tests | Demonstrate large text, switch and speech-free use |
| Planner experiment | Implement the planner interface with the same strict contracts | Offline fixtures, malformed responses and consent checks. Keep GPT-6 Luna as the production model. |
| Better targeting | Replace the local tracker behind its interface | Test a new scene, occlusion, jitter and lost tracking |
| Compatibility fix | Identify the underlying input or capture capability | Show the failure and fix on two independent fixtures without a title branch |

Document public interfaces and breaking changes. Version contract changes and provide a migration or reject old versions clearly. Submit synthetic examples rather than personal recordings or copyrighted game files. For accessibility changes describe the task, preferred access path, observed failure and improvement. Avoid collecting medical information.

## Release checks

Use [Verification](docs/Verification.md). Produce a dependency inventory covering package, exact version, source URL, licence, redistribution requirements, included notices and whether a native binary or model is bundled. Do not include credentials, profiles, test fixtures, proprietary assets or unreviewed model weights in release binaries. Keep API-powered capabilities optional. Publish only with the project owner's explicit instruction.
