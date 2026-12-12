# InputX at CogniCraft

> InputX lets players bring familiar picture buttons, voice commands and optional hints into unfamiliar PC games while keeping every decision in their hands.

[Software track](https://techxcognicraft.vercel.app/) · [Minecraft setup](../Minecraft-First.md) · [Verification](Verification.md) · [Evidence log](Status.md)

**Evidence boundary.** The offline Input Lab has been exercised in Chromium with shuffled bindings. The Windows controller, real touchscreen, Minecraft commands, live Luna requests and cross-game transfer remain unverified at handoff. This script describes a demonstration to perform once those features have been tested. Present only the capabilities observed on the build you bring.

## Before the audience arrives

Use a fresh Minecraft Java Creative world in windowed single-player mode. Follow the setup guide to build a seven-position strip at eye height, alternating dark concrete and birch planks with a gap in the centre. Aim manually at the backing stone. This removes the need for precise camera control during the puzzle. Tell the audience the aim is preset.

Teach four picture tiles for **Dark block**, **Wood**, **Place** and **Inventory** through the ordinary mapping screen. Use textures and text alongside colour. Save the original Place binding before changing it to an unused letter. Keep **Stop** and **Help** separate. Disable the microphone, verify Stop locally and prepare a goal card reading “Complete the repeating row.”

## The 90-second silent challenge

| Time | What the audience sees | Presenter line |
|---|---|---|
| 0–12 s | Show the gap, microphone off and the goal card. | “You might already know the missing block. Which key selects it?” |
| 12–25 s | The player taps Inventory, then taps again to close it. | “The picture stays in the same place even if the underlying key changes.” |
| 25–42 s | Invite the player to examine the pattern. Offer Help once and wait. | “If you want a clue, tap Help. You can also just keep going.” |
| 42–55 s | The player chooses a material. Ask them to confirm that choice as their last step. | “You chose the material. The app remembered your step.” |
| 55–70 s | Tap Stop. Reopen the goal card and show the confirmed step. Live input stays off. | “After an interruption, you can see where you left off.” |
| 70–82 s | The player checks the selected block, explicitly re-arms and taps Place. | “The game received one action. You decided what belonged in that gap.” |
| 82–90 s | Ask the player if the pattern is complete. Stop and show the disarmed state. | “You solved that without speaking or memorising the keyboard.” |

If asked for a hint, offer “Compare the blocks on either side of the gap.” If the player wants another attempt, disarm and reset the gap manually. Keep the pace flexible. A player using switch scanning gets as much time as needed.

## Prove the controls transfer

1. **Change the key.** Disarm and change the game’s Place binding. With a consenting adult, preview the cropped controls row and send only approved content to Luna. Review the change and confirm it. Offline, teach the new key manually and identify that route honestly. Repeat using the same tile. Restore the original binding afterwards.
2. **Change the layout.** Let a judge shuffle [Input Lab](../tools/InputLab.html). Learn the visible controls, clear counters and navigate to the beacon. Check for one down and one up per short tap, no leaks and no held controls. The lab alone cannot prove game compatibility.
3. **Change the game.** Freeze the binary hash before a tester picks another permitted offline title. Teach controls through the same interface. Try menu navigation or interaction using a familiar tile. Record the hash, version, profile changes, actual outcome and unsupported functions. Never edit production code to make the demonstration pass.

If the network fails, continue with reviewed local controls and the saved goal. If input fails, show the stopped state and use the independent receiver. Label any recording as a recording.

## Questions from the jury

**How does this support cognition?** The player recognises pictures, checks one step and returns to a goal after interruptions. Measure independent completion, unwanted presses, help requests and comfort. A successful puzzle cannot establish clinical improvement.

**What if a player cannot speak or reach the screen?** Speech is optional. Show the silent route. Switch scanning is the alternative for someone who can make a reliable selection. State whether it has passed a physical switch test.

**Why use AI when remappers already exist?** Luna can propose controls from a new settings screen and interpret a request in context. The player checks the mapping. The everyday button press stays local.

**What prevents the AI from solving the puzzle?** Help is optional, the player selects the material and each action needs a deliberate choice. No puzzle answer is stored in the controller.

**Will every game work?** Support depends on capture, accepted inputs and camera behaviour. Show the recorded results per capability. Demonstrate calibrated movement separately from this pre-aimed puzzle.
