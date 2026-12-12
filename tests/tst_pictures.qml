// Qt Quick sends touchscreen sequences directly to the same controls used by Quickshell.
pragma ComponentBehavior: Bound
import QtQuick
import QtTest
import "../ix"

Item {
    id: root
    width: 880; height: 600
    PictureBoard { id: board; width: 878; height: 596 }
    SignalSpy { id: spy; target: board; signalName: "picked" }

    TestCase {
        name: "Pictures"
        when: windowShown
        readonly property var jump: ({label: "Jump", icon: "jump", page: "", caption: "", index: 0})
        readonly property var move: ({label: "Move", icon: "walk", page: "move", caption: ""})
        readonly property var wood: ({label: "Collect wood", icon: "wood", page: "", caption: "", confirm:true, index:3})

        function init() {
            board.width = 878
            board.reset({actions: {title: "Actions", cards:[jump, move, jump, jump], more:[wood]},
                         move: {title:"Move",cards:[jump]}, goals:{title:"My goals",cards:[wood]}})
            wait(35)
            spy.clear()
        }
        function tap(item) {
            verify(item !== null)
            verify(item.visible)
            const touch = touchEvent(item)
            touch.press(0,item,item.width/2,item.height/2).commit()
            wait(35)
            touch.release(0,item,item.width/2,item.height/2).commit()
            wait(25)
        }
        function test_touch_jump() {
            const item = findChild(board, "choice0")
            verify(item.width > 120 && item.height > 120)
            tap(item)
            compare(spy.count,1)
            compare(spy.signalArguments[0][0],0)
        }
        function test_voice_available_only_in_speech_sessions() {
            const button = findChild(board, "startVoice")
            verify(!button.visible)
            for (const width of [878, 375]) {
                board.width = width
                board.reset({actions: {title: "Actions", cards:[jump, move], voiceIndex: 12},
                             move: {title:"Move", cards:[jump]}})
                wait(35)
                spy.clear()
                tap(button)
                compare(spy.count, 1)
                compare(spy.signalArguments[0][0], 12)
                board.go("move")
                verify(!button.visible)
            }
        }
        function test_touch_navigation() {
            tap(findChild(board, "choice1"))
            compare(board.page,"move")
            compare(spy.count,0)
            keyClick(Qt.Key_Escape)
            compare(board.page,"actions")
            compare(spy.count,0)
            keyClick(Qt.Key_Escape)
            compare(spy.signalArguments[0][0],-1)
        }
        function test_confirmation() {
            tap(findChild(board,"suggestion0"))
            verify(!!board.pending)
            compare(spy.count,0)
            keyClick(Qt.Key_Escape)
            verify(!board.pending)
            compare(spy.count,0)
        }
        function test_keyboard() {
            keyClick(Qt.Key_1)
            compare(spy.count,1)
            compare(spy.signalArguments[0][0],0)
        }
        function test_narrow() {
            board.width=375
            wait(35)
            const item = findChild(board,"choice1")
            verify(item.width > 120 && item.width < 180)
            tap(item)
            compare(board.page,"move")
        }
    }
}
