pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root
    property var notice: ({ mode: "off" })
    readonly property bool listening: notice.mode === "listen"
    readonly property bool mic: notice.mic === true
    readonly property bool working: notice.mode === "busy"
    readonly property bool compact: notice.mode === "idle"
    readonly property bool armed: notice.armed === true
    readonly property bool warning: notice.mode === "error" || notice.mode === "stopped"
    readonly property color mint: "#72f4c4"
    readonly property color muted: "#adb9ca"
    readonly property color lavender: "#c3afff"
    readonly property color accent: warning ? "#ffc094" : working ? "#93d4ff" : mint
    readonly property string tag: notice.stage || (listening ? "Listening" : notice.mode === "done" ?
        "Done" : warning ? (armed ? "Notice" : "Stopped") : armed ? "Ready" : "Standby")
    property var levels: Array(17).fill(0)

    component Label: Text {
        font.family: "Inter"
        font.pixelSize: 13
        font.weight: Font.Medium
        color: "#f3f7fc"
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }

    Socket {
        id: channel
        path: Quickshell.env("INPUTX_DISPLAY")
        connected: true
        parser: SplitParser {
            splitMarker: "\n"
            onRead: data => {
                const n = JSON.parse(data)
                if (n.mode === "exit") {
                    channel.connected = false
                    Qt.quit()
                    return
                }
                root.notice = n
                root.levels = n.mode === "listen" ? root.levels.slice(1).concat([n.level]) : Array(17).fill(0)
                collapse.stop()
                if (["ready", "done", "error", "stopped"].includes(n.mode)) collapse.restart()
            }
        }
        onConnectionStateChanged: if (!connected) Qt.quit()
    }

    Timer {
        id: collapse
        interval: Math.min(12500, Math.max(3800, (root.notice.title || "").length * 60))
        onTriggered: root.notice = Object.assign({}, root.notice, {mode: "idle"})
    }

    PanelWindow {
        id: overlay
        visible: root.notice.mode !== "off" && channel.connected
        screen: Quickshell.screens.find(s => s.name === root.notice.monitor) ?? Quickshell.screens[0]
        anchors { top: true; left: true }
        margins {
            top: root.notice.top ?? 0
            left: (root.notice.left ?? 0) + Math.round(((root.notice.width ?? 456) - overlay.implicitWidth) / 2)
        }
        implicitWidth: Math.min(root.compact ? 360 : 456, root.notice.width ?? 456)
        implicitHeight: root.compact ? 46 : Math.ceil(body.implicitHeight) + 76
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        WlrLayershell.namespace: "inputx-voice"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        mask: Region { width: 0; height: 0 }

        Rectangle {
            anchors.fill: parent
            radius: root.compact ? 23 : 18
            border.color: root.warning ? "#aa785c" : root.mic ? "#76dcb9" : "#556477"
            border.width: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "#fa101e27" }
                GradientStop { position: 0.54; color: "#fa101722" }
                GradientStop { position: 1; color: "#fa171e2c" }
            }
            Item {
                id: header
                anchors { top: parent.top; left: parent.left; right: parent.right; leftMargin: 15; rightMargin: 12 }
                height: root.compact ? 46 : 48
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
                        visible: header.width >= 282
                        anchors.verticalCenter: parent.verticalCenter
                        text: "InputX"; font.pixelSize: 16; font.weight: Font.Bold; font.letterSpacing: -.45
                    }
                }
                Row {
                    anchors { left: brand.right; leftMargin: 13; verticalCenter: parent.verticalCenter }
                    spacing: 6
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 7; height: 7; radius: 4
                        color: root.armed ? root.mint : "#9caabd"
                    }
                    Label {
                        text: root.armed ? "Armed" : "Disarmed"
                        color: root.armed ? root.mint : root.muted
                        font.weight: Font.DemiBold
                    }
                }
                Row {
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    spacing: header.width > 320 ? 13 : 8
                    Row {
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
                        Label {
                            visible: header.width >= 325
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.mic ? "Mic on" : "Mic off"
                            color: root.mic ? root.mint : root.muted
                            font.pixelSize: 12
                        }
                    }
                    Rectangle {
                        width: 74; height: 26; radius: 13
                        color: "#283240"
                        border.color: "#3d4a5b"
                        Label {
                            anchors.centerIn: parent
                            text: "On device"
                            color: "#c4cedc"
                            font.pixelSize: 12; font.weight: Font.DemiBold
                        }
                    }
                }
            }
            Rectangle {
                id: rail
                visible: !root.compact
                anchors { top: header.bottom; left: parent.left; right: parent.right; leftMargin: 16; rightMargin: 16 }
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
                id: body
                visible: !root.compact
                anchors { top: rail.bottom; topMargin: 11; left: rail.left; right: rail.right }
                spacing: 7
                Label {
                    width: parent.width - (root.listening ? 85 : 0)
                    text: root.notice.title || ""
                    font.pixelSize: text.length > 38 ? 16 : 19
                    font.letterSpacing: -.2
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    maximumLineCount: 10
                }
                Row {
                    width: parent.width; spacing: 10
                    Label {
                        id: tag
                        text: root.tag.toUpperCase()
                        color: root.accent
                        font.weight: Font.Bold
                        font.pixelSize: 11
                        font.letterSpacing: 1.15
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Label {
                        width: parent.width - tag.width - parent.spacing
                        text: root.notice.detail || ""
                        font.pixelSize: 13
                        color: "#c3d0df"
                        wrapMode: Text.WordWrap
                        maximumLineCount: 3
                    }
                }
            }
            Row {
                visible: root.listening
                anchors { top: body.top; right: rail.right }
                height: 24; spacing: 2
                Repeater {
                    model: 17
                    Rectangle {
                        required property int index
                        anchors.verticalCenter: parent.verticalCenter
                        width: 2.6; radius: 1.3
                        height: 3 + 22 * (root.levels[index] || 0)
                        color: root.mint
                        Behavior on height { NumberAnimation { duration: 65 } }
                    }
                }
            }
        }
    }
}
