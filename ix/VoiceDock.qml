pragma ComponentBehavior: Bound
import QtQuick

// This surface never takes keyboard focus. Only the guard can confirm a
// microphone change, and Stop stays in the same place during every command.
Rectangle {
    id: root
    property int gameWidth: 900
    property int gameHeight: 650
    property bool voice: false
    property bool phone: false
    property bool mic: false
    property bool available: false
    property bool working: false
    property string phase: ""
    signal activated(string event)

    readonly property bool tight: gameWidth < 370 && voice
    // Reserve space for the centred hotbar using Minecraft's 320×240 GUI
    // scale steps. In a small tile lift the dock above the hotbar instead.
    readonly property int guiScale: Math.max(1, Math.floor(Math.min(gameWidth / 320, gameHeight / 240)))
    readonly property real sideSpace: gameWidth / 2 - 91 * guiScale - 24
    readonly property bool large: sideSpace >= (voice ? 427 : 284)
    readonly property int bottomInset: implicitWidth <= sideSpace ? 20 : 52 * guiScale + 8
    implicitWidth: row.implicitWidth + 12
    implicitHeight: row.implicitHeight + 12
    color: "#101e30"
    border.color: "#667d93"
    radius: 20

    Row {
        id: row
        x: 6; y: 6
        spacing: root.large ? 8 : 5
        PictureButton {
            objectName: "actionsButton"
            visible: !root.phone
            enabled: visible && root.available && !root.working
            opacity: enabled ? 1 : .65
            text: "Actions"
            width: root.large ? 158 : root.tight ? 96 : 118
            height: root.large ? 70 : 64
            iconId: root.tight ? "" : "grid"
            iconSize: root.large ? 38 : 27
            lettering: root.large ? 20 : 16
            fill: "#fff2d7"
            ink: "#102238"
            Accessible.description: "Open picture controls with a tap or Super + F8."
            onClicked: root.activated("open")
        }
        VoiceButton {
            objectName: "voiceButton"
            visible: root.voice && !root.phone
            narrow: root.tight
            width: root.large ? 135 : narrow ? 86 : 100
            height: root.large ? 70 : 64
            iconSize: root.large ? 36 : narrow ? 21 : 26
            lettering: root.large ? 19 : narrow ? 15 : 16
            mic: root.mic
            enabled: visible && root.available && !root.working &&
                     (mic ? root.phase === "voice" : ["idle", "armed"].includes(root.phase))
            opacity: enabled ? 1 : .65
            onClicked: root.activated(mic ? "voice-off" : "voice-on")
        }
        PictureButton {
            objectName: "stopButton"
            text: "■ Stop"
            height: root.large ? 70 : 64
            width: root.large ? 106 : root.tight ? 73 : 82
            lettering: root.large ? 20 : 16
            fill: "#ff9990"
            ink: "#341623"
            Accessible.name: "Stop"
            Accessible.description: "Stop the command immediately. Ctrl + Shift + F10."
            onClicked: root.activated("stop")
        }
    }
}
