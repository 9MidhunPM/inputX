# Playing Survival with InputX

Use the [InputX 1.6.0 setup](START.md#setup-on-another-arch-machine) in a private Survival world. Start in first person on dry ground with the HUD visible. Leave several inventory slots free and empty your offhand. These commands work offline with `./inputx --voice`. For [more flexible phrasing through Luna](START.md#using-your-own-words), use `./play`.

Press **Super + Shift + [** to arm, then **Super + Shift + ]** to listen. Give one request at a time, or press **Super + F9** to type. **Ctrl + Shift + F10** releases controls and disarms. Completed changes stay in the world.

## From a tree to stone tools

Start with **walk to that tree**. Aim at one visible trunk. You can combine requests, for example **collect some wood from that tree then pick it up** or **craft a crafting table then place it**. Give longer instructions separately if a connecting word is hard to recognize.

| Step | Say or type | What to expect |
| --- | --- | --- |
| 1 | **Mark home** | Stand still where you want to return. Marking again replaces the previous spot in this dimension. |
| 2 | **Mine that tree** or **collect some wood from that tree** | Aim at one visible trunk. Say **mine the closest tree** to choose by distance. InputX can clear low leaves or grass, collect up to six logs from that trunk and check your inventory. |
| 3 | **Pick up all the wood** | Use this if logs remain on the ground. It looks for reachable loose logs within eight blocks of where you start. |
| 4 | **Craft a crafting table then place it** | Start with a clear inventory crafting grid. Aim at a clear top face nearby. If needed, InputX looks for suitable nearby ground. |
| 5 | **Make a pickaxe** | Stay within reach of the table. InputX opens it, makes missing planks and sticks, crafts a wooden pickaxe and closes the table. Three unstripped logs cover the table and pickaxe from scratch. |
| 6 | **Mine a staircase down** | Start outdoors in the Overworld on a full block with headroom, two clear blocks ahead and one behind. The shorter `mine down` does the same thing. InputX digs forward and down, stopping after reaching stone or descending two levels. |
| 7 | **Collect twelve cobblestone** | Choose a minimum inventory total from 1 to 16. Existing cobblestone counts. The staircase has an eight-level limit, so the requested total may be out of reach. |
| 8 | **Get back to the surface** | Stand on the recorded staircase. InputX rechecks each landing and retraces the steps to the entrance. |
| 9 | **Craft a stone pickaxe and a stone axe** | Return within reach of the table. The pair needs six cobblestone and four sticks. InputX can make missing sticks from wood. |
| 10 | **Collect more wood with that axe** | Face another trunk. Keep an axe in your inventory and room for the logs. |
| 11 | **Take me back home** | InputX walks toward the saved spot and checks the terrain as it goes. A blocked route or changed floor can stop the trip. |

If your hotbar fills up, InputX can swap a tool or crafting table into a slot holding ordinary leaf litter, dirt or cobblestone. The stack goes into the item's old slot. InputX verifies both slots before selecting the item.

## Reading the markers

The lower-left Minecraft panel shows the action and step. Mint brackets mark a selected point when it is on screen. Direction and distance help you follow a point outside the view. On a return trip, the marker can indicate the next waypoint. The desktop overlay shows the microphone state, current command, warnings and result.

## Farm animals

Type **find the nearest sheep** for direction and distance. **Face that sheep** turns toward the animal you aim at. Say **walk to that sheep** or type **walk to the nearest sheep** to approach one animal until it is within reach. You can also name a cow, pig or chicken. These commands use animals Minecraft renders in your current view, even beyond twelve blocks. They never interact with the animal. Losing sight of the selected animal stops the approach.

Say **kill an animal** once, or use **kill that animal** or **kill a animal**. Give it as a standalone command. Speak all three words distinctly or use **Super + F9** to type it.

Aim at one isolated adult cow, pig, sheep or chicken within reach. For this separate command, InputX can also approach a single eligible animal visible within twelve blocks. If several are visible, point directly at one within reach. Named, leashed, saddled and baby animals are excluded.

InputX follows the same animal as it moves, rechecks the route and aims again before each hit. It pauses movement if the animal slips out of view and briefly looks for that same animal. It reports success only when Minecraft confirms death. Losing the target, blocked terrain, a changed item or stalled progress can end the command early. Say **stop** or press **Ctrl + Shift + F10** to interrupt.

## If a command stops

- **Crafting**. Check your materials and clear the grid and cursor. Point at one table if several are nearby. Use **close the crafting table** if InputX left it open.
- **Mining**. After an interruption, re-arm on the recorded steps and say **get back to the surface**. If the path changed, check the obstruction before continuing.

Home coordinates and the staircase record stay on this computer in `.local/homes/` and `.local/mines/`, keyed by save and dimension. They survive disarming and restarts. A confirmed return to the surface clears the mine record. The recent walking trail lasts only while armed.
