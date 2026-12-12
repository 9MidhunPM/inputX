# Interaction design for InputX

A player can decide what to do, see what will happen, change their mind and stop. They can finish the same core task with the microphone disconnected. Design for players who communicate in different ways, including people who use few or no spoken words. Never infer comprehension, attention or a diagnosis from pauses, corrections or time taken.

## The first five minutes

The first run should work offline with a practice window and no capture, microphone, account or API key. Give each screen one immediate decision. Keep a visible way back. Preserve choices when someone leaves a screen.

| Screen | Primary area | Next decision |
| --- | --- | --- |
| Welcome | Two large cards, **Try the controls** and **Choose a window**. Show **Voice off** and **Local only**. | Start with practice or select a window. |
| Make it comfortable | Live sample of two controls. Offer left or right docking, button size, contrast, optional read-aloud and switch speed. | Try a choice and undo it. |
| Choose a window | Explain that only a selected, compatible single-player window can receive actions. Show the selected window and a way to change it. | Confirm the target. Keep input disarmed. |
| Set up actions | Show the player's picture, label and physical binding together. Offer manual setup or optional controls-screen analysis. | Verify each proposed binding. Practise it in a harmless input tester. |
| Play | Docked rail with current goal, one next step, action tiles and fixed utilities. | Choose **Teach**, **Guide** or **Assist**. Live control requires explicit arming. |
| Review | Previous choices, progress the player confirmed, and an option to forget the session. | Resume with a fresh check or finish. |

Cloud analysis is optional. In the adult demo, preview the exact selected game crop, disclose the destination and accompanying text, and offer **Send to GPT-6 Luna** or **Keep local**. Do not include chat, notifications, identifying details, microphone audio or desktop surroundings. Allow a smaller crop or cancellation. Use local practice and manual controls for children. Never require an upload to dismiss a screen or stop.

## Live layout

Dock the controls beside the play area when possible. Let the player move them to the opposite edge with a button. Avoid covering the centre, subtitles or essential controls. Use an opaque surface behind every label so a bright game scene cannot erase it.

| Region | What stays stable | What can change |
| --- | --- | --- |
| Header | Mode and control status in words and shapes | **Teach**, **Guide**, **Ready**, **Stopped**, **Check window** |
| Goal strip | Chosen objective with a progress marker | One brief suggestion, plus **Show steps** |
| Action area | Two to four primary slots, player-selected order | Available actions, a disabled reason, or a labelled **More** page |
| Utility strip | **Stop**, **Back**, **Help** in fixed positions | **Back** can be disabled at the root. **Stop** always works. |

Keep suggestions separate from pinned controls. A changed screenshot must never swap actions beneath a finger or during a scan. Leave unavailable slots in place and explain why. Show a single recommendation with two choices when more help would be overwhelming. Preserve the player's layout between games where the same intent exists.

- Start at 56 × 56 device-independent pixels per target with a 12 DIP gap. Offer larger sizes and spacing. At 200% text scale, wrap labels and page secondary controls before reducing hit areas. Keep Stop on screen.
- Use an 18 DIP starting label size, plain verbs, a simple pictogram and an accessible name. Match Windows contrast themes. Target at least 4.5:1 for text and 3:1 for important boundaries, icons and focus. Add a thick double outline for focus. Avoid flashing, countdown pressure, automatic dismissal and decorative motion.
- Pair pictures with short labels by default. Let players choose familiar pictures and labels. Test recognition in practice. Do not assume a symbol means the same thing to everyone. This action board borrows from augmentative and alternative communication (AAC). Players keep access to their own communication aids.

## Teach, Guide and Assist

**Teach** shows an explanation. **Guide** highlights one possible action. Both are coaching modes and emit zero game input. Let the player request a reminder, reveal a smaller step or dismiss the hint. Never reveal a puzzle solution simply because someone waits.

