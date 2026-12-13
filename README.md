# Tactula Companion for Home Assistant

Tactula Companion is a Home Assistant app for managing Tactula touchscreens. Pair your devices, share wallpapers and sounds, and copy dashboard layouts between screens without setting each one up from scratch.

Companion runs locally and handles image resizing and cropping for the devices. It's optional: Tactula still works without it.

## Features

### Device Management

- Automatic discovery of Tactula devices through Home Assistant MQTT.
- Secure pairing with physical touchscreen confirmation.
- Manage multiple Tactula devices from a single interface.
- Custom device display names.
- Online and offline status monitoring.
- Automatic firmware version reporting.
- Automatic IP address reporting.
- Automatic display resolution and orientation detection.
- Secure device unpairing.

### Layout Copying

- Copy pages, tiles, widget settings, visibility layers and both screen orientations.
- Copy custom PNG icons, including on/off images.
- Convert v2 Climate, Media Player and Bambu widgets for compatible v3 firmware.
- Check for required extensions before copying. Install and configure those on the destination yourself.
- Show transfer progress and check the saved layout and icons.

### Shared Sounds

- Upload WAV and MP3 files for voice prompts, notifications and timer alarms.
- Preview sounds, check their duration and copy their Home Assistant media URLs.
- Share the sound library with compatible paired devices.

### Wallpaper Library

- Centralised image library shared between Tactula devices.
- Drag-and-drop image uploads.
- Multiple simultaneous image uploads.
- JPEG, PNG and WebP support.
- JPEG originals up to 200 megapixels.
- Automatic image resizing and optimisation.
- Duplicate image detection.
- Image previews and thumbnails.
- Configurable storage limits.
- Original image preservation.

### Image Cropping

- Interactive visual crop editor.
- Drag images to adjust their position.
- Zoom controls.
- Shared landscape and portrait crops.
- Automatic generation of appropriately sized device images.
- Individual device crop overrides.
- Original photographs remain unchanged.

### Galleries

- Create multiple independent galleries.
- Assign galleries to individual devices or all registered devices.
- Assign multiple galleries to the same device.
- Combine uploaded photographs, remote sources and Home Assistant media folders.
- Automatically synchronise gallery changes.
- Automatically update modified image crops.
- Avoid downloading duplicate photographs.

Galleries can be configured for:

- Dashboard wallpapers only.
- Photo frame mode only.
- Both dashboard wallpapers and photo frame mode.

Independent wallpaper and photo frame galleries allow your dashboard to retain its usual wallpaper whilst displaying an entirely different collection of photographs in photo frame mode.

### Remote Wallpaper Sources

Companion supports a growing collection of remote image providers, including photographic, astronomical, scientific and cultural collections.

- Enable or disable individual providers.
- Automatic source refreshes.
- Manual refresh controls.
- Browse downloaded photographs by provider.
- Automatically include remote sources in galleries.
- Image attribution and provider credits.
- Configurable remote image cache.
- Automatic removal of eligible older cached images.
- Provider rate limiting and cooldown handling.

Some providers require an optional API key.

### Home Assistant Media

Use photographs that are already stored within Home Assistant without manually uploading them again.

- Browse the Home Assistant media directory.
- Subscribe to existing media folders.
- Optional recursive subfolder scanning.
- Automatically detect new, modified and removed photographs.
- Include subscribed folders in one or more galleries.
- Reuse identical images across multiple subscriptions.
- View skipped files and import errors.

Companion accesses the Home Assistant media directory in read-only mode. Your original media files are never modified or deleted.

## Requirements

### Home Assistant

- Home Assistant with Supervisor and app support, such as Home Assistant OS.
- A configured and functioning MQTT integration.
- An MQTT broker accessible to your Tactula devices.
- Sufficient storage space for your image library.
- A local network connection between Home Assistant and your Tactula devices.

Supported Home Assistant host architectures:

| Architecture | Supported |
| --- | --- |
| amd64 (64-bit Intel/AMD) | Yes |
| aarch64 (64-bit ARM) | Yes |
| armv7 (32-bit ARM) | No |
| i386 (32-bit Intel) | No |

