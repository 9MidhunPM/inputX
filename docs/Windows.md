# Windows implementation guide

Build a standard-user, x64 WPF desktop app on .NET 10 for Windows 11. Start with a single windowed game. Add borderless mode only after the same tests pass. These are implementation requirements. Hardware compatibility still needs to be measured.

## 1. Keep the operating system behind a narrow interface

| Module | Owns |
| --- | --- |
| `InputX.App` | Focusable setup and rehearsal UI, nonactivating play controls, Stop button, accessible status |
| `InputX.Core` | Target lease, evidence freshness, binding validation, cancellation, single-use approvals, clock and output abstractions |
| `InputX.Windows` | Window identity, capture, transforms, native input, dedicated stop listener and bounded release timer |
| `InputX.AI` | Analysis of permitted observations and proposals. No access to native input |

Use a Windows-specific target framework with a Windows SDK contract for the projects consuming WinRT. Keep pure logic runnable against fakes. Match native struct layout on x64, including the full `INPUT` union and pointer-sized fields. Test the size passed to Win32. Avoid multiple competing interop libraries.

## 2. Bind capture and input to the same selected window

1. Launch disarmed. Present an explicit in-app **window chooser** listing only visible, eligible top-level windows. Display app identity and title locally so users can distinguish two instances. Exclude InputX, the shell, tool windows, minimized windows and privileged or unverifiable targets. Do not capture thumbnails before consent.
2. Ask the player to confirm a permitted single-player session. A window name cannot establish whether a session is online or protected. Exclude competitive, protected, online and elevated targets. Never request administrator access, install a driver, inspect game memory or work around an input or capture restriction.
3. Resolve a session lease containing the selected HWND, process ID, process start time, current geometry revision and a fresh generation. Watch for closure. A matching title, saved profile, executable path or recycled handle cannot reauthorize input. Require a new selection after target loss.
4. For screen analysis, check [capture support](https://learn.microsoft.com/en-us/windows/apps/develop/media-authoring-processing/screen-capture). After explicit consent, use [IGraphicsCaptureItemInterop.CreateForWindow](https://learn.microsoft.com/en-us/windows/win32/api/windows.graphics.capture.interop/nf-windows-graphics-capture-interop-igraphicscaptureiteminterop-createforwindow) with that **exact HWND**. Leave the capture indicator visible. The generic system picker also permits displays and its [capture item](https://learn.microsoft.com/en-us/uwp/api/windows.graphics.capture.graphicscaptureitem?view=winrt-26100) lacks a public reverse-HWND property. Never pair capture and input by guessing from a title or dimensions.
5. If capture is active, show the local preview and current data-sharing choice. Manual control with verified bindings requires no capture. Capture permission and permission to transmit an image are separate. Have the player bring the selected target forward themselves. Never steal focus. Arm only by deliberate action when all checks pass.

## 3. Acquire frames without blocking touch or Stop

Create a D3D11 device and WinRT wrapper. For an SDR first pass, use a two-buffer BGRA8 frame pool. [CreateFreeThreaded](https://learn.microsoft.com/en-us/uwp/api/windows.graphics.capture.direct3d11captureframepool.createfreethreaded?view=winrt-26100) delivers frames on an internal worker. Serialize GPU-context access. In the callback, copy only valid content into owned memory, dispose the borrowed frame promptly and replace the previous sample. Permit a single latest sample. Never queue a video backlog, encode on the WPF thread or wait on a network call inside capture.

Stamp each observation with lease generation, frame ID, monotonic acquisition time, content bounds and transform revision. Do not refresh the age of cached pixels. On resize, discard transitional frames, invalidate outstanding choices, release held controls, then [recreate the pool](https://learn.microsoft.com/en-us/uwp/api/windows.graphics.capture.direct3d11captureframepool.recreate?view=winrt-26100) with the new valid size. On device loss, blocked content, invalid dimensions, stale capture or closure, halt live execution and explain the problem. Never fall back to whole-desktop screenshots. Unsubscribe and dispose session, pool, textures and device references on teardown.

## 4. Make a tap mean exactly one thing

Use a normal keyboard-accessible settings window while disarmed. During play use small independent top-level control windows covering only interactive regions. Set `ShowActivated=false` and [WS_EX_NOACTIVATE](https://learn.microsoft.com/en-us/windows/win32/winmsg/extended-window-styles). Handle [WM_POINTERACTIVATE](https://learn.microsoft.com/en-us/windows/win32/inputmsg/wm-pointeractivate) with `PA_NOACTIVATE` and [WM_MOUSEACTIVATE](https://learn.microsoft.com/en-us/windows/win32/inputdev/wm-mouseactivate) with `MA_NOACTIVATE`. Verify on real touch hardware. Keep a persistent Stop surface reachable outside any game selection region.

For a tapping surface, choose one input pipeline. A small native child or companion HWND consuming a complete [WM_POINTER sequence](https://learn.microsoft.com/en-us/windows/win32/inputmsg/wm-pointerdown) is one option. Claim one pointer ID, handle down through up or cancellation, and discard duplicates. Passing part of the stream to default handling can promote touch to mouse input. Do not also bind a WPF click command to that same gesture. Discard a gesture if its action changes, the finger slides away or capture is lost. A second contact on Stop must still interrupt.

In explicit point-selection mode, consume the tap in an overlay or preview. Show the target, return to a stable control rail, and wait for a selection. A point is evidence, never an implicit mouse click. Verify touch does not leak into gameplay. A frozen image does not pause the simulation. Keep local actions and cancellation independent of model latency.

### Coordinate contract

Declare [Per-Monitor V2](https://learn.microsoft.com/en-us/windows/win32/hidpi/high-dpi-desktop-application-development-on-windows) awareness before creating any HWND. WPF layout uses device-independent units. Native screen coordinates use physical pixels and can be negative. Transform once using the current visual's screen transform. Never scale native pointer coordinates twice.

- Measure the client rectangle with [GetClientRect](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getclientrect) and [ClientToScreen](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-clienttoscreen). Reconcile frame borders, title bars, viewport crop, preview padding and image rescaling. Calibrate or disable pointing when bounds cannot be established.
- For a visible image rectangle `(L,T,W,H)` in physical pixels, compute `u=(x-L)/W` and `v=(y-T)/H`. Reject zero sizes or points outside `[0,1)`. For a source crop `(cx,cy,cw,ch)`, use `(cx+floor(u*cw), cy+floor(v*ch))`. Keep the source transform with the frame. Model image coordinates must refer to the actual transmitted crop.
- A 1,600 × 900 preview at (100, 50) maps tap (900, 500) to (0.5, 0.5). A 1,280 × 720 crop starting at (20, 40) maps that point to (660, 400). Reject touches in the margins.
- Invalidate on movement, DPI change, minimization, resize or mode switch. Require a fresh observation before confirming a point. A 2D coordinate alone cannot identify depth or a safe walking route.

## 5. Deliver one bounded action

Route every real input through a single serialized Windows executor. Preview and tests default to a recording sink. Each approval authorizes one verified binding once. Refuse overlapping actions, arbitrary text, shortcuts, paste, macros or suggested keys outside the local policy.

1. Immediately before a down event, check the cancellation generation, current approval, target identity and [GetForegroundWindow](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getforegroundwindow). Null means stop. Check held modifiers and collisions using the [current-down bit](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getasynckeystate). Never take ownership of an already-held physical control.
2. Resolve approved keys locally. For physical bindings, preserve [scan code and extended-key metadata](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-keybdinput). Test arrows versus keypad and non-US layouts. For mouse taps, ensure the pointer resolves to the selected game client, outside overlay controls. If that cannot be verified, withhold the click.
3. [SendInput](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput) writes to the system input stream. It has no target HWND and focus can race a check. Equality of the inserted count verifies insertion only. Never infer in-game success. Prefer paired down/up in one batch for taps. For a hold, schedule an independent monotonic release deadline before down, capped at **750 ms**. Never wait for a screenshot or an AI response to release.
4. Keep a ledger for issued downs. On short writes, fault, release potentially outstanding owned controls and disarm. Never replay a partial action. Report failed releases and keep the app disarmed. UIPI can prevent delivery without a diagnostic identifying the cause.
5. Experimental relative motion needs a separate short calibration and explicit enablement. [Pointer speed](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-mouseinput) and game camera response vary. Stop if observed movement is inconsistent. Leave OS settings unchanged.

## 6. Stop before cleanup

On a dedicated local message loop register configurable **Ctrl+Shift+F10** with [RegisterHotKey](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-registerhotkey) and `MOD_NOREPEAT`. Reserve it from every binding. F12 is reserved for debugging. A failed registration keeps live input off until a working alternative is selected. Register switch shortcuts separately, reject conflicts with the Stop chord and profile bindings, and ignore auto-repeat. In a live hold a switch press cancels the current action. Verify against the recorder that reserved keys do not leak into gameplay. Unsupported switch input must remain disabled. Unregister on shutdown.

Touch Stop, the hotkey, focus loss, session lock, suspend, capture failure and target disconnect share an idempotent cancellation path. Monitor foreground changes even during holds. Atomically invalidate the generation, reject further dispatch, cancel deadlines and release owned downs immediately. Permit only cleanup ups after losing focus. Clear queued approvals and discard late results before disposing workers. Require explicit rearming. Network loss cancels cloud analysis only. Keep verified manual controls available. A process crash can defeat in-process timers. Never advertise crash-proof release.

## 7. Hardware verification before a live demo

Use a harmless input recorder window first. Record OS build, DPI, configuration, observed results and failures. Mark unrun checks as untested.

- At 100%, 125%, 150% and 200% scaling, test center, four corners, borders and a negative-origin second monitor. Move windows between displays mid-selection. Old points must be rejected.
- Perform 30 taps each with touch and mouse. Require exactly one action per accepted tap, no overlay focus theft, no native click-through and no double-fire. Cancel gestures by dragging out.
- Interrupt holds with Alt+Tab, Stop, app exit and target close. Simulate partial sends, late AI results, a busy UI and a hotkey collision. Verify no new downs, no automatic resume and attempted release of every owned control.
- Exercise two identically titled windows. Keep one unselected throughout. Confirm its pixels never enter model requests and switching to it disarms output. Repeat with the network disconnected and verify manual touch controls and Stop stay local.
