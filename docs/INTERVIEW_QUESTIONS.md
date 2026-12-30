# Interview questions to prepare

1. Why did you choose a modular monolith? What evidence would justify extracting a worker?
2. Explain idempotent ingestion and how you handle ETags, pagination, retries and rate limits.
3. What does OAuth `state` protect against? Why does the app request only `read:user`?
4. How are access tokens protected at rest, and what is the operational consequence of losing the Fernet key?
5. How does the CSRF token relate to the signed session cookie?
6. How do you ensure saved issues cannot be read by another user?
7. Why use a transparent recommendation baseline before training a ranker?
8. Why split ranking evaluation by repository rather than randomly by issue?
9. How do you prevent a brief from inventing an AI policy or citing another repository?
10. What is the difference between an LLM fallback, lexical retrieval, embeddings and a production RAG evaluation?

Write your own answers after you can explain each implementation detail and test it.
