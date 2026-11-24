# RAG Pipeline (as implemented in Step 2)

```
parsed pages -> chunking -> embeddings -> ChromaDB (collection per resume)
                                                   ^
job criterion -> query text -> query embedding ----+--> top-3 chunks (+ page, section, similarity)
```

| Stage | What we did | Why |
|---|---|---|
| Extraction | PyMuPDF text per page (Step 1) | page numbers = provenance |
| Chunking | Track the current section; pack lines until 450 chars; never cross sections; header skipped if other sections exist | meaningful pieces; recruiter can trace evidence to a section/page; data minimisation |
| Metadata | section, start page, all pages, chunk id `r<resume>_c<n>` | cite evidence exactly |
| Embedding | `BAAI/bge-small-en-v1.5`, normalised vectors; chunk text is embedded as `"<section>: <text>"` | semantic match (synonyms), fast on a laptop |
| Query | `"<criterion name>. <description>"`; BGE query prefix added to queries only | model was trained that way |
| Index | ChromaDB persistent store, one collection per resume | candidate isolation |
| Retrieval | top 3 per criterion (BRD) | exact BRD requirement |
| Similarity | Chroma returns squared-L2 distance; for unit vectors cosine = 1 - d/2 | readable 0-1 score |

**Retrieval does not decide anything.** It returns the 3 closest chunks even when the skill is absent;
low similarity is only a hint. Deciding "Evidenced / Partially / Not Evidenced" is the assessment step (Step 4).

**Known limits:** semantic search can rank a wrong chunk first; similarity scores are not calibrated
probabilities; very short chunks (skill lists) can match loosely; line-based packing can split a long
bullet across chunks. Real results will be added here after running on the synthetic resumes.
