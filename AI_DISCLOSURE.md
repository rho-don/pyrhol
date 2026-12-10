# AI Disclosure

The changes in the implementations are done mostly by AI agents (OpenCode and
Freebuff), according to the specs, design texts, additional code samples, and
guidance provided — nothing is committed without being reviewed.

This file records the AI disclosure and the rules agents are asked to follow;
the repository-specific working notes are in AGENTS.md.

## Summary of rules for AI agents

- Agents do not commit or push; they leave changes uncommitted for the
  maintainer.
- Work exclusively inside this repository's folder. For temporary files try
  to work in a tmp/ subfolder and clean up afterwards. If you need access to
  /tmp, ask for permission.
- Describe your plan and announce the steps when changing files. Do not change
  anything in the .git/ subfolder, and do not hesitate to experiment within the
  repository, as long as a 'git reset' is possible.
