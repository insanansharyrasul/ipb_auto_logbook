import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

ComboBox {
    id: root

    property bool compact: false
    property bool indicatorLeft: false

    implicitHeight: compact ? 34 : Theme.controlHeight
    font.pixelSize: compact ? Theme.fontSizeSmall : Theme.fontSize
    leftPadding: indicatorLeft ? 28 : Theme.spaceMd - 2
    rightPadding: indicatorLeft ? Theme.spaceMd - 2 : 28

    background: Rectangle {
        radius: root.compact ? Theme.radiusXs : Theme.radiusSm
        color: Theme.surface
        border.width: 1
        border.color: root.hovered ? Theme.borderStrong : Theme.border
    }

    contentItem: Text {
        text: root.displayText
        color: Theme.text
        font: root.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    indicator: Text {
        x: root.indicatorLeft ? Theme.spaceSm : root.width - width - Theme.spaceSm
        y: (root.height - height) / 2
        text: "▾"
        color: Theme.muted
        font.pixelSize: 12
    }

    delegate: ItemDelegate {
        width: root.width
        height: root.compact ? 32 : 36
        highlighted: root.highlightedIndex === index

        contentItem: Text {
            text: modelData
            color: Theme.text
            font: root.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }

        background: Rectangle {
            color: highlighted || hovered ? Theme.surfaceHover : Theme.surface
        }
    }

    popup: Popup {
        y: root.height + 2
        width: root.width
        implicitHeight: Math.min(contentItem.implicitHeight + 2, 260)
        padding: 1

        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        }

        background: Rectangle {
            color: Theme.surface
            border.width: 1
            border.color: Theme.border
            radius: root.compact ? Theme.radiusXs : Theme.radiusSm
        }
    }
}
