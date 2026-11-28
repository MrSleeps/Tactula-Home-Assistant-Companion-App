# Tactula Companion

Optional local companion for Tactula v2. Stage 1 provides an installable Home Assistant app and an Ingress dashboard. Firmware remains independent.

## Development installation

For the private repository, clone using your own authenticated Git client and copy the `tactula_companion` directory into Home Assistant's local apps directory (`/addons`). Reload the app store, install Tactula Companion, start it and open its web UI. Once the repository is public it can be added directly to the app store.

No device pairing or image processing is implemented yet.

## Local tests

From `tactula_companion`, install requirements and run `python -m unittest discover -s tests`. For a local Docker smoke test, build the image and run it with `-e TACTULA_LOCAL_TEST=1 -p 127.0.0.1:8099:8099`. Never use local test mode in a network-accessible deployment.
