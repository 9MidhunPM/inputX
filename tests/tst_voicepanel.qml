// QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software /usr/lib/qt6/bin/qmltestrunner -input tests/tst_voicepanel.qml
pragma ComponentBehavior: Bound
import QtQuick
import QtTest
import "../ix"

Item {
    width: 536; height: 620
    VoicePanel { id: panel }

    TestCase {
        name: "VoicePanel"
        when: windowShown

        readonly property var update: ({mode: "signals", signals: {
            health: 15, maxHealth: 20, maxAir: 300, air: 300, bearing: "N",
            held: "air", crosshair: {id: "oak_log", distance: 3.14},
            ahead: {kind: "lava", distance: 1.5}
        }})

        function destination(distance) {
            const goal = {id: "oak_door", distance: distance, direction: "right", angle: 37}
            return {mode: "signals", signals: Object.assign({}, update.signals, {goal: goal})}
        }

        function init() {
            panel.receive({mode: "off"})
            panel.gameWidth = 0
            panel.gameHeight = 0
        }
        function test_demo_progress_countdown_and_stop() {
            const chapter = findChild(panel, "demoChapter")
            const title = findChild(panel, "chapterTitle")
            const clock = findChild(panel, "demoClock")
            for (const width of [288, 456, 536]) {
                panel.receive({mode: "busy", title: "Walking to the next viewpoint", armed: true,
                    outcome: "Walking to the next viewpoint", verdict: "working", width: width,
                    voiceEnabled: false, chapter: {label: "Explore and hunt", number: 4, total: 4, seconds: 65}})
                panel.receive(update)
                tryCompare(chapter, "visible", true)
                compare(panel.sourceLabel, "Demo")
                compare(clock.text, "1:05")
                compare(title.text, "4/4    Explore and hunt")
                verify(!title.truncated)
                verify(title.x + title.width <= clock.x)
            }
            tryCompare(clock, "text", "1:04", 1800)
            panel.receive({mode: "stopped", title: "Controls released"})
            verify(!chapter.visible)
            compare(panel.sourceLabel, "Local")
            compare(panel.demoSeconds, 0)
        }
        function test_distant_tree_is_separate_from_interaction_reach() {
            panel.receive({mode: "done", title: "Facing the oak tree canopy", armed: true})
            panel.receive({mode: "signals", signals: Object.assign({}, update.signals,
                {crosshair: null, ahead: {kind: "clear"}})})
            const reach = findChild(panel, "reachText")
            tryCompare(reach, "text", "Nothing in reach")
            verify(!reach.truncated)
            panel.receive(update)
            verify(reach.text.includes("Oak log"))
        }
        function test_result_persists_until_next_command() {
            const phrase = "look at a sheep"
            const failure = "I can't see a sheep in the loaded view."
            const result = {mode: "error", armed: false, available: true, transcript: phrase,
                title: failure, outcome: failure, verdict: "error", detail: "Try another command"}
            panel.receive(result)
            const heard = findChild(panel, "heardText")
            const reason = findChild(panel, "outcomeText")
            compare(findChild(panel, "stateText").text, "Ready")
            compare(findChild(panel, "heardCaption").text, "Heard")
            compare(findChild(panel, "outcomeCaption").text, "Error")
            verify(!findChild(panel, "feedback").visible)
            tryCompare(panel, "compact", true, 5000)
            for (const mode of ["idle", "ready", "listen"]) {
                panel.receive(Object.assign({}, result, {mode: mode, title: "Listening", mic: true}))
                panel.receive(update)
                verify(heard.visible && reason.visible)
                compare(heard.text, phrase)
                compare(reason.text, failure)
            }
            panel.receive({mode: "done", transcriptLabel: "Typed", transcript: "jump",
                           outcome: "Jump", verdict: "done", title: "Jump"})
            compare(findChild(panel, "heardCaption").text, "Typed")
            compare(heard.text, "jump")
            compare(reason.text, "Done")
            verify(!findChild(panel, "feedback").visible)
            panel.receive({mode: "stopped", available: false, verdict: "stopped",
                title: "Controls released", outcome: "Controls released", transcript: ""})
            verify(!heard.visible && reason.visible)
            compare(findChild(panel, "stateText").text, "Paused")
            compare(reason.text, "Controls released")
            verify(!findChild(panel, "feedback").visible)
            panel.receive({mode: "error", transcript: "No words recognized", verdict: "error",
                outcome: "Please speak a little closer to the microphone."})
            compare(heard.text, "No words recognized")
            panel.receive(Object.assign({}, result, {mode: "off"}))
            verify(!heard.visible && !reason.visible)
            compare(heard.text, "")
            compare(reason.text, "")
            panel.receive({mode: "ready", title: "Ready"})
            verify(!panel.hasResult && findChild(panel, "feedback").visible)
        }
        function test_long_result_data() { return test_stop_only_data() }
        function test_finger_scroll() {
            panel.gameWidth = 350
            panel.gameHeight = 610
            panel.receive({mode: "idle", width: 322,
                           transcript: "show me how to find a nearby tree ".repeat(9),
                           outcome: "Look for the nearest visible tree, then turn towards it. ".repeat(4),
                           verdict: "done"})
            waitForRendering(panel)
            const scroll = findChild(panel, "heardScroll")
            verify(panel.replyArea.scrollable && scroll.interactive)
            const touch = touchEvent(scroll)
            touch.press(0, scroll, 40, scroll.height - 4).commit()
            for (let y = scroll.height - 10; y > 4; y -= 8) {
                touch.move(0, scroll, 40, y).commit()
                wait(15)
            }
            touch.release(0, scroll, 40, 4).commit()
            tryVerify(() => scroll.contentY > 0)
            compare(findChild(panel, "outcomeScroll").contentY, 0)
            panel.receive({mode: "off"})
            compare(scroll.contentY, 0)
            verify(!panel.replyArea.scrollable)
        }
        function test_long_result(data) {
            panel.gameWidth = data.width === 456 ? 1125 : data.width + 28
            panel.gameHeight = 674
            const phrase = "Could you help me make a pickaxe and gather wood from that tree? ".repeat(2)
            const message = "Find an oak tree, then move closer to it. Make sure the trunk is visible and there is a clear path to it. ".repeat(2)
            const result = {mode: "error", width: data.width, armed: true, mic: true, transcript: phrase,
                expanded: true, voiceFocus: true, filtering: true, focusPaused: true,
                verdict: "error", title: message, outcome: message, detail: "Listening   ·   Tap Mute to stop"}
            panel.receive(result)
            panel.receive(update)
            waitForRendering(panel)
            verify(!findChild(panel, "filterStatus").truncated)
            verify(findChild(panel, "filterStatus").text.includes("Voice focus paused"))
            verify(panel.aside || panel.height <= panel.centreLimit)
            verify(panel.height <= panel.heightLimit)
            for (const id of ["heard", "outcome"]) {
                const content = findChild(panel, id + "Text")
                const scroll = findChild(panel, id + "Scroll")
                verify(content.visible && !content.truncated)
                compare(content.text, id === "heard" ? phrase : message)
                verify(scroll.height >= 36)
                if (scroll.interactive) {
                    scroll.contentY = scroll.contentHeight - scroll.height
                    verify(scroll.atYEnd)
                }
            }
            panel.receive({mode: "busy", width: data.width, available: true, mic: true, armed: true,
                transcript: "walk to a tree", stage: "Walking", title: "Going to the tree",
                outcome: "Going to the tree", verdict: "working", detail: "Say stop or press Ctrl + Shift + F10"})
            waitForRendering(panel)
            compare(findChild(panel, "heardScroll").contentY, 0)
            compare(findChild(panel, "outcomeScroll").contentY, 0)
            verify(!panel.replyArea.scrollable && !panel.aside)
            verify(findChild(panel, "stopHint").visible)
            verify(!findChild(panel, "stopShortcut").truncated)
            compare(findChild(panel, "stateText").text, "Busy")
            verify(findChild(panel, "stopShortcut").mapToItem(panel, 0, 0).y > panel.replyArea.y + panel.replyArea.height)
        }
        function test_disarm() {
            panel.receive({mode: "idle", armed: true})
            panel.receive(update)
            verify(panel.sample !== null)
            panel.receive({mode: "stopped", armed: false, title: "Controls released"})
            compare(panel.sample, null)
            panel.receive(update)
            compare(panel.sample, null)
        }
        function test_mic() {
            panel.receive({mode: "listen", armed: true, mic: true, level: .8, title: "Face that tree"})
            panel.receive(update)
            compare(panel.notice.title, "Face that tree")
            compare(panel.levels[16], .8)
            panel.receive({mode: "signals", signals: null})
            compare(panel.sample, null)
            verify(panel.listening)
            compare(panel.levels[16], .8)
        }
        function test_details_data() { return test_stop_only_data() }
        function test_details(data) {
            const message = {mode: "done", armed: true, mic: true, width: data.width,
                expanded: true, voiceFocus: true, filtering: true, stage: "2/4 Guide me",
                title: "Make your first pickaxe. Turn two logs into eight planks. Make a crafting table, then place it on a clear patch of ground. Make four sticks and take three more planks to the table. Open the table and craft your pickaxe.",
                detail: "Listening   ·   Super + Shift + ] to mute"}
            const sample = Object.assign({}, update.signals, {
                slot: 2, held: "stone_axe", count: 1, dayTime: 18000, weather: "thunder",
                durability: {remaining: 7, max: 100}, food: 8, armor: 5,
                supplies: {logs: 0, planks: 21, sticks: 1, cobblestone: 233, torches: 2304, freeSlots: 16}
            })
            panel.receive(message)
            panel.receive({mode: "signals", signals: sample})
            waitForRendering(panel)
            const details = findChild(panel, "details")
            const strip = findChild(panel, "signalStrip")
            const shortcut = findChild(panel, "stopShortcut")
            const status = findChild(panel, "filterStatus")
            verify(panel.expanded && details.visible && status.visible)
            compare(status.text, "Voice focus   ·   Noise filter")
            verify(!status.truncated && !findChild(panel, "feedback").truncated && !shortcut.truncated)
            verify(shortcut.mapToItem(panel, 0, shortcut.height).y <= strip.y)
            compare(strip.y + strip.height, details.y)
            verify(details.y + details.height <= panel.height)
            compare(findChild(panel, "world").text, "00:00   ·   Thunder   ·   Facing N")
            compare(findChild(panel, "gear").text, "Slot 2   ·   Stone axe")
            compare(findChild(panel, "durability").text, "Durability 7%")
            for (const key in sample.supplies) {
                compare(findChild(panel, key).text, String(sample.supplies[key]))
                verify(!findChild(panel, key + "Label").truncated, key + " truncated at " + data.width)
            }
            panel.receive(Object.assign({}, message, {mode: "busy", stage: "Walking"}))
            verify(!details.visible && panel.stopOnly && status.visible)
            panel.receive(Object.assign({}, message, {mode: "idle", mic: false}))
            verify(details.visible && !status.visible)
            panel.receive({mode: "signals", signals: null})
            verify(!details.visible)
            compare(panel.height, 42)
        }
        function test_stop_only_data() {
            return [280, 305, 320, 340, 360, 380, 400, 440, 456].map(w => ({tag: w + "px", width: w}))
        }
        function test_stop_only(data) {
            const trace = findChild(panel, "equalizer")
            const mic = findChild(panel, "micState")
            const hint = findChild(panel, "stopHint")
            const state = findChild(panel, "readiness")
            const privacy = findChild(panel, "privacy")
            const shortcut = findChild(panel, "stopShortcut")
            const command = {mode: "busy", armed: true, width: data.width, mic: true, level: .9,
                             title: "Walking to the tree", stage: "2/3 Walking",
                             detail: "Say stop or press Ctrl + Shift + F10"}
            panel.receive({mode: "listen", armed: true, mic: true, level: .6})
            verify(trace.visible && !hint.visible)
            panel.receive(command)
            for (const source of ["Local", "Luna"]) {
                panel.receive(Object.assign({}, command, {source: source}))
                panel.waitSeconds = 150
                panel.receive(update)
                waitForRendering(panel)
                verify(panel.stopOnly && hint.visible && mic.visible)
                compare(mic.text, "Mic on")
                verify(!trace.visible && panel.levels.every(v => v === 0))
                verify(shortcut.text.includes("F10") && !shortcut.truncated)
                verify(state.x + state.width + 4 <= privacy.x,
                       source + " • armed and mic labels overlap at width " + panel.width)
                verify(hint.y + hint.height <= hint.parent.height)
                verify(hint.x + hint.width <= hint.parent.width)
            }
            panel.receive({mode: "done", armed: true, mic: true})
            verify(!hint.visible && !trace.visible)
            compare(mic.text, "Mic on")
            panel.receive(Object.assign({}, command, {mic: false}))
            verify(!hint.visible && !trace.visible)
            compare(mic.text, "Mic off")
        }
        function test_luna_test_mode_tracks_actual_requests() {
            panel.receive({mode: "ready", width: 280, source: "Local", lunaTest: true})
            compare(panel.sourceLabel, "Luna test")
            verify(!panel.luna && !panel.mic)
            panel.receive({mode: "busy", width: 280, source: "Luna", lunaTest: true})
            compare(panel.sourceLabel, "Luna")
            verify(panel.luna && panel.working)
            panel.receive({mode: "ready", width: 280, source: "Phone"})
            compare(panel.sourceLabel, "Phone")
            panel.receive({mode: "ready", width: 280, source: "Local"})
            compare(panel.sourceLabel, "Local")
        }
        function test_expiry() {
            panel.receive({mode: "busy", width: 280, armed: true, source: "Luna",
                           stage: "Verifying", title: "Checking the crosshair on the tree",
                           detail: "Say stop or press Ctrl + Shift + F10"})
            panel.receive(update)
            compare(panel.width, 280)
            compare(panel.sourceLabel, "Luna")
            verify(panel.sample !== null)
            waitForRendering(panel)
            const expanded = panel.height
            tryCompare(panel, "sample", null, 3000)
            verify(panel.height < expanded)
            verify(panel.luna && panel.working)
            compare(panel.tag, "Verifying")
            tryCompare(panel, "sourceLabel", "Luna · 2 s", 1500)
            panel.receive({mode: "idle", armed: true})
            compare(panel.waitSeconds, 0)
            compare(panel.sourceLabel, "Local")
        }
        function test_travel() {
            panel.receive({mode: "idle", armed: true})
            panel.receive(destination(8.3))
            compare(panel.goal, null)
            const move = {mode: "busy", width: 280, armed: true, stage: "2/3 · Jumping up",
                          title: "House   ·   8.7 blocks away", detail: "Say stop or press Ctrl + Shift + F10"}
            panel.receive(move)
            compare(panel.tag, move.stage)
            compare(panel.goal.distance, 8.3)
            compare(panel.title, "House")
            panel.receive(destination(6.5))
            compare(panel.goal.distance, 6.5)
            compare(panel.sample.ahead.kind, "lava")
            const travelHeight = panel.height
            panel.receive(Object.assign({}, move, {stage: "2/3 · Going down"}))
            compare(panel.goal.distance, 6.5)
            compare(panel.height, travelHeight)
            panel.receive(Object.assign({}, move, {stage: "3/3 · Walking"}))
            compare(panel.goal, null)
            compare(panel.title, move.title)
            panel.receive(destination(5))
            compare(panel.goal.id, "oak_door")
            panel.receive({mode: "busy", armed: true, stage: "Aiming"})
            panel.receive(destination(4))
            compare(panel.goal, null)
            panel.receive({mode: "done", armed: true})
            panel.receive(move)
            compare(panel.goal, null)
        }
        function test_picture_navigation_data() {
            return [280, 340, 380, 456, 536].map(w => ({tag: w + "px", width: w}))
        }
        function test_picture_navigation(data) {
            panel.gameWidth = data.width === 536 ? 1920 : data.width + 28
            panel.gameHeight = 600
            panel.receive({mode: "busy", width: data.width, armed: true, voiceEnabled: false,
                           stage: "Walking", title: "House", outcome: "House", verdict: "working",
                           detail: "Tap Stop or press Ctrl + Shift + F10"})
            const view = destination(117.5)
            view.signals.ahead = {kind: "blocked", distance: 2.5}
            panel.receive(view)
            waitForRendering(panel)
            const direction = findChild(panel, "goalDirection")
            const name = findChild(panel, "goalName")
            const risk = findChild(panel, "context")
            verify(!findChild(panel, "micState").visible)
            verify(!findChild(panel, "heardText").visible)
            verify(!findChild(panel, "feedback").visible)
            verify(!name.truncated && !risk.truncated)
            verify(risk.text.includes("Obstacle") && risk.text.includes("2.5"))
            compare(name.text, "Oak door")
            verify(direction.text.includes("Right") && direction.text.includes("117.5"))
            compare(findChild(panel, "goalArrow").rotation, 37)
            verify(!findChild(panel, "stopShortcut").truncated)
            verify(panel.aside || panel.height <= panel.centreLimit)
            panel.receive(update)
            verify(!findChild(panel, "destination").visible)
            compare(direction.text, "")
            compare(name.text, "")
        }
        function test_collapse() {
            panel.receive({mode: "done", armed: true, title: "Facing the tree"})
            // A sustained feed should not keep the transient command message on screen.
            for (let i = 0; i < 10; i++) {
                panel.receive(update)
                wait(420)
            }
            verify(panel.compact)
            verify(panel.sample !== null)
        }
    }
}
