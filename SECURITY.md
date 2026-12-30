# Security and responsible disclosure

SCAB is a research system. No release currently carries a production support commitment. Contact the repository owner privately using GitHub private vulnerability reporting if enabled. Otherwise ask the owner for a private channel without posting exploit details, credentials, infrastructure identifiers or sensitive requests. Include a revision, synthetic reproduction, impact and suggested mitigation.

Keep the workshop bound to loopback on a trusted machine. The demo user has administrator privileges inside its disposable environment. Its mock service is deliberately limited. Never connect it to private upstreams or production credentials. The demo build serves recorded synthetic traces as static files.

Use independent random secrets, restrict destinations and database grants, review egress, TLS, audit retention and tenant boundaries, and test backups before considering any operational use. A bounded retry can still cause a duplicate write when a remote service fails after commit. Require idempotency or independent reconciliation. Rotate any exposed secrets immediately.
