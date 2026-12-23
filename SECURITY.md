# Security Policy

## Supported versions

Only the latest release receives fixes while the project is pre-1.0.

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's private
"Report a vulnerability" button on the repository's Security tab instead. We aim to
reply within 7 days.

Examples of things to report:

- Code execution through crafted config files or data files.
- Leaks of secrets (for example Telegram tokens) in workflow logs or published artefacts.
- Supply-chain issues in the release or pipeline workflows.

## Handling secrets

stockscanner never needs broker credentials. The optional Telegram integration reads its
bot token from an environment variable or GitHub secret. Never commit tokens to the repository.
