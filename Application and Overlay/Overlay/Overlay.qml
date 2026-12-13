import QtQuick 2.15

Rectangle {
    id: overlayRoot
    color: "transparent"
    opacity: 0
    property color themeColor: "#ff4dc4"
    property bool recoilEnabled: false
    property bool rapid_fireEnabled: false
    property bool softaimEnabled: false
    property bool triggerbotEnabled: false

    Component.onCompleted: fadeIn.start()

    NumberAnimation {
        id: fadeIn
        target: overlayRoot
        property: "opacity"
        from: 0
        to: 1
        duration: 260
        easing.type: Easing.OutCubic
    }

    FontLoader {
        id: nunito
        source: "../Application/fonts/NunitoVariable.ttf"
    }

    Rectangle {
        id: statusPanel
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.topMargin: 10
        anchors.leftMargin: 10
        width: contentColumn.width + 32
        height: contentColumn.implicitHeight + 32
        color: "transparent"

        Column {
            id: contentColumn
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.margins: 16
            width: 228
            spacing: 10

            Row {
                id: logoRow
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 8

                Image {
                    width: 27
                    height: 27
                    source: "../../Images/Aimstar logo/aimstar logo.svg"
                    fillMode: Image.PreserveAspectFit
                }

                Text {
                    text: "<font color='" + themeColor + "'>AIM</font>STAR"
                    textFormat: Text.RichText
                    color: "#f0f0f0"
                    font.family: nunito.name
                    font.pixelSize: 27
                    font.weight: Font.Medium
                    verticalAlignment: Text.AlignVCenter
                }
            }

            Column {
                id: statusColumn
                width: parent.width
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 5

                StatusRow {
                    label: "Recoil"
                    featureEnabled: recoilEnabled
                }

                StatusRow {
                    label: "Rapid Fire"
                    featureEnabled: rapid_fireEnabled
                }

                StatusRow {
                    label: "Softaim"
                    featureEnabled: softaimEnabled
                }

                StatusRow {
                    label: "Triggerbot"
                    featureEnabled: triggerbotEnabled
                }
            }
        }
    }

    component StatusRow: Row {
        property string label
        property bool featureEnabled
        anchors.horizontalCenter: parent.horizontalCenter
        width: 228
        height: 24
        visible: featureEnabled
        spacing: 0

        Text {
            width: parent.width
            text: parent.label
            color: overlayRoot.themeColor
            font.family: nunito.name
            font.pixelSize: 18
            font.weight: Font.Medium
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }

    }
}
