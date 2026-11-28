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
