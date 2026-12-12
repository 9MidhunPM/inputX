# Playing Survival with InputX

Use the [InputX 1.8.2 setup](START.md#setup-on-another-arch-machine) in a private Survival world. Start in first person on dry ground with the HUD visible. Leave several inventory slots free and empty your offhand. These commands work offline with `./inputx --voice` or `./inputx --pictures`. For [more flexible phrasing through Luna](START.md#using-your-own-words), use `./play`.

Focus Minecraft and give a command. Use **Super + F9** to type or **Super + Shift + ]** to listen in voice mode. Give one request at a time. **Ctrl + Shift + F10** releases controls and turns the microphone off. Completed changes stay in the world.

## Saved goals

Close your inventory and workbench. Tap **Actions** → **Goals** in the dock. **Super + F8** opens the same menu. Choose **First pickaxe**, **Collect wood**, **Return home** or **Survival kit**.

| Choice | What happens |
| --- | --- |
| **Guide me** | Save the goal and show the next step. You keep control. |
| **Help me** | Perform one step. This can include walking to and harvesting a tree. |
| **Do it** | Confirm with **Yes, do it** to attempt up to ten steps. InputX checks each result and harvests at most one tree per request. |

Try typing **make my first pickaxe** for guidance. The shorter **make a pickaxe** immediately tries to use a nearby table. **First pickaxe** counts any pickaxe you already have. **Survival kit** aims for four spare planks, four sticks and a crafting table. **Collect wood** checks for an increase in logs. **Return home** needs a spot you saved with **mark home**.

InputX checks supplies, table placement or arrival against fresh game observations after each action. If a step fails, check your surroundings and inventory. Open **Goals** → **My progress** and tap **Continue task** to attempt one step of a picture goal. Spoken or typed **continue my task** can also resume a newer diamond search.

Progress survives restarts in `.local/goals/`. Selecting a different goal and help level replaces the current goal for that save and dimension. Nothing resumes automatically.

## From a tree to stone tools

Start with **walk to that tree**. Aim at one visible trunk. You can combine requests, for example **collect some wood from that tree then pick it up** or **craft a crafting table then place it**. Give longer instructions separately if a connecting word is hard to recognize.

For a particular wood type, type **find the nearest birch then walk to it** or choose **Move** → **Trees** → **Birch** in the picture menu. The species filter applies before distance. Oak, dark oak and pale oak are distinct. If the selected tree disappears, choose again.

| Step | Say or type | What to expect |
| --- | --- | --- |
| 1 | **Mark home** | Stand still where you want to return. Marking again replaces the previous spot in this dimension. |
| 2 | **Mine that tree** or **collect some wood from that tree** | Aim at one visible trunk. Say **mine the closest tree** to choose by distance. InputX can clear low leaves or grass, collect up to six logs from that trunk and check your inventory. |
| 3 | **Pick up all the wood** | Use this if logs remain on the ground. It looks for reachable loose logs within eight blocks of where you start. |
| 4 | **Craft a crafting table then place it** | Start with a clear inventory crafting grid. Aim at a clear top face nearby. If needed, InputX looks for suitable nearby ground. |
| 5 | **Make a pickaxe** | Stay within reach of the table. InputX opens it, makes missing planks and sticks, crafts a wooden pickaxe and closes the table. Three unstripped logs cover the table and pickaxe from scratch. |
| 6 | **Dig down** | Stand on solid ground in the Survival Overworld. InputX checks nearby openings and can move up to two blocks to start, turn around obstacles and make a landing. **Mine down** and **mine a staircase down** also work. One request stops after reaching stone or descending two levels. Soil can be cleared by hand. Rock and cobblestone collection need a pickaxe. |
| 7 | **Collect twelve cobblestone** | Choose a minimum inventory total from 1 to 16. Existing cobblestone counts. Shallow digging and cobblestone collection stop at eight levels below the entrance. |
| 8 | **Get back to the surface** | Stand on the recorded staircase. InputX rechecks each landing and retraces the steps to the entrance. |
| 9 | **Craft a stone pickaxe and a stone axe** | Return within reach of the table. The pair needs six cobblestone and four sticks. InputX can make missing sticks from wood. |
| 10 | **Collect more wood with that axe** | Face another trunk. Keep an axe in your inventory and room for the logs. |
| 11 | **Take me back home** | InputX walks toward the saved spot and checks the terrain as it goes. A blocked route or changed floor can stop the trip. |

If your hotbar fills up, InputX can swap a tool or crafting table into a slot holding ordinary leaf litter, dirt or cobblestone. The stack goes into the item's old slot. InputX verifies both slots before selecting the item.

For a single break, aim at a reachable block and say **mine**. Say **mine the dirt block** to restrict it to soil. **Mine the dirt blocks** checks a short row across the same exposed face, starting with the block under the crosshair. It clears up to three verified soil blocks, including grass blocks, podzol, coarse dirt and rooted dirt. It stays in place, skips other materials and returns the camera to its previous angle after a completed row.

