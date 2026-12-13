# InputX at CogniCraft 2026

Open a private Survival test world in the [InputX instance](START.md). Use first person with the hotbar visible. Run **`./demo`** from the project directory. The picture board works offline with the microphone off.

Run one launcher at a time. If `./play` is running, press **Ctrl + C** in its terminal first. For local speech alongside pictures, use `./demo --voice` and hold **[** and **]** together to talk. **Ctrl + Shift + F10** stops movement and listening in either mode.

## A 90-second walkthrough from empty hands

Create a **Survival** world with **Default** terrain and **Bonus Chest** off. For a repeatable landscape, use seed `-3999114665302941454` in Minecraft Java 26.4. Two test worlds on this seed had different spawn points and both completed the pickaxe goal. Stand on dry grass near a visible oak with space for a crafting table. If you spawn in the treetops, choose a spot on the ground before presenting.

Open **Actions** after each command. **Super + F8** opens the same board. Wait for the on-screen result before moving to the next step.

| Time | What to show |
| --- | --- |
| 0–10 s | Tap **Save home** under **Getting started** and confirm. Wait for **Home saved**. |
| 10–20 s | Tap **First pickaxe → Guide me**. Show the next step and the empty hotbar. |
| 20–60 s | Open **Goals → First pickaxe → Do it**. Check the tree and log count, then confirm. Point out the route markers, log count and crafting steps. |
| 60–70 s | Check for **6/6** and the wooden pickaxe. Open **My bag → All recipes** to show which actions the remaining materials allow. |
| 70–90 s | Choose **Goals → Return home → Help me** and confirm. For a longer walk, stop with **Ctrl + Shift + F10**, reopen **Actions** and confirm **Continue task**. Wait for **You’re home**. |

Timing depends on the terrain. **Look around** turns in place when no tree is visible. If a choice is ambiguous, use **Choose a tree** and pick by species or position. If a task stops, **Steps** shows what remains. A completed pickaxe goal stays complete while you have the tool. Use a fresh test world to repeat the full demo.

For a short voice segment, try **set home**, **look around for a tree**, **collect some wood** or **what should I do next?** For a longer navigation segment, aim near a visible tree and use **look at that tree**, **walk to that tree**, then **go home**.

## Before going on stage

Run `./demo --rehearse` for simulated checks. After waking the laptop, open the world and try **My bag → My health** before presenting. If Minecraft reports `VK_ERROR_DEVICE_LOST`, restart the game and reopen the test save. Wait for the hotbar and check **My health** again. Movement requires a new command.

## Optional phone segment

Save home locally first. Turn off mirroring and screen sharing. Start the [phone session](COMPANION.md) with **`./demo --companion`** on the configured laptop. Press **Enter** in the private terminal, scan the code within 60 seconds and tap **Connect**. When the terminal shows **Phone paired**, focus the game in first person and press **Super + Shift + [**.

Choose **What’s ahead?** and tap **Send**. Once the phone says **Ready**, aim at the tree and choose **Visit tree → Send**. Wait for the arrival message and **Ready**, then choose **Go home → Send**. Scroll if the fixed Stop bar covers a picture. **Stop** ends the session. If the phone tab closes, press **Ctrl + Shift + F10** immediately. Return to the offline picture board for crafting.
