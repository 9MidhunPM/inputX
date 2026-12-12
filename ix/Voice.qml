pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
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
                panel.receive(n)
            }
        }
        onConnectionStateChanged: if (!connected) Qt.quit()
    }

    PanelWindow {
        id: overlay
        visible: panel.notice.mode !== "off" && channel.connected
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