Companion is a Home Assistant app (formerly known as an add-on), not a HACS custom integration.

### Tactula Firmware

Use the latest compatible Tactula firmware for your hardware. Some features need a recent firmware version, including sound delivery, layout copying and v3 extension support.

The following hardware is supported by Tactula:

| Hardware | Processor | Resolution |
| --- | --- | --- |
| Guition JC3248W535 | ESP32-S3 | 320 x 480 |
| Guition JC8012P4A1C | ESP32-P4 | 1280 x 800 |
| Waveshare ESP32-P4 7B | ESP32-P4 | 1024 x 600 |

Companion works with compatible v2 Standard and Bambu builds as well as v3 builds. For v3, install any extensions you need on the device.

A microSD card is strongly recommended and is required when using independent dashboard and photo frame gallery assignments.

## Installation

### Method 1: Home Assistant App Store (Recommended)

Use the button below to add the repository to Home Assistant.

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FMrSleeps%2FTactula-Home-Assistant-Companion-App)

Alternatively, add the repository manually:

1. Open Home Assistant.
2. Navigate to **Settings > Apps** (called Add-ons in older Home Assistant versions).
3. Open the app store.
4. Click the three-dot menu in the top-right corner.
5. Select **Repositories**.
6. Enter the following repository URL:

       https://github.com/MrSleeps/Tactula-Home-Assistant-Companion-App

7. Click **Add**.
8. Close the repository dialogue.
9. Locate **Tactula Companion** in the app store.
10. Open it and click **Install**.

Home Assistant will build the app for your system. The initial installation may take a few minutes.

### Method 2: Manual Installation

Manual installation is useful for development builds, offline installations or testing unreleased versions.

1. Download or clone this repository.
2. Copy the `tactula_companion` directory into your Home Assistant local apps directory.
3. Ensure the resulting directory structure is:

       /addons/
       └── tactula_companion/
           ├── config.yaml
           ├── Dockerfile
           ├── app.py
           ├── requirements.txt
           └── ...

4. Open the Home Assistant app store.
5. Refresh or reload the available apps.
6. Locate Tactula Companion under Local apps.
7. Click **Install**.

## Initial Setup

Once installation has completed:

1. Open the Tactula Companion app in Home Assistant.
2. Enable **Start on boot**.
3. Optionally enable **Watchdog**.
4. Enable **Show in sidebar**.
5. Click **Start**.
6. Check the app logs for startup errors.
7. Click **Open Web UI**, or select Tactula Companion from the Home Assistant sidebar.

Companion uses Home Assistant Ingress for its management interface.

No separate web interface username, password or manually generated Home Assistant access token is required.

## Preparing Your Tactula Device

Before pairing, ensure your Tactula device:

- Is running compatible firmware.
- Is connected to your Wi-Fi network.
- Is connected to Home Assistant.
- Has MQTT enabled and correctly configured.
- Is visible as a device in Home Assistant.
- Can communicate with the Home Assistant host over your local network.

Firmware updates are available from the main Tactula project.

