## 0.8.17

- Automatically recover existing Companion pairings after the V3 MQTT identity rename, using the original pairing key and a verified heartbeat on the new MQTT topic.
- Preserve device names, display geometry, gallery assignments and existing per-device wallpaper crops without re-pairing or copying images.
- Leave conflicting records and older firmware untouched. Home Assistant entity/device registry migration is separate.

## 0.8.16

### Immich support

- Browse albums, people, tags and favourites through the existing Home Assistant Immich integration, without a separate API key.
- Subscribe to collections and assign them to wallpaper and photo frame galleries.
- Automatically check for new photographs on startup and approximately every hour, with manual synchronisation available.
- Manage subscriptions, view cached photographs, check image counts and last scan status, and remove subscriptions from Sources.
- Set a photo limit when subscribing, skip videos and reuse duplicate images.
- Retain cached photographs when Immich is unavailable.
- Resize and crop photographs for each device using the existing local wallpaper download system.

### Fixes

- Mark already subscribed collections in the Immich browser.
- Include the Immich module in the Companion Docker image.

### Upgrade instructions

Update Companion through Home Assistant. Existing pairings, galleries and settings are retained. No firmware update is required for devices already supporting Companion wallpaper delivery.

Open **Sources → Manage Immich subscriptions** to subscribe to a collection, then assign it under **Galleries → Home Assistant media sources**. Photographs are downloaded to the device and remain available offline after synchronisation. Changes to already cached Immich asset IDs are not currently detected.

## 0.8.15

### Device-to-device layout copying

- Copy pages, tiles, widget settings, ordering, visibility layers and portrait/landscape layouts between securely paired compatible Tactula devices.
- Transfer custom PNG icons, including on/off variants, and skip identical files.
- Preserve destination device identity, pairing, network settings, wallpapers, photo frame galleries and individual device settings.

### Tactula v3 compatibility

- Convert legacy v2 Climate, Media Player and Bambu widgets to native v3 module equivalents.
- Preserve Bambu widget geometry, appearance and AMS selection, and update legacy printer page identifiers and navigation references.
- Check required destination extensions before copying. Extension installation remains manual.

### Reliability and interface

- Run transfers as Companion jobs with live progress reporting to avoid gateway timeouts.
- Verify copied layouts and PNGs, attempt rollback on failure, and prevent concurrent transfers.
- Add a responsive Copy layout dialog with optional portal passwords and explicit replacement confirmation.
- Update the Home Assistant app description.

### Upgrade instructions

Update Companion through Home Assistant. Existing pairings, wallpaper galleries and sound libraries are retained; no re-pairing is required solely for this Companion update.

To copy a layout, open **Tactula Companion → Devices**, select **Copy layout** beside the source, choose the destination and confirm. Both devices must be online and securely paired. Required extensions must be installed and configured on the destination. Use Waveshare firmware with corrected 8 × 6 grid support for layouts requiring that grid.

## 0.8.14

- Support the new `tactula_` device identifiers and `tactula/` MQTT topics for discovery, secure pairing, heartbeat monitoring and authenticated wallpaper and sound delivery.
- Retain support for legacy device identifiers and MQTT topics during the firmware rollout.
- Add regression coverage for the new identifiers and topics.

### Upgrade instructions

Update Companion before installing firmware with the renamed device identifiers. After upgrading a device, remove its old Companion entry, pair it again using the new identity, reassign its galleries and Home Assistant area, and check automations, scripts and dashboards that reference the old device. Device-specific wallpaper crops may need recreating. Existing wallpaper and sound libraries remain intact. Older firmware continues to work.

## 0.8.13

- Support native Waveshare ESP32-P4 7B wallpaper and photo frame delivery in landscape (1024 × 600) and portrait (600 × 1024), including shared crops, device overrides and existing galleries without re-uploading images.

## 0.8.12

- Separate Overview from Devices: live registered, online and offline counts, read-only device status, and quick access to shared content and diagnostics.
- Keep pairing, renaming and unpairing on the dedicated Devices page; return to Devices after unpairing.
- Clarify wallpaper storage with adaptive size units, quota percentage and remaining allowance, separate filesystem free space and over-limit warnings.

## 0.8.11

- Recognise Waveshare ESP32-P4 7B devices separately from Guition P4 devices and initialise their correct 1024 × 600 display size.
- Refresh model metadata for existing securely paired online devices without changing their names, keys or gallery assignments.

## 0.8.10

- Deliver short shared WAV/MP3 voice cues to paired Tactula devices as signed 16 kHz mono PCM for local playback.

## 0.8.9

- Fix a startup indentation error introduced in 0.8.8.
- Restore manual token registration and apply the MQTT readiness guard to the correct secure pairing endpoint.

