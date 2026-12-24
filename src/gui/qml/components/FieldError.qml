import QtQuick
import QtQuick.Layouts
import "../Theme.js" as Theme
import "."

Text {
    required property AppTextField field

    Layout.fillWidth: true
    Layout.leftMargin: field.x
    Layout.topMargin: -Theme.spaceSm
    visible: field.invalid
    text: field.errorText
    color: Theme.danger
    font.pixelSize: Theme.fontSizeSmall
    wrapMode: Text.Wrap
}
