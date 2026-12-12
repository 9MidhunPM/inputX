# InputX

Control Minecraft Java with picture buttons, local English speech or a floating command bar on Arch Linux and Hyprland. The InputX 1.7.1 Fabric client companion targets Minecraft 26.4 in a private, single-player world.

Run `./play` after [setting up the instance](START.md). Focus Minecraft in first person. Press **Super + Shift + [** to arm and **Super + Shift + ]** to listen. Try **jump**, **face that tree**, then **walk to that tree**. **Ctrl + Shift + F10** releases controls and disarms.

For touch, tap **Arm InputX** in the lower-left dock, then **Actions** → **Jump**. **Super + F8** opens the same [picture menu](START.md#picture-controls) while armed. Run `./inputx --pictures` for offline picture and typed controls without loading speech.

Try **Goals** → **First pickaxe** → **Guide me** for the next step. **Help me** performs one step. **Do it** can work through several, checking the game after each. [Saved goals](SURVIVAL.md#saved-goals) let you pick up where you left off.

Try **move forward for three seconds** on clear ground. While the overlay says **Stop only**, InputX listens locally for **stop** and discards other speech.

Aim at clear ground and say **walk there**. You can also point at a visible solid block in render distance and say **what is that block?** or **walk to that block**. InputX plans a route across the nearby terrain and checks each movement against fresh game observations. It can detour, use stairs, jump up one block and step down onto a clear landing.

Press **Super + F9** and type **find the nearest sheep** to get its direction and distance without moving. **Face that sheep** turns toward it. **Walk to that sheep** approaches it. For wood, aim at a trunk and say **mine that tree**, or type **mine the closest birch tree**. The [Survival guide](SURVIVAL.md) covers gathering logs, making tools, mining a shallow staircase and returning home.

Try **look at that tree then walk to it**, **walk to that house then go inside**, or **craft planks then make a crafting table**. Give up to five steps in one request. The overlay shows the active step. The house command needs Luna and one visible wooden entrance.

With the updated Fabric mod, the overlay shows health, the crosshair target and warnings about terrain ahead. Ask **what is nearby?** or **what am I holding?** for a local answer. The latest [Minecraft signals](START.md#live-minecraft-signals) are available in `.local/minecraft.json` while armed.

Speech recognition runs on your computer. With `./play`, familiar controls run locally. If InputX doesn't recognize a request, it can send the typed text or a high-confidence Minecraft transcript to Luna for interpretation. Visual requests can also send selected game frames and a limited scene summary. Use `./inputx --voice` to keep everything offline.

[Setup, controls, privacy and limitations](START.md)