## 0.8.8

- Explain the Home Assistant MQTT requirement on the pairing screen.
- Verify MQTT publish and receive before enabling assisted pairing; automatically retry after a disconnect.
- Reject assisted pairing requests when MQTT is unavailable. No firmware changes required.

## 0.8.7

- Extend the shared sound catalogue with filename aliases for notifications and timer alarms.
- Clarify shared audio usage in the Sounds page.
- Retain existing Home Assistant media URLs and authenticated catalogue compatibility.

## 0.8.6

### Branding and interface
- Use the Tactula brand mark in the Companion interface and Home Assistant app store.
- Expand the responsive workspace and keep navigation accessible on wide displays.
- Improve consistency of buttons, form controls, spacing and responsive layouts.

### Gallery management
- Reorganise gallery editing into separate settings, image selection and subscription preview areas.
- Add a searchable and paginated image picker with a selected-images-only filter.
- Keep the save action visible while editing galleries.
- Add collapsible source and subscription previews.
- Improve usability when managing large image collections.

### Sound library
- Add a dedicated Sounds page for managing custom countdown timer alarms.
- Support WAV and MP3 uploads with automatic audio duration detection.
- Support multiple file uploads using drag and drop.
- Add an upload queue with progress indicators, duplicate detection and failed upload retries.
- Provide built-in audio previews and human-readable sound names.
- Add a Copy URL button and expandable alarm URL details.
- Automatically refresh the sound library following successful uploads.
- Store sounds in Home Assistant Media, allowing playback when Companion is stopped.
- Enforce audio validation, individual file size and total library limits.

### Firmware integration
- Provide a signed, paginated sound catalogue for securely paired Tactula devices.
- Supply measured duration metadata for automatic alarm repetition.
- Reuse the authenticated delivery infrastructure; compatible firmware can select sounds directly.

### Device management
- Combine width and height into one resolution column, with online/offline indicators and improved actions.
- Confirm before unpairing and exclude paired devices from the discovery list.
- Refresh device rows only when their information changes.

### Security and compatibility
- Protect sound storage against path traversal and symlink access, and use atomic uploads.
- Enable writable Home Assistant Media for sounds while keeping subscribed original photographs read-only.
- Preserve existing pairing, galleries and configuration. Automatic sound selection requires compatible Tactula v2 firmware.

## 0.8.5

- Editable Companion device display names without changing pairing IDs.
- Authenticated live firmware and IPv4 reporting with updated firmware.

## 0.8.4
- Independent dashboard and photo frame gallery assignments, with shared JPEG cache and signed usage flags. Existing galleries default to both. Requires matching firmware and microSD for separate usage. Based on 0.8.3; no server-side dimming or blur.

## 0.8.3
- Accept JPEG originals up to 200 megapixels with reduced-resolution decoding for imports, previews, crops and delivery. Preserve original bytes and oriented dimensions. PNG/WebP retain the 40 MP limit.

## 0.8.2
- Report skipped media filenames and import errors; align subscription actions.

## 0.8.1
- Read-only Home Assistant `/media` mount, Media browser and folder subscriptions with optional recursive scanning.
- Gallery subscriptions include indexed media images and deduplicate identical originals across folders and the existing library.
- Scan every minute and on demand; additions, edits and removals use the existing signed gallery generation protocol. Unavailable folders retain previous membership.
- Bound file reads, reject symlinks and traversal, enforce existing upload/pixel limits and wallpaper storage quota. Unreferenced media-generated cache entries are removed unless manually uploaded, explicitly selected, used by a remote source, or cropped.
- No firmware protocol changes. Full Home Assistant mount and hardware testing remain outstanding.

## 0.8.0
- Signed gallery generation notifications and per-image crop revisions for automatic SD synchronisation (requires matching firmware).
- Remote cache evicts oldest eligible imports when needed; explicit selections, personal uploads and customised crops are protected.
- Existing flash cache limits retained.

## 0.7.21

- Browse cached images by source, with thumbnails and credits.
- Respect upstream Retry-After and stop batches on rate limiting; retain Chicago refusal cooldown.
- Pace Wikimedia metadata requests.

## 0.7.20
- Allow NASA original image downloads up to 32 MiB, leaving other upstream and metadata limits unchanged. Keep the 40 megapixel decode limit and device JPEG cap. Include the applicable size limit in errors.

## 0.7.19
- Add nine additional source adapters based on the website importers, disabled by default. Commons imports public-domain and CC0 material only.
- Share navigation and header across pages; add HTML diagnostics and a Devices navigation route.
- Poll source status without replacing unsaved form settings; improve spacing and UTC date formatting.
- Live provider verification and advanced catalogue rotation/caching remain outstanding.

