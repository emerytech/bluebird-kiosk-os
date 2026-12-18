# BlueBird Kiosk OS installation and pairing

Internal pilot for dedicated Intel or AMD 64-bit players. QR pairing requires the corresponding BlueBird server pilot. This branch does not change the fleet release or enable pairing in production. Older media can erase storage without confirmation. Reject older, unsigned or unverified media. For an existing paired player use [supervised updates](STAGED_UPDATES.md).

## Only need a browser?

For public signage on a compatible online TV, skip installation and pairing. In the BlueBird admin console, select the campus and open **Signage → Browser display links** when available. Choose the Beacon Board display page or the Legacy Wall full-screen slideshow. Copy the entire URL and open it in a signed-out browser on the display. Use full screen, prevent sleep and test reopening after restart. Only share content intended for the public. Screen allowances still apply.

Existing consoles also offer public links in the individual editors. The regular Legacy Wall link includes navigation. Browser links do not provide managed emergency takeover, offline recovery or remote device controls. For those features, continue with the managed installation.

## Before you touch a disk

1. Get authorization to repurpose the player. Verify the backup can be restored and record recovery keys. Write down the target drive model and size. Unplug external storage and extra drives.
2. Have a dedicated PC with at least 4 GB of RAM and 64 GB of storage, a keyboard, a mouse or touch display, power, wired internet and a blank USB drive of at least 8 GB. Installation downloads Ubuntu packages and Chromium from XtraDeb. IT must approve these sources.
3. Have the district administrator verify the intended campus, product entitlement and unused kiosk license. Keep a phone or laptop at hand. If the new player already displays Welcome to BlueBird, skip to pairing.

## Install

1. Have IT verify the approved release signature and SHA-256. Use balenaEtcher on a separate computer. Choose **Flash from file**, open the ISO, then **Select target**. Verify the USB by size. **Flash** erases the USB. Wait for validation and eject. Decline any prompt to reformat.
2. Connect the display, Ethernet and keyboard to the player. Insert the USB. Power on and open the one-time boot menu (often F12, F11 or Esc). Choose the USB. Select **Start guided installation** and press Enter. If boot fails, check with IT before changing security settings.
3. Ubuntu handles installation. Move with Tab and arrow keys, toggle options with Space, and press Enter to select. Under Network configuration wait for a valid address, then select **Done**. If there is no address or your school requires special settings, contact IT.
4. Under Guided storage match the disk by model and capacity before choosing **Use an entire disk**. Follow IT policy on encryption, startup unlocks and recovery keys. Select **Done**. Review every filesystem, partition and used device. Select **Back** to correct mistakes or **Done** to proceed.
5. Enter your name, a unique computer name, a local administrator username and a unique strong password twice. Store credentials in the district vault. Select **Done**.
6. At the final destructive-action warning leave **No** selected if unsure. **Continue will erase the target disk**. Proceed only after confirming authorization, backup and drive identity.
7. Leave power and Ethernet connected. If an error appears, save the error for IT and stop. After success remove the USB when prompted, press Enter if requested and boot from internal storage. If the USB menu returns, check boot order without repeating the install.

## Pair one screen at a time

1. Choose **Set up this screen**. Keep Ethernet connected or select the approved Wi-Fi network, enter its password and tap **Connect**. Check the connection and choose **Continue**.
2. Leave **Pair your screen** visible. Use only the QR code on the physical player in front of you or go to bluebirdalerts.com/activate. The eight-character screen code expires in ten minutes. Never approve forwarded codes.
3. Verify the domain, then **Continue to BlueBird**. Sign in as a district administrator if requested and select the intended campus. Navigate through **Signage → Screens & devices → Kiosk management → Set up a screen** if needed.
4. Compare the screen code. Type all eight characters if missing. Choose an unused license for the correct location. Check the school on the **Approve** button before pressing it.
5. On the player compare the school name and identifier with the intended campus. Only tap **Confirm school** if both match. For a mismatch stop, contact IT, then use **New code**. A pending reservation can last up to ten minutes.
6. If QR pairing is unavailable and IT provided an unused license, use **Enter license instead**. Verify the license belongs to the intended campus before entering it. Enter the full BB-XXXX-XXXX-XXXX value, choose **Continue** and verify the linked school. This path directly redeems the license. Never enter a pairing code here.
7. Choose a private six-digit device PIN. Enter it on the left, repeat on the right, then select **Finish Setup**. Store the PIN for on-site staff separately from the OS password. Wait for **All set** and the restart.

## Verify before leaving

- In **Signage → Screens & devices** open **Managed kiosks**. Refresh and check the player name, campus and recent check-in. Open **Review screen assignments**. Verify the expected Legacy Wall or published Beacon Board, output and schedule for this player only.
- Check the picture on the physical display, touch response if applicable and normal wake behavior. A check-in alone does not prove successful rendering.
- On expiry use **New code** and repeat approval. If check-in fails check power and Ethernet and refresh. Contact IT for missing licenses, mismatched schools, boot problems or a stalled restart. Provide the player name, time and error. Keep private credentials and codes out of screenshots.
- Normal pairing needs no Tailscale account or inbound SSH. Do not open router ports or enable remote administration for installation.
