---
type: overview
title: "torq repository map"
description: "Source navigation, workflow boundaries and checks for torq."
tags: [architecture, operations]
---

# torq repository map

## From inventory proposal to reconciliation

Follow the CLI, web or MCP request into the orchestrator. Compare the proposed change with the approved action before tracing the SAP and Maximo outcomes. Reconcile both systems before closing the operation.

### How to verify the change

Simulate success in one system and failure in the other. Inspect retry identity and compensation before replaying the original request.

[Implementation and test locations](source-index.md)

CLI, web console and MCP requests converge on the orchestrator. Follow the proposed inventory action through approval, SAP and Maximo execution, reconciliation and compensation. Use simulated systems for verification.

## Source guide

[README](../README.md) · [Engineering instructions](../AGENTS.md)

- [The Frankenstein part](../README.md#L21)
- [Quick start](../README.md#L39)
- [Architecture](../README.md#L77)
- [Safety](../README.md#L113)
- [Tests](../README.md#L125)
- [Container image](../README.md#L132)
- [How Kiro was used](../README.md#L137)
- [Optional: a real S/4HANA or Maximo](../README.md#L141)
- [Credits and trademarks](../README.md#L147)

## Evidence

Mapped on 2026-12-29 from README blob `e9b23f9bf8249214bf07adaa6990b00dfb455927`. This guide describes repository documentation. Verify implementation and deployment separately.
