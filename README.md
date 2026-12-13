# InputX

Control Minecraft Java with picture buttons, local English speech or a floating command bar on Arch Linux and Hyprland. The InputX 1.8.5 Fabric client companion targets Minecraft 26.4 in a private, single-player world.

**CogniCraft 2026** · After [setup](START.md), open the game and run `./demo` for offline picture controls. Tap **Actions** to begin. The [90-second walkthrough](DEMO.md) starts with empty hands and includes a tested Survival seed, gathering wood, crafting and getting home. Run `./demo --rehearse` for simulated game and phone checks without touching Minecraft.

For the [phone controller](COMPANION.md), run **`./demo --companion`** on a configured laptop or append the published HTTPS origin. Pair privately, then press **Super + Shift + [** in the focused game. **Ctrl + Shift + F10** stops the desktop controller independently of the phone.

Run `./play` after [setting up the instance](START.md). Focus Minecraft in first person. Press **Super + F9**, type **jump** and press Enter. InputX is ready for your first command with the mic off.

For [one session with Luna deciding every typed and spoken request](START.md#try-luna-on-every-request), run **`./play --luna`**. Even **jump** goes to OpenAI. Recognition stays on the laptop, Stop works locally and ordinary play resumes when you restart without the flag.

For voice, hold **[** and **]** together, say **turn left** while **Push to talk** is visible, then release either key. **Super + Shift + ]** toggles hands-free listening. **Ctrl + Shift + F10** or losing game focus cancels the task, releases controls and stops listening. Focus Minecraft and give a fresh command to play again.

For touch, tap **Actions** → **Jump** in the lower-left dock. **Super + F8** opens the same [picture menu](START.md#picture-controls). Run `./inputx --pictures` for offline picture and typed controls without loading speech.

Try **Goals** → **First pickaxe** → **Guide me** for the next step. **Help me** performs one step. **Do it** can work through several, checking the game after each. [Saved goals](SURVIVAL.md#saved-goals) let you pick up where you left off.

With `./play`, you can [ask for an outcome in your own words](START.md#using-your-own-words). Try **Can we craft a pickaxe yet?** to check your supplies without using them. **I need something to mine stone with** can start the first pickaxe goal, including gathering logs and placing a table. **Where did we leave off?** reads your progress. Luna chooses a tool and InputX checks the game locally before acting.

Try **move forward for three seconds** on clear ground. While the overlay says **Stop only**, InputX listens locally for **stop** and discards other speech.

Run `./inputx --enroll-voice` once to teach [voice focus](START.md#voice-focus) your voice. Try `./inputx --test-voice` to see what the local models hear without controlling the game. Say **turn left**, **turn right**, **look down**, or **look straight ahead**. With voice focus on, you can also say **left** or **right**.

If hands-free voice misses a word, use push-to-talk for one request. It skips voice matching, so speak without others talking over you. To pause matching for this session, type `standard mic` with **Super + F9**. Type `voice focus on` to switch back.

InputX understands near misses. A misheard word that sounds like a game word, such as **collect word** or **mind that lock**, runs as **collect wood** or **mine that block**. Typos in the command bar, such as **trun left** or **craft a pikaxe**, are corrected. Mining, crafting, attacking and saving home still need both local recognizers to agree, and **don't** always cancels.

Point at a reachable block and say **mine**, even at point-blank range. Say **break this crafting table** to require a table under the crosshair. InputX protects containers, hazards and the block supporting you. **Mine the dirt blocks** clears a row of up to three soil blocks within reach. **Dig down** makes a shallow staircase in Survival. Say **show details** for food, armor, air, equipment, supplies, time and weather. Say **hide details** to collapse it.

**Get some cobblestone** or **mine cobblestone** asks for six new pieces. In Survival, InputX can gather wood, craft a pickaxe and dig toward stone, checking actual pickups. For a short staircase, say **mine down**. To choose its depth, say **dig down two blocks**. **Get back to the surface** retraces the steps. See [gathering cobblestone](SURVIVAL.md#gathering-cobblestone) for amounts, follow-ups and limits.

**Where are the diamonds?** checks for exposed ore in your current view and within reach. **Keep digging down** attempts up to four staircase landings. **Get diamonds** starts a [longer search for one new diamond](SURVIVAL.md#searching-for-diamonds) that can spend supplies and change the world. **Ctrl + Shift + F10** stops InputX independently of the mic and network.

Aim at clear ground and say **walk there**. You can also point at a visible solid block in render distance and say **what is that block?** or **walk to that block**. InputX plans a route across the nearby terrain and checks each movement against fresh game observations. It can detour, use stairs, jump up one block and step down onto a clear landing.

Press **Super + F9** and type **find the nearest sheep** to get its direction and distance without moving. **Face that sheep** turns toward it. **Walk to that sheep** approaches it. For wood, aim at a trunk and say **mine that tree**, or type **mine the closest birch tree**. The [Survival guide](SURVIVAL.md) covers gathering logs, making tools, mining a shallow staircase and returning home.

Try **look at that tree then walk to it**, **walk to that house then go inside**, or **craft planks then make a crafting table**. Give up to five steps in one request. For a separate follow-up, say **find the nearest sheep**, then say **walk to it** within 20 seconds. The overlay shows the active step. The house command needs Luna and one visible wooden entrance.

While Minecraft has focus, the overlay shows what local speech recognition heard and the result or reason a request stopped. The overlay saves no transcript. Ask **what is nearby?** or **what am I holding?** for a local answer. The latest [Minecraft signals](START.md#live-minecraft-signals) are available in `.local/minecraft.json` during play.

Speech recognition runs on your computer. With `./play`, familiar controls run locally. If InputX doesn't recognize a request, it can send the typed text or a high-confidence Minecraft transcript to Luna for interpretation. Visual requests can also send selected game frames and a limited scene summary. Use `./inputx --voice` to keep everything offline.

[Setup, controls, privacy and limitations](START.md)
