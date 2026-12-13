pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: board
    property var pages: ({})
    property string page: "actions"
    property var history: []
    property var pending: null
    property bool showingSteps: false
    readonly property var dataPage: pages[page] ?? ({})
    readonly property var progress: dataPage.progress ?? dataPage.saved ?? null
    readonly property bool goalPage: page.startsWith("goal-")
    readonly property bool narrow: width < 645
    readonly property bool compact: width < 410
    readonly property int pad: compact ? 11 : narrow ? 16 : 24
    readonly property int gap: narrow ? 10 : 14
    readonly property color mint: "#72f4c4"
    readonly property var paletteCards: ["#92efd3", "#a5d7ff", "#cfc7ff", "#ffda92"]
    signal picked(int index)
    signal stopped()
    color: "#101e30"
    radius: narrow ? 19 : 26
    border.width: 2
    border.color: "#405771"
    clip: true
    focus: true

    function reset(menu) {
        pending = null
        showingSteps = false
        history = []
        page = "actions"
        pages = menu
        board.forceActiveFocus()
        viewport.contentY = 0
    }
    function go(name) {
        if (!pages[name]) return
        showingSteps = false
        if (name === "actions" || name === "goals") history = []
        else history = history.concat([page])
        page = name
        pending = null
        viewport.contentY = 0
        board.forceActiveFocus()
        reveal.restart()
    }
    function back() {
        if (showingSteps) {
            showingSteps = false
            const panel = goalPage ? goalPanel : savedPanel
            panel.stepControl.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        if (pending) { pending = null; board.forceActiveFocus(); return }
        if (!history.length) { picked(-1); return }
        const old = history.slice()
        page = old.pop()
        history = old
        viewport.contentY = 0
        board.forceActiveFocus()
    }
    function openSteps() {
        if (pending || showingSteps || !progress?.steps?.length) return
        showingSteps = true
        stepList.contentY = 0
        stepsBack.forceActiveFocus(Qt.TabFocusReason)
    }
    function keepVisible(item) {
        const top = item.mapToItem(content, 0, 0).y
        if (top < viewport.contentY) viewport.contentY = top
        else if (top + item.height > viewport.contentY + viewport.height)
            viewport.contentY = top + item.height - viewport.height
    }
    function activate(item) {
        if (item.disabled || pending || showingSteps) return
        if (item.page) go(item.page)
        else if (!Number.isInteger(item.index)) return
        else if (item.confirm) {
            pending = item
            cancel.forceActiveFocus(Qt.TabFocusReason)
        } else picked(item.index)
    }
    Keys.onEscapePressed: back()
    Keys.onBackPressed: back()
    Keys.onPressed: event => {
        if (showingSteps) {
            const delta = event.key === Qt.Key_Down ? 68 : event.key === Qt.Key_Up ? -68
                : event.key === Qt.Key_PageDown ? stepList.height : event.key === Qt.Key_PageUp ? -stepList.height : 0
            if (delta) {
                stepList.contentY = Math.max(0, Math.min(stepList.contentHeight - stepList.height, stepList.contentY + delta))
                event.accepted = true
            }
            return
        }
        if (event.key === Qt.Key_S && event.modifiers === Qt.NoModifier && !event.isAutoRepeat) {
            openSteps()
            event.accepted = true
            return
        }
        if (event.key >= Qt.Key_1 && event.key <= Qt.Key_9 && !pending) {
            const cards = (dataPage.cards ?? []).concat(dataPage.more ?? [])
            const item = cards[event.key - Qt.Key_1]
            if (item && !event.isAutoRepeat) activate(item)
            event.accepted = true
        }
    }
    component LabelText: Text {
        color: "#fff8e9"
        font { family: "Inter"; pixelSize: 20; weight: Font.DemiBold }
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }
    Row {
        id: header
        x: board.pad; y: board.narrow ? 12 : 16
        height: board.compact ? 48 : 56
        spacing: board.compact ? 7 : 10
        Row {
            visible: !board.narrow
            width: 112; height: header.height
            LabelText {
                anchors.verticalCenter: parent.verticalCenter
                text: "Input"
                font.pixelSize: 27; font.weight: Font.ExtraBold
            }
            LabelText {
                anchors.verticalCenter: parent.verticalCenter
                text: "X"
                font.pixelSize: 27; font.weight: Font.ExtraBold
                color: board.mint
            }
        }
        PictureButton {
            width: board.compact ? 80 : board.narrow ? 110 : 140
            height: header.height
            text: "Actions"; iconId: board.narrow ? "" : "grid"
            current: board.page !== "goals" && !board.goalPage
            fill: current ? "#18473f" : "#22374d"
            onClicked: board.go("actions")
        }
        PictureButton {
            visible: !!board.pages.goals
            width: board.compact ? 67 : board.narrow ? 94 : 128
            height: header.height
            text: "Goals"; iconId: board.narrow ? "" : "goal"
            current: board.page === "goals" || board.goalPage
            fill: current ? "#18473f" : "#22374d"
            onClicked: board.go("goals")
        }
    }
    Row {
        anchors.right: parent.right; anchors.rightMargin: board.pad
        y: header.y; spacing: header.spacing
        PictureButton {
            objectName: "stop"
            height: header.height; width: board.narrow ? 65 : 104
            fill: "#ff918c"; ink: "#361822"; text: board.narrow ? "Stop" : "■  Stop"
            Accessible.name: "Stop"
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
        id: divider
        x: board.pad; width: parent.width-2*x
        y: header.y + header.height + board.gap; height: 1; color: "#354b61"
    }
    component ProgressPanel: Rectangle {
        id: panel
        readonly property alias stepControl: stepsButton
        readonly property var goal: board.progress
        readonly property bool hasSteps: !!goal?.steps?.length
        readonly property int count: goal?.completedCount ?? goal?.completed?.length ?? 0
        readonly property int total: goal?.totalCount ?? (count + (goal?.remaining?.length ?? 0))
        readonly property color accent: goal?.blocked ? "#ffcf73" : board.mint
        readonly property int inset: board.compact ? 10 : 12
        width: parent.width
        height: Math.max(labels.height, stepIcon.height) + 2 * inset
        color: goal?.blocked ? "#383127" : "#1b3643"
        radius: 16
        Item {
            id: stepIcon
            x: panel.inset
            anchors.verticalCenter: parent.verticalCenter
            width: panel.hasSteps ? (board.compact ? 64 : 76) : board.compact ? 40 : 62
            height: panel.hasSteps ? 80 : width
            Image {
                anchors.fill: parent
                visible: !panel.hasSteps
                source: visible && panel.goal?.id ? "art/" + (panel.goal.nextIcon || "goal") + ".svg" : ""
                sourceSize: Qt.size(128,128)
            }
            PictureButton {
                id: stepsButton
                objectName: panel.visible ? "stepsButton" : ""
                anchors.fill: parent
                visible: panel.hasSteps
                text: "Steps"; vertical: true; lettering: board.compact ? 15 : 16
                iconId: panel.goal?.nextIcon ?? "goal"
                fill: "#304c62"; rounding: 13
                Accessible.name: "Show steps for " + (panel.goal?.title ?? "my goal")
                Accessible.description: "Press S to review the steps without starting a task."
                onClicked: board.openSteps()
                onVisualFocusChanged: if (visualFocus) board.keepVisible(this)
            }
        }
        Column {
            id: labels
            x: stepIcon.x + stepIcon.width + panel.inset
            y: panel.inset
            width: parent.width - x - panel.inset
            spacing: board.compact ? 3 : 5
            Row {
                width: parent.width; spacing: 8
                LabelText {
                    width: parent.width - countText.width - parent.spacing
                    font.pixelSize: board.compact ? 14 : 17
                    color: panel.accent
                    text: !board.goalPage ? panel.goal?.title ?? ""
                        : panel.goal?.done ? "All steps done" : panel.goal?.blocked ? "Needs your help" : "Next step"
                }
                LabelText {
                    id: countText
                    font.pixelSize: board.compact ? 15 : 17
                    color: panel.accent
                    text: panel.total ? panel.count + (board.compact ? "/" : " of ") + panel.total : ""
                }
            }
            Row {
                id: track
                width: parent.width; spacing: 4
                Repeater {
                    model: panel.total
                    Rectangle {
                        required property int index
                        width: (track.width - track.spacing * (panel.total - 1)) / Math.max(panel.total, 1)
                        height: 6; radius: 3
                        color: (panel.goal?.steps?.[index]?.state ?? (index < panel.count ? "done" : "")) === "done"
                            ? board.mint : "#587082"
                    }
                }
            }
            LabelText {
                objectName: panel.visible ? "nextStep" : ""
                width: parent.width
                font.pixelSize: board.narrow ? 19 : 23
                font.weight: Font.Bold
                text: panel.goal?.done ? "Goal complete" : panel.goal?.nextLabel || panel.goal?.next || ""
            }
            LabelText {
                visible: text.length > 0
                width: parent.width
                font.pixelSize: board.narrow ? 15 : 17
                color: "#e0ecf5"
                text: panel.goal?.done ? "" : panel.goal?.hint ?? ""
            }
        }
    }
    component Tile: PictureButton {
        required property var modelData
        required property int index
        text: modelData.label
        caption: modelData.caption ?? ""
        iconId: modelData.icon
        opensPage: !!modelData.page
        enabled: !modelData.disabled
        onClicked: board.activate(modelData)
        onVisualFocusChanged: if (visualFocus) board.keepVisible(this)
    }
    NumberAnimation { id: reveal; target: content; property: "opacity"; from: .55; to: 1; duration: 115 }
    Flickable {
        id: viewport
        x: board.pad; y: divider.y + board.gap
        width: parent.width - 2*x; height: parent.height - y - board.gap
        contentWidth: width; contentHeight: content.height
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        visible: !board.pending && !board.showingSteps
        ScrollBar.vertical: ScrollBar {
            parent: board
            visible: viewport.visible && viewport.contentHeight > viewport.height
            policy: ScrollBar.AlwaysOn
            x: board.width - (width + board.pad) / 2; y: viewport.y
            height: viewport.height; width: 6
            contentItem: Rectangle { radius: 3; color: "#a0b7c7" }
        }
        Column {
            id: content
            width: viewport.width
            spacing: board.gap
            Row {
                width: parent.width; height: Math.max(board.narrow ? 48 : 52, heading.implicitHeight)
                spacing: board.gap
                PictureButton {
                    id: backButton
                    visible: board.history.length > 0
                    text: "‹  Back"; width: board.compact ? 84 : 100; height: 48
                    onClicked: board.back()
                }
                LabelText {
                    id: heading
                    width: parent.width - (backButton.visible ? backButton.width + board.gap : 0)
                           - (voiceButton.visible ? voiceButton.width + board.gap : 0)
                    anchors.verticalCenter: parent.verticalCenter
                    font.pixelSize: board.narrow ? 22 : 27; font.weight: Font.Bold
                    text: board.page === "actions" && board.pages.goals && !board.dataPage.showcase
                        ? (board.narrow ? "Pick an action" : "What would you like to do?")
                        : board.page === "goals" ? "Choose a goal" : board.dataPage.title ?? ""
                }
                VoiceButton {
                    id: voiceButton
                    objectName: "startVoice"
                    visible: board.page === "actions" && Number.isInteger(board.dataPage.voiceIndex)
                    height: parent.height
                    narrow: board.narrow
                    onClicked: board.picked(board.dataPage.voiceIndex)
                }
            }
            ProgressPanel { id: goalPanel; visible: board.goalPage && !!board.progress?.id }
            Grid {
                id: cards
                readonly property int count: board.dataPage.cards?.length ?? 0
                readonly property bool stacked: board.goalPage && board.narrow
                visible: count > 0
                width: parent.width
                columns: stacked ? 1 : Math.max(1, Math.min(count, board.narrow ? 2 : count === 6 ? 3 : 4))
                spacing: board.gap
                Repeater {
                    model: board.dataPage.cards ?? []
                    Tile {
                        objectName: "choice" + index
                        number: index + 1
                        width: Math.floor((cards.width - cards.spacing*(cards.columns-1))/cards.columns)
                        height: cards.stacked ? 80
                            : board.narrow && board.page === "actions" && cards.count === 4
                                ? Math.min(102, Math.max(74, (viewport.height - 70) / 2))
                            : board.narrow ? Math.min(140, Math.max(114, board.height*.234))
                            : board.goalPage ? 157 : cards.count > 4 ? 128
                            : Math.min(board.width < 730 ? 154 : 174, Math.max(132, board.height*.28))
                        vertical: !cards.stacked
                        lettering: board.narrow || width < 175 ? 19 : 23
                        fill: enabled ? board.paletteCards[index % 4] : "#3b4b5e"
                        ink: enabled ? "#112637" : "#e0e7ef"
                    }
                }
            }
            LabelText {
                visible: !cards.count
                width: parent.width; text: "No clear target yet. Look toward a tree and try again."
            }
            ProgressPanel { id: savedPanel; visible: !board.goalPage && !!board.progress?.id }
            LabelText {
                visible: suggestions.visible && !board.progress?.id && text.length > 0
                width: parent.width; height: 32; verticalAlignment: Text.AlignBottom
                color: "#c4d8ec"
                text: board.dataPage.heading ?? ""
            }
            Grid {
                id: suggestions
                readonly property int count: board.dataPage.more?.length ?? 0
                visible: count > 0
                columns: board.narrow ? 1 : Math.max(1, Math.min(count, 3))
                spacing: board.gap
                width: parent.width
                Repeater {
                    model: board.dataPage.more ?? []
                    Tile {
                        objectName: "suggestion" + index
                        number: cards.count + index + 1
                        iconSize: width < 230 ? 36 : 48
                        width: Math.floor((suggestions.width - suggestions.spacing*(suggestions.columns-1))/suggestions.columns)
                        height: board.narrow ? 76 : 84
                        lettering: width < 230 ? 17 : 19
                        current: !!modelData.goalAction
                        fill: current ? "#18473f" : "#25394e"
                    }
                }
            }
        }
    }
    // A read-only view of this board's snapshot. Keep Back and Stop within reach while scrolling.
    Item {
        id: checklist
        anchors.fill: viewport
        visible: board.showingSteps
        Row {
            id: checklistHeader
            width: parent.width; height: Math.max(48, checklistTitle.implicitHeight)
            spacing: board.gap
            PictureButton {
                id: stepsBack
                objectName: "stepsBack"
                text: "‹  Back"; width: board.compact ? 84 : 100; height: 48
                anchors.verticalCenter: parent.verticalCenter
                onClicked: board.back()
            }
            LabelText {
                id: checklistTitle
                width: parent.width - stepsBack.width - board.gap
                anchors.verticalCenter: parent.verticalCenter
                text: board.progress?.title ?? "My steps"
                font.pixelSize: board.narrow ? 19 : 25; font.weight: Font.Bold
            }
        }
        Flickable {
            id: stepList
            objectName: "stepList"
            y: checklistHeader.height + board.gap
            width: parent.width; height: parent.height - y
            contentWidth: width; contentHeight: stepRows.height
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.VerticalFlick
            clip: true
            ScrollBar.vertical: ScrollBar {
                policy: ScrollBar.AlwaysOn
                visible: stepList.contentHeight > stepList.height
                width: 6
                contentItem: Rectangle { radius: 3; color: "#a0b7c7" }
            }
            Column {
                id: stepRows
                width: stepList.width - (stepList.contentHeight > stepList.height ? 12 : 0)
                spacing: 8
                Repeater {
                    model: board.showingSteps ? board.progress?.steps ?? [] : []
                    Rectangle {
                        id: step
                        required property int index
                        required property var modelData
                        readonly property bool done: modelData.state === "done"
                        readonly property bool next: modelData.state === "next"
                        readonly property color accent: done ? board.mint : next ? "#ffda92" : "#b8c7d8"
                        objectName: "step" + index
                        width: stepRows.width
                        height: Math.max(60, stepLabel.implicitHeight + 18)
                        radius: 14; color: next ? "#3b3429" : done ? "#18393d" : "#203145"
                        border.width: next ? 2 : 0; border.color: accent
                        Accessible.role: Accessible.ListItem
                        Accessible.name: (index + 1) + ". " + modelData.label + ". " + stepState.text
                        Image {
                            id: stepArt
                            x: board.narrow ? 10 : 16
                            anchors.verticalCenter: parent.verticalCenter
                            width: board.narrow ? 36 : 44; height: width
                            sourceSize: Qt.size(128,128)
                            source: "art/" + step.modelData.icon + ".svg"
                        }
                        LabelText {
                            id: stepLabel
                            x: stepArt.x + stepArt.width + board.gap
                            anchors.verticalCenter: parent.verticalCenter
                            width: statusTag.x - x - board.gap
                            text: step.modelData.label
                            font.pixelSize: board.narrow ? 17 : 21
                            color: step.next ? step.accent : "#f5f8fc"
                            Accessible.ignored: true
                        }
                        Rectangle {
                            id: statusTag
                            anchors.verticalCenter: parent.verticalCenter
                            x: step.width - width - stepArt.x
                            width: board.narrow ? 74 : 104; height: 34; radius: 17
                            color: step.next ? step.accent : Qt.alpha(step.accent, .1)
                            LabelText {
                                id: stepState
                                anchors.centerIn: parent
                                text: step.done ? "✓ Done" : step.next ? "Next" : "Later"
                                color: step.next ? "#35260f" : step.accent
                                font.pixelSize: board.narrow ? 15 : 17
                                Accessible.ignored: true
                            }
                        }
                    }
                }
            }
        }
    }
    Column {
        id: confirmation
        visible: !!board.pending
        anchors.horizontalCenter: parent.horizontalCenter
        y: viewport.y + (viewport.height - height)/2
        width: viewport.width
        spacing: board.gap
        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.max(1, Math.min(110, viewport.height - question.height - answers.height - 2*board.gap))
            height: width; sourceSize: Qt.size(220,220)
            source: board.pending ? "art/" + board.pending.icon + ".svg" : ""
        }
        Column {
            id: question
            width: parent.width
            spacing: 4
            LabelText {
                width: parent.width
                text: !board.pending ? "" : (board.pending.label === "Do it" ? board.dataPage.title : board.pending.label) + "?"
                horizontalAlignment: Text.AlignHCenter; font.pixelSize: board.narrow ? 22 : 26
            }
            LabelText {
                objectName: "confirmDetail"
                visible: !!text
                width: parent.width
                text: board.pending?.detail ?? (board.pending?.label === "Help me" && board.progress?.nextLabel
                    ? board.progress.nextLabel : board.pending?.caption ?? "")
                horizontalAlignment: Text.AlignHCenter; font.pixelSize: board.narrow ? 17 : 20
                color: board.mint
            }
        }
        Row {
            id: answers
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: board.gap
            PictureButton {
                id: cancel
                objectName: "cancel"
                width: Math.min(202, (confirmation.width - board.gap)/2)
                height: board.narrow ? 60 : 70; text: "Go back"
                onClicked: board.back()
            }
            PictureButton {
                objectName: "confirm"
                width: cancel.width; height: cancel.height
                text: "Yes, do it"; ink: "#102b28"; fill: board.mint
                onClicked: if (board.pending) board.picked(board.pending.index)
            }
        }
    }
}
