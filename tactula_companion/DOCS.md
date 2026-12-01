# Tactula Companion development

Install as a local Home Assistant app under `/addons/tactula_companion`; rebuild after replacing files. Use the Home Assistant Ingress web UI. Supervisor provides the HA API token; no separate broker or manual HA token is needed. Keep optional TLS device API disabled for this MQTT pairing test. This app has administrator-level Home Assistant API permission and uses the device registry, MQTT publish service and MQTT WebSocket subscriptions.

## Pairing

Home Assistant must have a connected MQTT integration and working broker. Companion verifies the connection by publishing and receiving a temporary non-retained test message. Pair and Test confirmation are disabled while MQTT is unavailable; configure or reconnect MQTT in Home Assistant and the controls will become available automatically on the next successful check. A discovered device may remain listed even when the broker is disconnected.

Use firmware from PR #188, branch `feat/companion-integration`, with protocol v2 support. Click Pair beside a discovered device. Compare the full code on the actual touchscreen and the Home Assistant UI. If identical, click Codes match in Home Assistant, then Accept on the touchscreen. If different, decline and investigate. Both sides must confirm. No reusable credential is sent via MQTT. Pairing times out after two minutes. The registered device should show Online after authenticated challenge responses. Restart the app or device to verify persistence. The Test confirmation button remains available for the older protocol.

The protocol uses ephemeral P-256 ECDH, a transcript-bound SHA-256 derived key, HMAC-SHA-256 proofs and a 12-digit comparison code (three groups of four). User comparison is essential; this is a development protocol, not an independently audited security implementation. MQTT messages are non-retained and include no private keys. Keys are stored in the app's protected SQLite file and firmware NVS. Physical storage encryption depends on host/device configuration. No image API or remote firmware privileges are enabled by this pairing.

## Revocation and recovery

Unpair removes the Companion-side credential immediately and attempts to notify the device via signed MQTT revocation. If the device is offline, its stale key may remain in NVS but is no longer accepted by Companion. A new physically verified pairing replaces it. If the final saved acknowledgement is lost, the background authenticated status check can recover a pending pairing when the device responds. Clear pending pairing explicitly if recovery fails; then pair again. A device-side unpair UI is not yet available. No credentials are shown in API responses or logs.

## Testing

Run `python -m unittest discover -s tests -v` locally. GitHub Actions is not needed. Actual Home Assistant and ESP32 testing is still required; Python tests do not compile or execute firmware.

## Wallpapers

Open Wallpapers in the sidebar. Upload JPEG, PNG or WebP (20 MiB per file; JPEG up to 200 MP, PNG/WebP up to 40 MP). Originals, metadata and generated JPEGs are stored under `/data/wallpapers`. The 1280 × 800 output uses EXIF orientation and a centre crop, JPEG quality 88, with transparent areas flattened onto black. Storage defaults to 512 MiB and can be changed live on the Wallpapers page; originals and generated files count toward the quota. Preview or download the output; delete removes all versions. Back up the app data to retain the library. Device delivery and S3 support are not implemented yet.

### Wallpaper editing (0.7.1)
Drop multiple files into the upload area or click to browse, then choose Upload images. Adjust crop opens a visual editor: drag to reposition, use the wheel or zoom slider to zoom, and save the selected display crop. P4 and S3 crops are independent; originals are unchanged. S3 image delivery is not yet implemented. Galleries, Home Assistant media folders and device delivery remain upcoming features.

### Duplicate uploads (0.7.5)
Byte-identical originals are indexed lazily on the first upload after startup. Duplicate files are skipped even when renamed or the storage quota is full. Existing images and crops are preserved; existing duplicate entries are not automatically deleted. Recompressed or edited photos are treated as new files. Upload results remain visible; use Refresh library to update the gallery.

### Display orientations (0.7.6)
Select a shared format or a registered device and its configured orientation. Device overrides are separate from shared crops; existing P4 landscape and S3 portrait crops are unchanged. MQTT pairing currently records model defaults, not live orientation. Choose the actual orientation manually. Wallpaper delivery is not implemented yet.

### Shared orientation crops
Choose Landscape or Portrait to generate P4 and S3 JPEGs from one crop. Existing per-format crops are used as initial defaults (P4 first) until you save a shared crop, which replaces the generated JPEGs for that orientation. Existing device overrides are retained. Live firmware orientation reporting is not yet implemented.

### Development device delivery API (0.7.10)

The device API is available only on the optional HTTPS device listener (9274), never on the production Ingress listener. It requires a valid TLS certificate trusted by the device, an existing MQTT secure pairing and authenticated display geometry. Firmware support is not yet implemented. Do not expose the port to the Internet.

GET `/api/v1/delivery/manifest` returns assigned, deduplicated image IDs and relative JPEG paths. GET `/api/v1/delivery/images/<id>.jpg` returns an orientation-specific JPEG, subject to current gallery assignment. Both require headers `X-Tactula-Device`, `X-Tactula-Time` (Unix seconds), `X-Tactula-Nonce` (32 lowercase hex digits), `X-Tactula-Proof` (HMAC-SHA256 hex over ASCII `gallery-v1:<device>:<time>:<nonce>:GET:<path>` with the existing paired key). Each request needs a new nonce; timestamps must be within 60 seconds. Replay cache is in memory and reset on service restart; TLS protects requests in transit. No API tokens or pairing keys are transmitted. The firmware must validate the server certificate; do not use insecure TLS.

