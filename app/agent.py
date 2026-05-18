"""Core agent logic: routing, LLM interaction, and response generation."""
import json
import re
import os
import logging
from typing import List, Optional

from groq import Groq

from app.catalog import Catalog, CatalogItem
from app.retriever import Retriever
from app.prompts import SYSTEM_PROMPT
from app.schemas import ChatRequest, ChatResponse, Recommendation, Message

logger = logging.getLogger(__name__)


class Agent:
    """SHL Assessment Recommender Agent.
    
    Single-call architecture:
    1. Extract search context from conversation history
    2. Retrieve relevant catalog items via FAISS
    3. Send to LLM with system prompt + catalog context
    4. Validate and return structured response
    """
    
    def __init__(self):
        # Initialize Groq client
        api_key = os.environ.get("GROQ_API_KEY", "")
        if not api_key:
            raise ValueError("GROQ_API_KEY environment variable is required")
        
        self.client = Groq(api_key=api_key)
        self.model_name = "llama-3.3-70b-versatile"
        
        # Load catalog and build retriever
        self.catalog = Catalog()
        self.retriever = Retriever(self.catalog)
        
        logger.info(f"Agent initialized with {len(self.catalog)} catalog items")
    
    def _build_search_query(self, messages: List[Message]) -> str:
        """Extract a search query from the conversation history.
        
        Combines all user messages to capture full context for retrieval.
        """
        user_messages = [m.content for m in messages if m.role == "user"]
        
        # Combine all user messages for comprehensive retrieval
        combined = " ".join(user_messages)
        
        # If very long, weight recent messages more
        if len(user_messages) > 3:
            recent = " ".join(user_messages[-3:])
            earlier_keywords = " ".join(user_messages[:-3])[:150]
            return f"{earlier_keywords} {recent}"
        
        return combined
    
    def _retrieve_context(self, query: str, messages: List[Message]) -> str:
        """Retrieve relevant catalog items and format as context for the LLM."""
        # Determine if user is asking about specific test types
        test_type_keywords = {
            "personality": "P",
            "cognitive": "A",
            "ability": "A",
            "aptitude": "A",
            "reasoning": "A",
            "numerical": "A",
            "verbal": "A",
            "inductive": "A",
            "deductive": "A",
            "knowledge": "K",
            "skills": "K",
            "technical": "K",
            "programming": "K",
            "coding": "K",
            "simulation": "S",
            "situational": "B",
            "judgment": "B",
            "judgement": "B",
            "competency": "C",
            "competencies": "C",
            "development": "D",
            "exercise": "E",
            "safety": "P",
            "dependability": "P",
        }
        
        # Check for type filters in conversation
        conv_text = " ".join(m.content.lower() for m in messages)
        type_filters = []
        for keyword, code in test_type_keywords.items():
            if keyword in conv_text:
                type_filters.append(code)
        
        # Remove duplicates
        type_filters = list(set(type_filters))
        
        # Retrieve candidates
        results = self.retriever.search(query, top_k=30)
        
        # If type filters detected, also do a filtered search and merge
        if type_filters:
            filtered_results = self.retriever.search_with_filters(
                query, test_types=type_filters, top_k=20
            )
            seen_names = set()
            merged = []
            for item, score in filtered_results:
                if item.name not in seen_names:
                    merged.append((item, score))
                    seen_names.add(item.name)
            for item, score in results:
                if item.name not in seen_names:
                    merged.append((item, score))
                    seen_names.add(item.name)
            results = merged[:30]
        
        # Format as context
        context_lines = []
        for i, (item, score) in enumerate(results, 1):
            context_lines.append(f"{i}. {item.to_context_string()}")
        
        return "\n".join(context_lines)
    
    def _parse_llm_response(self, text: str) -> Optional[dict]:
        """Parse LLM response, extracting JSON from potentially wrapped output."""
        text = text.strip()
        
        # Remove markdown code fences if present
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:])
            if text.endswith("```"):
                text = text[:-3]
            text = text.strip()
        
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        
        # Try to find JSON object in the text
        json_match = re.search(r'\{[\s\S]*\}', text)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass
        
        return None
    
    def _validate_response(self, parsed: dict) -> ChatResponse:
        """Validate and sanitize the LLM response against the catalog.
        
        ALWAYS uses catalog data for final output to prevent hallucination.
        """
        reply = parsed.get("reply", "I can help you find the right SHL assessment. Could you tell me more about the role?")
        recommendations = parsed.get("recommendations", [])
        end_of_conversation = parsed.get("end_of_conversation", False)
        
        # Validate recommendations - only keep items that exist in catalog
        valid_recommendations = []
        seen_urls = set()
        
        for rec in recommendations:
            if not isinstance(rec, dict):
                continue
            
            name = rec.get("name", "")
            url = rec.get("url", "")
            
            catalog_item = None
            
            # Try to match by URL first
            if url and self.catalog.validate_url(url):
                # Find the catalog item by URL
                for item in self.catalog.items:
                    if item.url == url:
                        catalog_item = item
                        break
            
            # Try to find by exact name
            if not catalog_item:
                catalog_item = self.catalog.find_by_name(name)
            
            # Try fuzzy match
            if not catalog_item:
                fuzzy_matches = self.catalog.find_by_name_fuzzy(name)
                if fuzzy_matches:
                    catalog_item = fuzzy_matches[0]
            
            if catalog_item and catalog_item.url not in seen_urls:
                seen_urls.add(catalog_item.url)
                valid_recommendations.append(Recommendation(
                    name=catalog_item.name,
                    url=catalog_item.url,
                    test_type=catalog_item.test_type
                ))
            elif not catalog_item:
                logger.warning(f"Dropping hallucinated recommendation: {name} ({url})")
        
        # Cap at 10
        valid_recommendations = valid_recommendations[:10]
        
        # If end_of_conversation is true but no recommendations, it's likely a mistake
        if end_of_conversation and not valid_recommendations:
            end_of_conversation = False
        
        return ChatResponse(
            reply=reply,
            recommendations=valid_recommendations,
            end_of_conversation=bool(end_of_conversation)
        )
    
    async def chat(self, request: ChatRequest) -> ChatResponse:
        """Process a chat request and return the agent's response.
        
        Pipeline:
        1. Build search query from conversation
        2. Retrieve relevant catalog items
        3. Call LLM with context
        4. Validate and return
        """
        messages = request.messages
        
        if not messages:
            return ChatResponse(
                reply="Hello! I'm the SHL Assessment Recommendation Agent. I can help you find the right assessments for your hiring needs. What role are you looking to assess?",
                recommendations=[],
                end_of_conversation=False
            )
        
        try:
            # Step 1: Build search query from full conversation
            search_query = self._build_search_query(messages)
            logger.info(f"Search query: {search_query[:100]}")
            
            # Step 2: Retrieve relevant catalog items
            catalog_context = self._retrieve_context(search_query, messages)
            
            # Step 3: Build system prompt with catalog context
            system_prompt = SYSTEM_PROMPT.replace("{catalog_context}", catalog_context)
            
            # Build messages for the LLM
            llm_messages = [{"role": "system", "content": system_prompt}]
            for msg in messages:
                llm_messages.append({
                    "role": msg.role,
                    "content": msg.content
                })
            
            # Call Groq LLM
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=llm_messages,
                temperature=0.3,
                max_tokens=2048,
                response_format={"type": "json_object"},
            )
            
            # Step 4: Parse and validate
            response_text = response.choices[0].message.content
            logger.info(f"LLM response: {response_text[:200]}")
            
            parsed = self._parse_llm_response(response_text)
            
            if parsed is None:
                logger.error(f"Failed to parse LLM response: {response_text[:500]}")
                return ChatResponse(
                    reply="I'd be happy to help you find the right SHL assessment. Could you tell me about the role you're hiring for and what skills matter most?",
                    recommendations=[],
                    end_of_conversation=False
                )
            
            return self._validate_response(parsed)
        
        except Exception as e:
            logger.error(f"Agent error: {e}", exc_info=True)
            return ChatResponse(
                reply="I can help you find SHL assessments. Could you tell me about the role and key requirements?",
                recommendations=[],
                end_of_conversation=False
            )
