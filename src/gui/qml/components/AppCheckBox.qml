import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

CheckBox {
    id: root

    spacing: text !== "" ? Theme.spaceSm : 0
    font.pixelSize: Theme.fontSize
    topPadding: 0
    bottomPadding: 0
    implicitWidth: text !== "" ? (indicator.width + spacing + contentItem.implicitWidth) : indicator.width
    implicitHeight: Math.max(indicator.height, text !== "" ? contentItem.implicitHeight : 0)

    indicator: Rectangle {
        implicitWidth: 18
        implicitHeight: 18
        x: 0
        y: (root.availableHeight - height) / 2
        radius: 4
        color: root.checked ? Theme.accent : Theme.surface
        border.width: 1
        border.color: root.checked ? Theme.accent : Theme.borderStrong

        Text {
            visible: root.checked
            anchors.centerIn: parent
            text: "✓"
            color: Theme.surface
            font.pixelSize: 12
            font.weight: Font.Bold
        }
    }

    contentItem: Text {
        visible: root.text !== ""
        text: root.text
        color: Theme.text
        font.pixelSize: Theme.fontSize
        leftPadding: root.text !== "" ? (root.indicator.width + root.spacing) : 0
        verticalAlignment: Text.AlignVCenter
    }

    HoverHandler {
        cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
    }
}
