from pathlib import Path

import chromadb
from langchain_core.prompts import ChatPromptTemplate
from sentence_transformers import SentenceTransformer

from app.llm import get_structured_llm
from app.models import RagAnswer

RAG_DIR = Path(__file__).parent
CHROMA_DIR = Path("chroma_db")
COLLECTION_NAME = "shramii_faq_prices"
EMBED_MODEL = "intfloat/multilingual-e5-small"

_embedder = None
_collection = None

RAG_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Answer the customer's question using ONLY the provided context chunks.\n"
            "Rules:\n"
            "- If the exact answer is NOT in the context (for example, a total repair cost or "
            "spare-part price), set answerable=false.\n"
            "- Never guess or invent a price or policy.\n"
            "- When answerable=false, put any relevant listed fact (such as the visit/inspection "
            "fee only) in 'answer' and state clearly that a human agent will confirm the rest.",
        ),
        (
            "human",
            "Context:\n{context}\n\nCustomer question: {question}",
        ),
    ]
)


def _load_chunks() -> list[str]:
    chunks = []
    for name in ("faq.md", "prices.md"):
        text = (RAG_DIR / name).read_text(encoding="utf-8")
        for block in text.split("\n## "):
            cleaned = block.strip()
            if cleaned and not cleaned.startswith("# "):
                chunks.append(cleaned)
    return chunks


def _get_store():
    global _embedder, _collection
    if _embedder is None:
        _embedder = SentenceTransformer(EMBED_MODEL)
    if _collection is None:
        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        _collection = client.get_or_create_collection(COLLECTION_NAME)
        if _collection.count() == 0:
            chunks = _load_chunks()
            # multilingual-e5-small expects "passage: " on indexed documents.
            vectors = _embedder.encode([f"passage: {c}" for c in chunks]).tolist()
            ids = [f"doc_{i}" for i in range(len(chunks))]
            _collection.add(ids=ids, documents=chunks, embeddings=vectors)
    return _embedder, _collection


def answer_question(question: str) -> RagAnswer:
    embedder, collection = _get_store()
    # multilingual-e5-small expects "query: " on search queries.
    q_vec = embedder.encode([f"query: {question}"]).tolist()
    results = collection.query(query_embeddings=q_vec, n_results=3)
    docs = results["documents"][0] if results["documents"] else []
    context = "\n---\n".join(docs)

    try:
        chain = RAG_PROMPT | get_structured_llm(RagAnswer)
        return chain.invoke({"context": context, "question": question})
    except Exception:
        return RagAnswer(
            answerable=False,
            answer="I cannot verify this answer right now. Passing your question to a human agent.",
        )
