# InputX Companion integration handoff

## Release 2 compatibility

At 05:17 UTC on 13 December 2026 the owner used a physical phone and the published app with locally armed Minecraft 26.4. **Visit tree** reached the birch. The laptop reported 2.6 blocks to its log and the owner confirmed success on the phone. **What’s ahead?** identified the obstacle in the same session. Manual input cancelled further phone control.

The published mobile app and desktop exchanged all six action IDs over the seven routes in the shared brief. The desktop verified the production HTTPS responses, including the initial disarmed state, command IDs and acknowledgement messages. A mobile Chromium test at 390 × 844 confirmed **Visit tree** and **Go home** completions. A separate 360 × 800 run pressed **Stop** during a 28-block simulated walk. InputX released the held control before arrival and the server acknowledged the stop and session end. The game boundary in these tests was simulated.

## Changes requested from Manus

The 05:00–05:15 UTC retest on 13 December also saw intermittent HTTP 503 on `/api/ix/pair`, `/api/ix/poll` and `/api/ix/result`. All seven routes passed in a later run. The desktop now spaces concurrent poll and result calls, refreshes the heartbeat before a test command, and tolerates a single idle 503 within the original lease. An error during a walk still cancels movement. The relay needs to stay available throughout a walk.

At 05:52 UTC a server-only run timed out on its first poll before pairing. Revocation succeeded. A fresh run took 48 seconds for all seven routes and passed. The desktop now waits for the first authenticated disarmed heartbeat before displaying a QR. At 05:54 UTC session creation took 2.80 seconds and that first poll took 0.93 seconds on the same TLS connection. Pairing, disarmed status and revocation all succeeded.

1. **Disconnect an inactive phone.** In a disarmed test session, the host kept polling after the phone stopped sending status requests. At 6.5 seconds the host still received `paired: true`. Use the latest successful pairing, authenticated phone status request or phone command as the phone heartbeat. If it goes stale for three seconds, invalidate the phone role and drop outstanding work atomically. Return `{"paired":false,"command":null}` to the next authenticated host poll. InputX already handles this by stopping and revoking locally. Keep the existing independent three-second host heartbeat.
2. **Investigate intermittent HTTP 503 replies.** Two mobile runs received a successful command submission followed by a 503 on the host poll. One also received 503 on session end. Separate runs succeeded using the same routes. In a repeat run on 2026-12-13 around 02:05 UTC all five regular actions completed, then an idle `POST /api/ix/poll` returned 503. The desktop disarmed, `POST /api/ix/end` succeeded and the later phone Stop got 401 on the revoked role. Check transaction contention, capacity and error handling with concurrent phone status and host polling. The cause is unconfirmed. Do not log request bodies, QR links or authorization headers. Preserve atomic claims, ID deduplication and Stop priority. InputX cannot replay a movement to recover.
3. **Make the control sequence clear on small screens.** Today a picture selects an action and a separate **Send** button submits it. Keep Stop visible. The sticky bar can cover lower controls at mobile widths. Reserve space for the bar and scroll the selected action and its Send button into view together. If implementing one-tap Visit tree, submit the same `TREE` choice exactly once only while the paired laptop is online, armed and idle. Keep practice and copy mode independent.

## Future protocol work

The desktop pins the current contract in `ix/phone_protocol.py`. The Release 2 endpoints are unversioned on the wire. Do not add version fields to existing responses or send new action IDs to a Release 2 client.

`ix/phone_preview.py` demonstrates read-only local projections of cognitive goal steps, picture suggestions and two observation summaries. The existing parser can suggest one of the six buttons from a local phrase only when all intent fields match. No raw text from a server can invoke that parser. Nothing in this preview is advertised to the server.

Before enabling additional capabilities, agree on a new contract with explicit version selection, local consent, supported fields and confirmation rules. Keep picture selections and goal approvals bound to fresh local observations. Never send private observation records, executable commands, target coordinates, save identifiers or confirmation objects.