## Searching for diamonds

Start in the Survival Overworld with room for drops. Try **where are the diamonds?** first. This reports exposed diamond ore within reach and in your current first-person view. It leaves the camera and blocks alone. The companion checks clear lines of sight to exposed faces. Hidden ore stays unknown.

| Standalone request | What to expect |
| --- | --- |
| **Keep digging down** | Attempt up to four staircase landings, even past the shallow limit. From an earlier recorded step, InputX rechecks the route as it walks back down to the working end. It stops if diamond ore blocks the next cut. |
| **Get diamonds** | Search for one new diamond. InputX can turn to check walls, collect loose diamonds, dig toward Y = −54 and then tunnel horizontally. Each request lasts up to 20 minutes. A route can include up to 64 level tunnel sections. A search can end without finding diamonds. |
| **Get three diamonds** | Choose 1–8 new diamonds. With two already in your inventory, the target is five. InputX checks the inventory gain after pickup. Keep your starting diamonds with you. |
| **Dig until I have three diamonds** | Set an inventory total. With two already in your inventory, the search needs one more. |

Each step needs two spaces with a solid floor and enough room to jump back up. When blocked, InputX can turn or clear up to two short level sections. It leaves the floor intact while turning, then checks for a new step from the far end. If no downward step is available, **Keep digging down** and **Get diamonds** can follow a verified level passage for up to 16 blocks, checking every two blocks. That limit survives interruptions. Starting in a tight space can involve a short move to a nearby dry tile. If you step off a recorded staircase, rejoin the indicated step before continuing.

Pack spare digging picks and an **iron, diamond or netherite pickaxe** with at least two uses left and no Silk Touch. To make one yourself, type **craft an iron pickaxe** near a table with three iron ingots and two sticks.

If you lack a suitable pick, the search can use your materials to make one. Bring a wooden pickaxe or three cobblestone for a stone pick, spare wood for sticks and a crafting table, and a cold empty furnace or eight more cobblestone. InputX can mine exposed iron, smelt up to three raw iron with coal, charcoal or matching wooden planks, and clear a side alcove for workstations. If it reaches Y = 0 without enough iron in reach, bring three ingots or a suitable pick.

Press **Ctrl + Shift + F10** to release controls and stop listening independently of speech and network requests. Check the furnace or crafting grid after an interruption. Stand on the last landing and ask **what was I doing?** If it reports a diamond search, **continue my task** resumes that search. Repeating the same requested count also resumes an unfinished search. A different count starts a new target from your current inventory.

**Get back to the surface** retraces the saved route to its starting point. Rejoin a recorded step first. Damage, hazards or an altered route can interrupt mining. Dug blocks and placed workstations stay in the world.

## Reading the markers

The lower-left Minecraft panel shows the action and step. Mint brackets mark a selected point when it is on screen. Direction and distance help you follow a point outside the view. On a return trip, the marker can indicate the next waypoint. The desktop overlay shows the microphone state, current command, warnings and result.

The dotted trail previews the next part of a planned route. Mint marks level travel, blue marks height changes and amber briefly signals a new route. An edge arrow points toward an off-screen target. Waypoints update as terrain comes into view. The preview covers only the current local route and disappears when guidance ends.

## Farm animals

Type **find the nearest sheep** for direction and distance. **Face that sheep** turns toward the animal you aim at. Say **walk to that sheep** or type **walk to the nearest sheep** to approach one animal until it is within reach. You can also name a cow, pig or chicken. These commands use animals Minecraft renders in your current view, even beyond twelve blocks. They never interact with the animal. Losing sight of the selected animal stops the approach.

Say **kill an animal** once, or use **kill that animal** or **kill a animal**. Give it as a standalone command. Speak all three words distinctly or use **Super + F9** to type it.

Aim at one isolated adult cow, pig, sheep or chicken within reach. For this separate command, InputX can also approach a single eligible animal visible within twelve blocks. If several are visible, point directly at one within reach. Named, leashed, saddled and baby animals are excluded.

InputX follows the same animal as it moves, rechecks the route and aims again before each hit. It pauses movement if the animal slips out of view and briefly looks for that same animal. It reports success only when Minecraft confirms death. Losing the target, blocked terrain, a changed item or stalled progress can end the command early. Say **stop** or press **Ctrl + Shift + F10** to interrupt.

## If a command stops

- **Crafting**. Check your materials and clear the grid and cursor. Point at one table if several are nearby. Use **close the crafting table** if InputX left it open.
- **Mining**. After an interruption, stand on the recorded steps and say **get back to the surface**. If the path changed, check the obstruction before continuing.

Home coordinates and the staircase record stay on this computer in `.local/homes/` and `.local/mines/`, keyed by save and dimension. They survive stops and restarts. A confirmed return to the surface clears the mine record. The recent walking trail clears on stop or focus loss.
