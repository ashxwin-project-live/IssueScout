# ADR 0001: Modular monolith

- Status: Accepted
- Decision: Keep one FastAPI deployable with distinct service modules.
- Context: The first product version has a small number of related workflows and no measured scaling need.
- Consequences: Simple local development and transactions; module boundaries are explicit. A worker can be added later without splitting the API into microservices.
