# Polaris Facesign

Windows self-hosted biometric authentication project — v0.1.0-alpha.

## Status
Development scaffold only. No validated biometric engine is included. Do not use for production authentication. Unknown or unvalidated biometric results must fail closed.

## Run
Extract the repository on Windows x64 and execute START.cmd. First installation requires internet access. The server binds to loopback and remembers its selected port. Open /consolemanager for initial administrator setup.

## Design targets
- Consent-based enrollment: frontal and eight head-pose directions; optional second scan without glasses.
- Blue short scan markers expand and turn green only after validated capture.
- Registration, deletion and re-enrollment use expiring browser sessions and authorized callbacks; FID is a random identifier, not a credential.
- Prefer account-bound 1:1 authentication with passkeys; no unrestricted identification of people from camera streams.
- Browser-based anti-spoofing: one randomly selected left, right or upward head movement plus independently validated presentation attack detection.
- No raw image retention by default; encrypted biometric templates and deletion controls required before enabling enrollment.

Windows installation and biometric performance have not been verified.
