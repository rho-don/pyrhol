# AI Disclosure

The changes in the implementations are done mostly by AI agents (OpenCode and
Freebuff with their default models (Big Pickle and Deepseek)), according to the
specs, design texts, additional code samples, and guidance provided — nothing
is committed without being reviewed.

This file records the AI disclosure and the rules agents are asked to follow;
the repository-specific working notes are in AGENTS.md.

## Summary of rules for AI agents

- Agents do not commit or push; they leave changes uncommitted for the
  maintainer.
- Work exclusively inside this repository's folder. For temporary files try
  to work in a tmp/ subfolder and clean up afterwards. If you need access to
  /tmp, ask for permission.
- Describe your plan and announce the steps when changing files. Do not change
  anything in the .git/ subfolder.
- When a file that already carries a copyright notice is changed (beyond
  whitespace/formatting), update that notice to state that changes were made
  (e.g.: Copyright (c) 2026 Roland Horsch (for recent changes, done with
  AI assistance)), while retaining the original notice.
- Experiment freely as long as `git reset` can undo it.
