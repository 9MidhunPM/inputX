# From a controls screen to a playable touch board

Build this once for every target. The person says, types or points to what they want. InputX preserves their familiar actions and uses evidence from the current window to propose a choice. Never guess which keys a game uses from its title.

## Generate controls

1. Capture a controls page only after permission. The player crops and masks it. Pass the approved image through the discovery contract in [Luna](Luna.md). Present literal label and binding pairs, including conflicts and missing rows.
2. The player confirms individual rows or teaches them manually. Assign each action an opaque ID. When a physical key changes, preserve the ID only if the player confirms it still has the same meaning. Invalidate previous previews and increment the revision.
3. Offer **Arrange for me**. Preview the approved IDs and labels. Send only this list in a separate, optional text request using the [board contract](../contracts/board.schema.json). The model suggests semantic roles and an ordering. It cannot supply code, executable bindings, layout markup, objective answers or coordinates.
4. Resolve a proposed role to a local pictogram. Honour the player’s preferred icon, label and position first. Match a directional role to a local arrow, an unknown role to a neutral tile. Require player review for a new association. When offline or rejected, generate a deterministic draft in the player's selected order.
5. Preview 2–4 primary actions and page the rest. Keep Stop, Back and Help outside model control. Support a single action for a small profile. Let the player edit, reorder, undo or discard the draft. Never reorder a live control automatically. Committing a new board disarms input and requires explicit re-arm.

**Board validation.** For an approved list of 1–64 actions, require each eligible ID exactly once, no extras, no duplicate non-custom role and no stale revision. Validate before rendering. Use the first available suggested actions to fill unpinned positions only. The array expresses preference, never an execution sequence. The [example](../examples/board.json) corresponds to the included test profile.

## Touch a visible object

| Phase | Observable result |
|---|---|
| Select | Capture a deliberate touchscreen or switch-grid selection in the game view. Consume the contact once. A visible marker and enlarged crop show exactly what was selected. |
| Interpret | Locally offer verified actions. With consent, use the marked crop and known action IDs for a context suggestion. A tap alone does not request an upload or send a game click. |
| Choose | Present up to three relevant choices in a separate suggestion area. Show the one validated model suggestion first, then distinct player-pinned alternatives. If a feature needs a missing control, show Teach or Change. |
| Recheck | On confirmation revalidate foreground, geometry, image region, target, profile and armed state. On mismatch ask for a new selection. |
| Execute | Dispatch one verified input. For ordinary pointer games offer a calibrated click. For a relative camera offer manual aim or one calibrated turn or step. Explain when the crosshair is elsewhere. |
| Review | Ask whether it worked. Keep the goal if the player declines. No implicit success, retries or follow-up keys. |

**Example.** A player touches a closed container and says “Open this.” If the game has a clear interaction prompt and a verified Use control, preview Use. In a relative-look game first check whether the marker matches the calibrated interaction area. If it does not, suggest adjusting the view. Never send an inventory shortcut just because its label includes “open.”

## Language and context

Match exact aliases locally. For a novel request, pass the approved transcript, target marker and eligible catalogue to the suggestion operation. Resolve “that one” only if the user has selected a current target. A request such as “go there and use it” becomes a preview of one supported next step. Retain the player's goal as a reminder, never as executable work. Provide the same choice through touch-only pictures. Do not interpret silence as agreement.

Use diagnostics to distinguish an unreadable label, unsupported binding, rejected draft, expired subject, lost focus and an input the game ignored. Document a fallback for each. Speech and cloud errors must leave approved local tiles usable when the target is safe.
