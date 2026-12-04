"""Workflow builder and simulator: declarative workflows (config/workflows/*.json), a validator, a read-only simulator with replay, and the /workflows console page.

Design rule of the product: rules and code do more, the LLM does less. Nothing in this package calls a model, posts to SAP or Maximo, or sends a message."""
