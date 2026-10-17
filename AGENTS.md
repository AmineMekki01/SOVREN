# Interaction preferences

- Do not use computer-use tools or browser/native UI automation in this repository.
- Use source code, command-line tools, and automated tests for implementation and verification.
- The user supplies screenshots and performs visual, screen-reader, and touch-device walkthroughs. Leave those checks explicitly pending until the user confirms them.

# Change trace

- For context and agent reliability work, keep a local-only trace in the ignored `docs/context-engineering/CHANGELOG.md`. Record the reason, changed behavior, exact verification results, and remaining limitations. Preserve failed evaluation results; distinguish unit tests, synthetic live probes, and complete agent evaluations. Keep these reports and evaluation artifacts ignored; do not stage, commit, push, or add Git ignore exceptions for them.
