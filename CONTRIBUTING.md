# Contributing

Start with docs/README.md and the safety assumptions in SECURITY.md. Submit only code you have the right to contribute under the [MIT License](LICENSE). Identify third-party material and preserve its notices. Describe a minimal synthetic failing command, the current outcome, the desired effect and the evidence that authorizes it. Remove all secrets and customer identifiers.

Use a separate branch. Keep UI, recovery changes and experiments independently reviewable. Add success, ambiguous input, denial, duplicate and late-response cases when changing replay behavior. Run the isolated checks in README.md and record any unavailable fixtures. Supply a migration and a rollback plan for schema changes.

Keep the two-attempt budget, scope checks and verified-only positive learning. Preserve frozen results and name new study outputs separately. Keep reference answers outside retrieval and training. Report denominators, exclusions and unsuccessful cases. Never submit raw datasets or private captures.