## 0.7.18
- Gallery summaries show unique delivered images, uploaded and remote counts, subscriptions and device assignments.
- Preview saved remote subscriptions with lazy-loaded thumbnails and source labels.

## 0.7.17
- Keep rate-limited refreshes on Sources and display remaining cooldown.
- Disable refresh buttons while a provider is cooling down or busy.

## 0.7.16

- Signed, paginated device gallery manifests (64 images per page), supporting full SD-backed galleries without a single large manifest. Legacy endpoint remains available.

## 0.7.15
- Add Sources page, first ten remote providers, automatic refresh and dynamic gallery subscriptions.
- Native optional Smithsonian API key and GitHub token. Remote import quota enforced before new imports.
- Remaining museum and RSS sources, automatic cache eviction and live upstream verification are pending.

## 0.7.14
- Native Home Assistant service configuration, translated options, read-only storage usage, legacy quota preservation and optional local wallpaper delivery. Remote cache limit reserved for future providers.

## 0.7.12
- Consistent dark form controls, accessible focus styling and responsive gallery name fields and device selection rows.

## 0.7.10
- Add paired-device TLS gallery manifest and JPEG delivery API with signed requests, replay protection and device assignment checks. Firmware client pending.

## 0.7.9
- Gallery membership, shared or selected-device assignments, and ingress-only provider manifest preview.
- Originals and crop settings are not duplicated or modified.

## 0.7.8
- Verify authenticated display geometry from firmware heartbeats and automatically select the active crop orientation. Older firmware retains manual orientation choices.

## 0.7.7
- Shared landscape and portrait crops generate both display sizes; device overrides and legacy crop metadata retained.
- Shared orientation is the default in the crop editor.

## 0.7.6
- Four independent crop formats and registered-device crop overrides. Orientation is manually selected until firmware telemetry is available.
- Improved crop dialog controls and sizing.

## 0.7.5

- SHA-256 duplicate detection, including existing originals on first upload after upgrade.
- Duplicate uploads preserve crops, bypass storage quota and show a separate skipped count.
- Keep upload results visible until manually refreshing the library.

## 0.7.4

- Persistent configurable wallpaper quota in the web UI, with usage and free disk space.
- Account for replacement crop sizes without double counting.

## 0.7.3

- Fix duplicate upload controls and explicitly bind the submit button.
- Allow local blob image previews in the image-only CSP directive.

## 0.7.2
- Compact scrollable upload queue with local thumbnails, file sizes, per-file status and overall progress.
- Retry only failed uploads.

## 0.7.1
- Drag-and-drop wallpaper uploads and independent P4/S3 visual crops.

# 0.7.0

- Ingress-only wallpaper library with multiple uploads, persistent originals, thumbnails and P4 JPEG previews/downloads.
- Bounded image processing and 512 MiB storage limit. No device delivery yet.

# 0.6.4

- Show assisted pairing in a prominent modal with a large verification code and explicit confirmation controls.

# 0.6.3

- Verify MQTT subscription readiness before sending secure pairing or heartbeat requests.
- Regression test for delayed broker subscription.

# 0.6.2

- Resume existing secure pairing requests instead of returning 429.
- Allow cancellation before credential commit, with clearer pending status.
- Accept JSON-object MQTT event payloads as well as JSON strings.

# 0.6.1

- Align discovery device actions in responsive rows; distinguish primary, secondary and destructive actions.
- Add versioned frontend asset URLs. No pairing protocol changes.

# 0.6.0

- Code-verified P-256 MQTT pairing, persistent credentials and signed liveness checks.
- Companion-side revocation and pending-pair recovery.
- Browser and touchscreen confirmation required.
- Adds cryptography dependency.

# 0.5.0

- Home Assistant MQTT touchscreen confirmation test and correlated decision status. No device access is granted.

# 0.3.0

- Discover existing Tactula MQTT devices through the Supervisor-provided Home Assistant API.
- Automatic dashboard refresh and manual pairing dialog.
- Optional TLS listener for manual pairing experiments, disabled by default.
- MQTT-assisted pairing requires future firmware and app changes.

# 0.4.0 development

- Add targeted MQTT pairing request probes via Home Assistant Core.
- Validate target against the HA device registry; reject wildcard identifiers.
- Requests are non-retained and contain no credentials. Existing firmware does not respond.
- Fix unpair action CSRF source when manual pairing is disabled.

## 0.7.11
- Dedicated signed HTTP wallpaper delivery on port 9274, no TLS required.
- Signed MQTT endpoint announcements and response digests; JPEG delivery limited to 200 KiB.

## 0.7.13
- Request default-role Supervisor API access for automatic LAN endpoint discovery.
- Log network discovery and MQTT announcement failures instead of silently ignoring them.
