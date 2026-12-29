import QtQuick
import QtQuick.Layouts
import App 1.0
import "../Theme.js" as Theme

// A link's href is the name passed to Controller.openData.
Text {
    id: root

    required property string modelData

    Layout.fillWidth: true
    text: modelData
    textFormat: Text.StyledText
    color: Theme.textSoft
    linkColor: Theme.accent
    font.pixelSize: Theme.fontSize
    wrapMode: Text.Wrap
    onLinkActivated: link => Controller.openData(link)

    HoverHandler {
        enabled: root.hoveredLink !== ""
        cursorShape: Qt.PointingHandCursor
    }
}
