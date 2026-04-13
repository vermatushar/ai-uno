"""ChromaDB vector store interface with two collections."""

import chromadb

from rag.config import CHROMA_PERSIST_DIR, CHUNKS_COLLECTION, PARENTS_COLLECTION
from rag.chunker import Chunk


class VectorStore:
    def __init__(self, persist_dir: str | None = None):
        self._persist_dir = persist_dir or CHROMA_PERSIST_DIR
        self._client = chromadb.PersistentClient(path=self._persist_dir)
        self._chunks = self._client.get_or_create_collection(
            name=CHUNKS_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
        self._parents = self._client.get_or_create_collection(
            name=PARENTS_COLLECTION,
        )

    def add_chunks(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        if not chunks:
            return
        ids = []
        documents = []
        metadatas = []
        parent_ids = []
        parent_docs = []
        for chunk, emb in zip(chunks, embeddings):
            ids.append(chunk.chunk_id)
            documents.append(chunk.chunk_text)
            clean_meta = {}
            for k, v in chunk.metadata.items():
                if isinstance(v, (str, int, float, bool)):
                    clean_meta[k] = v
                elif isinstance(v, list):
                    clean_meta[k] = ", ".join(str(x) for x in v)
                else:
                    clean_meta[k] = str(v)
            clean_meta["chunk_type"] = chunk.chunk_type
            metadatas.append(clean_meta)
            parent_ids.append(chunk.chunk_id)
            parent_docs.append(chunk.parent_text)
        self._chunks.add(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
        self._parents.add(ids=parent_ids, documents=parent_docs)

    def query(self, query_embedding: list[float], top_k: int = 5, where: dict | None = None) -> list[dict]:
        kwargs = {"query_embeddings": [query_embedding], "n_results": top_k, "include": ["documents", "metadatas", "distances"]}
        if where:
            kwargs["where"] = where
        results = self._chunks.query(**kwargs)
        output = []
        for i in range(len(results["ids"][0])):
            chunk_id = results["ids"][0][i]
            parent_text = self.get_parent_text(chunk_id)
            output.append({
                "chunk_id": chunk_id,
                "chunk_text": results["documents"][0][i],
                "parent_text": parent_text,
                "metadata": results["metadatas"][0][i],
                "email_id": results["metadatas"][0][i].get("email_id", ""),
                "distance": results["distances"][0][i],
            })
        return output

    def get_parent_text(self, chunk_id: str) -> str:
        result = self._parents.get(ids=[chunk_id], include=["documents"])
        if result["documents"]:
            return result["documents"][0]
        return ""

    def count(self) -> int:
        return self._chunks.count()
