// From the project root after setup, run
// QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software qml6 tests/overlay-preview.qml
pragma ComponentBehavior: Bound
import QtQuick
import "../ix"

Window {
    id: win
    visible: true
    width: 840
    height: states.y + states.height + 32
    readonly property var examples: [
        {mode: "idle", armed: true},
        {mode: "listen", armed: true, mic: true, voiceFocus: true, filtering: true, expanded: true,
         title: "Listening…", detail: "Super + Shift + ] to mute"},
        {mode: "busy", armed: true, mic: true, title: "Checking the crosshair on the tree",
         stage: "Verifying", source: "Luna", detail: "Say stop or press Ctrl + Shift + F10"},
        {mode: "busy", armed: true, mic: true, title: "House   ·   8.7 blocks away",
         stage: "2/3 · Jumping up", detail: "Say stop or press Ctrl + Shift + F10"},
        {mode: "error", armed: true, mic: true, title: "The ground ahead is uncertain",
         detail: "Still listening   ·   Try another command"},
        {mode: "stopped", title: "Controls released", detail: "Super + Shift + [ to arm again"}
    ]
    Rectangle {
        id: page
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#243b45" }
            GradientStop { position: 1; color: "#1c2538" }
        }
        Text {
            x: 36; y: 29
            text: "InputX    /    Minecraft"
            color: "#ecfcff"
            font { family: "Inter"; pixelSize: 22; weight: Font.DemiBold }
        }
        Text {
            anchors { right: parent.right; rightMargin: 36; top: parent.top; topMargin: 36 }
            text: "Simulated signals"
            color: "#bcd1de"
            font { family: "Inter"; pixelSize: 14 }
        }
        Row {
            id: states
            x: 36; y: 80
            spacing: 32
            Repeater {
                model: [456, 280]
                Column {
                    id: series
                    required property int modelData
                    spacing: 14
                    Text {
                        color: "#87f4cd"
                        text: series.modelData === 456 ? "FULL WIDTH   /   456 PX" : "NARROW   /   280 PX"
                        font { family: "Inter"; pixelSize: 11; letterSpacing: 1.5; weight: Font.Bold }
                    }
                    Repeater {
                        model: win.examples
                        VoicePanel {
                            required property var modelData
                            Component.onCompleted: {
                                receive(Object.assign({width: series.modelData}, modelData))
                                if (listening) levels = [.1,.2,.4,.2,.5,.8,.4,.6,.9,.7,.8,.4,.3,.4,.5,.4,.2]
                                if (luna) waitSeconds = 4
                                receive({mode: "signals", signals: {
                                    health: 17, maxHealth: 20, air: 300, maxAir: 300, bearing: "NW",
                                    held: listening ? "stone_pickaxe" : "oak_planks", count: listening ? 1 : 32,
                                    slot: 3, armor: 8, food: 15, dayTime: 9350, weather: "clear",
                                    dimension: "overworld", speed: 0, entities: [],
                                    durability: listening ? {remaining: 86, max: 131} : null,
                                    supplies: {logs: 7, planks: 32, sticks: 8, cobblestone: 23, torches: 12, freeSlots: 9},
                                    crosshair: listening || (working && !luna) ? null : {id: "oak_log", distance: 3.3},
                                    ahead: {kind: warning ? "water" : working && !luna ? "step" : "clear", distance: 1.4},
                                    goal: working && !luna ? {id: "oak_door", distance: 8.3, direction: "right", angle: 37} : null
                                }})
                            }
                        }
                    }
                }
            }
        }
    }
    Timer {
        interval: 500
        running: true
        onTriggered: page.grabToImage(image => {
            Qt.exit(image.saveToFile(".local/overlay-preview.png") ? 0 : 1)
        })
    }
}
