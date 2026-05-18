"""Catalog data loader and validator."""
import json
import os
from typing import List, Dict, Optional

CATALOG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "catalog.json")

# Test type code to description mapping
TEST_TYPE_MAP = {
    "A": "Ability & Aptitude",
    "B": "Biodata & Situational Judgment",
    "C": "Competencies",
    "D": "Development & 360",
    "E": "Assessment Exercises",
    "K": "Knowledge & Skills",
    "P": "Personality & Behavior",
    "S": "Simulations",
}


class CatalogItem:
    """Represents a single assessment from the catalog."""
    
    def __init__(self, data: dict):
        self.name: str = data["name"]
        self.url: str = data["url"]
        self.test_type: str = data.get("test_type", "")
        self.remote_testing: str = data.get("remote_testing", "No")
        self.adaptive_irt: str = data.get("adaptive_irt", "No")
        self.description: str = data.get("description", "")
        self.duration_minutes: Optional[int] = data.get("duration_minutes")
        self.languages: str = data.get("languages", "")
    
    @property
    def test_type_descriptions(self) -> List[str]:
        return [TEST_TYPE_MAP.get(t, t) for t in self.test_type.split() if t]
    
    def to_search_text(self) -> str:
        """Generate rich text for embedding/search."""
        parts = [self.name]
        if self.test_type_descriptions:
            parts.append(f"Type: {', '.join(self.test_type_descriptions)}")
        if self.description:
            parts.append(self.description)
        if self.remote_testing == "Yes":
            parts.append("Remote testing available")
        if self.adaptive_irt == "Yes":
            parts.append("Adaptive/IRT")
        return ". ".join(parts)
    
    def to_context_string(self) -> str:
        """Format for LLM context."""
        parts = [f"Name: {self.name}"]
        parts.append(f"URL: {self.url}")
        parts.append(f"Test Type: {self.test_type} ({', '.join(self.test_type_descriptions)})")
        if self.remote_testing == "Yes":
            parts.append("Remote Testing: Yes")
        if self.adaptive_irt == "Yes":
            parts.append("Adaptive/IRT: Yes")
        return " | ".join(parts)
    
    def to_recommendation_dict(self) -> dict:
        """Format for API response."""
        return {
            "name": self.name,
            "url": self.url,
            "test_type": self.test_type,
        }


class Catalog:
    """Loads and manages the SHL assessment catalog."""
    
    def __init__(self, path: str = CATALOG_PATH):
        with open(path, "r") as f:
            raw_data = json.load(f)
        
        self.items: List[CatalogItem] = [CatalogItem(d) for d in raw_data]
        self._url_set = {item.url for item in self.items}
        self._name_map = {item.name.lower(): item for item in self.items}
    
    def __len__(self):
        return len(self.items)
    
    def validate_url(self, url: str) -> bool:
        """Check if a URL exists in the catalog."""
        return url in self._url_set
    
    def find_by_name(self, name: str) -> Optional[CatalogItem]:
        """Find an assessment by name (case-insensitive)."""
        return self._name_map.get(name.lower())
    
    def find_by_name_fuzzy(self, query: str) -> List[CatalogItem]:
        """Find assessments with names containing the query."""
        query_lower = query.lower()
        return [item for item in self.items if query_lower in item.name.lower()]
    
    def get_all_search_texts(self) -> List[str]:
        """Get search texts for all items (for embedding)."""
        return [item.to_search_text() for item in self.items]
