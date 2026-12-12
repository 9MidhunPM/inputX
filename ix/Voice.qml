pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root
    property var dock: ({})
    property string token: ""
    readonly property bool playing: !!dock.monitor && panel.notice.mode !== "off" && channel.connected
    function send(event, index = -1) {
        channel.write(JSON.stringify({event, index, token: event === "pick" ? token : dock.token}) + "\n")
        channel.flush()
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
                if (n.mode === "dock") { root.dock = n; return }
                if (n.mode === "pictures") {
                    board.reset(n.pages)
                    root.token = n.token
                    return
                }
                if (n.mode === "dismiss") { root.token = ""; return }
                panel.receive(n)
            }
        }
        onConnectionStateChanged: if (!connected) Qt.quit()
    }

    PanelWindow {
        id: dockWindow
        visible: root.playing && !root.token
        screen: overlay.screen
        WlrLayershell.namespace: "inputx-touch"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        anchors { top: true; left: true }
        margins {
            top: Math.max(0,(root.dock.top ?? 0) + (root.dock.height ?? 0) - 94)
            left: Math.max(0,(root.dock.left ?? 0) + 18)
        }
        implicitHeight: 68
        implicitWidth: buttons.implicitWidth
        Row {
            id: buttons
            spacing: 9
            PictureButton {
                enabled: panel.notice.mode !== "busy"
                opacity: enabled ? 1 : .45
                text: panel.armed ? "Actions" : "Arm InputX"
                width: 164; height: 66
                iconId: "grid"; iconSize: 38
                fill: "#122839"
                onClicked: root.send(panel.armed ? "open" : "arm")
            }
            PictureButton {
                visible: panel.armed
                text: "■ Stop"; height: 66; width: 99
                fill: "#ff918c"; ink: "#361822"
                onClicked: root.send("stop")
            }
        }
    }
    PanelWindow {
        id: menu
        visible: !!root.token && channel.connected
        screen: overlay.screen
        anchors { top: true; left: true }
        implicitWidth: Math.max(310, Math.min(878,(root.dock.width ?? 900)-24))
        implicitHeight: Math.max(316, Math.min(596,(root.dock.height ?? 650)-24))
        margins {
            top: Math.max(0, (root.dock.top ?? 0) + ((root.dock.height ?? 0)-menu.implicitHeight)/2)
            left: Math.max(0, (root.dock.left ?? 0) + ((root.dock.width ?? 0)-menu.implicitWidth)/2)
        }
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        WlrLayershell.namespace: "inputx-pictures"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
        PictureBoard {
            id: board
            anchors.fill: parent
            onPicked: index => {
                if (root.token) root.send("pick", index)
                root.token = ""
            }
            onStopped: root.send("stop")
        }
    }
    PanelWindow {
        id: overlay
        visible: panel.notice.mode !== "off" && channel.connected && !root.token
        screen: Quickshell.screens.find(s => s.name === panel.notice.monitor) ?? Quickshell.screens[0]
        anchors { top: true; left: true }
        margins {
            top: panel.notice.top ?? 0
            left: (panel.notice.left ?? 0) + Math.round(((panel.notice.width ?? 456) - overlay.implicitWidth) / 2)
        }
        implicitWidth: panel.implicitWidth
        implicitHeight: panel.implicitHeight
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        WlrLayershell.namespace: "inputx-voice"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        mask: Region { width: 0; height: 0 }

        VoicePanel {
            id: panel
            anchors.fill: parent
        }
    }
}
