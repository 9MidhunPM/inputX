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
    SignalSpy { id: stops; target: board; signalName: "stopped" }

    TestCase {
        name: "Pictures"
        when: windowShown
        readonly property var jump: ({label: "Jump", icon: "jump", page: "", caption: "", index: 0})
        readonly property var move: ({label: "Move", icon: "walk", page: "move", caption: ""})
        readonly property var wood: ({label: "Collect wood", icon: "wood", page: "", caption: "", confirm:true, index:3})
        readonly property var goal: ({id:"pickaxe", title:"Make my first pickaxe", nextLabel:"Make planks",
            nextIcon:"planks", hint:"Turn one log into four planks. You have 4 of 9 planks.",
            steps:[{label:"Gather logs", icon:"wood", state:"done"},
                   {label:"Make planks", icon:"planks", state:"next"},
                   {label:"Make sticks", icon:"supplies", state:"later"},
                   {label:"Make table", icon:"table", state:"done"},
                   {label:"Place table", icon:"table", state:"later"},
                   {label:"Make pickaxe", icon:"pickaxe", state:"later"}],
            completedCount:2, totalCount:6})
        readonly property var resume: ({label:"Continue task", icon:"planks", caption:"Make planks",
            goalAction:true, confirm:true, index:8})

        function init() {
            board.width = 878
            board.height = 596
            board.reset({actions: {title: "Actions", cards:[jump, move, jump, jump], more:[wood]},
                         move: {title:"Move",cards:[jump]}, goals:{title:"My goals",cards:[wood]}})
            wait(35)
            spy.clear()
            stops.clear()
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
        function test_showcase_is_reviewed_before_play() {
            const item = {icon: "pickaxe", label: "Survival run", caption: "Wood, stone and animals",
                detail: "Cut wood, craft, dig and hunt up to 3 adult farm animals. This changes the world.",
                index: 42, confirm: true}
            board.reset({actions: {title: "Five-minute demo", cards: [item], more: []}})
            wait(35)
            keyClick(Qt.Key_1)
            compare(findChild(board, "confirmDetail").text, item.detail)
            compare(spy.count, 0)
            tap(findChild(board, "cancel"))
            compare(spy.count, 0)
            tap(findChild(board, "choice0"))
            tap(findChild(board, "confirm"))
            compare(spy.count, 1)
            compare(spy.signalArguments[0][0], 42)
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
        function test_progress_data() {
            return [310, 375, 645, 878].map(w => ({tag: String(w), width: w}))
        }
        function test_review_steps_data() { return test_progress_data() }
        function test_review_steps(data) {
            board.width = data.width
            board.reset({actions:{title:"Actions", cards:[jump, move, jump, jump], saved:goal,
                                   more:[resume], voiceIndex:12}, goals:{title:"Goals",cards:[jump]}})
            wait(35)
            const button = findChild(board,"stepsButton")
            verify(button.width >= 48 && button.height >= 48)
            const location = button.mapToItem(board, 0, 0)
            tap(button)
            verify(board.showingSteps)
            verify(!findChild(board,"startVoice").visible)
            const list = findChild(board,"stepList")
            for (let i = 0; i < goal.steps.length; ++i) {
                const row = findChild(board,"step" + i)
                verify(row.visible)
                const name = row.Accessible.name.toLowerCase()
                verify(name.includes(goal.steps[i].label.toLowerCase()))
                verify(name.includes(goal.steps[i].state))
                verify(row.mapToItem(list, row.width, row.height).x <= list.width)
            }
            verify(list.contentHeight <= list.height)
            keyClick(Qt.Key_1)
            keyClick(Qt.Key_5)
            verify(!board.pending)
            compare(spy.count, 0)
            tap(findChild(board,"stepsBack"))
            verify(!board.showingSteps)
            compare(findChild(board,"stepsButton").mapToItem(board,0,0), location)
            compare(spy.count, 0)
            tap(findChild(board,"suggestion0"))
            verify(!!board.pending)
            keyClick(Qt.Key_S)
            verify(!board.showingSteps)
            compare(spy.count, 0)
        }
        function test_step_keyboard_and_scroll() {
            board.width = 310
            board.height = 316
            const longName = Object.assign({}, goal, {title:"Prepare basic survival resources"})
            board.reset({actions:{title:"Actions",cards:[jump]}, goals:{title:"My goals",cards:[wood]},
                         "goal-survival":{title:longName.title, progress:longName,cards:[resume]}})
            board.go("goal-survival")
            wait(35)
            keyClick(Qt.Key_S)
            verify(board.showingSteps)
            wait(35)
            const list = findChild(board,"stepList")
            verify(list.contentHeight > list.height)
            keyClick(Qt.Key_Down)
            verify(list.contentY > 0)
            keyClick(Qt.Key_PageDown)
            keyClick(Qt.Key_PageDown)
            compare(list.contentY + list.height, list.contentHeight)
            tap(findChild(board,"stop"))
            compare(stops.count, 1)
            keyClick(Qt.Key_Escape)
            verify(!board.showingSteps)
            compare(board.page,"goal-survival")
            compare(spy.count, 0)
            verify(findChild(board,"stepsButton").visualFocus)
            keyClick(Qt.Key_Return)
            verify(board.showingSteps)
            compare(list.contentY, 0)
            keyClick(Qt.Key_Return)
            verify(!board.showingSteps)
            compare(spy.count, 0)
        }
        function test_finished_steps_and_reset() {
            const complete = {id:"wood", title:"Collect wood", nextIcon:"goal", done:true,
                steps:[{label:"Gather log",icon:"wood",state:"done"}], completedCount:1,totalCount:1}
            board.reset({actions:{title:"Actions",cards:[jump]},goals:{title:"My goals",saved:complete,cards:[wood]}})
            board.go("goals")
            wait(35)
            tap(findChild(board,"stepsButton"))
            verify(board.showingSteps)
            verify(findChild(board,"step0").Accessible.name.includes("Done"))
            board.reset({actions:{title:"Actions",cards:[jump]}})
            keyClick(Qt.Key_S)
            verify(!board.showingSteps)
            compare(spy.count, 0)
        }
        function test_confirmation_detail() {
            const detail = "Collect one birch log for my pickaxe"
            board.reset({actions:{title:"Actions",cards:[Object.assign({}, resume, {detail:detail})]}})
            wait(35)
            keyClick(Qt.Key_1)
            compare(findChild(board,"confirmDetail").text,detail)
            compare(spy.count,0)
        }
        function test_progress(data) {
            board.width = data.width
            const actions = {title: "Actions", cards:[jump, move, jump, jump], more:[resume, wood, move], voiceIndex: 12}
            board.reset({actions: actions, goals: {title:"Goals"}})
            wait(35)
            const pos = findChild(board, "choice3").mapToItem(board, 0, 0)
            board.reset({actions: Object.assign({}, actions, {saved:goal}), goals:{title:"Goals"}})
            wait(35)
            compare(findChild(board,"choice3").mapToItem(board,0,0), pos)
            compare(findChild(board,"nextStep").text, goal.nextLabel)
            const button = findChild(board, "suggestion0")
            verify(button.current && button.numbered)
            compare(button.number, 5)
            verify(button.mapToItem(board,0,button.height).y <= board.height - board.gap)
            tap(button)
            compare(findChild(board, "confirmDetail").text, goal.nextLabel)
            compare(spy.count, 0)
            keyClick(Qt.Key_5)
            compare(spy.count, 0)
            tap(findChild(board, "confirm"))
            compare(spy.signalArguments[0][0], resume.index)
        }
        function test_blocked_goal() {
            const blocked = {label:"Help me", icon:"help", disabled:true, confirm:true, index:9}
            const findTree = {label:"Find a tree", icon:"tree", page:"trees"}
            board.reset({actions:{title:"Actions", cards:[jump]},
                "goal-wood":{title:"Collect wood", progress:{id:"wood", blocked:true, nextLabel:"Gather logs",
                    hint:"Look toward a tree so I can see a trunk or leaves.", nextIcon:"wood",
                    completedCount:0, totalCount:1},
                    cards:[jump,blocked,{label:"Do it",icon:"play",disabled:true}], more:[findTree]},
                trees:{title:"Choose a tree", cards:[wood]}})
            board.go("goal-wood")
            wait(35)
            compare(findChild(board,"nextStep").text, "Gather logs")
            const help = findChild(board, "choice1")
            verify(!help.enabled && !help.numbered)
            tap(help)
            keyClick(Qt.Key_2)
            keyClick(Qt.Key_3)
            verify(!board.pending)
            compare(spy.count, 0)
            keyClick(Qt.Key_4)
            compare(board.page, "trees")
            compare(spy.count, 0)
        }
        function test_smallest_confirmation() {
            board.width = 310
            board.height = 316
            board.reset({actions:{title:"Actions", cards:[jump,move,jump,jump], more:[resume], voiceIndex:9},
                         goals:{title:"Goals"}})
            wait(35)
            const bag = findChild(board, "choice3")
            verify(bag.mapToItem(board,0,bag.height).y <= board.height - board.gap)
            keyClick(Qt.Key_5)
            wait(35)
            const confirm = findChild(board, "confirm")
            verify(confirm.mapToItem(board, confirm.width, confirm.height).y <= board.height - board.gap)
            tap(findChild(board, "stop"))
            compare(stops.count, 1)
            compare(spy.count, 0)
            tap(findChild(board, "cancel"))
            verify(!board.pending)
            keyClick(Qt.Key_1)
            compare(spy.signalArguments[0][0], jump.index)
        }
    }
}
