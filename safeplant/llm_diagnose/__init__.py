"""LLM fault-diagnosis layer (Week 5) over the FROZEN Week-4 harness.

Offline-first: renderer, schema, parser, few-shot selection, bundle, and cache
are all deterministic and testable without any API call. The API client is the
only online piece; the committed response cache is the reproducibility anchor.
"""
