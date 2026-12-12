# Learning, picture choices and session memory

A player may know the solution and still need help operating a control. Keep those decisions separate. The player chooses how much guidance to receive, which action to take and whether it worked. Never estimate comprehension from speech, errors, reaction time or inactivity.

## Build a choice without speaking

Keep **Stop**, **Back** and **Help** visible in fixed positions. Make **Show again**, **Change**, **Where was I?** and **Take a break** available by picture and short label. Every choice must work with the microphone denied and narration off. Support touch and keyboard first, then adjustable single-switch scanning. A missed scan cycles back. Silence leaves the current selection intact.

1. **Choose a goal.** Offer a small set of editable picture cards or a player-created goal. A helper may prepare cards in advance. Keep the selected picture and a short description in view. Offer **Explain goal** to restate it in one plain sentence.
2. **Choose a target.** Tap a visible area or select a row and column by scanning. Show an enlarged crop and a marker when capture is enabled. Provide manual picture choices when it is off.
3. **Choose an action.** Show up to three relevant, verified choices. Pair a familiar icon with its label. Use the player's preferred order. Combine an object picture with an action picture in the preview. Let the player replace either selection without starting over.
4. **Review the result.** Teach explains the control. Guide highlights a choice. Neither sends input. In armed Assist, a deliberate confirmation sends one bounded action. Show **Worked**, **Try again** and **Change**. Try again returns to preview and requires fresh confirmation.

The picture sequence expresses one intention. Never turn it into a queue of keypresses. Resolve a choice against the approved action ID and current profile revision. Use the existing [profile contract](../contracts/profile.schema.json) for actions. Keep goal pictures and personal labels separate from physical bindings. Reject stale targets and conflicting mappings. Never turn a hint into an executable command.

## Offer progressively stronger hints

Start with a player-selected goal and let the player ask for more. Keep each hint short. The following pattern puzzle is illustrative QA material only.

| Choice | Example response |
|---|---|
| Explain goal | Complete the row so the pattern repeats. |
| Hint | Look for two blocks that repeat together. |
| More help | Compare the blocks immediately beside the gap. |
| Show controls | Highlight the material choices, leaving the answer open. |
| Less help | Hide the current hint and retain the pinned goal. |

Offer **Try the next one without hints** after a player-confirmed success. Apply that choice to the next task only unless the player saves a preference. Restore support with one Help selection. Never remove or rearrange access controls when guidance fades. Offline hints come from reviewed local notes or control explanations. For an optional cloud hint, follow [Luna](Luna.md) and use a fresh, approved request.

## Resume after interruption

**Take a break** disarms InputX, releases owned inputs and cancels pending choices. Explain that the game itself may continue. Hold the summary in memory by default. With permission, save only the goal, last player-confirmed step, one unfinished suggestion, timestamp and profile reference locally.

On return, show “You wanted to finish the row. You marked the material as selected. Check the gap next?” Offer **Continue**, **Correct** and **Forget**. Restore disarmed. Recheck the target and profile before explicitly arming. Never restore a screenshot, pending confirmation or executable action.

## Acceptance checks

- Finish a task with touch and no network or microphone. Repeat using one switch. Exercise Help and cancellation in both runs.
- Change a binding mid-preview. Confirmation sends zero input until review and a new choice.
- Reject a proposed step as unsuccessful. Reopen the summary and verify that completed progress has not advanced.
- Choose less help, then restore it. All controls retain their location.
- Forget a saved goal, restart and verify it cannot reappear. Exported diagnostics contain no goal text.
