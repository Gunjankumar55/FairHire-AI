# RAG Pipeline

```
parsed pages -> chunking -> embeddings -> ChromaDB (collection per resume)
                                                   ^
job criterion -> query embedding -> candidate pool (default 10)
                                      -> deduplicate -> section-diverse top-3
                                      -> assessment + page/section provenance
```

| Stage | What we did | Why |
|---|---|---|
| Extraction | PyMuPDF text per page (Step 1) | page numbers = provenance |
| Chunking | Track the current section; pack lines until 450 chars; never cross sections; header skipped if other sections exist | meaningful pieces; recruiter can trace evidence to a section/page; data minimisation |
| Metadata | section, start page, all pages, chunk id `r<resume>_c<n>` | cite evidence exactly |
| Embedding | `BAAI/bge-small-en-v1.5`, normalised vectors; chunk text is embedded as `"<section>: <text>"` | semantic match (synonyms), fast on a laptop |
| Query | `"<criterion name>. <description>"`; BGE query prefix added to queries only | model was trained that way |
| Index | ChromaDB persistent store, one collection per resume | candidate isolation |
| Candidate retrieval | top 10 per criterion by similarity (`RETRIEVAL_CANDIDATE_K`) | widen the candidate pool before selection |
| Duplicate handling | exact normalized text and near-duplicates at >=0.94 similarity | avoid repeated evidence |
| Selection | at most top 3, preferring a different section when within 0.05 similarity of the best remaining chunk | balanced evidence without discarding strong matches |
| Assessment input | selected top 3 only; unsafe prompt-injection chunks are removed | bound model context and keep other candidates reviewer-only |
| Similarity | Chroma returns squared-L2 distance; for unit vectors cosine = 1 - d/2 | readable 0-1 score |

**Retrieval does not decide anything.** The detailed evidence API and screening view keep the deduplicated candidate pool separate from the final top 3. Only the final set is sent to the assessment model; other passages are reviewer-visible and cannot support an AI citation. Similarity is a retrieval hint, not a probability or proof.

The assessment groups evidence by approved criterion, considers the surrounding text, and must cite source chunks. A skills-list keyword alone is not proof of applied experience. The validator verifies citation IDs and quoted text; duplicate citations are errors and model-reported contradictions are reviewer warnings.

**Known limits:** semantic search can rank a wrong chunk first; similarity scores are not calibrated probabilities; very short chunks (skill lists) can match loosely; line-based packing can split a long bullet across chunks; section diversity can trade a small similarity difference for source variety. Reviewers can inspect the wider candidate pool.
