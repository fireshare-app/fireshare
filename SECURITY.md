# Security Policy

## Reporting a vulnerability

Please report security vulnerabilities privately, not in public issues, pull requests or discussions.

Use GitHub's private vulnerability reporting: open the repository's **Security** tab and choose **Report a vulnerability**, or go directly to
<https://github.com/fireshare-app/fireshare/security/advisories/new>.

A helpful report includes:

- The version of Fireshare and the image you run (`latest` or `latest-lite`)
- What an attacker can do, and what access they need first (anonymous visitor, logged-in user, admin)
- Steps or a request that reproduces it
- Any relevant configuration, such as a reverse proxy or the environment variables involved

You'll get a reply in the advisory thread. Once a fix is released, the advisory is published with credit to the reporter, unless you'd rather stay anonymous.

## Supported versions

Fixes are released in a new version of Fireshare. Only the latest release receives security fixes, so keep your instance up to date. See [Updating](./README.md#updating).

## Hardening your instance

[docs/Security.md](./docs/Security.md) covers two-factor authentication, the login IP whitelist, requiring login to browse, and cookie settings for HTTPS.
