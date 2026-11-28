# Tactula Companion 0.6.0 development

Install as a local Home Assistant app under `/addons/tactula_companion`; rebuild after replacing files. Use the Home Assistant Ingress web UI. Supervisor provides the HA API token; no separate broker or manual HA token is needed. Keep optional TLS device API disabled for this MQTT pairing test. This app has administrator-level Home Assistant API permission and uses the device registry, MQTT publish service and MQTT WebSocket subscriptions.

## Pairing

Use firmware from PR #188, branch `feat/companion-integration`, with protocol v2 support. Click Pair beside a discovered device. Compare the full code on the actual touchscreen and the Home Assistant UI. If identical, click Codes match in Home Assistant, then Accept on the touchscreen. If different, decline and investigate. Both sides must confirm. No reusable credential is sent via MQTT. Pairing times out after two minutes. The registered device should show Online after authenticated challenge responses. Restart the app or device to verify persistence. The Test confirmation button remains available for the older protocol.

The protocol uses ephemeral P-256 ECDH, a transcript-bound SHA-256 derived key, HMAC-SHA-256 proofs and a 12-digit comparison code (three groups of four). User comparison is essential; this is a development protocol, not an independently audited security implementation. MQTT messages are non-retained and include no private keys. Keys are stored in the app's protected SQLite file and firmware NVS. Physical storage encryption depends on host/device configuration. No image API or remote firmware privileges are enabled by this pairing.

## Revocation and recovery

Unpair removes the Companion-side credential immediately and attempts to notify the device via signed MQTT revocation. If the device is offline, its stale key may remain in NVS but is no longer accepted by Companion. A new physically verified pairing replaces it. If the final saved acknowledgement is lost, the background authenticated status check can recover a pending pairing when the device responds. Clear pending pairing explicitly if recovery fails; then pair again. A device-side unpair UI is not yet available. No credentials are shown in API responses or logs.

## Testing

Run `python -m unittest discover -s tests -v` locally. GitHub Actions is not needed. Actual Home Assistant and ESP32 testing is still required; Python tests do not compile or execute firmware.
