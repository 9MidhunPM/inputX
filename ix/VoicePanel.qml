pragma ComponentBehavior: Bound
import QtQuick

Rectangle {
    id: root
    property var notice: ({mode: "off"})
    property var sample: null
    property var levels: Array(17).fill(0)
    property int waitSeconds: 0
    property int demoSeconds: 0
    property int gameWidth: 0
    property int gameHeight: 0

    readonly property bool listening: notice.mode === "listen"
    readonly property bool mic: notice.mic === true
    readonly property bool large: width >= 500
    readonly property bool working: notice.mode === "busy"
    readonly property bool stopOnly: mic && working
    readonly property bool compact: notice.mode === "idle"
    readonly property bool armed: notice.armed === true
    readonly property bool available: notice.mode !== "off" && notice.available !== false
    readonly property string transcript: notice.transcript || ""
    readonly property string outcome: goal && notice.outcome === notice.title ? title : notice.outcome || ""
    readonly property bool hasResult: !!transcript || !!outcome
    readonly property string verdict: notice.verdict || ""
    readonly property string verdictText: ({error: "Error", done: "Done", working: "Working", goal: "Goal",
                                           stopped: "Stopped"})[verdict] || "Result"
    readonly property bool echoed: !!outcome && outcome.trim().toLowerCase() === transcript.trim().toLowerCase()
    readonly property color resultColor: verdict === "error" ? "#ffab9d" : verdict === "stopped"
        ? honey : verdict === "working" ? "#93d4ff" : mint
    readonly property bool duplicate: hasResult && !listening &&
        [outcome, transcript].some(t => !!t && t.trim().toLowerCase() === title.trim().toLowerCase())

    // A long reply can sit beside the crosshair on a wide monitor. In a
    // smaller tile each line scrolls separately so neither field disappears.
    readonly property bool sideSpace: gameWidth >= implicitWidth * 2 + 96
    readonly property int centreLimit: Math.floor(gameHeight / 2) - 40
    readonly property int heightLimit: !gameHeight ? 4096 : sideSpace ? gameHeight - 120 : centreLimit
    readonly property bool aside: gameHeight > 0 && sideSpace && implicitHeight > centreLimit
    readonly property bool shortTile: gameHeight > 0 && !sideSpace && gameHeight < 620
    readonly property int controlsHeight: header.height + filters.height + chapter.height + (sample ? strip.height : 0)
        + (body.visible ? Math.ceil(body.implicitHeight) + 20 : hasResult ? 20 : 0)
    readonly property alias replyArea: replies
    // Keep the crosshair clear during actions. A new sample must never
    // re-expand the panel before the current command has finished.
    readonly property bool expanded: notice.expanded === true && armed && !!sample && !working
        && (!hasResult || heightLimit - controlsHeight >= 260)
    readonly property bool luna: notice.source === "Luna"
    readonly property string sourceLabel: notice.chapter ? "Demo" : notice.source === "Phone" ? "Phone" :
        !luna ? (notice.lunaTest ? "Luna test" : "Local") :
        waitSeconds < 2 ? "Luna" : "Luna · " + waitSeconds + " s"
    readonly property bool warning: notice.mode === "error" || notice.mode === "stopped"
    readonly property color mint: "#72f4c4"
    readonly property color honey: "#ffcf73"
    readonly property color muted: "#b4c2d5"
    readonly property color accent: warning ? "#ffc094" : working ? "#93d4ff" : mint
    readonly property string tag: warning ? (notice.mode === "stopped" ? "Stopped" : "Notice")
        : listening ? "Listening" : notice.stage || (working ? "Working" :
            notice.mode === "done" ? "Done" : available ? "Ready" : "Paused")
    readonly property var goal: armed && working && travelStep(tag) !== null
        ? sample?.goal ?? null : null
    readonly property string title: goal
        ? (notice.title || "").replace(/\s+·\s+[\d.]+ blocks away$/, "") : notice.title || ""

    function label(id) {
        return id ? id.charAt(0).toUpperCase() + id.slice(1).replace(/_/g, " ") : ""
    }

    function clockText(ticks) {
        const minutes = (360 + Math.floor(ticks * 60 / 1000)) % 1440
        return String(Math.floor(minutes / 60)).padStart(2, "0") + ":" + String(minutes % 60).padStart(2, "0")
    }

    function travelStep(stage) {
        const match = /^(.*?)(Walking|Jumping up|Going down|Stepping)$/.exec(stage || "")
        return match ? match[1] : null
    }

    // World samples must not interrupt the command, reset its timer or affect the mic trace.
    function receive(n) {
        if (n.mode === "signals") {
            sample = armed && notice.mode !== "off" ? n.signals : null
            if (sample) expiry.restart()
            return
        }
        // A walk, jump and landing can share a goal within one command step.
        // Never retain the old goal across commands or step counters.
        if (sample?.goal && (n.mode !== "busy" || (goal && travelStep(n.stage) !== travelStep(tag))))
            sample = Object.assign({}, sample, {goal: null})
        // Never retain a transcript across a change of foreground window.
        notice = n.mode === "off" ? {mode: "off"} : n
        demoSeconds = notice.chapter?.seconds ?? 0
        if (!armed || n.mode === "off") sample = null
        elapsed.stop()
        waitSeconds = 0
        if (luna && working) elapsed.start()
        levels = listening ? levels.slice(1).concat([n.level]) : Array(17).fill(0)
        collapse.stop()
        if (["ready", "done", "error", "stopped"].includes(n.mode)) collapse.restart()
    }

    Timer {
        id: elapsed
        interval: 1000
        repeat: true
        onTriggered: root.waitSeconds++
    }
    Timer {
        interval: 1000
        repeat: true
        running: chapter.visible && root.demoSeconds > 0
        onTriggered: root.demoSeconds--
    }
    Timer {
        id: expiry
        interval: 1800
        onTriggered: root.sample = null
    }
    Timer {
        id: collapse
        interval: Math.min(12500, Math.max(3800, (root.notice.title || "").length * 60))
        onTriggered: root.notice = Object.assign({}, root.notice, {mode: "idle"})
    }

    component Label: Text {
        font.family: "Inter"
        font.pixelSize: root.large ? 15 : 13
        font.weight: Font.Medium
        color: "#f3f7fc"
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }

    component Reply: Item {
        id: line
        required property string caption
        required property string message
        required property color accent
        required property int budget
        readonly property real lineHeight: content.implicitHeight / Math.max(1, content.lineCount)
        readonly property bool overflow: visible && content.height > height
        visible: !!message
        width: parent.width
        implicitHeight: Math.ceil(content.implicitHeight)
        height: !visible ? 0 : implicitHeight <= budget ? implicitHeight
            : Math.floor(budget / lineHeight) * lineHeight
        Label {
            anchors.top: parent.top
            anchors.topMargin: 2
            objectName: line.objectName + "Caption"
            text: line.caption
            color: line.accent
            font { pixelSize: root.large ? 14 : 12; weight: Font.Bold }
        }
        Label {
            anchors { top: parent.top; topMargin: 19 }
            visible: line.overflow
            text: "Scroll"
            color: root.muted; font.pixelSize: 11
        }
        Flickable {
            id: scroll
            objectName: line.objectName + "Scroll"
            anchors { left: parent.left; leftMargin: root.large ? 74 : 62; right: parent.right; top: parent.top; bottom: parent.bottom }
            contentHeight: content.height
            boundsBehavior: Flickable.StopAtBounds
            interactive: line.overflow
            clip: true
            Label {
                id: content
                objectName: line.objectName + "Text"
                width: scroll.width - 7
                text: line.message
                wrapMode: Text.Wrap
                elide: Text.ElideNone
                font.pixelSize: root.large ? 18 : 15
                font.weight: Font.DemiBold
                onTextChanged: scroll.contentY = 0
            }
        }
        Rectangle {
            visible: line.overflow
            anchors.right: parent.right
            y: scroll.visibleArea.yPosition * parent.height
            width: 3; radius: 1.5
            height: scroll.visibleArea.heightRatio * parent.height
            color: line.accent
        }
    }

    component Gauge: Column {
        id: gauge
        required property string caption
        required property real value
        required property real limit
        required property color tint
        property string suffix: ""
        spacing: 5
        Label {
            width: parent.width
            font.pixelSize: root.large ? 14 : 12
            text: gauge.caption + "  " + gauge.value + gauge.suffix
            color: gauge.tint
        }
        Rectangle {
            width: parent.width
            height: 4; radius: 2
            color: "#38495f"
            Rectangle {
                height: parent.height; radius: 2
                width: parent.width * Math.max(0, Math.min(1, gauge.value / gauge.limit))
                color: gauge.tint
                Behavior on width { NumberAnimation { duration: 125; easing.type: Easing.OutCubic } }
            }
        }
    }

    implicitWidth: Math.min(compact && !sample && !hasResult ? 340 : 536, notice.width ?? 456)
    implicitHeight: controlsHeight + replies.height + (hasResult && body.visible ? 8 : 0) + details.height
    radius: compact && !sample ? 21 : 16
    border.color: warning ? "#ffab9d" : mic ? "#76dcb9" : "#647d96"
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: "#fc101e30" }
        GradientStop { position: 1; color: "#fc15283e" }
    }

    Item {
        id: header
        readonly property int inset: root.width < 320 ? 10 : 14
        anchors { top: parent.top; left: parent.left; right: parent.right; leftMargin: inset; rightMargin: inset }
        height: root.large ? 48 : 42
        Row {
            id: brand
            anchors.verticalCenter: parent.verticalCenter
            spacing: 7
            Canvas {
                width: 21; height: 21
                anchors.verticalCenter: parent.verticalCenter
                onPaint: {
                    const c = getContext("2d")
                    c.reset()
                    c.lineWidth = 3.4
                    c.lineCap = "round"
                    c.beginPath()
                    c.moveTo(3, 3); c.lineTo(17.6, 18)
                    c.strokeStyle = "#75f1c5"; c.stroke()
                    c.beginPath()
                    c.moveTo(17.6, 3); c.lineTo(13.8, 7)
                    c.moveTo(7, 14); c.lineTo(3, 18)
                    c.strokeStyle = "#d6e9ff"; c.stroke()
                }
            }
            Label {
                visible: header.width >= 180 + privacy.width
                anchors.verticalCenter: parent.verticalCenter
                text: "InputX"; font.pixelSize: root.large ? 19 : 16; font.weight: Font.Bold; font.letterSpacing: -.45
            }
        }
        Row {
            objectName: "readiness"
            anchors { left: brand.right; leftMargin: root.width < 320 ? 7 : 13; verticalCenter: parent.verticalCenter }
            spacing: 6
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 7; height: 7; radius: 4
                color: !root.available ? "#9caabd" : root.working ? root.accent : root.mint
            }
            Label {
                objectName: "stateText"
                text: !root.available ? "Paused" : root.working ? "Busy" : "Ready"
                color: !root.available ? root.muted : root.working ? root.accent : root.mint
                font.weight: Font.DemiBold
            }
        }
        Row {
            id: privacy
            objectName: "privacy"
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: root.width < 320 ? 7 : 12
            Row {
                visible: root.notice.voiceEnabled !== false || root.mic
                spacing: 4
                anchors.verticalCenter: parent.verticalCenter
                Canvas {
                    width: 17; height: 18
                    anchors.verticalCenter: parent.verticalCenter
                    property bool active: root.mic
                    onActiveChanged: requestPaint()
                    onPaint: {
                        const c = getContext("2d")
                        c.reset()
                        c.lineWidth = 1.55
                        c.strokeStyle = active ? "#72f4c4" : "#adb9ca"
                        c.lineCap = "round"
                        c.beginPath()
                        c.roundedRect(6, 1.5, 5, 8.8, 2.5, 2.5)
                        c.moveTo(2.8, 8)
                        c.arc(8.5, 8, 5.7, Math.PI, 0, true)
                        c.moveTo(8.5, 13.7); c.lineTo(8.5, 16.5)
                        c.stroke()
                        if (!active) {
                            c.beginPath(); c.moveTo(1.5, 2.5); c.lineTo(15.4, 16.4)
                            c.strokeStyle = "#121926"; c.lineWidth = 4; c.stroke()
                            c.strokeStyle = "#adb9ca"; c.lineWidth = 1.5; c.stroke()
                        }
                    }
                }
                Item {
                    // Busy hands-free input still listens for cancellation.
                    // Preserve the mic indicator even when the two labels stack.
                    readonly property bool stacked: root.stopOnly && header.width < 264 + source.width
                    width: stacked ? Math.max(micState.width, stopHint.width)
                        : micState.width + (root.stopOnly ? 7 + stopHint.width : 0)
                    height: stacked ? micState.height + stopHint.height : Math.max(micState.height, stopHint.height)
                    anchors.verticalCenter: parent.verticalCenter
                    Label {
                        id: micState
                        objectName: "micState"
                        y: parent.stacked ? 0 : (parent.height - height) / 2
                        text: root.mic ? "Mic on" : "Mic off"
                        color: root.mic ? root.mint : root.muted
                        font.pixelSize: root.large ? 15 : 12
                    }
                    Rectangle {
                        id: stopHint
                        objectName: "stopHint"
                        visible: root.stopOnly
                        x: parent.stacked ? 0 : micState.width + 7
                        y: parent.stacked ? micState.height : 0
                        width: stopLabel.implicitWidth + (parent.stacked ? 0 : 12)
                        height: stopLabel.implicitHeight + (parent.stacked ? 0 : 7)
                        radius: 7
                        color: parent.stacked ? "transparent" : "#44342b"
                        Label {
                            id: stopLabel
                            anchors.centerIn: parent
                            text: "Stop only"
                            color: "#ffca96"
                            font { pixelSize: root.large ? 14 : 11; weight: Font.DemiBold }
                        }
                    }
                }
            }
            Rectangle {
                id: source
                width: Math.max(57, sourceText.implicitWidth + 16); height: root.large ? 28 : 23; radius: 7
                color: root.luna || root.notice.lunaTest ? "#483960" : "#2a415b"
                Label {
                    id: sourceText
                    anchors.centerIn: parent
                    text: root.sourceLabel
                    color: root.luna ? "#e1ceff" : "#d3deeb"
                    font.pixelSize: root.large ? 14 : 12; font.weight: Font.DemiBold
                }
            }
        }
    }
    Item {
        id: filters
        objectName: "voiceFilters"
        readonly property bool focused: root.mic && (root.notice.voiceFocus === true || root.notice.focusPaused === true)
        readonly property bool filtering: root.mic && root.notice.filtering === true
        anchors { top: header.bottom; left: header.left; right: header.right }
        visible: focused || filtering
        height: visible ? root.large ? 26 : 23 : 0
        Label {
            width: parent.width
            objectName: "filterStatus"
            text: [filters.focused ? (root.notice.focusPaused ? "Voice focus paused" : "Voice focus") : "",
                   filters.filtering ? "Noise filter" : ""]
                .filter(Boolean).join("   ·   ")
            color: root.mint
            horizontalAlignment: Text.AlignRight
            font.pixelSize: root.large ? 14 : 12
        }
    }
    Item {
        id: chapter
        objectName: "demoChapter"
        readonly property var dataPoint: root.notice.chapter ?? null
        visible: root.working && !!dataPoint
        height: visible ? (root.large ? 40 : 35) : 0
        anchors { top: filters.bottom; left: header.left; right: header.right }
        Label {
            objectName: "chapterTitle"
            anchors { left: parent.left; right: remaining.left; rightMargin: 8 }
            text: chapter.dataPoint ? chapter.dataPoint.number + "/" + chapter.dataPoint.total
                                      + "    " + chapter.dataPoint.label : ""
            color: root.mint
            font.weight: Font.DemiBold
        }
        Label {
            id: remaining
            objectName: "demoClock"
            anchors.right: parent.right
            text: Math.floor(root.demoSeconds / 60) + ":" + String(root.demoSeconds % 60).padStart(2, "0")
            color: root.muted
        }
        Row {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: 8 }
            spacing: 5
            Repeater {
                model: chapter.dataPoint?.total ?? 0
                Rectangle {
                    required property int index
                    width: (chapter.width + 5) / (chapter.dataPoint?.total ?? 1) - 5
                    height: 3; radius: 2
                    color: index < (chapter.dataPoint?.number ?? 0) ? root.mint : "#394d61"
                }
            }
        }
    }
    Rectangle {
        id: rail
        visible: !root.compact || root.hasResult
        anchors { top: chapter.bottom; left: header.left; right: header.right }
        height: 1
        color: "#364352"
        Rectangle {
            visible: root.working
            width: parent.width * .25; height: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "transparent" }
                GradientStop { position: .5; color: root.accent }
                GradientStop { position: 1; color: "transparent" }
            }
            SequentialAnimation on x {
                running: root.working
                loops: Animation.Infinite
                NumberAnimation { to: rail.width * .75; duration: 960; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0; duration: 960; easing.type: Easing.InOutSine }
            }
        }
    }
    Column {
        id: replies
        objectName: "replies"
        readonly property int room: root.heightLimit - root.controlsHeight - details.height
            - (body.visible ? 8 : 0) - (root.transcript && root.outcome ? spacing : 0)
        readonly property bool scrollable: heardRow.overflow || resultRow.overflow
        visible: root.hasResult
        anchors { top: rail.bottom; topMargin: 8; left: rail.left; right: rail.right }
        height: visible ? implicitHeight : 0
        spacing: root.large ? 7 : 5
        Reply {
            id: heardRow
            objectName: "heard"
            caption: root.notice.transcriptLabel || "Heard"
            message: root.transcript
            accent: "#a5d4ff"
            budget: Math.max(38, replies.room - (root.outcome ? Math.min(resultRow.implicitHeight, Math.ceil(replies.room/2)) : 0))
        }
        Reply {
            id: resultRow
            objectName: "outcome"
            caption: root.echoed ? "Result" : root.verdictText
            message: root.echoed ? root.verdictText : root.outcome
            accent: root.resultColor
            budget: Math.max(38, replies.room - heardRow.height)
        }
    }
    Column {
        id: body
        visible: !root.compact
        anchors { top: replies.bottom; topMargin: root.hasResult ? 8 : 0; left: rail.left; right: rail.right }
        spacing: 6
        Label {
            objectName: "feedback"
            visible: !root.duplicate && !!root.title
            width: parent.width - (root.listening ? 85 : 0)
            text: root.title
            font.pixelSize: (text.length > 38 ? 16 : 18) + (root.large ? 2 : 0)
            font.letterSpacing: -.2
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
            maximumLineCount: 14
        }
        Rectangle {
            id: destination
            objectName: "destination"
            visible: !!root.goal
            width: parent.width
            height: root.large ? 46 : root.shortTile ? 30 : 38
            radius: 10
            color: "#183e42"
            readonly property bool narrow: width < 348
            Label {
                id: goalTag
                visible: !destination.narrow
                anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                text: "GOAL"
                color: root.mint
                font { pixelSize: root.large ? 13 : 11; weight: Font.Bold; letterSpacing: 1 }
            }
            Label {
                objectName: "goalName"
                anchors { left: goalTag.visible ? goalTag.right : parent.left; leftMargin: 10; right: compass.left; rightMargin: 7; verticalCenter: parent.verticalCenter }
                text: root.goal ? root.label(root.goal.id) : ""
                font { pixelSize: root.large ? 18 : 15; weight: Font.Bold }
                color: "#fff4df"
            }
            Rectangle {
                id: compass
                width: root.large ? 32 : root.shortTile ? 22 : 26; height: width; radius: width / 2
                anchors { right: direction.left; rightMargin: 7; verticalCenter: parent.verticalCenter }
                color: root.mint
                Canvas {
                    objectName: "goalArrow"
                    width: 20; height: 20
                    anchors.centerIn: parent
                    rotation: root.goal?.angle ?? 0
                    onPaint: {
                        const c = getContext("2d")
                        c.fillStyle = "#103038"
                        c.beginPath()
                        c.moveTo(10, 1); c.lineTo(18, 18); c.lineTo(10, 14); c.lineTo(2, 18)
                        c.fill()
                    }
                }
            }
            Label {
                id: direction
                objectName: "goalDirection"
                anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                text: root.goal ? root.label(root.goal.direction) + " · " + root.goal.distance.toFixed(1)
                    + (destination.narrow ? " m" : " blocks") : ""
                color: root.mint
                font { pixelSize: root.large ? 17 : destination.narrow ? 13 : 14; weight: Font.Bold }
            }
        }
        Row {
            width: parent.width; spacing: 10
            Label {
                id: stageLabel
                text: (root.outcome && root.tag === root.verdictText ? "Next" : root.tag).toUpperCase()
                width: Math.min(implicitWidth, parent.width - 116)
                wrapMode: Text.Wrap
                color: root.accent
                font.weight: Font.Bold
                font.pixelSize: root.large ? 13 : 11
                font.letterSpacing: 1.1
                anchors.verticalCenter: parent.verticalCenter
            }
            Label {
                objectName: "stopShortcut"
                width: parent.width - stageLabel.width - parent.spacing
                text: {
                    const detail = root.notice.detail || ""
                    if (root.working && root.shortTile && detail.endsWith("Ctrl + Shift + F10"))
                        return "Stop · Ctrl+Shift+F10"
                    return root.working && root.width < 380 ? detail.replace(/ *\+ */g, "+") : detail
                }
                color: "#c3d0df"
                wrapMode: Text.Wrap
                maximumLineCount: 5
            }
        }
    }
    Row {
        objectName: "equalizer"
        visible: root.listening
        anchors { top: body.top; right: rail.right }
        height: 22; spacing: 2
        Repeater {
            model: 17
            Rectangle {
                required property int index
                anchors.verticalCenter: parent.verticalCenter
                width: 2.6; radius: 1.3
                height: 3 + 19 * (root.levels[index] || 0)
                color: root.mint
                Behavior on height { NumberAnimation { duration: 65 } }
            }
        }
    }
    Item {
        id: strip
        objectName: "signalStrip"
        anchors { bottom: details.top; left: header.left; right: header.right }
        height: root.large ? 42 : root.shortTile ? 30 : 36
        visible: !!root.sample
        readonly property var hit: root.sample?.crosshair
        readonly property var ahead: root.sample?.ahead
        readonly property bool narrow: width < 330
        readonly property string hazard: {
            const s = root.sample
            if (!s) return ""
            if (s.inLava) return "In lava"
            if (s.onFire) return "On fire"
            if (s.air < s.maxAir * .3) return "Low air"
            if (s.inWater) return "In water"
            if (ahead && ahead.kind !== "clear") {
                if (ahead.kind === "unknown") return "Unclear ahead"
                const name = ahead.kind === "blocked" ? "Obstacle" : root.label(ahead.kind)
                return name + (narrow ? " · " : " ahead · ") + ahead.distance.toFixed(1) + " m"
            }
            return ""
        }

        Rectangle { width: parent.width; height: 1; color: "#364352" }
        Row {
            id: vitals
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            Canvas {
                width: 16; height: 14
                anchors.verticalCenter: parent.verticalCenter
                onPaint: {
                    const c = getContext("2d")
                    c.fillStyle = "#ff91a4"
                    c.fillRect(2, 0, 5, 2); c.fillRect(9, 0, 5, 2)
                    c.fillRect(0, 2, 16, 4)
                    for (let i = 0; i < 4; i++) c.fillRect(i*2, i*2 + 6, 16 - i*4, 2)
                }
            }
            Label {
                text: root.sample ? root.sample.health + (strip.narrow ? "" : "/" + root.sample.maxHealth) : ""
                color: root.sample && root.sample.health <= root.sample.maxHealth * .3 ? "#ff9d9d" : "#f8e3e7"
                font.weight: Font.DemiBold
            }
            Label {
                visible: strip.width >= 390 && !root.expanded
                text: "  " + (root.sample?.bearing || "")
                color: root.muted
            }
        }
        Label {
            id: context
            objectName: "context"
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            width: Math.min(implicitWidth, strip.hazard ? parent.width - vitals.width - 80 : parent.width * .40)
            text: {
                const s = root.sample
                if (!s) return ""
                if (strip.hazard) return strip.hazard
                if (root.expanded || (strip.narrow && strip.hit)) return ""
                return s.held === "air" ? "Empty hand" : "Hand  " + root.label(s.held) + " ×" + s.count
            }
            color: strip.hazard ? root.honey : root.muted
            font.weight: strip.hazard ? Font.Bold : Font.Medium
        }
        Canvas {
            id: crosshair
            anchors { left: vitals.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
            width: 16; height: 16
            onPaint: {
                const c = getContext("2d")
                c.strokeStyle = "#b8d5f7"; c.lineWidth = 1.3
                c.beginPath()
                c.arc(8, 8, 5.5, 0, 2*Math.PI)
                c.moveTo(0, 8); c.lineTo(5, 8)
                c.moveTo(11, 8); c.lineTo(16, 8)
                c.moveTo(8, 0); c.lineTo(8, 5)
                c.moveTo(8, 11); c.lineTo(8, 16)
                c.stroke()
            }
        }
        Label {
            objectName: "reachText"
            anchors { left: crosshair.right; right: context.left; leftMargin: 6; rightMargin: 8; verticalCenter: parent.verticalCenter }
            text: !strip.hit ? (width < 120 ? "No hit" : "Nothing in reach") : root.label(strip.hit.id) +
                (strip.narrow && strip.hazard ? "" : " · " + strip.hit.distance.toFixed(1) + " m")
            color: strip.hit ? "#d0e7ff" : root.muted
        }
    }
    Column {
        id: details
        objectName: "details"
        visible: root.expanded
        anchors { bottom: parent.bottom; left: header.left; right: header.right }
        height: visible ? implicitHeight : 0
        bottomPadding: 12
        spacing: 10
        readonly property var s: root.sample
        readonly property var wear: s?.durability
        Rectangle { width: parent.width; height: 1; color: "#364352" }
        Row {
            id: gauges
            width: parent.width; spacing: 12
            visible: details.s?.food !== undefined
            readonly property real cell: (width - spacing * 2) / 3
            Gauge {
                width: gauges.cell; caption: "Food"; limit: 20
                value: details.s?.food ?? 0; tint: value <= 6 ? "#ff9d9d" : root.honey
            }
            Gauge {
                width: gauges.cell; caption: "Armor"; limit: 20
                value: details.s?.armor ?? 0; tint: "#adceff"
            }
            Gauge {
                width: gauges.cell; caption: "Air"; limit: 100; suffix: "%"
                value: details.s ? Math.ceil(100 * Math.max(0, details.s.air) / details.s.maxAir) : 0
                tint: value < 30 ? "#ff9d9d" : root.mint
            }
        }
        Item {
            width: parent.width; height: held.height
            Label {
                id: held
                objectName: "gear"
                anchors { left: parent.left; right: durability.left; rightMargin: 8 }
                text: !details.s ? "" : (details.s.slot ? "Slot " + details.s.slot + "   ·   " : "") +
                    (details.s.held === "air" ? "Empty hand" : root.label(details.s.held)
                    + (details.s.count > 1 ? " ×" + details.s.count : ""))
            }
            Label {
                id: durability
                objectName: "durability"
                anchors.right: parent.right
                text: details.wear ? "Durability " + Math.ceil(100 * details.wear.remaining / details.wear.max) + "%" : ""
                color: details.wear && details.wear.remaining / details.wear.max < .2 ? root.honey : root.muted
                font.pixelSize: root.large ? 14 : 12
            }
        }
        Grid {
            id: stock
            objectName: "stock"
            visible: !!details.s?.supplies
            width: parent.width
            columns: 3; spacing: 5
            Repeater {
                model: ["logs", "planks", "sticks", "cobblestone", "torches", "freeSlots"]
                Rectangle {
                    required property string modelData
                    width: (stock.width - 2 * stock.spacing) / 3
                    height: root.large ? 30 : 25; radius: 7; color: "#26374c"
                    Label {
                        objectName: parent.modelData + "Label"
                        anchors { left: parent.left; leftMargin: strip.narrow ? 4 : 6; right: count.left; rightMargin: 2; verticalCenter: parent.verticalCenter }
                        text: parent.modelData === "freeSlots" ? (strip.narrow ? "Free" : "Free slots")
                            : parent.modelData === "cobblestone" ? "Cobble" : root.label(parent.modelData)
                        font.pixelSize: strip.narrow ? 11 : root.large ? 14 : 12
                        color: root.muted
                    }
                    Label {
                        id: count
                        objectName: parent.modelData
                        anchors { right: parent.right; rightMargin: strip.narrow ? 4 : 6; verticalCenter: parent.verticalCenter }
                        text: details.s?.supplies?.[parent.modelData] ?? ""
                        font { pixelSize: strip.narrow ? 11 : root.large ? 15 : 13; weight: Font.Bold }
                        color: parent.modelData === "freeSlots" ? root.mint : "#f3f7fc"
                    }
                }
            }
        }
        Label {
            objectName: "world"
            visible: details.s?.dayTime !== undefined
            width: parent.width
            text: !visible ? "" : root.clockText(details.s.dayTime) + "   ·   " + root.label(details.s.weather)
                + "   ·   Facing " + details.s.bearing
            color: root.muted
            font.pixelSize: root.large ? 14 : 12
        }
    }
}
