# InputX Companion for Linux

Use a phone to choose a small set of actions in the focused, private Minecraft Java world. The laptop keeps control of arming and movement. **Ctrl + Shift + F10** releases InputX controls and ends the pairing locally, including when the network is down.

## Start on the configured laptop

```sh
./demo --companion
```

Keep Minecraft open in a private single-player world. Close any other InputX launcher with **Ctrl + C** in its terminal before starting Companion.

1. **Save home once in this world.** If you need a marker, type `local` and press **Enter** at the initial prompt. On dry ground in Minecraft, use **Super + F9** and enter `mark home`. Wait for confirmation. Return to the terminal, type `pair` and press **Enter**. If home is already marked, skip this step.
2. **Connect.** On the private laptop screen press **Enter**, scan the code and tap **Connect**. Wait for **Phone paired** before switching windows.
3. **Arm locally.** In first-person gameplay, aim at the tree and press **Super + Shift + [**. The phone cannot perform this step.
4. **Try the route.** When the phone shows **Ready**, select **What’s ahead? → Send**, then **Visit tree → Send**, then **Go home → Send**. Wait for the result and **Ready** between choices. Keep your hands off the mouse and movement keys during a walk. The website's practice and copy controls cannot move your character.

**Stop before closing your phone tab.** In a hosted test, the server still reported a paired phone 6.5 seconds after its last status poll. Press **Ctrl + Shift + F10** on the laptop if the phone becomes unavailable.

## Check the published backend without controlling the game

```sh
./inputx --check-companion
```

This creates two temporary test roles, exercises all seven HTTPS endpoints, confirms the six button choices and checks that Stop preempts a busy command. It requests revocation in a cleanup step. It cannot join another session, arm Minecraft or send input. A result here proves the relay contract only. The check works alongside a running local launcher.

For another deployment, pass a clean HTTPS origin after either option. A supplied origin takes precedence over the configured one. To configure a fresh checkout, save just the public origin on one line in `.local/companion-origin`, owned by your account with mode 600. The file is ignored by Git. Do not put a pairing link or account credential there. Ordinary startup never loads it.

## Rehearse without the website or Minecraft

From the InputX directory, run the simulated visit and return.

```sh
.venv/bin/python -m unittest -v tests.test_phone_game.Gameplay.test_phone_ahead_tree_then_home
```

The test supplies a local home marker, private-world observations and a simulated compositor. It uses the actual InputX parser, Fabric bridge, walking planner, movement loop and arrival checks. An in-memory phone asks **What’s ahead?**, visits the selected tree, returns home and checks the other choices. No keyboard, mic, desktop capture, live API or listening port is involved.

For the rest of the offline checks, run these commands.

```sh
.venv/bin/python -m unittest -v tests.test_phone_contract tests.test_phone_api tests.test_phone_link tests.test_phone_game tests.test_phone_startup tests.test_phone_check tests.test_phone_protocol
lua tests/phone_guard.lua
lua tests/guard.lua
```

The server-contract tests simulate two phones racing to redeem one invitation and concurrent polls for one command. The broader `./demo --rehearse` also covers picture controls and gameplay scenarios.

To exercise the actual HTTPS host with the mock relay, run the following test. It pairs, checks ahead, walks to the tree, returns home and stops. It uses a temporary OpenSSL certificate and unnamed local socket pairs. It opens no port and needs no network. A separate OpenCV check decodes the QR rendered for an 80×24 terminal.

```sh
.venv/bin/python -m unittest -v tests.test_phone_api.Wire.test_verified_https_host_and_mock_phone_walk_to_tree_then_return_home
```

## Prepare the laptop

1. Use the existing [InputX setup](START.md) with the Fabric client companion. Enter a private, single-player test world. Stay in first person with the hotbar visible. Close menus and stop moving.
2. If normal local InputX is already running, stand on dry ground near a visible tree. Press **Super + F9**, enter `mark home`, and wait for the home-saved confirmation. Verify that the way to the tree and back is clear. You can also use the `local` step above at Companion startup.
3. Stop any existing launcher with **Ctrl + C** in its terminal. Only one InputX guard can run at a time. Keep Minecraft open.
4. Turn off projection, screen sharing, terminal logging and display mirroring. Use a private laptop terminal. The QR encoder uses the installed local `libqrencode` library. If the encoder is unavailable or the QR is too large for the terminal, the one-use link appears there temporarily.

## Launch and pair

Replace `MY-PUBLISHED-HOST` with the host Manus provides. Use a bare HTTPS origin. A port is allowed. Paths, queries, fragments and embedded credentials are refused.

```sh
./inputx --companion https://MY-PUBLISHED-HOST
```

For the local overlay and normal voice controls after phone mode ends, use the following launch command on a laptop with voice already installed.

```sh
./inputx --voice --companion https://MY-PUBLISHED-HOST
```

1. Press **Enter** in the private terminal to request a fresh session. InputX checks the connection with a disarmed heartbeat before revealing the QR. The invitation expires **60 seconds after session creation**, so scan it promptly. Leave the terminal focused and tap **Connect** on the phone. The QR clears when paired, cancelled or expired. If you see a text link, enlarge the terminal before your next launch to give the QR more room.
2. Wait for **Phone paired**. Only now focus Minecraft, close any menus, aim at the tree and press **Super + Shift + [** on the laptop. The phone cannot select the game, enable the mic or arm it. A valid Fabric connection and local game check are required.
3. Wait for **Companion armed** and the phone’s ready state. Speech stays off throughout phone control. Choose one action at a time. Wait for a real completion before choosing another. You can aim between choices. Moving the camera during a walk takes back control and ends the pairing. If InputX cannot verify a home in this world, stop, save home using the local controls, then pair again.

| Phone button | Action | Local command |
| --- | --- | --- |
| What’s ahead? | `AHEAD` | `what is ahead` |
| Identify block | `IDENTIFY` | `what is that block` |
| Visit tree | `TREE` | `walk to that tree` |
| Walk there | `SPOT` | `walk there` |
| Go home | `HOME` | `take me back home` |
| Stop | `STOP` | `stop` through the cancellation path |

For the first live test, the laptop owner must arm the game personally. Use **What’s ahead?** first. Confirm the answer without movement. Next use **Visit tree**, wait until InputX stops near the selected trunk, then use **Go home**. Verify arrival at the marked spot. Aimed actions use the laptop view. No species selection or coordinates come from the phone.

## Stop, disconnect and roll back

- **Ctrl + Shift + F10** is the independent local emergency stop. The phone’s Stop button depends on connectivity. Stop ends the current phone session. If a fresh Stop for the active walk arrives after its delivery deadline, InputX still releases the controls and ends authorization. It discards the expired request ID without reporting success.
- Press **Super + Shift + [** again to disarm locally. Losing focus, manual takeover, a dropped connection or expiry also ends authorization. The session lasts at most 15 minutes. A laptop sleep long enough to miss the three-second heartbeat cancels the session. InputX attempts server revocation even when it cannot confirm delivery.
- A failed pairing or disconnect leaves normal local controls available. No action is replayed when the connection returns. To pair again, focus the original private terminal, type `pair` and press **Enter**. Confirm the new invitation, scan it and arm locally again. Each attempt gets a new guard and a new session.
- If the phone says **Movement stopped. Wait for Minecraft to catch up**, InputX could not verify the path in time. Check where the character stopped. When the game is responding and the phone shows **Ready**, aim again and send a fresh choice.
- To return to ordinary offline play, stop the Companion launcher with **Ctrl + C** and run one of the following commands. No Fabric reinstall or credential change is required.

```sh
./inputx
# Or, for offline speech and pictures
./inputx --voice
```

Use `./play` separately to restore the usual Luna-enabled workflow.

## Contract and privacy

The desktop sends outbound JSON POST requests to four fixed routes. TLS verifies the server and hostname. Redirects are refused. The host bearer token stays in memory and is used only on the three protected host routes. The pairing URL uses the one-use token in the `#pair=` fragment. No tokens go to launcher arguments, disk, notifications or the game overlay.

| Endpoint | Desktop request | Expected reply |
| --- | --- | --- |
| `/api/ix/session` | Empty JSON object | `hostToken`, `pairToken`, `expiresIn` in seconds |
| `/api/ix/poll` | `armed`, `busy` booleans | `paired`, `command` as null or an object containing `id`, `action`, `remainingMs` |
| `/api/ix/result` | `id`, `state`, `message` | `ok` set to true |
| `/api/ix/end` | Empty JSON object | `ok` set to true |

The phone owns POST `/api/ix/pair`, POST `/api/ix/command` and GET `/api/ix/status`. All API replies must be JSON with `Cache-Control: no-store`. If the desktop reports a route or format error, serve that POST directly on the published origin with those exact fields and headers. A redirect to login, an HTML app shell or a different API prefix is incompatible.

If the session endpoint returns **401** or redirects to a sign-in page, verify that the published site and session creation are accessible without a Manus login. The protected routes still need their bearer tokens. A **503** means the service could not handle the request. An intermittent 503 occurred during hosted testing. If this happens, use the local controls until the relay recovers, then type `pair` in the private terminal to start a fresh session. Check the actual player position before choosing another action.

**Closed phone tabs need relay support.** The laptop sees only the server connection. If a tab closes but the relay keeps returning `paired: true`, the laptop cannot detect the missing phone. The [Manus handoff](MANUS-HANDOFF.md) documents the observed behavior and a fix that needs no new endpoint or payload fields.

Each server-issued ID is consumed once. The delivery budget is three seconds including polling delay and local wait time. A walk can continue past that deadline after starting. The desktop reports `running`, `done`, `failed` or `stopped`. The relay owns `pending` and `expired`. A late result must never replace a newer ID. The terminal prints **Companion confirmed** only after the server acknowledges a final result.

A lost heartbeat, transport failure or failed poll during an action ends authorization. With controls released, InputX can absorb one idle poll returning HTTP 503 within the existing three-second heartbeat. It can also retry the same final `done` or `failed` receipt once after a 503, and retry session revocation once after a temporary gateway error. It never retries a movement or its `running` acknowledgement.

Only the arm/busy flags, command IDs and short approved results go to the relay after session creation. An ahead answer describes the terrain category. Identification may include a sanitized block name. The normal game checks and Fabric telemetry stay local. Phone actions make no Luna requests and send no images, audio, health, inventory, game coordinates, files or player names.

## What has been verified

**Physical phone and game, 13 December 2026.** The owner paired through the published website and armed the focused Minecraft 26.4 single-player window. Visit tree moved the character to a birch. The desktop reported arrival, showed the birch log 2.6 blocks away and released movement. The owner confirmed success on the phone. What’s ahead? then identified the obstacle in the same session. Manual input ended phone control and released the guard. A complete return to a locally marked home in this world still needs the owner's test.

**Isolated Minecraft, local commands.** A separate offline Survival world on the laptop ran the same five local commands with real Fabric observations. After marking home, InputX reported clear ground ahead, identified short grass, visited an oak and returned from 9.79 blocks away. A second trip used Walk there and returned from 3.96 blocks away. Both returns stopped within 0.08 blocks of the marker. During a third walk, the local emergency shortcut released the forward key and paused the game. These tests used a private virtual display with no phone or microphone.

In a private virtual display on the laptop, the installed Hyprland, Kitty and Quickshell ran `./demo --companion` against the published site. A mobile browser paired from the QR decoded directly from the terminal pixels. InputX erased the QR, the phone's Send button stayed disabled and the guard remained idle. **Ctrl + Shift + F10** revoked the role, restored the local picture shortcut and disconnected the browser. Typing `pair` opened a fresh prompt without arming. This check ran without a game on that display.

The published website paired with an isolated mobile browser using the actual terminal QR. The desktop ran the real parser, pathfinding and arrival tests with **simulated Minecraft observations and controls**. The website displayed the expected results for all five non-Stop buttons, including Go home. A separate mobile test stopped an in-progress walk. Never substitute an automated keypress for the laptop owner's arming shortcut.

**Pairing recheck.** A server-only run timed out at the first poll and revoked its test session. A second run passed all seven routes. The updated launcher waits for a successful disarmed poll over the same verified HTTPS connection used for creation when the server permits reuse. A fresh published session passed this check and paired through the 80 × 24 terminal QR. The server reported online, disarmed and idle, then acknowledged session end.
