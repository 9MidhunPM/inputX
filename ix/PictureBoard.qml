pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: board
    property var pages: ({})
    property string page: "actions"
    property var history: []
    property var pending: null
    readonly property var dataPage: pages[page] ?? ({})
    readonly property var progress: dataPage.progress ?? dataPage.saved ?? null
    readonly property bool narrow: width < 645
    readonly property int pad: narrow ? 14 : 26
    readonly property color mint: "#72f4c4"
    readonly property var paletteCards: ["#9ceacf", "#a5d7ff", "#c7bcff", "#ffda92"]
    signal picked(int index)
    signal stopped()
    color: "#101d2c"
    radius: 26
    border.width: 2
    border.color: "#405771"
    clip: true
    focus: true

    function reset(menu) {
        pending = null
        history = []
        page = "actions"
        pages = menu
        board.forceActiveFocus()
        viewport.contentY = 0
    }
    function go(name) {
        if (!pages[name]) return
        if (name === "actions" || name === "goals") history = []
        else history = history.concat([page])
        page = name
        pending = null
        viewport.contentY = 0
        board.forceActiveFocus()
        reveal.restart()
    }
    function back() {
        if (pending) { pending = null; return }
        if (!history.length) { picked(-1); return }
        const old = history.slice()
        page = old.pop()
        history = old
        viewport.contentY = 0
        board.forceActiveFocus()
    }
    function activate(item) {
        if (item.page) go(item.page)
        else if (item.confirm) pending = item
        else picked(item.index)
    }
    Keys.onEscapePressed: back()
    Keys.onBackPressed: back()
    Keys.onPressed: event => {
        if (event.key >= Qt.Key_1 && event.key <= Qt.Key_9 && !pending) {
            const cards = (dataPage.cards ?? []).concat(dataPage.more ?? [])
            const item = cards[event.key - Qt.Key_1]
            if (item) activate(item)
            event.accepted = true
        }
    }
    component LabelText: Text {
        color: "#f3f8ff"
        font { family: "Inter"; pixelSize: 20; weight: Font.DemiBold }
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
    }
    Row {
        id: header
        x: board.pad; y: 18
        width: parent.width - 2*x
        height: 56
        spacing: 10
        LabelText {
            visible: !board.narrow
            width: 118; height: header.height
            text: "InputX"
            font.pixelSize: 26
            font.weight: Font.ExtraBold
            color: board.mint
            verticalAlignment: Text.AlignVCenter
        }
        PictureButton {
            width: board.narrow ? (board.width < 410 ? 72 : 105) : 140
            height: header.height
            text: "Actions"; iconId: board.narrow ? "" : "grid"
            current: board.page !== "goals" && !board.page.startsWith("goal-")
            fill: current ? "#235445" : "#1e3144"
            onClicked: board.go("actions")
        }
        PictureButton {
            visible: !!board.pages.goals
            width: board.narrow ? (board.width < 410 ? 62 : 94) : 128
            height: header.height
            text: "Goals"; iconId: board.narrow ? "" : "goal"
            current: board.page === "goals" || board.page.startsWith("goal-")
            fill: current ? "#235445" : "#1e3144"
            onClicked: board.go("goals")
        }
    }
    Row {
        anchors.right: parent.right; anchors.rightMargin: board.pad
        y: header.y; spacing: 10
        PictureButton {
            height: header.height; width: board.narrow ? 65 : 104
            fill: "#ff918c"; ink: "#361822"; text: board.narrow ? "Stop" : "■  Stop"
            Accessible.name: "Stop and disarm"
            onClicked: board.stopped()
        }
        PictureButton {
            height: header.height; width: header.height
            text: "×"; lettering: 32
            Accessible.name: "Close actions"
            onClicked: board.picked(-1)
        }
    }
    Rectangle {
        x: board.pad; width: parent.width-2*x
        y: header.y + header.height + 16; height: 1; color: "#31475c"
    }
    NumberAnimation { id: reveal; target: content; property: "opacity"; from: .45; to: 1; duration: 135 }
    Flickable {
        id: viewport
        x: board.pad; y: 101
        width: parent.width - 2*x; height: parent.height - y - 16
        contentWidth: width; contentHeight: content.height + 6
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        visible: !board.pending
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded; width: 6 }
        Column {
            id: content
            width: viewport.width
            spacing: 15
            Row {
                width: parent.width; height: Math.max(51, heading.implicitHeight)
                spacing: 15
                PictureButton {
                    id: backButton
                    visible: board.history.length > 0
                    text: "‹  Back"; width: 100; height: 51
                    onClicked: board.back()
                }
                LabelText {
                    id: heading
                    width: parent.width - (backButton.visible ? 115 : 0)
                           - (voiceButton.visible ? voiceButton.width + 15 : 0)
                    anchors.verticalCenter: parent.verticalCenter
                    font.pixelSize: board.narrow ? 22 : 27; font.weight: Font.Bold
                    text: board.page === "actions" && board.pages.goals && !board.narrow ? "What would you like to do?"
                        : board.page === "goals" ? "Choose a goal" : board.dataPage.title ?? ""
                }
                VoiceButton {
                    id: voiceButton
                    objectName: "startVoice"
                    visible: board.page === "actions" && Number.isInteger(board.dataPage.voiceIndex)
                    height: 51
                    narrow: board.narrow
                    onClicked: board.picked(board.dataPage.voiceIndex)
                }
            }
            Rectangle {
                id: progressBox
                visible: !!board.progress?.id
                width: parent.width
                height: goalLabels.height + 32
                color: "#1a3542"; radius: 16
                Column {
                    id: goalLabels
                    x: 18; y: 16; width: parent.width-36
                    spacing: 9
                    readonly property int count: board.progress?.completed?.length ?? 0
                    readonly property int total: count + (board.progress?.remaining?.length ?? 0)
                    LabelText {
                        width: parent.width; color: board.mint; font.pixelSize: 17
                        text: (board.progress?.title ?? "") + "    ·    " + goalLabels.count + " of " + goalLabels.total + " done"
                    }
                    Rectangle {
                        width: parent.width; height: 7; radius: 4; color: "#425563"
                        Rectangle {
                            width: parent.width * goalLabels.count / Math.max(1,goalLabels.total)
                            height: parent.height; radius: 4; color: board.mint
                        }
                    }
                    LabelText {
                        width: parent.width; font.pixelSize: 18
                        text: board.progress?.next ?? ""
                    }
                    LabelText {
                        visible: board.page !== "goals" && goalLabels.count > 0
                        width: parent.width; font.pixelSize: 15; color: "#bdebdc"
                        text: "✓  " + (board.progress?.completed ?? []).join("    ✓  ")
                    }
                }
            }
            Grid {
                id: cards
                width: parent.width
                columns: Math.max(1,Math.min(board.dataPage.cards?.length ?? 0, board.narrow ? 2 : 4))
                spacing: 14
                Repeater {
                    model: board.dataPage.cards ?? []
                    PictureButton {
                        required property var modelData
                        required property int index
                        objectName: "choice" + index
                        text: modelData.label
                        caption: modelData.caption
                        iconId: modelData.icon
                        width: Math.floor((cards.width - cards.spacing*(cards.columns-1))/cards.columns)
                        height: board.narrow ? 143 : board.dataPage.saved ? 132 : board.progress?.id ? 162 :
                                Math.max(153, Math.min(210, board.height*.35))
                        vertical: true
                        fill: board.paletteCards[index % 4]
                        ink: "#112637"
                        onClicked: board.activate(modelData)
                    }
                }
            }
            LabelText {
                visible: !cards.children.length || board.dataPage.cards?.length === 0
                width: parent.width; text: "No clear target yet. Look toward a tree and try again."
            }
            LabelText {
                visible: (board.dataPage.more?.length ?? 0) > 0
                width: parent.width; height: 30; verticalAlignment: Text.AlignBottom
                color: "#c4d8ec"
                text: board.dataPage.heading ?? ""
            }
            Grid {
                id: suggestions
                columns: board.narrow ? 1 : Math.max(1, board.dataPage.more?.length ?? 1)
                spacing: 12
                width: parent.width
                Repeater {
                    model: board.dataPage.more ?? []
                    PictureButton {
                        required property var modelData
                        required property int index
                        objectName: "suggestion" + index
                        text: modelData.label; caption: modelData.caption
                        iconId: modelData.icon; iconSize: board.narrow ? 44 : 55
                        width: Math.floor((suggestions.width - suggestions.spacing*(suggestions.columns-1))/suggestions.columns)
                        height: board.narrow ? 66 : board.dataPage.saved ? 72 : 88
                        lettering: 18
                        onClicked: board.activate(modelData)
                    }
                }
            }
        }
    }
    Column {
        visible: !!board.pending
        anchors.horizontalCenter: parent.horizontalCenter
        y: header.y + header.height + Math.max(30, (parent.height - header.height - height)/2)
        width: parent.width - 2*board.pad
        spacing: 20
        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 104; height: width; sourceSize: Qt.size(208,208)
            source: board.pending ? "art/" + board.pending.icon + ".svg" : ""
        }
        LabelText {
            width: parent.width
            text: !board.pending ? "" : board.pending.label === "Do it" ? board.dataPage.title + "?" : board.pending.label + "?"
            horizontalAlignment: Text.AlignHCenter; font.pixelSize: 26
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 14
            PictureButton { width: Math.min(202,board.width*.39); height: 70; text: "Go back"; onClicked: board.pending = null }
            PictureButton {
                width: Math.min(202,board.width*.39); height: 70
                text: "Yes, do it"; ink: "#102b28"; fill: board.mint
                onClicked: if (board.pending) board.picked(board.pending.index)
            }
        }
    }
}
