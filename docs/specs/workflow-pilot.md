# Workflow pilot

## Problem

Verify that the workflow can dispatch, verify and independently review a small task.

## Users

Repository maintainers using Codex, Antigravity or OpenCode.

## In scope

Add a short checklist to the workflow for testing instruction and skill discovery in fresh sessions.

## Out of scope

Application changes, provider configuration, pushes and merges.

## Design

Ask each fresh session to show that it received repository instructions and can discover the skills without relying on earlier chat context. Use a public or synthetic checkout for the OpenCode test.

## Failure cases

A provider misses the instructions, cannot find a skill, requires payment or lacks eligible quota. Report each case explicitly.

## Acceptance criteria

- [ ] The checklist covers all three providers and separates rule discovery from skill discovery.
- [ ] The OpenCode route uses public or synthetic inputs and current free-model terms.
- [ ] The worker's change is verified and reviewed independently.

## Approval status

Approved by the user on 2026-12-21 as the documentation-only workflow pilot.
