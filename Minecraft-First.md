# InputX · Minecraft first

**Your first goal is one working touchscreen button.** Tap Inventory, see it open, tap again and see it close. Minecraft should keep focus and the camera should stay still. Then give someone a small puzzle they can solve without speech or precise aiming.

This is the Windows build guide and Codex prompt. The included browser Input Lab runs immediately. The native InputX app still needs to be built. This walkthrough assumes vanilla Minecraft Java Edition on Windows 11, single-player and windowed. Bedrock has different controls, so do not use the Java commands there.

## 1. Set up the Windows laptop

1. If you are starting fresh, extract the full InputX ZIP to a writable folder. Open the directory that directly contains AGENTS.md, PRD.md and this file. If Codex already started building the earlier pack, keep that work and copy only this guide into the existing root.
2. Open PowerShell and run `dotnet --list-sdks`. If there is a 10.0.x entry, continue. If not, run the following command, reopen PowerShell and check again. A runtime alone cannot compile the project.

```powershell
winget install --id Microsoft.DotNet.SDK.10 --exact
```

3. Open the project in Codex on Windows. Use a Windows PowerShell session for WPF and hardware checks. A Linux-only or remote session cannot interact with your laptop's actual game window. Keep the app and game at normal user privileges.
4. Launch Java Edition and create a **new disposable** Creative, Peaceful, Superflat single-player world. Set Allow Commands on only for the optional setup below. Use windowed mode and keep enough desktop space for a narrow rail beside the game. Keep your normal Windows display scaling for the first test.
5. Check the actual bindings in Options → Controls → Key Binds. Press the physical inventory key twice. Defaults are E for inventory and 1–9 for hotbar slots. The values in these notes are test examples only.

## 2. Paste this into Codex

```text
Build InputX here. Read AGENTS.md, PRD.md, Minecraft-First.md and docs/Build.md. Inspect existing code first. Use native Windows 11 x64, C# on .NET 10 and WPF. Make Minecraft Java single-player the first real compatibility test. Keep the shipped app completely independent of titles. No mod, process-name branch, preset keys, custom prompt, hotbar rectangle or puzzle solution. Do not read the Input Lab source, DOM or seed as a product integration.

Start coding now. Prioritise M0–M2 as one runnable vertical slice. Build practice with a recording sink, then a window selector, manual label-to-key teaching, a docked nonactivating touchscreen rail and a visible local Stop. Gate live input on explicit arming, registered Ctrl+Shift+F10, target and foreground checks. Cancel on focus loss, release only owned inputs and prevent touch-to-mouse double delivery. Make one approved tile send one bounded key action. No AI or mic dependency for this slice.

Build and test it. Give me the exact launch command, a first runnable build path and the manual handoff when ready. Use tools/InputLab.html as a visual black-box receiver before a game. Never send inputs into my game or other windows without me selecting and arming the target. Record real and untested results separately in docs/Status.md. Keep working on independent tasks if I have not yet completed a device check.

Next prioritise a four-tile player-made control panel and a local pinned goal with an optional hint and resume card. Then implement M3 with gpt-6-luna in the Responses API. Extract bindings from a user-approved controls crop and show a reviewable diff. Add a one-step hint without solving the puzzle. No raw key from the model can execute. Implement all F01–F11 from the PRD. Follow docs/AdaptiveControls.md for a generated and editable picture board and tap-to-inspect, docs/Learning.md for speech-free communication, progressive hints and memory, and CONTRIBUTING.md for the open architecture. Finish M4–M6 including optional local speech, single-switch access, guided point-and-step, clean build checks and a win-x64 package. Track each feature separately. Test the same binary against a withheld application after the Minecraft demo. Do not hardcode any test data in production.
```

## 3. Verify the first build

The following commands apply after Codex creates the solution. Use the launch path Codex reports if the existing solution has a different layout.

```powershell
dotnet build .\InputX.slnx -c Release
dotnet test .\InputX.slnx -c Release --no-build
dotnet run --project .\src\InputX.App -c Release -- --practice
```

1. **Practice.** A tap changes the simulated output counter exactly once. Practice must send no real key. Close practice and launch the normal app with `dotnet run --project .\src\InputX.App -c Release`. It should start disarmed.
2. **Input Lab.** Open tools/InputLab.html in a dedicated browser window. Teach just one currently visible direction key. Clear counters, focus the lab page and arm the rail. Tap ten times. Expect 10 downs, 10 ups, 0 repeats, 0 underlying pointer downs and no held keys. Test Stop and focus loss before moving on.
3. **Game.** Stop and choose the running game window, not its launcher. Manually teach Inventory from the binding you checked. Return focus to the game, explicitly arm and tap twice. Repeat ten open/close cycles. Pass only when each tap causes one transition and the game keeps focus. Check that Stop disarms and that switching away leaves all controls released.
4. **If it fails.** If the game pauses, investigate overlay activation. If it opens and closes on one tap, count duplicate pointer events. If no change occurs, compare the physical key and the receiver record, check the current binding, focus and integrity level. A successful Windows send is not proof the game accepted it. Stay in practice if blocked. Do not bypass input restrictions.

