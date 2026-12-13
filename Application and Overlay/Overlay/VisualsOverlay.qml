import QtQuick 2.15

Rectangle {
    id: visualsRoot
    color: "transparent"

    property bool outlineEnabled: true
    property int outlineThickness: 3
    property color outlineColor: "#ff4dc4"
    property bool fovCircleEnabled: false
    property color fovCircleColor: "#ff4dc4"
    property real fovDegrees: 100
    property bool targetLineEnabled: false
    property color targetLineColor: "#ffffff"
    property bool targetVisible: false
    property bool targetAligned: false
    property bool targetInFov: false
    property real targetX: 0
    property real targetY: 0
    property color alignedTargetColor: "#55e391"
    property real alignmentRadius: 0
    property real startCircleRadius: 6
    property real targetWidth: 80
    property real targetHeight: 160
    property real screenCenterX: width / 2
    property real screenCenterY: height / 2
    property var detections: []

    Rectangle {
        id: fovCircle
        visible: fovCircleEnabled
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height) * Math.max(1, Math.min(360, fovDegrees)) / 180
        height: width
        color: "transparent"
        radius: width / 2
        border.color: fovCircleColor
        border.width: 2
    }

    Repeater {
        model: visualsRoot.detections

        delegate: Rectangle {
            visible: visualsRoot.outlineEnabled
            x: modelData.x1
            y: modelData.y1
            width: Math.max(1, modelData.x2 - modelData.x1)
            height: Math.max(1, modelData.y2 - modelData.y1)
            color: "transparent"
            border.color: visualsRoot.outlineColor
            border.width: visualsRoot.outlineThickness
            opacity: modelData.state === "TRACKING" ? 0.7 : 1.0
        }
    }

    Rectangle {
        id: startCircle
        visible: targetLineEnabled && targetVisible
        width: startCircleRadius * 2
        height: width
        radius: width / 2
        x: screenCenterX - startCircleRadius
        y: screenCenterY - startCircleRadius
        color: "transparent"
        border.width: 2
        border.color: targetAligned ? alignedTargetColor : "#ef4444"
    }

    Rectangle {
        id: endCircle
        visible: targetLineEnabled && targetVisible
        width: alignmentRadius * 2
        height: width
        radius: width / 2
        x: targetX - alignmentRadius
        y: targetY - alignmentRadius
        color: "transparent"
        border.width: 2
        border.color: targetAligned ? alignedTargetColor : "#ef4444"
    }

    Rectangle {
        id: targetLine
        visible: targetLineEnabled && targetVisible
        x: screenCenterX
        y: screenCenterY - height / 2
        width: Math.sqrt(
            Math.pow(targetX - screenCenterX, 2)
            + Math.pow(targetY - screenCenterY, 2)
        )
        height: 2
        transformOrigin: Item.Left
        rotation: Math.atan2(
            targetY - screenCenterY,
            targetX - screenCenterX
        ) * 180 / Math.PI
        color: targetAligned ? alignedTargetColor : targetLineColor
    }
}
