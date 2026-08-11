# Security policy

## Supported scope

The current repository is a local portfolio and research prototype. Security fixes target the latest `main` branch.

## Reporting

Please report suspected vulnerabilities privately through GitHub's security-advisory interface rather than opening a public issue. Include the affected endpoint or component, reproduction steps, and expected impact.

## Deployment boundary

The API, WebSocket, and video feed do not implement authentication. Run them on localhost or a trusted lab network. Do not expose the demo or vision stack directly to the public internet, and do not process footage without the required authorization and privacy controls.