## 4. Build the silent pattern challenge

**Fast manual setup.** Make a seven-block horizontal strip at eye height. Use dark concrete at positions 1, 3, 5 and 7 and birch planks at 2 and 6. Leave position 4 empty with a solid stone block one block behind it. Put the two materials in the first two hotbar slots. Stand facing the stone through the gap. The player should see all seven positions. Use texture and words as well as colour.

**Optional Java commands.** These are manual QA setup for a fresh, empty Superflat world only. They replace blocks near the origin and overwrite the first two hotbar slots. Never run them in a valued save. Disarm InputX first. If away from the origin, travel near X 0, Z 0 first. Paste one line at a time in the game's command input. No commands are required for the app.

```text
/fill -5 100 -2 5 100 5 minecraft:smooth_stone
/fill -3 101 3 3 101 3 minecraft:smooth_stone
/fill -3 102 3 3 102 3 minecraft:black_concrete
/setblock -2 102 3 minecraft:birch_planks
/setblock 2 102 3 minecraft:birch_planks
/setblock 0 102 3 minecraft:air
/setblock 0 102 4 minecraft:smooth_stone
/item replace entity @s hotbar.0 with minecraft:black_concrete
/item replace entity @s hotbar.1 with minecraft:birch_planks
/tp @s 0.5 101 -0.5 0 0
```

Stand normally in first person. If the ends are clipped, widen the field of view slightly or step back within placement reach. Aim at the front face of the stone behind the gap. Check it manually once. To reset, disarm the app, repeat the centre air command and the final teleport. These commands are a suggested layout and have not been run in a live Java world.

**Give the player four controls.** The operator should use the normal teaching UI to make these labels. Keep them out of source code and bundled profiles.

| Picture tile | Test binding |
|---|---|
| Dark block | Actual first hotbar key, usually 1 |
| Wood | Actual second hotbar key, usually 2 |
| Place | Temporarily map Use Item/Place Block to a free, conflict-free letter in Minecraft, then teach that key in InputX |
| Inventory | Current inventory key |

Save the original binding first. Use a tap, with hold/toggle settings checked. Keep Stop and Help separate. The alternative Place key avoids relying on mouse capture for this first demo. Restore the original binding after testing. If the hotbar changes, update the tile labels before continuing.

## 5. Show cognitive assistance and portability

- Turn the microphone off. Pin “Complete the repeating row.” Let the player choose a material and place it. Do not auto-complete the pattern.
- If they ask for Help, offer one hint such as “Compare the blocks on either side of the gap.” Let them decide. Mark completion only after confirmation.
- Stop halfway through a second attempt. Resume with the pinned goal and last confirmed step, with live control still disarmed.
- Only now test Luna with a consenting adult and a cropped, nonpersonal settings screen. Show which key changed. Review and confirm the new binding. Capture the relevant rows separately if necessary. The action labelled Place is a player alias for the game's displayed binding.
- Change the Place key to another unused key. Repeat with the same visible tile and unchanged executable. Then try a second single-player app chosen after the build. Record each result. A single title cannot prove cross-game compatibility.

## 6. Add movement after placement works

Start with one manually taught 150 ms forward pulse in an open area. Repeat with Stop and focus loss. Add a visible point marker, local tracking and separately confirmed short turns or steps only after the controller is reliable. A tap on an image is not a 3D path. A frozen screenshot does not pause the game. If tracking fails, stop and offer manual directions.

For a short demo, prioritise the silent puzzle and the remapping proof. Add speech and optional one-switch input as alternate routes to those same choices. Skip autonomous travel if it has not passed real tests.

## References

[Microsoft .NET on Windows](https://learn.microsoft.com/en-us/dotnet/core/install/windows) · [Minecraft controls](https://www.minecraft.net/en-us/article/minecraft-controls) · [Commands](https://www.minecraft.net/en-us/article/minecraft-commands) · [Java relative mouse input](https://www.minecraft.net/en-us/article/minecraft-java-edition-26-3) · [OpenAI model reference](https://developers.openai.com/api/docs/models/gpt-6-luna)
