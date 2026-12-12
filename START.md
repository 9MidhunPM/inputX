# InputX on Hyprland

## Play

Open the **InputX** instance in MultiMC, enter a private single-player world and use first person with the HUD visible. Run `./play` as your desktop user and focus Minecraft. InputX is ready with the mic off. Try **Super + F9**, type **jump** and press Enter. InputX can resume a recognized vanilla pause menu when you request a command.

| Shortcut | Action |
| --- | --- |
| **[** + **]** | Hold both brackets together in either order, with no modifiers. Speak while **Push to talk** is visible. Release either key to send one request, then lift both before the next one. |
| **Super + Shift + ]** | Toggle hands-free listening. Wait for **Mic on**, say a request in under seven seconds, then pause. |
| **Super + F8** | Open the picture menu. This mutes hands-free listening. |
| **Super + F9** | Type a command into rofi. Press Enter to run it or Escape to dismiss it. This mutes the mic. |
| **Ctrl + Shift + F10** | Cancel the task, release InputX controls and stop listening independently of speech and network requests. |

Push-to-talk works with `./play` and `./inputx --voice`. It uses the entire hold, including pauses, up to seven seconds. It skips speaker matching for this deliberate request, so another person speaking nearby could be heard. It closes the mic on release, processes speech locally and leaves hands-free listening off. Use **Ctrl + Shift + F10** to cancel even after release. An overlong, interrupted or unclear recording sends no gameplay input.

In hands-free mode, the overlay shows **Stop only** while a task runs. The local mic stays open for **stop**. Other speech is discarded, including speech still in the buffer when the task ends. Wait for the task to finish before speaking again. If the detector hears sustained noise without recognizable words, it starts rejecting the noise after 2.5 seconds and waits for a pause.

Say **stop** while listening or use the emergency shortcut for an immediate stop. Losing game focus also cancels the task and stops listening. Returning to Minecraft starts neither movement nor recording. Give a new command or explicitly toggle hands-free listening again. To quit, press Ctrl+C in the launching terminal. Shortcuts exist only while InputX is running. The old GPT-Live switch is disabled.

For a first Survival run, follow the [guide to marking home, gathering wood, crafting tools and mining](SURVIVAL.md). It also covers the in-game markers, farm animals and returning to the surface after an interruption.

## Voice focus

1. Mute hands-free play. Run `./inputx --setup-voice` once, including after an upgrade from the older speech bundle.
2. Run `./inputx --enroll-voice` in a terminal. Use the mic and distance you play with. Press Enter before each line and read it aloud by yourself. Each capture ends after a pause or seven seconds. Cancelling leaves your previous profile intact.
3. Try `./inputx --test-voice`. Press Enter and say any request. Only the terminal displays the transcript and proposed command. Type **q** to finish. No Minecraft input or online service is involved.
4. Start listening again. **Voice focus** means the local player filter is active. **Noise filter** appears when the detector reduces room noise. A skipped speaker does not reach Luna. Anyone can still say **stop**.

The filter compares complete phrases and short commands against your local profile. It can miss a very quiet word or confuse overlapping voices. Speak near the mic and pause between requests. While using the same mic, say **turn left**, **Luna, right**, **look down a bit**, **switch to slot three**, or **how many torches do I have?** Single directions such as **left** also work with voice focus or `--single`. Without a profile, use **turn left** or **Luna, left** hands-free.

If voice focus skips your commands, press **Super + F9**, type `standard mic`, press Enter, then enable the mic again. This pauses matching until you type `voice focus on` or restart InputX. The noise filter stays active, but other people can issue commands in Standard mic mode. Both choices are also in **Actions** → **More** → **Game details**. A spoken request cannot switch off voice focus.

Use `./inputx --voice-status` to check the models and enrollment without opening the mic. To switch microphones, enroll again. To delete your profile, run `./inputx --forget-voice`. Toggle listening off and back on after changing the profile. Only the numeric voice references, level and model identifier are saved in the owner-only file `.local/speech/player.json`. Treat this file as private.

## Picture controls

Use `./inputx --pictures` for offline touch and typed controls without loading speech. Both `./play` and `./inputx --voice` already include pictures.

1. Focus your single-player game. Tap **Actions** in the lower-left dock or press **Super + F8**. Try **Jump** on clear ground. The menu closes before the command runs.
2. Tap or click a card, swipe up to see more, or use **1–9** in card order. **Back** or **Escape** goes up one level. **×** closes the menu. Tap **Stop** to cancel the task and stop listening.
3. To choose a visible tree, open **Move** → **Trees** and pick **Closest tree** or a species. Try **Find it**, **Look at it** or **Walk to it**. **Collect wood** asks for confirmation. If the view changes, reopen the menu to refresh suggestions.
4. For a longer task, open **Goals** → **First pickaxe** → **Guide me**. Read the [goal controls and limits](SURVIVAL.md#saved-goals) before choosing **Help me** or **Do it**. Close any open bag or workbench first.

Touches select menu actions. For **Move** → **Go there**, aim the crosshair at walkable ground before opening the menu. The dock remains available during a task for stopping it. Use **Super + Shift + ]** to resume voice in a speech-enabled session.

