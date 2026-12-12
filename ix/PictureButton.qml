pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: button
    property string iconId: ""
    property string caption: ""
    property color fill: "#25394e"
    property color ink: "#f4f9fd"
    property bool vertical: false
    property bool current: false
    property int iconSize: vertical ? Math.min(102, height * .52, width * .67) : 33
    property int lettering: vertical ? 21 : 17
    property int rounding: vertical ? 20 : 14
    padding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    Accessible.description: caption
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()
    scale: down ? .96 : 1
    Behavior on scale { NumberAnimation { duration: 85; easing.type: Easing.OutCubic } }
    background: Rectangle {
        radius: button.rounding
        color: button.down ? Qt.darker(button.fill, 1.17) : button.hovered ? Qt.lighter(button.fill, 1.1) : button.fill
        border.width: button.visualFocus ? 4 : 1
        border.color: button.visualFocus ? "#fff9ce" : button.current ? "#7aefd1" : "#25ffffff"
        Behavior on color { ColorAnimation { duration: 110 } }
    }
    contentItem: Item {
        id: area
        readonly property real gap: button.iconId ? 9 : 0
        readonly property real groupWidth: symbol.width + gap + Math.min(lines.implicitWidth, lines.width)
        Image {
            id: symbol
            source: button.iconId ? "art/" + button.iconId + ".svg" : ""
            sourceSize: Qt.size(208,208)
            width: button.iconId ? button.iconSize : 0
            height: width
            x: button.vertical ? (area.width - width) / 2 : Math.max(8, (area.width - area.groupWidth) / 2)
            y: button.vertical ? Math.max(3, (area.height - height - area.gap - lines.height) / 2) : (area.height - height) / 2
            fillMode: Image.PreserveAspectFit
            mipmap: true
        }
        Column {
            id: lines
            width: area.width - (button.vertical ? 16 : symbol.width + area.gap + 16)
            x: button.vertical || !button.iconId ? 8 : symbol.x + symbol.width + area.gap
            y: button.vertical ? symbol.y + symbol.height + area.gap : (area.height - height) / 2
            spacing: 4
            Text {
                width: parent.width
                text: button.text
                textFormat: Text.PlainText
                color: button.ink
                horizontalAlignment: button.vertical || !button.iconId ? Text.AlignHCenter : Text.AlignLeft
                font { family: "Inter"; weight: Font.Bold; pixelSize: button.lettering }
                minimumPixelSize: 14
                fontSizeMode: Text.Fit
                wrapMode: Text.WordWrap
                maximumLineCount: 2
            }
            Text {
                visible: button.caption !== ""
                width: parent.width
                text: button.caption
                textFormat: Text.PlainText
                color: button.ink
                opacity: .87
                horizontalAlignment: button.vertical ? Text.AlignHCenter : Text.AlignLeft
                font { family: "Inter"; weight: Font.Medium; pixelSize: 15 }
                minimumPixelSize: 12
                fontSizeMode: Text.Fit
                maximumLineCount: 1
            }
        }
    }
}
