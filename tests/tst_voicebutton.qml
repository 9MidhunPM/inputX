pragma ComponentBehavior: Bound
import QtQuick
import QtTest
import "../ix"

Item {
    width: 180; height: 100
    VoiceButton { id: button; anchors.centerIn: parent }
    SignalSpy { id: clicks; target: button; signalName: "clicked" }

    TestCase {
        name: "VoiceButton"
        when: windowShown

        function init() {
            button.mic = false
            button.narrow = false
            button.enabled = true
            clicks.clear()
        }

        function test_layout_data() {
            return [{tag: "normal", narrow: false, width: 124},
                    {tag: "narrow", narrow: true, width: 86}]
        }

        function test_layout(data) {
            button.narrow = data.narrow
            const icon = button.contentItem.children[0]
            const label = button.contentItem.children[1].children[0]
            tryCompare(icon, "status", Image.Ready)
            for (const listening of [false, true, false]) {
                button.mic = listening
                waitForRendering(button, 150)
                compare(button.width, data.width)
                compare(button.height, 66)
                compare(button.current, listening)
                compare(label.text, listening ? "Mute" : "Voice")
                compare(label.lineCount, 1)
                verify(!label.truncated && label.contentWidth <= label.width)
                verify(label.mapToItem(button, 0, 0).x > icon.x + icon.width)
                verify(label.mapToItem(button, label.contentWidth, 0).x <= button.width - 6)
                compare(button.Accessible.name, label.text)
                verify(button.Accessible.description.includes(listening ? "Microphone on" : "Microphone off"))
                verify(button.Accessible.description.includes("Super + Shift + ]"))
            }
        }

        function test_touch_waits_for_confirmation() {
            button.narrow = true
            const touch = touchEvent(button)
            touch.press(0, button, 42, 33).commit()
            tryCompare(button, "down", true)
            compare(clicks.count, 0)
            touch.release(0, button, 42, 33).commit()
            tryCompare(clicks, "count", 1)
            compare(button.mic, false)
            button.mic = true
            mouseClick(button)
            compare(clicks.count, 2)
            compare(button.mic, true)
            button.enabled = false
            mouseClick(button)
            compare(clicks.count, 2)
        }
    }
}
