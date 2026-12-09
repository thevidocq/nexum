"""Integrations of an organization (ticketing, EDR, identity): the Mentis plugin model, shared code.

The contract (app.connectors.contract), the guarded HTTP client (http), discovery (registry) and the configuration
schema (schema) are the same files as in Mentis; the plugins are the same packages (`plugins/<name>/`). Nexum adds
the instances per organization (instances) and their use in the investigation (app.investigation.agent).
"""
