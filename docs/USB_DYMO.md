# Dell pilot • USB badge printing

This is a test build for a dedicated Intel or AMD 64-bit PC. It retains Beacon, Legacy Wall and Visitor mode. No printer or campus is preselected. The image is unsigned and is for supervised testing only.

## Installation

1. Back up the Dell. Disconnect extra drives. Use wired internet, a monitor, keyboard, mouse and a blank 8 GB or larger USB stick. Flashing erases the USB. Selecting the whole disk and confirming storage changes erases the chosen Dell drive.
2. Verify the ISO against the supplied SHA-256. Flash it as an image with Etcher and let it validate. On the Dell, press F12 at startup and choose the UEFI USB entry. Choose Start guided installation. Review networking and the target disk, create a unique local admin account and check the final confirmation carefully. Keep Ethernet connected for Ubuntu packages and the Chromium download. Remove the stick when prompted.
3. At first boot use **Enter license instead** and an unused BlueBird kiosk license for the intended school if QR pairing is unavailable. Verify the school and create the device PIN.
4. In BlueBird kiosk management open the new Dell, verify the device identity and enable **Visitor check-in kiosk**. Allow a heartbeat for the switch. Turn it off to return to the assigned board. Local tests work in any display mode.

## One local test

1. Connect the powered LabelWriter by USB and load a supported roll. Wait 15 seconds. Press Ctrl+Alt+B and enter the device PIN. Choose **Printer** and **Refresh**.
2. Select the detected model and match the roll number. Leave automatic printing off. Press **Print one test badge** once. Check that one label feeds, the text fits, and TEST / NO ACCESS is visible. Save printer settings to remember the selection.
3. A successful CUPS job reports software completion. Inspect the actual label before retrying. The local test uses no school queue, visitor record or real visitor data. If no device appears, check USB and power, then refresh. Never substitute a different printer model or roll.

The current USB match list includes LabelWriter 330, 400, 450 and their Turbo versions, 450 Twin Turbo and 4XL. A 350 Turbo is unconfirmed. The seven roll presets are 11356, 30252, 30256, 30323, 30364, 30857 and 99014. Only choose a roll supported by the exact device. Physical compatibility is pending.

## Live check-ins • separate from testing

Use one print agent per school. The existing cloud queue is school-wide. Review pending and previously claimed jobs before enabling an agent, especially NEN's old pending test. Other destinations claimed by the USB agent will be marked failed. Do not enable it alongside another printer agent. Do not change school settings for the local test.

After approval for live printing, set the school Visitors printer type to DYMO and its address to the literal marker usb-dymo.invalid. Leave the port at 9100. The current backend requires a nonempty address to enqueue. This reserved marker is matched locally, never contacted over the network. On the designated Dell, choose Printer → Automatic printing → Print school check-ins in Visitor mode, then Save printer settings. The agent polls only in Visitor mode with a ready selected queue. It renders plain text from BlueBird's six-field badge template and reports the CUPS result to BlueBird. A confirmation on the visitor screen means queued. Monitor the local Printer panel for the last result. If a printer disconnects, inspect the queue and physical output before retrying. Loss of an acknowledgement can cause a repeat job.

An administrator can switch automatic printing off and save before disconnecting the printer. School printer settings govern whether new jobs continue to accumulate. No live school settings are changed by installing this image.
