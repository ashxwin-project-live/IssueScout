# ADR 0004: Same-repository retrieval and explicit fallback

- Status: Accepted
- Decision: Retrieve documentation chunks only from the issue's repository; cite source URLs; say when policy or setup evidence is missing.
- Context: Cross-repository retrieval risks mixing project conventions, and LLMs may hallucinate facts.
- Consequences: Briefs are narrower but easier to audit. The optional Ollama provider has no tools. The current lexical retrieval and evaluation coverage are baseline implementations, not a validated RAG system.
