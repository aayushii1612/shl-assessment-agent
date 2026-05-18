"""FAISS-based retriever for assessment catalog."""
import numpy as np
from typing import List, Tuple
from sentence_transformers import SentenceTransformer
import faiss

from app.catalog import Catalog, CatalogItem


class Retriever:
    """Semantic search over the SHL assessment catalog using FAISS."""
    
    def __init__(self, catalog: Catalog, model_name: str = "all-MiniLM-L6-v2"):
        self.catalog = catalog
        self.model = SentenceTransformer(model_name)
        self._build_index()
    
    def _build_index(self):
        """Build FAISS index from catalog items."""
        search_texts = self.catalog.get_all_search_texts()
        
        # Encode all catalog items
        self.embeddings = self.model.encode(
            search_texts,
            normalize_embeddings=True,
            show_progress_bar=False
        )
        
        # Build FAISS index (cosine similarity via normalized vectors + inner product)
        dimension = self.embeddings.shape[1]
        self.index = faiss.IndexFlatIP(dimension)
        self.index.add(self.embeddings.astype(np.float32))
    
    def search(self, query: str, top_k: int = 20) -> List[Tuple[CatalogItem, float]]:
        """Search for assessments matching the query.
        
        Returns list of (CatalogItem, score) tuples sorted by relevance.
        """
        # Encode query
        query_embedding = self.model.encode(
            [query],
            normalize_embeddings=True
        ).astype(np.float32)
        
        # Search
        scores, indices = self.index.search(query_embedding, top_k)
        
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < len(self.catalog.items):
                results.append((self.catalog.items[idx], float(score)))
        
        return results
    
    def search_with_filters(
        self,
        query: str,
        test_types: List[str] = None,
        top_k: int = 20
    ) -> List[Tuple[CatalogItem, float]]:
        """Search with optional test type filtering.
        
        Retrieves more candidates then filters, to avoid missing relevant items.
        """
        # Retrieve more candidates to account for filtering
        fetch_k = top_k * 3 if test_types else top_k
        results = self.search(query, top_k=fetch_k)
        
        if test_types:
            filtered = []
            for item, score in results:
                item_types = set(item.test_type.split())
                if item_types.intersection(set(test_types)):
                    filtered.append((item, score))
            results = filtered
        
        return results[:top_k]
