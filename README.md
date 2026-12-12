# InputX

Control Minecraft Java with local English speech or a floating command bar on Arch Linux and Hyprland. The InputX Fabric client companion targets Minecraft 26.4 in a private, single-player world.

Run `./play` after [setting up the instance](START.md). Focus Minecraft in first person. Press **Super + Shift + [** to arm and **Super + Shift + ]** to listen. Try **jump**, **face that tree**, then **walk to that tree**. **Ctrl + Shift + F10** releases controls and disarms.

Try **move forward for three seconds** on clear ground. While the overlay says **Stop only**, InputX listens locally for **stop** and discards other speech.

Aim at clear ground and say **walk there**. With Fabric companion 1.5.0 you can also point at a visible solid block in render distance and say **what is that block?** or **walk to that block**. InputX plans a route across the nearby terrain and checks each movement against fresh game observations. It can detour, use stairs, jump up one block and step down onto a clear landing.

The [Survival guide](SURVIVAL.md) walks through marking home, gathering logs, making tools at a crafting table, mining a shallow staircase and getting back to the surface with the 1.5 companion.

Try **look at that tree then walk to it**, **walk to that house then go inside**, or **craft planks then make a crafting table**. Give up to five steps in one request. The overlay shows the active step. The house command needs Luna and one visible wooden entrance.

With the updated Fabric mod, the overlay shows health, the crosshair target and warnings about terrain ahead. Ask **what is nearby?** or **what am I holding?** for a local answer. The latest [Minecraft signals](START.md#live-minecraft-signals) are available in `.local/minecraft.json` while armed.

Speech recognition runs on your computer. Complex navigation and visual requests can send command text, selected game frames and a limited scene summary to Luna. Use `./inputx --voice` to keep everything offline.

[Setup, controls, privacy and limitations](START.md)