[Download Tactula Firmware](https://github.com/MrSleeps/tactula/releases)

When installing beta firmware through OTA, ensure beta releases are enabled in the Tactula Maintenance settings.

## Pairing a Device

1. Open Tactula Companion in Home Assistant.
2. Select **Devices** from the navigation menu.
3. Locate your Tactula device in the discovered devices list.
4. Click **Pair**.
5. A verification code will appear in Companion and on the physical touchscreen.
6. Carefully compare the complete 12-digit verification code on both displays.
7. If the codes match, confirm the pairing in Companion.
8. Press **Accept** on the Tactula touchscreen.
9. Wait for the device to appear in the registered devices list.

Your device should now report its online status.

Both the Home Assistant interface and the physical touchscreen must confirm the pairing.

If the codes do not match, decline the pairing request and investigate before attempting again.

Pairing requests expire after two minutes.

### Renaming Devices

Registered devices can be given a custom display name using the device name editing control.

Changing a device name within Companion does not change:

- The device hostname.
- Its MQTT identity.
- Home Assistant entity IDs.
- Pairing credentials.
- Existing gallery assignments.
- Existing device-specific crops.

This is particularly useful when managing multiple screens around your home.

### Unpairing Devices

Select **Unpair** beside the registered device.

Companion will revoke its stored pairing credential and attempt to notify the device.

If the device is offline, its existing credential may remain on the device until it is paired again. The revoked credential will no longer be accepted by Companion.

## Copying a dashboard to another device

Available from Companion 0.8.15.

1. Make sure both devices are online, securely paired and reachable from Home Assistant.
2. Install and start any required extensions on the destination. If copying legacy Bambu widgets to v3, configure the printer in the destination's Bambu module first.
3. Open **Devices** and click **Copy layout** beside the source device.
4. Select the destination. If either device has a web portal password, enter it under **Portal passwords**.
5. Confirm the replacement and click **Copy layout**.

The destination's existing pages and tiles are replaced. Custom PNGs with matching filenames are replaced too, but other icons are left alone. Wi-Fi, pairing, wallpapers, photo frame galleries and device-specific settings stay as they are. Nothing is changed on the source.

The source needs a mounted microSD card. The destination needs one if there are PNG icons to copy.

You can close the dialog while copying and reopen it to check progress. Companion verifies the transfer and attempts to restore the previous destination layout and affected icons if it fails. Don't restart the app or either device during a transfer. Export a device configuration backup first if you need to keep its existing layout.

### Copying between different screens or firmware versions

Layouts that fit both devices can be copied without changing the tile positions. A larger grid cannot be copied to a device with a smaller supported grid. Use firmware with corrected 8 x 6 grid support on Waveshare for layouts that need it.

When copying from v2 to v3, Companion converts supported legacy Climate, Media Player and Bambu widgets and checks the target module registry. It does not install extensions, copy executable modules or copy printer credentials. Not every older widget format is convertible.

## Shared Sounds

Open **Sounds** to upload and preview WAV or MP3 files. Files are stored in Home Assistant Media under `tactula-sounds`, so they remain available to Home Assistant when Companion is stopped.

Use **Copy URL** for Home Assistant playback or select sounds from the shared library on compatible Tactula firmware. The library supports up to 100 files, 10 MiB per file and 100 MiB in total.

## Adding Wallpapers

1. Open **Wallpapers** in Companion.
2. Drag photographs into the upload area or click to browse for files.
3. Select the images you wish to upload.
4. Click **Upload images**.
5. Wait for the uploads to complete.
6. Refresh the library if required.

Supported image formats:

| Format | Maximum upload size | Maximum resolution |
| --- | --- | --- |
| JPEG | 20 MiB | 200 megapixels |
| PNG | 20 MiB | 40 megapixels |
| WebP | 20 MiB | 40 megapixels |

Companion automatically detects byte-identical files.

Uploading an identical photograph under a different filename will not create another copy or overwrite existing crop settings.

Edited or recompressed images may be treated as new photographs.

## Adjusting Image Crops

1. Open the wallpaper library.
2. Locate the photograph you wish to adjust.
3. Select **Adjust crop**.
4. Choose a shared display orientation or a registered device.
5. Drag the photograph to adjust its position.
6. Use the zoom controls to frame the photograph.
7. Save the crop.

### Shared Crops

Shared landscape and portrait crops allow photographs to be prepared for multiple screen sizes without manually cropping every image for each device.

Companion automatically generates the appropriate device-sized JPEG.

### Device-Specific Crops

If a photograph needs a different composition on a particular screen, select that device when editing the crop.

Device-specific overrides take precedence over shared crops.

The original uploaded image is preserved, allowing you to adjust the crop again at any time.

Changes to crops are automatically synchronised to assigned devices running compatible firmware.

## Creating Galleries

Galleries determine which photographs are available to each Tactula device.

1. Open **Galleries**.
2. Create a new gallery.
3. Enter a descriptive gallery name.
4. Select the photographs you wish to include.
5. Optionally select remote wallpaper sources.
6. Optionally select subscribed Home Assistant media folders.
7. Choose the gallery usage.
8. Select the devices that should receive the gallery, or enable assignment to all devices.
9. Save the gallery.

A gallery must be assigned to a device before that device can download its photographs.

Devices can be assigned to multiple galleries simultaneously.

If the same photograph appears in multiple assigned galleries, Companion deduplicates the photograph for delivery.

### Gallery Usage

| Usage | Behaviour |
| --- | --- |
| Dashboard wallpaper only | Available as a normal dashboard wallpaper |
| Photo frame only | Available exclusively in photo frame mode |
| Both (shared gallery) | Available to both dashboard and photo frame mode |

If a photograph belongs to both a wallpaper gallery and a photo frame gallery assigned to the same device, it is available in both modes without requiring two cached JPEG files.

### Example Gallery Setup

| Gallery | Usage | Assigned devices |
| --- | --- | --- |
| Space and Astronomy | Dashboard wallpaper | All devices |
| Family Photographs | Photo frame | Bedroom |
| Landscape Photography | Both | Office |
| Artwork | Dashboard wallpaper | Office |
| Holiday Photographs | Photo frame | Bedroom and Office |

This allows each device to have its own combination of wallpaper and photo frame photographs.

## Enabling Companion Wallpapers on Tactula

After creating and assigning a gallery:

1. Open your Tactula device's web configuration interface.
2. Navigate to the wallpaper settings.
3. Select **Tactula Companion** as the wallpaper source.
4. Save the settings.
5. Allow the device to synchronise its assigned galleries.

You can also use the manual synchronisation control to request an immediate update.

The Tactula wallpaper interface displays synchronisation information, cached photographs and gallery usage.

### Automatic Synchronisation

On compatible devices using microSD storage, Companion automatically notifies devices when assigned galleries change.

This includes:

- Adding photographs.
- Removing photographs.
- Modifying crops.
- Changing gallery assignments.
- Changing gallery usage.
- Updating remote wallpaper sources.
- Changes to subscribed media folders.

Devices download new or modified photographs and reconcile their cached galleries after successful synchronisation.

Existing valid cached photographs are retained when synchronisation cannot be completed successfully.

Devices using internal flash storage remain subject to firmware storage limits and synchronisation schedules.

### Offline Operation

Downloaded photographs are stored locally on the Tactula device.

Once synchronised, wallpapers and photo frame photographs remain available if Companion or Home Assistant is temporarily unavailable.

New gallery changes will be synchronised when connectivity is restored.

## Using Remote Wallpaper Sources

1. Open **Sources** in Companion.
2. Browse the available providers.
3. Enable the sources you wish to use.
4. Save the source settings.
5. Allow the sources to refresh.
6. Open **Galleries**.
7. Edit or create a gallery.
8. Select the required remote sources.
9. Assign the gallery to your devices.
10. Save the gallery.

Newly imported photographs from subscribed sources will automatically become part of the associated gallery.

Some providers may temporarily refuse requests or impose rate limits. Companion respects supported provider cooldown periods before attempting further downloads.

Remote photographs retain their available attribution and provider information.

Image availability and usage rights depend on the individual provider.

## Using Home Assistant Media Folders

Companion can automatically import photographs from your existing Home Assistant media directory.

1. Open **Media** in Companion.
2. Navigate to the folder containing your photographs.
3. Select **Subscribe to this folder**.
4. Enable **Include subfolders** if required.
5. Save the subscription.
6. Open **Galleries**.
7. Create or edit a gallery.
8. Select the subscribed media folder.
9. Assign the gallery to your devices.
10. Save the gallery.

Companion checks subscribed folders approximately once per minute, after the previous scan completes.

You can also request a manual scan using the **Scan now** control.

### Media Folder Behaviour

- New photographs are automatically imported.
- Modified photographs are detected and imported as updated images.
- Removed photographs are removed from the subscription.
- Identical files reuse existing cached library entries.
- Unavailable folders retain their last successful gallery membership.
- Symbolic links are ignored.
- Unsupported or oversized files are skipped.
- Each subscription supports up to 10,000 candidate files.
- Original media files are never modified or deleted.

If a file changes its contents, it receives a new image identity. Previous custom crop settings are not automatically transferred to the modified photograph.

## Using Immich photos

If the official Immich integration is configured in Home Assistant, open **Sources** in Companion and select **Manage Immich subscriptions** and browse to an album, person, tag or favourites collection. Choose a photo limit (100 by default, up to 250) and subscribe. Companion uses the existing Home Assistant integration; there is no separate Immich API key to enter.

Open **Galleries**, select the subscription under **Home Assistant media sources**, choose wallpaper, photo frame or both and assign the gallery to your devices. The usual Companion wallpaper synchronisation downloads device-sized JPEGs to the screens. Photos remain available offline after synchronisation. Companion checks subscriptions on startup and approximately hourly thereafter. The Immich card under **Sources** lists subscribed collections, photo counts, limits and last scan status. Use **Sync now**, **View downloaded images** or **Remove subscription** directly from that card. Removing a subscription does not delete anything from Immich; its automatically assigned images are removed from gallery membership unless still included through another source.

Only photos are imported, and Immich originals are never changed. Imported images count towards the wallpaper storage allowance. The current implementation keeps existing photos when an upstream collection returns empty or fails, and does not refresh already cached asset IDs in place. A working Immich Media browser in Home Assistant is required. Image downloads currently require the standard internal Home Assistant HTTP endpoint (homeassistant:8123); nonstandard HTTPS/port configurations need further testing.

## Photo Frame Mode

Tactula Companion can supply a dedicated collection of photographs for Tactula's photo frame mode.

To configure independent photo frame photographs:

1. Create a gallery in Companion.
2. Set its usage to **Photo frame only**.
3. Add the desired photographs, sources or media folders.
4. Assign the gallery to your Tactula device.
5. Save the gallery.
6. Allow the device to synchronise.
7. Enable photo frame mode in the Tactula Screen settings.
8. Configure the inactivity timeout and photograph rotation interval.

Photo frame mode can also be activated manually from the Tactula quick settings menu.

When leaving photo frame mode, the device returns to its normal dashboard wallpaper.

Independent photo frame and dashboard galleries require compatible firmware and microSD storage.

## Configuration

Companion configuration is managed through:

**Home Assistant > Settings > Apps > Tactula Companion > Configuration**

Save your changes and restart Companion where required.

| Option | Default | Description |
| --- | --- | --- |
| wallpaper_delivery | true | Enable wallpaper delivery to paired devices |
| wallpaper_storage_mib | 0 | Total wallpaper library storage limit in MiB |
| remote_cache_mib | 1024 | Remote photograph cache limit in MiB |
| log_level | info | Application logging verbosity |
| device_tls | false | Enable the optional legacy TLS device API |
| certfile | fullchain.pem | Certificate for the optional TLS API |
| keyfile | privkey.pem | Private key for the optional TLS API |
| smithsonian_api_key | Empty | Optional Smithsonian API key |
| github_token | Empty | Optional GitHub access token |

A wallpaper storage limit of `0` preserves an existing configured quota, or defaults to 2048 MiB for a new installation. It does not mean unlimited storage.

The overall wallpaper storage limit includes original photographs and generated image files.

Reducing the storage limit does not automatically delete personal uploads.

### Remote Cache Management

The remote cache has a separate configurable storage allowance.

When additional storage is required, Companion can remove eligible older remote photographs.

Personal uploads, explicitly selected photographs and photographs with customised crops are protected from automatic remote cache eviction.

The overall wallpaper library storage limit still applies.

### API Keys

Most functionality does not require third-party API keys.

Optional credentials may be configured for supported providers.

Smithsonian API keys are available from:

https://api.data.gov/signup/

Do not share API keys or access tokens in screenshots, logs or public issue reports.

## Network Requirements

Companion uses Home Assistant MQTT for device discovery, pairing, authenticated status checks and gallery change notifications.

The app uses a separate local HTTP endpoint for wallpaper and sound delivery. Layout copying also needs access from Companion to each device's web portal on TCP port 80.

| Port | Purpose |
| --- | --- |
| 8099 | Internal Home Assistant Ingress interface |
| 9274 | Authenticated local wallpaper and sound delivery |
| 9275 | Optional legacy TLS device API |

Port 9274 must be reachable from your Tactula devices.

If your devices are on a separate IoT VLAN, ensure the relevant firewall rules permit communication with the Home Assistant host.

Companion attempts to discover the appropriate local delivery address automatically.

No router port forwarding is required.

Do not expose the Companion device API directly to the Internet.

The optional legacy TLS API is disabled by default and is not required for normal MQTT pairing or wallpaper delivery.

## Security

Companion is designed primarily for local network use.

Security features include:

- Home Assistant Ingress authentication.
- Physical touchscreen pairing confirmation.
- 12-digit pairing verification codes.
- Ephemeral P-256 elliptic-curve key exchange.
- HMAC-SHA256 authenticated device communication.
- Persistent per-device pairing credentials.
- Authenticated heartbeat challenges.
- Authenticated gallery announcements.
- Signed gallery manifests.
- Authenticated image downloads.
- Request replay protection.
- Device-specific gallery access restrictions.
- Authenticated firmware and IP address reporting.
- Read-only access to original Home Assistant media files.

Normal wallpaper and sound delivery uses authenticated local HTTP, not encrypted transport. Layout copying uses the device web portal over local HTTP, with its existing password if enabled. Portal passwords entered for copying are not saved by Companion. Only use this feature on a trusted LAN.

Keep Companion and its device API on a trusted local network.

Pairing credentials are stored in Companion's persistent database and the device's non-volatile storage. Physical storage encryption depends on the host and device configuration.

The Companion security implementation has not undergone an independent security audit.

## Updating Companion

### Repository Installation

If installed through the Home Assistant app store:

1. Open the Tactula Companion app information page.
2. Check for available updates.
3. Create a backup if required.
4. Install the available update.
5. Restart Companion if necessary.

Home Assistant normally retains the app's persistent data when updating.

### Manual Installation

If installed as a local app:

1. Back up the existing app data.
2. Download the updated Companion files.
3. Replace the contents of `/addons/tactula_companion/`.
4. Open the Companion app information page.
5. Rebuild the app.
6. Start the app.
7. Check the logs and open the web interface.

Do not uninstall the existing app simply to update its files.

### Updating Tactula Firmware

Companion and Tactula firmware are released independently.

Some Companion features require corresponding firmware changes.

For the best compatibility, keep both Companion and your Tactula devices up to date.

## Backups

Companion stores persistent application data within the Home Assistant app data directory.

This includes:

- Device pairing information.
- Custom device names.
- Wallpaper originals.
- Generated device images.
- Crop settings.
- Gallery assignments.
- Remote source settings.
- Media folder subscriptions.
- Storage configuration.

Include Tactula Companion in your Home Assistant backups.

Uninstalling the app or deleting its persistent data may remove your image library, gallery configuration and registered devices.

## Troubleshooting

### Companion Does Not Appear in the App Store

- Check that the correct repository URL has been added.
- Ensure the repository is publicly accessible when using repository installation.
- Refresh the app store.
- Check that your Home Assistant host uses a supported architecture.
- Confirm that your installation supports Home Assistant apps.

### My Tactula Device Is Not Discovered

- Check that the device is powered on.
- Confirm that MQTT is enabled on the device.
- Check that the device is connected to the MQTT broker.
- Confirm that the device appears in Home Assistant.
- Ensure compatible Tactula firmware is installed.
- Check the Companion and Tactula diagnostic logs.

### Pairing Does Not Complete

- Check the verification codes on both displays.
- Confirm the pairing in both Companion and on the physical touchscreen.
- Ensure the pairing request has not expired.
- Check MQTT connectivity.
- Clear any unsuccessful pending pairing and try again.

### A Paired Device Shows Offline

- Confirm that the device is powered on.
- Check its Wi-Fi connection.
- Check MQTT connectivity.
- Restart Companion if necessary.
- Allow time for the next authenticated heartbeat.

### Firmware Version or IP Address Is Incorrect

Live firmware and IP address reporting requires compatible Tactula firmware and Companion v0.8.5 or newer.

Update both components and allow the next device heartbeat to complete.

Existing paired devices should not need to be paired again.

### Layout copy fails

- Check both devices are online and their web portals are reachable from Companion.
- Check the portal passwords if authentication is enabled.
- Mount the source microSD card and the destination card if copying icons.
- Install and start any missing extensions on the destination.
- Check the destination grid limits and the transfer status for details of a verification failure.

If rollback fails, inspect the destination and restore your device backup before trying again.

### Wallpapers Are Not Synchronising

- Confirm the device is paired and online.
- Check that wallpaper delivery is enabled in Companion.
- Confirm that the gallery contains photographs.
- Ensure the gallery is assigned to the correct device.
- Check that Tactula Companion is selected as the wallpaper source on the device.
- Check available device storage.
- Ensure TCP port 9274 is reachable from the device.
- Check the wallpaper synchronisation diagnostics.
- Attempt a manual synchronisation.

### Photo Frame Mode Is Not Using the Correct Photographs

- Confirm that the gallery is assigned to the correct device.
- Check that the gallery usage includes photo frame mode.
- Ensure a microSD card is installed when using independent galleries.
- Allow gallery synchronisation to complete.
- Check that cached photographs are labelled Photo frame or Both.
- Verify the photo frame settings on the Tactula device.
- Ensure the device is running compatible firmware.

### Photo Frame Mode Does Not Start Automatically

- Confirm automatic photo frame mode is enabled.
- Check that the inactivity timeout is greater than zero.
- Ensure the device is not manually switched off.
- Check whether scheduled night settings prevent the display from activating.
- Check whether a media player popup is configured to keep the display awake.
- Ensure the assigned photo frame gallery contains photographs.
- Install the latest compatible firmware.

### Photographs Have Stopped Importing

- Check the overall wallpaper storage allowance.
- Check the remote cache allowance.
- Confirm sufficient disk space is available.
- Check provider rate limits.
- Review any skipped image or import error messages.
- Confirm the photographs use supported formats and resolutions.

### Media Folder Changes Are Not Appearing

- Ensure the folder is subscribed.
- Check that the subscription is included in an assigned gallery.
- Enable recursive scanning if photographs are stored in subfolders.
- Check the subscription status and skipped file list.
- Request a manual scan.
- Allow the device to complete its next synchronisation.

## Development and Testing

The Companion application is written in Python and uses a web interface served through Home Assistant Ingress.

To run the local Python test suite:

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r tactula_companion/requirements.txt
    cd tactula_companion
    python -m unittest discover -s tests -v

Automated application tests do not replace physical ESP32 hardware testing.

## Project Status

Companion is under active development alongside the Tactula firmware. See the [changelog](tactula_companion/CHANGELOG.md) for release changes and upgrade instructions.

Back up important data before installing development or beta releases.

## Reporting Issues

When reporting an issue, please include:

- Companion version.
- Tactula firmware version.
- Tactula hardware model.
- Home Assistant version.
- Relevant Companion logs.
- Relevant Tactula diagnostic logs.
- Steps required to reproduce the issue.
- Expected and actual behaviour.

Remove passwords, access tokens, API keys and other sensitive information before submitting logs.

[Report a Companion Issue](https://github.com/MrSleeps/Tactula-Home-Assistant-Companion-App/issues)

[Report a Firmware Issue](https://github.com/MrSleeps/tactula/issues)

## Project Links

- [Tactula Firmware](https://github.com/MrSleeps/tactula)
- [Tactula Firmware Releases](https://github.com/MrSleeps/tactula/releases)
- [Tactula Firmware Website](https://firmware.mrsleeps.uk/tactula)
- [Tactula Companion Repository](https://github.com/MrSleeps/Tactula-Home-Assistant-Companion-App)
- [Home Assistant](https://www.home-assistant.io/)

## Acknowledgements

Thank you to the Home Assistant community, the TouchDeck project and everyone contributing ideas, feedback and testing to Tactula.

Tactula Companion is an independent community project and is not an official Home Assistant or Open Home Foundation product.