Choose **More** → **Game details** to ask about supplies, time, weather, health, heading or nearby creatures. Choose **Show details** to keep the extra readings on screen when idle. When you aim at a safe reachable block, **Mine a block** offers a confirmed single break. On soil it also offers **Mine dirt row**. If your aim changes before confirmation, select the block again.

## What to try

| Goal | Examples and limits |
| --- | --- |
| Local status | **Check my status**, **what am I holding?**, **what is that block?**, **what is ahead?**, **what is nearby?** These read the Fabric companion without moving or calling Luna. |
| Tunnel lighting | Say or type **full bright on** or **full bright off**. **Turn on full brightness** and **normal brightness** also work. Only the private single-player view changes. The setting stays in this instance under `config/inputx-fullbright.txt`. |
| Display and supplies | **Show details**, **hide details**, **show commands**, **what time is it?**, **which way am I facing?**, **how many sticks do I have?** |
| Camera | **Turn left**, **turn right**, **look down**, **turn a little left**, **look straight up**, **look straight ahead**. A little turn is 10 degrees. Straight up, down and ahead use the companion to align the camera. |
| Survival | **Mark home**, **collect some wood from that tree**, **make a pickaxe**, **mine a staircase down**, **collect twelve cobblestone**, **get back to the surface**, **take me back home**. Check the [materials and limits](SURVIVAL.md) before starting. |
| Movement | **Jump**, **move forward for three seconds**, **walk forward for two seconds**, **move backwards**, **sidestep left**, **turn around**, **turn right thirty degrees**, **look up**, **look down**. Timed walks last at most ten seconds. |
| Choose a spot | **Walk there**. Point at the top of a walkable solid block. A thin layer of snow, dry grass, ferns or leaf litter can cover it. |
| Choose a block | **What is that block?**, **look at that block**, **walk to that block**. Aim directly at a visible face. InputX approaches ordinary solid blocks like stone, grass blocks, planks and logs. It skips fluids, hazards, partial shapes and interactive blocks. |
| Trees | **Find a tree**, **face that tree**, **walk to that tree**, **stop near that tree and look up**. Aim near the desired tree. InputX can also recognize a partially hidden trunk by its connected leaves. Low leaves increase the stopping distance. |
| Tree species | Type **find the nearest dark oak then walk to it**, **look at that birch** or **mine the nearest spruce tree**. Choose one species in view. If none match, InputX stops and asks for another view. |
| Wood | **Mine that tree** gathers logs from the tree you aim at. **Mine the nearest tree** or **mine the closest tree** picks the visible tree with the closest trunk base. The command bar also accepts the typo `mine the cloest tree`. |
| Farm animals | **Find the nearest sheep** reports direction and distance without moving. **Face that sheep** turns the camera. **Walk to the nearest sheep** approaches it. You can also name a cow, pig or chicken. |
| See and navigate | **What am I looking at?**, **walk until you reach that house**, **look towards the water**, **approach that chest**, **walk to the door and open it**, **follow the visible path**. Aim near one target. Path following needs a clear, level path. |
| Doorways | **Open the door**, **enter the house**, **take me back outside**. Stand near a visible wooden door. Leave an empty hotbar slot and an empty offhand for opening. Stopping or losing game focus clears the remembered entrance. |
| Inventory | **Open inventory**, **close inventory**, **select slot nine**, **equip a sapling**, **plant a tree**. Planting needs an existing sapling, suitable ground and a free slot if the sapling is outside the hotbar. |
| Building | **Place a block** uses a held building block on a clear top face. **Break the block** or **mine that block** can break a reachable block or crafting table at point-blank range. **Break this crafting table** checks that you are pointing at one. Containers, hazards and blocks supporting your feet stay protected. |
| Mining | **Mine** targets the block under the crosshair. **Mine the dirt blocks** tries the same block and two neighbors on the same face. **Dig down** starts a shallow staircase in Survival. **Keep digging down** attempts up to four landings per request. **Get back to the surface** retraces the recorded route. |
| Diamonds | **Where are the diamonds?** checks the current view without moving. **Get diamonds** starts a search for one new diamond. **Get three diamonds** asks for three new diamonds. Give these requests separately. Read the [gear and search limits](SURVIVAL.md#searching-for-diamonds) before starting. |
| Crafting | **Craft planks**, **craft sticks**, **craft a crafting table**, **craft torches**. InputX makes missing planks from unstripped logs and missing sticks from planks. Torches also need coal or charcoal. Close inventory, clear the 2×2 grid and keep spare slots free. Check the grid if interrupted. |

## Using your own words

With `./play`, try **Is there a sheep near me?** If the local parser has no match, the **Luna** badge shows when InputX asks for help. Luna can select supported actions, ask for clarification or explain a limitation. InputX checks the whole plan and discards stale replies. The request still needs a visible target and a safe route for guided travel.

For speech, InputX only considers clear, game-related transcripts for this fallback. If it misses your words, try **Super + F9** to type the request. For local commands only, use `./inputx --voice`.

## Combining commands

Use **then** between up to five supported steps. You can type longer requests with **Super + F9**. Try **look at that tree then walk to it**, **walk to that house then go inside**, **craft planks then make a crafting table** or **open inventory then close it**. Ask status questions separately.

For a separate follow-up, try **find the nearest sheep**, pause for the result, then say **walk to it**. You can also say **face it** or **where is it?** after locating a tree or farm animal. InputX checks the original target again. It forgets the reference after 20 seconds, a different command, stopping, losing focus or changing worlds. Name the target explicitly for mining or other interactions.

InputX checks the entire instruction before starting. It reads the game again between steps and checks ingredients before a run of crafting recipes. The first failure ends the request. Completed actions stay in the world. Say **stop** by itself while listening or press **Ctrl + Shift + F10** at any time. The usual 90-second limit extends by 60 seconds for staircase digging or gathering cobblestone. Returning to the surface allows extra time for a long climb.

## Terrain and limits

Target selection uses loaded, visible blocks within the effective render distance (up to 160 blocks at 10 chunks). For trees, doors and chests, InputX considers up to 160 visible candidates per scan. It favors targets near the crosshair and reserves space for the nearest trees. **That tree** favors direct aim. **Nearest tree** uses distance from your feet to the trunk base, including elevation. A selected target stays fixed throughout the approach.

The companion refreshes a 21 × 21 local map as you move. InputX uses A* for selected ground, solid blocks, trees, ordinary chests and wooden doors. For a house, Luna identifies the building and InputX matches its entrance to a visible door. A single house approach without a matching door can use the older level-ground visual controller. A sequence that needs an entrance stops if InputX cannot identify one.

InputX checks headroom and the width of the player, combines clear straight stretches and looks for a detour when a route changes. It can use straight stairs, slabs and one-block rises or descents with clear landing space. It walks on supported snow layers and can coast on ordinary, packed or blue ice when a wide, level stopping area is available. Powder snow, frosted ice and jumps onto ice are blocked. Keep still while it moves. Losing the target, changing focus or stalling stops movement. Direct timed controls like **walk forward** do not plan routes.

Navigation cannot cross arbitrary gaps, swim, bridge or dig through obstacles. The inventory handles four basic recipes. At a crafting table, InputX can also make wooden and stone pickaxes and axes, plus iron pickaxes.

## Setup on another Arch machine

1. Use a regular x86-64 Wayland session with Hyprland's Lua API, Python with Pillow, rofi, grim, Lua, Quickshell, PipeWire, WirePlumber, SpeexDSP and a JDK supporting Java 25. The WebRTC fallback needs `webrtc-audio-processing-1`.
2. Create a MultiMC instance named **InputX** using Minecraft Java **26.4** with Fabric Loader **0.20.1**. Run it once, then close the game. Check the instance path in `minecraft.toml`. The file reads the game's actual key bindings and camera options. Overrides must match the game.
3. Run `./fabric/build`. Add `.local/InputX-26.4.jar` to that instance's **Loader mods**. Replace any older InputX jar and restart Minecraft and InputX. Use companion 1.8.2 for close-range mining, block feedback, exposed ore checks, tools and furnace support. The build reads the local MultiMC libraries and packages only InputX code. Set `MULTIMC_ROOT` if your libraries are elsewhere.
4. Run `./inputx --setup-cv` and `./inputx --setup-voice`. The speech setup installs Vosk, Silero, [Parakeet TDT](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/offline-transducer/nemo-transducer-models.html) and [TitaNet Small](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models). The Parakeet download is 482 MB. Run `./inputx --check` to check the desktop, controls and microphone source. `tests/mic-check` checks the source without listening.
5. For Luna, set `OPENAI_API_KEY` through the environment or a private `.env` in the project directory with permissions 600. Start with `./play`. For offline speech and Fabric commands only, run `./inputx --voice`. For typed local controls, run `./inputx`.

## Live Minecraft signals

While Minecraft has focus, the overlay shows the local speech transcript and the outcome or reason a command stopped. The overlay keeps no transcript file. **Local** and **Luna** indicate who is handling the current stage. During longer Luna stages the badge shows elapsed seconds.

Point at a nearby block and ask **what is that block?** The overlay shows the block name and distance next to the crosshair icon. A warning takes priority over the held item. The strip disappears after 1.8 seconds without a fresh sample, including during longer requests. The microphone and command display work independently.

Guided travel can show an arrow and the horizontal distance to the selected block. The arrow points toward the goal even while the route takes a detour. For a house, the goal can be its wooden door. The Fabric mod can draw a temporary action panel, brackets around a target and a [dotted trail to upcoming waypoints](SURVIVAL.md#reading-the-markers).

**What is that block?** checks the normal hit first, then looks for a visible solid block farther along the crosshair. **What am I looking at?** asks Luna to describe the wider scene and needs vision enabled. **What is ahead?** samples only the next three blocks along the center of your heading. A clear sample can miss gaps at the edges or moving creatures. **What is nearby?** reports up to four visible creatures within twelve blocks. Crowds may hide others.

The mod supplies JSON over the existing private socket. InputX writes one owner-only snapshot to `.local/minecraft.json` at most five times a second as observations arrive. The file is replaced atomically and removed when you stop, lose game focus, open inventory through InputX or exit normally. A crash can leave an old file. Check `sampledAtMs` before displaying it. The controller uses fresh socket replies directly.

| Snapshot field | Meaning |
| --- | --- |
| `sampledAtMs`, `tick` | Unix time in milliseconds and the companion's client tick counter. |
| `signals.schema` | Version 1. |
| Player | Health, food, armor, air, fire and fluid flags, grounded, flying, sprinting, crouching, horizontal speed in blocks per second and compass bearing. |
| World | Dimension ID, overworld time in ticks and weather. |
| Hand | Hotbar slot 1–9, held item ID, stack count and optional durability. |
| `signals.supplies` | Totals for logs, planks, sticks, cobblestone, torches and free slots. The display receives counts without individual inventory slots. |
| Scene | `crosshair` gives a block or entity ID and distance, or null. `ahead` gives terrain kind, block ID and distance. `entities` lists creature IDs, distances and screen sides. Distances use blocks. |
| Optional route fields | A focused terrain sample can include `goal` with the block ID, horizontal distance, direction and relative angle. A landmark scan can include `landmarks` with up to four visible wooden doors or chests, their distances, relative angles and door states. Positive angles are to the right. |

## Privacy and tests

InputX keeps home coordinates in `.local/homes/`, mining routes in `.local/mines/`, picture goals in `.local/goals/` and diamond search progress in `.local/diamonds/`. These local records are separate for each save and dimension and persist after stopping. The [Survival guide](SURVIVAL.md) explains how to use them.

Speech recognition and noise filtering run locally. Vosk listens for commands and immediate stops. Parakeet reads the whole utterance with an open vocabulary. Older installations without Parakeet can still use the previous local fallback. No microphone audio is uploaded or saved. `./play` enables `--vision`. Eligible navigation text can go to Luna Decisions. Unmatched typed requests and eligible game-related transcripts can go to Luna Responses as text only. The response schema limits plans to predefined actions. InputX never runs model-generated shell commands or raw controls. API calls can incur charges.

Visual tasks can separately send selected Minecraft frames to Luna Responses and Decisions. When signals are available, these image requests also include the held item, bearing, weather, movement and hazard flags, crosshair, terrain ahead and visible creatures. Scene descriptions and visual checks for doors, houses and chests can include the limited landmark list. The summary omits world coordinates, route goals, names, chat, remaining inventory and vital stats. Anything visible in an image can still appear in that image. InputX checks the view and game state again after a response. The latest debug preview is in `.local/preview.png`.

Run `.venv/bin/python -m unittest discover` and `lua tests/guard.lua` for offline checks. Some speech tests need the optional synthetic voice fixture in `tests/voice-fixture`. Desktop QA scripts are opt-in and may control Minecraft, save local test videos or use paid APIs. Keep recordings, models, game files and keys outside Git.

Run `./fabric/build --test` for headless terrain, excavation, workbench and HUD tests against the installed game libraries. Preview the overlay with simulated readings and run its tests using Qt 6 on Arch.

```sh
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software qml6 tests/overlay-preview.qml
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software /usr/lib/qt6/bin/qmltestrunner -input tests/tst_voicepanel.qml
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software /usr/lib/qt6/bin/qmltestrunner -input tests/tst_pictures.qml
```

The preview is saved to `.local/overlay-preview.png`.
