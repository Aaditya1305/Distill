# Security

distill sits between your coding tools and the model API and stores what
passes through, so a bug in scrubbing, storage or the proxy can expose secrets.

Please report vulnerabilities privately through
[GitHub's security advisories](https://github.com/modelpath-dev/Distill/security/advisories/new),
not as a public issue. Include the version (`distill --version`) and the steps
to reproduce. Don't include real captures.

Fixes go into the latest release only.
