pragma ComponentBehavior: Bound
import QtQuick
import QtTest
import "../ix"

Item {
    width: 520; height: 100
    VoiceDock { id: dock }
    SignalSpy { id: actions; target: dock; signalName: "activated" }

    TestCase {
        name: "VoiceDock"
        when: windowShown

        function init() {
            dock.phase = "idle"
            dock.available = true
            dock.working = false
            dock.mic = false
            dock.voice = true
            dock.phone = false
            actions.clear()
        }

        function test_layout_data() {
            return [308, 368, 370, 740, 960, 1125, 1360, 2272].map(w => ({tag: w + "px", width: w}))
        }

        function test_layout(data) {
            dock.gameWidth = data.width
            dock.gameHeight = data.width >= 1024 ? 1080 : 600
            for (const voice of [true, false]) {
                dock.voice = voice
                waitForRendering(dock, 100)
                verify(dock.width + 28 <= data.width)
                verify(dock.width + 16 <= data.width / 2 - dock.guiScale * 91 ||
                       dock.bottomInset >= dock.guiScale * 22)
                let last = 0
                for (const name of ["actionsButton", "voiceButton", "stopButton"]) {
                    const button = findChild(dock, name)
                    compare(button.visible, name !== "voiceButton" || voice)
                    if (!button.visible) continue
                    const label = button.contentItem.children[1].children[0]
                    verify(button.x >= last && button.height >= 60 && button.width >= 60)
                    last = button.x + button.width
                    compare(label.lineCount, 1, name)
                    verify(!label.truncated && label.contentWidth <= label.width)
                    verify(label.mapToItem(button, label.contentWidth, 0).x <= button.width - 6)
                }
            }
        }

        function tap(button, event) {
            const touch = touchEvent(button)
            actions.clear()
            touch.press(0, button, 30, 30).commit()
            compare(actions.count, 0)
            touch.release(0, button, 30, 30).commit()
            tryCompare(actions, "count", 1)
            compare(actions.signalArguments[0][0], event)
        }

        function test_paired_phone_has_only_immediate_stop() {
            dock.phone = true
            dock.working = true
            waitForRendering(dock, 100)
            verify(!findChild(dock, "actionsButton").visible)
            verify(!findChild(dock, "voiceButton").visible)
            tap(findChild(dock, "stopButton"), "stop")
        }

        function test_guarded_events() {
            waitForRendering(dock, 100)
            const open = findChild(dock, "actionsButton")
            const mic = findChild(dock, "voiceButton")
            const stop = findChild(dock, "stopButton")
            tap(open, "open")
            tap(mic, "voice-on")
            verify(!mic.mic)
            dock.phase = "voice"
            dock.mic = true
            tap(mic, "voice-off")
            const position = stop.mapToItem(dock, 0, 0)
            dock.working = true
            verify(!mic.enabled && !open.enabled)
            compare(stop.mapToItem(dock, 0, 0), position)
            tap(stop, "stop")
            dock.available = false
            tap(stop, "stop")
        }
    }
}
