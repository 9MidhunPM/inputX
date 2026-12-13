pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: button
    property string iconId: ""
    property string caption: ""
    property color fill: "#25394e"
    property color ink: "#fff8e9"
    property bool vertical: false
    property bool current: false
    property int number: 0
    property bool opensPage: false
    property int iconSize: vertical ? Math.min(102, height * .53, width * .62) : 33
    property int lettering: vertical ? 22 : 17
    property int rounding: vertical ? 20 : 14
    readonly property bool numbered: enabled && number >= 1 && number <= 9
    padding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    Accessible.description: [caption, opensPage ? "Opens a menu" : "", numbered ? "Key " + number : ""].filter(Boolean).join(". ")
    Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
    Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
    scale: down ? .96 : 1
    Behavior on scale { NumberAnimation { duration: 85; easing.type: Easing.OutCubic } }
    background: Rectangle {
        radius: button.rounding
        color: button.vertical ? Qt.darker(button.fill, 1.32) : button.fill
        Rectangle {
            width: parent.width; height: parent.height - (button.vertical && !button.down ? 4 : 0)
            radius: parent.radius
            color: button.down ? Qt.darker(button.fill, 1.14)
                : button.hovered ? Qt.lighter(button.fill, 1.12) : button.fill
            border.width: button.visualFocus ? 4 : button.current ? 2 : 1
            border.color: button.visualFocus ? "#ffcf73" : button.current ? "#72f4c4" : "#28ffffff"
            Behavior on color { ColorAnimation { duration: 110 } }
        }
    }
    contentItem: Item {
        id: area
        readonly property int gap: !button.iconId ? 0 : button.vertical || width < 110 ? 5 : 10
        readonly property int insetLeft: !button.vertical && button.numbered ? badge.width + 14 : 8
        readonly property int insetRight: !button.vertical && button.opensPage ? 28 : 8
        readonly property real groupWidth: symbol.width + gap + Math.min(lines.width, Math.max(label.implicitWidth, subtitle.implicitWidth))
        Image {
            id: symbol
            source: button.iconId ? "art/" + button.iconId + ".svg" : ""
            sourceSize: Qt.size(208,208)
            width: !button.iconId ? 0 : button.vertical
                ? Math.max(1, Math.min(button.iconSize, area.height - lines.height - area.gap - 16))
                : button.iconSize
            height: width
            x: button.vertical ? (area.width - width) / 2
                : area.insetLeft + Math.max(0, (area.width - area.insetLeft - area.insetRight - area.groupWidth) / 2)
            y: button.vertical ? Math.max(4, (area.height - 4 - height - area.gap - lines.height) / 2)
                : (area.height - height) / 2
            fillMode: Image.PreserveAspectFit
            mipmap: true
            opacity: button.enabled ? 1 : .55
        }
        Column {
            id: lines
            width: Math.max(1, area.width - area.insetLeft - area.insetRight - (button.vertical ? 0 : symbol.width + area.gap))
            x: button.vertical || !button.iconId ? area.insetLeft : symbol.x + symbol.width + area.gap
            y: button.vertical ? symbol.y + symbol.height + area.gap : (area.height - height) / 2
            spacing: 3
            Text {
                id: label
                width: parent.width
                text: button.text
                textFormat: Text.PlainText
                color: button.ink
                horizontalAlignment: button.vertical || !button.iconId ? Text.AlignHCenter : Text.AlignLeft
                font { family: "Inter"; weight: Font.Bold; pixelSize: button.lettering }
                minimumPixelSize: 14
                fontSizeMode: Text.Fit
                wrapMode: Text.Wrap
                maximumLineCount: 2
            }
            Text {
                id: subtitle
                visible: button.caption !== ""
                width: parent.width
                text: button.caption
                textFormat: Text.PlainText
                color: button.ink
                opacity: .91
                horizontalAlignment: button.vertical ? Text.AlignHCenter : Text.AlignLeft
                font { family: "Inter"; weight: Font.Medium; pixelSize: 15 }
                minimumPixelSize: 13
                fontSizeMode: Text.Fit
                wrapMode: Text.Wrap
                maximumLineCount: 2
            }
        }
        Rectangle {
            id: badge
            visible: button.numbered
            x: 9; y: button.vertical ? 9 : (parent.height - height) / 2
            width: button.width < 165 ? 21 : 25
            height: width
            radius: 7
            color: Qt.alpha(button.ink, .12)
            Text {
                anchors.centerIn: parent
                text: button.number
                color: button.ink
                font { family: "Inter"; pixelSize: 15; weight: Font.Bold }
            }
        }
        Text {
            visible: button.opensPage
            x: parent.width - width - 12
            y: button.vertical ? 3 : (parent.height - height) / 2
            text: "›"
            color: button.ink
            font { family: "Inter"; pixelSize: 28; weight: Font.Bold }
        }
    }
}
