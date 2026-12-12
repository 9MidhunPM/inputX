# InputX on Hyprland

## Play

Open the **InputX** instance in MultiMC, enter a private single-player world and use first person with the HUD visible. Run `./play` as your desktop user and focus Minecraft. The overlay starts disarmed with the mic off.

| Shortcut | Action |
| --- | --- |
| **Super + Shift + [** | Arm the selected game or disarm it. InputX can resume a recognized vanilla pause menu. |
| **Super + Shift + ]** | Toggle hands-free listening. Wait for **Mic on**, say one command, then pause. |
| **Super + F9** | Type a command into rofi. Press Enter to run it or Escape to dismiss it. This mutes the mic. |
| **Ctrl + Shift + F10** | Emergency stop. Releases owned keys and disarms independently of speech and network requests. |

Say **stop** to interrupt while listening. Use the emergency shortcut for an immediate stop. Focus loss disarms InputX. To quit, press Ctrl+C in the launching terminal. Shortcuts exist only while InputX is running. The old GPT-Live switch is disabled.

## What to try

| Goal | Examples and limits |
| --- | --- |
| Movement | **Jump**, **walk forward for two seconds**, **move backwards**, **sidestep left**, **turn around**, **turn right thirty degrees**, **look up**, **look down**. Timed walks last at most ten seconds. |
| Trees | **Find a tree**, **face that tree**, **walk to that tree**, **stop near that tree and look up**. Start on flat, dry ground with one trunk visible. Low leaves increase the stopping distance. |
| See and navigate | **What am I looking at?**, **walk until you reach that house**, **look towards the water**, **approach that chest**, **walk to the door and open it**, **follow the visible path**. Aim near one target. Use a short, straight, level route. |
| Doorways | **Open the door**, **enter the house**, **take me back outside**. Stand near a visible wooden door. Leave an empty hotbar slot and an empty offhand for opening. Entry memory lasts only while armed. |
| Inventory | **Open inventory**, **close inventory**, **select slot nine**, **equip a sapling**, **plant a tree**. Planting needs an existing sapling, suitable ground and a free slot if the sapling is outside the hotbar. |
| Building | **Place a block** uses a held building block on a clear top face. **Break that block** targets one reachable, supported block away from your feet. Unsafe or uncertain blocks are refused. |
| Crafting | **Craft planks**, **craft sticks**, **craft a crafting table**, **craft torches**. One batch uses the actual 2×2 inventory grid. Close inventory, clear the grid and have ingredients and a free slot. Check the grid if interrupted. |

Keep still during an instruction. If a target disappears, the game loses focus or progress stalls, the controller stops. Complex terrain, long trips, arbitrary sequences and full-game voice play remain unsupported.

## Setup on another Arch machine

1. Use a regular x86-64 Wayland session with Hyprland's Lua API, Python with Pillow, rofi, grim, Lua, Quickshell, PipeWire, WirePlumber, SpeexDSP and a JDK supporting Java 25. The WebRTC fallback needs `webrtc-audio-processing-1`.
2. Create a MultiMC instance named **InputX** using Minecraft Java **26.4** with Fabric Loader **0.20.1**. Run it once, then close the game. Check the instance path in `minecraft.toml`. The file reads the game's actual key bindings and camera options. Overrides must match the game.
3. Run `./fabric/build`. Add `.local/InputX-26.4.jar` to that instance's **Loader mods** and restart Minecraft. The build reads the local MultiMC libraries and packages only InputX code. Set `MULTIMC_ROOT` if your libraries are elsewhere.
4. Run `./inputx --setup-cv` and `./inputx --setup-voice`. The second command installs local Vosk and Silero detection. Run `./inputx --check` to check the desktop, controls and microphone source. `tests/mic-check` checks the source without listening. `tests/mic-trial` prompts you to speak twice for a local 14-second diagnostic with no game input.
5. For Luna, set `OPENAI_API_KEY` through the environment or a private `.env` in the project directory with permissions 600. Start with `./play`. For offline speech and Fabric commands only, run `./inputx --voice`. For typed local controls, run `./inputx`.

## Privacy and tests

Speech recognition and noise filtering run locally. No microphone audio is uploaded or saved. With vision enabled, eligible navigation text can go to Luna Decisions. Visual requests can send selected Minecraft frames to Luna Responses and Decisions and incur API charges. InputX checks the view again after a response. The model cannot send shell commands or raw input. The latest debug preview is in `.local/preview.png`.

Run `.venv/bin/python -m unittest discover` and `lua tests/guard.lua` for offline checks. Some speech tests need the optional synthetic voice fixture in `tests/voice-fixture`. Desktop QA scripts are opt-in and may control Minecraft, save local test videos or use paid APIs. Keep recordings, models, game files and keys outside Git.