**Assist** turns an approved choice into one bounded action. A target tap selects and outlines a candidate. Show a preview with a plain description such as “Take one step forward.” Offer **Do it** and **Change**. An explicit confirmation sends one approved action. Limit any hold to 750 ms. Never chain another action, repeat on a timer or infer confirmation from silence. For direct, verified controls, a clearly labelled action tile can itself serve as the confirmation. Model suggestions always require a separate deliberate choice.

Distinguish “Step sent” from “You arrived.” A visible target can be out of reach. If a suggestion expires, keep the goal and let the player request a fresh observation. Never ask the player to race a timeout. **Back** cancels a pending selection and returns one level. It cannot reverse an action already sent.

## Equal access to each choice

| Method | Interaction contract |
| --- | --- |
| Touch | Commit a tap on release over the same tile. A separately marked press-and-hold control starts on deliberate contact and releases on lift, slide-out or the deadline. Sliding out cancels a pending tap. Suppress duplicate mouse activation. Ignore additional contacts except Stop, which acts immediately on contact. |
| Keyboard | In setup and practice, support Tab, Shift+Tab, arrows, Enter or Space and Escape. Expose name, role, state, order and disabled reason through Windows UI Automation. Announce status changes once. |
| Switch | Highlight one available choice at a time, starting at 1.5 seconds per choice with adjustable timing. One press chooses the highlighted item. Require release before the next press. Missed choices cycle back. Include Stop, Back, Help and cancellation. |
| Optional speech | Local push-to-talk or tap-to-start/tap-to-finish proposes the same choices. Display what was understood and allow correction by touch. An uncertain transcript produces no input. Do not upload audio. |

During play, keep the target foreground. Use explicitly reserved, nonconflicting navigation or switch shortcuts that cannot leak into gameplay. If registration fails, return to setup. Never commandeer ordinary typing. Keep a direct emergency stop available independently of scanning. With one switch, allow any switch press during a hold to cancel it. Suspend scanning on focus loss. A focusable review panel must disarm live input.

## A complete silent task

In a local grid puzzle, the player chooses a picture of a crate and its destination. Show the goal “Move the crate onto the square.” Offer directions without indicating a solution. The player chooses a direction, checks its effect and decides what to do next. **Help** first explains the rule. A second request can highlight an obstacle. Return to the same selection after closing Help.

After an interruption, show “You chose the striped crate. Last action sent was left. Continue?” Include **Check goal** and **Start over**. Reset only the InputX plan when starting over. Ask the player before marking a step complete. Keep a short, editable session summary in memory by default. Forget clears the summary. This scenario is a test fixture. The interface uses player choices and profile data across titles.

## Failure copy

| Condition | Response |
| --- | --- |
| Two plausible objects | “Which one?” Show numbered outlines and Cancel. |
| Unclear game state | “I can’t see the target. Choose again.” |
| Lost focus | “Stopped. Return to your game and choose Resume.” |
| Network unavailable | “AI help is offline. Your saved controls still work.” |
| Game continues behind a panel | “Controls stopped. The game may still be running.” |

## Usability evidence

Invite consenting adults, including players who use alternative inputs when possible. Offer participation without speech and with their usual communication support. Explain withdrawal and data deletion. Use no private recordings. Compare two matched tasks, alternating which interface is tried first. Record task completion, unwanted inputs, requested hints, external help and a participant-selected comfort rating. Ask which choices were unclear and whether the player felt in control. Time is optional. Do not score cognition.

For the local fallback rehearsal, disconnect the mic and network. Complete one task with touch, repeat by switch, request Help, interrupt and resume, then stop during a hold. Verify no duplicate activation, accidental movement or automatic resumption. Record untested modalities honestly.

## Design references

- [ASHA on direct selection and scanning](https://www.asha.org/practice-portal/professional-issues/augmentative-and-alternative-communication/)
- [W3C on making each step clear](https://www.w3.org/WAI/WCAG2/supplemental/patterns/o1p04-clear-steps/)
- [Xbox Accessibility Guideline 109 on objectives and progress](https://learn.microsoft.com/en-us/xbox/accessibility/xbox-accessibility-guidelines/109)
- [W3C on text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) and [non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)