Wallpaper delivery uses TCP 9274 on the HA host; keep this port on your trusted LAN. Requests and responses are authenticated but HTTP does not encrypt photographs. The optional legacy TLS API uses TCP 9275.

Automatic LAN discovery uses the read-only network/info endpoint via the default Supervisor role. No manager/admin Supervisor role or TLS certificate is needed. Check the app log for gallery endpoint announcements.

## Native app configuration (0.7.14)

Set service options in Home Assistant → Apps → Tactula Companion → Configuration. Save and restart to apply. The wallpaper storage limit is read from `/data/options.json`. A value of 0 preserves the previous web UI quota if present, otherwise defaults to 2048 MiB. A positive value overrides it; no originals are deleted. The wallpaper page shows usage but no longer edits the quota. Remote cache limit is reserved for future sources. Wallpaper delivery can be disabled independently of pairing and device status. Legacy TLS is optional and not used by the MQTT-paired HTTP wallpaper provider. MQTT credentials remain managed by Home Assistant, not Companion.

## Remote sources (0.7.15)
Enable sources or refresh manually on Sources. Select sources in a gallery to automatically include imported images. Remote originals share the overall library quota and have an additional import quota; no automatic deletion yet. Configure Smithsonian API key (api.data.gov) and optional GitHub token in Home Assistant Configuration. Provider credits appear in the library. Upstream availability and individual image rights vary.

For large galleries, GET `/api/v1/delivery/manifest/0` and subsequent numbered pages return up to 64 assigned images with `page`, `total`, and `more` fields. Sign the full page path using the existing protocol. The legacy unpaged route remains available.

## Home Assistant Media (0.8.1)

The app maps Home Assistant's `/media` directory; photo subscriptions are read-only. Open Media, navigate into an existing folder and select **Subscribe to this folder**. Choose **Include subfolders** if desired. In Galleries, select the subscribed folder and assign the gallery to your devices. Media subscriptions may be combined with uploaded photos and remote sources. Scan now requests a scan; otherwise the app checks the folder approximately every minute (after the previous scan completes). Status and image previews are visible on the Media page. A missing or unreadable folder keeps the last successful membership. File additions, edits and deletions update the gallery using the existing Companion v0.8.0 signed generation protocol. Actual device delivery still depends on the firmware's sync policy (automatic on SD, scheduled for internal flash).

JPEG, PNG and WebP up to 20 MiB are accepted (JPEG up to 200 MP; PNG/WebP up to 40 MP). Each subscription supports at most 10,000 candidate files; symlinks are ignored. Cached originals and generated JPEGs are stored in the existing wallpaper library and count towards its total storage quota, not the remote provider quota. Identical files reuse cached entries. Photo subscriptions do not write to or delete original media. Unreferenced media-generated cache entries are reclaimed; explicit gallery selections, personal uploads, remote source references and customised crops are preserved. When a source file changes its bytes, a new image ID is generated, so an old crop is not automatically transferred to the new content. Deleting a cached copy of a still-subscribed file will cause it to be imported again. A deleted subscription stops supplying images to galleries. Back up `/data` to preserve subscriptions and crop settings. No new credentials or firmware changes are required.

## Sounds (development)

Drag and drop one or more WAV or MP3 files onto the upload area under **Sounds** (or click to browse). Select **Upload sounds** to process the queue one file at a time, with per-file status and retries. Refresh the library after uploading, preview it and copy its `media-source://media_source/local/tactula-sounds/...` URI into **Time > Countdown timer alarm** in the firmware portal. The selected Home Assistant player must support the format. Sounds are stored in `/media/tactula-sounds`, requiring a writable media mount; the photo subscription code still treats existing photos as read-only. The library is shared by local and repository installs. Removing a sound breaks timers referencing it. Back up Home Assistant Media separately from app data. Limits: 10 MiB per sound, 100 MiB or 100 files total. Uploads check file signatures, not full codec validity. No public playback endpoint or firmware update is required beyond the timer feature.

The Sounds page reads WAV and MP3 duration metadata and includes it as a `#tactula-duration-ms=...` suffix in the Tactula alarm URL. Paste that URL into the firmware timer settings to fill in the duration automatically. This suffix is for Tactula, not Home Assistant; the firmware strips it before playback. For sounds without readable metadata, set the duration manually if using repeat mode.

The device sound dropdown uses the authenticated delivery listener on port 9274. Enable `wallpaper_delivery` (the existing delivery switch) for this feature; manual audio URLs remain usable without it. The Sounds library refreshes automatically after a successful upload queue.

### Shared audio aliases

The authenticated sound catalogue also includes an `alias` field derived from the original normalised filename, without the content digest. Paired Tactula devices can resolve a unique alias (for example `doorbell.wav`) to the existing Home Assistant media-source URL. If several sounds have the same alias, select a specific catalogue item by its full URI. Existing catalogue clients can ignore the additional field. The files remain on Home Assistant Media and no new public endpoint is exposed.
