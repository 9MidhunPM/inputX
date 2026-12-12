pragma ComponentBehavior: Bound
import QtQuick

PictureButton {
    property bool mic: false
    property bool narrow: false

    implicitWidth: narrow ? 86 : 124
    implicitHeight: 66
    iconId: "mic"
    iconSize: narrow ? 21 : 36
    lettering: narrow ? 15 : 17
    text: mic ? "Mute" : "Voice"
    current: mic
    fill: mic ? "#72f4c4" : "#203d5b"
    ink: mic ? "#103529" : "#f4f9fd"
    Accessible.description: mic
        ? "Microphone on. Mute hands-free listening with Super + Shift + ]."
        : "Microphone off. Start hands-free listening with Super + Shift + ]."
}
