"""
LangChain-powered Service for ServerSense AI Performance Monitoring
Integrates ChromaDB, Ollama, and intelligent prompt chains for advanced analysis.
Supports conversation memory via LangChain ConversationBufferWindowMemory.
"""
import os
from typing import List, Dict, Optional
from datetime import datetime

import config

# Disable telemetry
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY"] = "False"

from langchain_community.llms import Ollama
from langchain_community.vectorstores import Chroma
from langchain_community.embeddings import OllamaEmbeddings
from langchain_core.prompts import PromptTemplate, ChatPromptTemplate, MessagesPlaceholder
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough, RunnableLambda
from langchain_text_splitters import RecursiveCharacterTextSplitter
import chromadb
from chromadb.config import Settings


class NmonLangChainService:
    """
    Advanced ServerSense AI analysis using LangChain.
    Combines vector search, prompt templates, and LLM chains.
    """
    
    def __init__(self, 
                 chroma_host: str = "localhost", 
                 chroma_port: int = 8000,
                 ollama_model: Optional[str] = None,
                 llm_provider: Optional[str] = None):
        """Initialize LangChain components.

        Args:
            llm_provider: 'local' (Ollama), 'github', or 'groq'. Defaults to
                the LLM_PROVIDER environment setting.
            ollama_model: Override the local Ollama model name.
        """

        # Decide which chat LLM backend to use.
        self.llm_provider = (llm_provider or config.LLM_PROVIDER).strip().lower()
        self.llm = self._init_llm(ollama_model)

        # Embeddings follow the master mode switch: GitHub-hosted embedding model
        # (text-embedding-3-small, 1536 dims) in 'new' mode, or Ollama
        # nomic-embed-text (768 dims) in 'old' mode.
        self.embeddings = self._init_embeddings()

        # Vector store backend follows config.VECTOR_DB.
        self.backend = config.VECTOR_DB
        self.chroma_client = None
        if self.backend != "qdrant":
            self.chroma_client = chromadb.HttpClient(
                host=chroma_host or config.CHROMA_HOST,
                port=chroma_port or config.CHROMA_PORT,
                settings=Settings(anonymized_telemetry=False)
            )

        # Initialize vector stores for each collection
        self.incident_store = self._init_vector_store("incident_knowledge")
        self.normal_patterns_store = self._init_vector_store("normal_patterns")
        self.performance_store = self._init_vector_store("performance_patterns")

        # Create prompt templates
        self._create_prompts()

    def _init_embeddings(self):
        """Build the embedding backend based on the active EMBED_PROVIDER."""
        if config.EMBED_PROVIDER == "github":
            from langchain_openai import OpenAIEmbeddings
            print(f"[EMBED] Using GitHub hosted embeddings: {config.GITHUB_EMBED_MODEL}")
            return OpenAIEmbeddings(
                model=config.GITHUB_EMBED_MODEL,
                base_url=config.GITHUB_MODELS_ENDPOINT,
                api_key=config.GITHUB_TOKEN,
                check_embedding_ctx_length=False,
            )
        print(f"[EMBED] Using local Ollama embeddings: {config.OLLAMA_EMBED_MODEL}")
        return OllamaEmbeddings(
            model=config.OLLAMA_EMBED_MODEL,
            base_url=config.OLLAMA_BASE_URL
        )


    def _init_llm(self, ollama_model: Optional[str] = None):
        """Build the chat LLM based on the selected provider."""
        if self.llm_provider in {"github", "groq"}:
            from langchain_openai import ChatOpenAI

            if self.llm_provider == "github":
                api_key = config.GITHUB_TOKEN
                model = config.GITHUB_MODEL
                base_url = config.GITHUB_MODELS_ENDPOINT
                key_name = "GITHUB_TOKEN"
            else:
                api_key = config.GROQ_API_KEY
                model = config.GROQ_MODEL
                base_url = config.GROQ_API_BASE
                key_name = "GROQ_API_KEY"
            if not api_key:
                raise ValueError(
                    f"LLM_PROVIDER={self.llm_provider} but {key_name} is not set."
                )
            print(f"[LLM] Using {self.llm_provider} model: {model}")
            return ChatOpenAI(
                model=model,
                base_url=base_url,
                api_key=api_key,
                temperature=config.LLM_TEMPERATURE,
                max_tokens=config.LLM_MAX_TOKENS,
            )

        if self.llm_provider != "local":
            raise ValueError(
                f"Unsupported LLM provider: {self.llm_provider}. "
                "Use 'github', 'groq', or 'local'."
            )

        model_name = ollama_model or config.OLLAMA_MODEL
        print(f"[LLM] Using local Ollama model: {model_name}")
        return Ollama(
            model=model_name,
            base_url=config.OLLAMA_BASE_URL,
            temperature=config.LLM_TEMPERATURE,
            num_predict=config.LLM_MAX_TOKENS,
        )
    
    def _init_vector_store(self, collection_name: str):
        """Initialize a LangChain vector store from the existing collection."""
        try:
            if self.backend == "qdrant":
                from langchain_qdrant import QdrantVectorStore
                cname = f"{config.QDRANT_COLLECTION_PREFIX}{collection_name}"
                kwargs = {"api_key": config.QDRANT_API_KEY} if config.QDRANT_API_KEY else {}
                if config.QDRANT_URL:
                    kwargs["url"] = config.QDRANT_URL
                else:
                    kwargs["host"] = config.QDRANT_HOST
                    kwargs["port"] = config.QDRANT_PORT
                # Payload keys match how vector_store.py writes points.
                return QdrantVectorStore.from_existing_collection(
                    embedding=self.embeddings,
                    collection_name=cname,
                    content_payload_key="document",
                    **kwargs,
                )
            return Chroma(
                client=self.chroma_client,
                collection_name=collection_name,
                embedding_function=self.embeddings
            )
        except Exception as e:
            print(f"Warning: Could not initialize {collection_name}: {e}")
            return None
    
    def _create_prompts(self):
        """Create reusable prompt templates."""
        
        # Intent extraction prompt
        self.intent_prompt = PromptTemplate(
            input_variables=["question"],
            template="""Extract structured information from the user's question.

Question: {question}

Identify:
1. SERVER: Which server? (Sampleserver1, Sampleserver2, Sampleserver3, or "all")
2. METRIC: What metric? (cpu, memory, disk, network, health, or "general")
3. TYPE: What analysis? (status, comparison, troubleshooting, capacity, or "overview")

Return ONLY in this format:
SERVER: <server_name>
METRIC: <metric_type>
TYPE: <analysis_type>
"""
        )
        
        # Performance analysis prompt
        self.analysis_prompt = PromptTemplate(
            input_variables=["question", "timescale_data", "vector_insights", "similar_incidents"],
            template="""You are an expert ServerSense AI performance analyst with AI-powered anomaly detection.

**User Question:** {question}

**Real-Time Performance Data (TimescaleDB):**
{timescale_data}

**AI Anomaly Detection (Vector DB):**
{vector_insights}

**Similar Past Incidents (Knowledge Base):**
{similar_incidents}

Provide a comprehensive 300-500 word analysis with these sections:

**📊 Current Status:**
- Summarize current metrics and rankings
- Identify server load distribution

**🤖 AI Anomaly Detection:**
- Report any anomalies found
- Explain deviation from normal patterns
- Assess severity (Low/Medium/High)

**⚠️ Issues Identified:**
- List specific problems detected
- Include metric thresholds breached

**🔍 Root Cause Analysis:**
- Analyze why issues occurred
- Reference similar past incidents if applicable

**💥 Impact & Risk:**
- Potential consequences if unaddressed
- Business impact assessment

**💡 Recommendations:**
- Specific actionable steps
- Prioritized remediation plan

**🎯 Next Steps:**
- Immediate actions required
- Monitoring suggestions

Be specific, technical, and actionable. Use data to support conclusions.
"""
        )
        
        # Incident retrieval prompt
        self.incident_qa_prompt = PromptTemplate(
            input_variables=["context", "question"],
            template="""Use the following incident knowledge to answer the question.

Incident Knowledge Base:
{context}

Question: {question}

Provide solutions based on past incidents with similar symptoms. Include:
1. Incident type
2. Root cause
3. Proven solution
4. Prevention tips

Answer:"""
        )
        
        # Conversation-aware analysis prompt (uses chat history)
        self.conversational_analysis_prompt = PromptTemplate(
            input_variables=["conversation_history", "question", "timescale_data", "vector_insights"],
            template="""You are an expert ServerSense AI performance analyst. You have access to the conversation history below.
Use the conversation context to understand follow-up questions and provide relevant responses.

**Conversation History:**
{conversation_history}

**Current Question:** {question}

**Real-Time Performance Data (TimescaleDB):**
{timescale_data}

**AI Anomaly Detection (Vector DB):**
{vector_insights}

Rules:
- If the user refers to "it", "that server", "same thing", check the conversation history for context
- Be specific with server names and numbers from the data
- Don't repeat information already provided in the conversation unless asked
- If this is a follow-up, acknowledge the connection to the previous topic

Provide a concise, data-driven response (150-300 words):"""
        )
        
        # Build LangChain chains (LCEL - LangChain Expression Language)
        self.intent_chain = self.intent_prompt | self.llm | StrOutputParser()
        self.analysis_chain = self.analysis_prompt | self.llm | StrOutputParser()
        self.conversational_chain = self.conversational_analysis_prompt | self.llm | StrOutputParser()
        self.incident_chain = self.incident_qa_prompt | self.llm | StrOutputParser()
    
    def extract_intent(self, question: str) -> Dict[str, str]:
        """Extract user intent using LangChain LCEL chain."""
        # Use the chain (prompt | llm | parser)
        response = self.intent_chain.invoke({"question": question})
        
        # Parse response
        intent = {
            "server": "all",
            "metric": "general",
            "type": "overview"
        }
        
        for line in response.strip().split('\n'):
            if line.startswith('SERVER:'):
                intent["server"] = line.split('SERVER:')[1].strip().lower()
            elif line.startswith('METRIC:'):
                intent["metric"] = line.split('METRIC:')[1].strip().lower()
            elif line.startswith('TYPE:'):
                intent["type"] = line.split('TYPE:')[1].strip().lower()
        
        return intent
    
    def find_similar_incidents(self, query: str, k: int = 3) -> List[Dict]:
        """
        Use LangChain retrieval to find similar incidents.
        
        Args:
            query: Description of current problem
            k: Number of similar incidents to return
        
        Returns:
            List of similar incidents with metadata
        """
        if not self.incident_store:
            return []
        
        try:
            # Semantic search for similar incidents
            docs = self.incident_store.similarity_search_with_score(query, k=k)
            
            incidents = []
            for doc, score in docs:
                incidents.append({
                    "content": doc.page_content,
                    "metadata": doc.metadata,
                    "similarity": 1.0 - score  # Convert distance to similarity
                })
            
            return incidents
        except Exception as e:
            print(f"Incident search error: {e}")
            return []
    
    def analyze_with_retrieval(self, question: str, timescale_data: str) -> str:
        """
        Advanced analysis using retrieval-augmented generation (RAG).
        
        Args:
            question: User's question
            timescale_data: Performance data from TimescaleDB
        
        Returns:
            Comprehensive analysis response
        """
        # Step 1: Find similar incidents using semantic search
        similar_incidents = self.find_similar_incidents(question, k=3)
        
        incident_context = "\n\n".join([
            f"Incident {i+1}:\n{inc['content']}\nRelevance: {inc['similarity']*100:.1f}%"
            for i, inc in enumerate(similar_incidents)
        ]) if similar_incidents else "No similar incidents found."
        
        # Step 2: Check for anomalies (placeholder - integrate with vector_db_service)
        vector_insights = "Vector DB anomaly detection: [Integrate with existing vector_db_service]"
        
        # Step 3: Generate comprehensive analysis using LCEL chain
        response = self.analysis_chain.invoke({
            "question": question,
            "timescale_data": timescale_data,
            "vector_insights": vector_insights,
            "similar_incidents": incident_context
        })
        
        return response
    
    def analyze_with_context(self, question: str, timescale_data: str,
                             conversation_history: str = "",
                             vector_insights: str = "") -> str:
        """
        Context-aware analysis using conversation history + RAG.
        
        This method is used when the chatbot has conversation memory enabled.
        It passes the conversation history to the LLM so it can resolve follow-ups
        and avoid repeating information.
        
        Args:
            question: User's current question
            timescale_data: Performance data from TimescaleDB
            conversation_history: Formatted conversation history string
            vector_insights: Vector DB anomaly/pattern data
        
        Returns:
            Context-aware analysis response
        """
        if not conversation_history:
            # No history - fall back to standard analysis
            return self.analyze_with_retrieval(question, timescale_data)
        
        # Find similar incidents for RAG context
        similar_incidents = self.find_similar_incidents(question, k=2)
        incident_context = ""
        if similar_incidents:
            incident_context = "\n".join([
                f"Similar incident: {inc['content'][:200]}"
                for inc in similar_incidents
            ])
        
        # Combine vector insights
        combined_insights = vector_insights or "No anomalies detected."
        if incident_context:
            combined_insights += f"\n\nRelated past incidents:\n{incident_context}"
        
        # Use conversational chain with history
        response = self.conversational_chain.invoke({
            "conversation_history": conversation_history,
            "question": question,
            "timescale_data": timescale_data,
            "vector_insights": combined_insights
        })
        
        return response
    
    def create_qa_chain(self, collection_name: str = "incident_knowledge"):
        """
        Create a question-answering retriever over incident knowledge.
        
        Args:
            collection_name: ChromaDB collection to query
        
        Returns:
            Retriever for QA
        """
        vector_store = self._init_vector_store(collection_name)
        
        if not vector_store:
            return None
        
        # Return retriever instead of deprecated chain
        return vector_store.as_retriever(search_kwargs={"k": 3})
    
    def add_incident_to_kb(self, 
                          incident_type: str,
                          description: str,
                          solution: str,
                          metrics: Dict,
                          hostname: str = None):
        """
        Add new incident to knowledge base using LangChain Documents.
        
        Args:
            incident_type: Type of incident (e.g., "memory_leak")
            description: Detailed description
            solution: Proven solution
            metrics: Performance metrics at time of incident
            hostname: Server name (optional)
        """
        if not self.incident_store:
            print("Incident store not available")
            return
        
        # Create document with metadata
        doc = Document(
            page_content=f"""
Incident Type: {incident_type}
Description: {description}
Solution: {solution}
Metrics: CPU={metrics.get('cpu', 0):.1f}%, Memory={metrics.get('memory', 0):.1f}%, 
Disk={metrics.get('disk_busy', 0):.1f}%, Network RX={metrics.get('network_rx', 0):.2f} KB/s
""",
            metadata={
                "incident_type": incident_type,
                "hostname": hostname or "unknown",
                "timestamp": datetime.now().isoformat(),
                **metrics
            }
        )
        
        # Add to vector store
        try:
            self.incident_store.add_documents([doc])
            print(f"✅ Added incident '{incident_type}' to knowledge base")
        except Exception as e:
            print(f"❌ Failed to add incident: {e}")
    
    def batch_add_documents(self, documents: List[str], collection: str = "performance_patterns"):
        """
        Add multiple documents to a collection with text splitting.
        
        Args:
            documents: List of text documents
            collection: Target collection name
        """
        # Text splitter for large documents
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=500,
            chunk_overlap=50,
            length_function=len
        )
        
        # Split documents
        docs = [Document(page_content=doc) for doc in documents]
        split_docs = text_splitter.split_documents(docs)
        
        # Add to vector store
        vector_store = self._init_vector_store(collection)
        if vector_store:
            vector_store.add_documents(split_docs)
            print(f"✅ Added {len(split_docs)} document chunks to {collection}")


# Example usage
if __name__ == "__main__":
    # Initialize service
    lc_service = NmonLangChainService()
    
    # Example 1: Extract intent
    question = "What's wrong with Sampleserver2 memory?"
    intent = lc_service.extract_intent(question)
    print(f"Intent: {intent}")
    
    # Example 2: Find similar incidents
    incidents = lc_service.find_similar_incidents("High memory usage and swap thrashing")
    print(f"\nSimilar incidents: {len(incidents)}")
    for inc in incidents:
        print(f"  - {inc['metadata'].get('incident_type', 'unknown')}: {inc['similarity']*100:.1f}% match")
    
    # Example 3: Add new incident
    lc_service.add_incident_to_kb(
        incident_type="disk_io_saturation",
        description="Disk busy at 100%, slow application response",
        solution="Identified large log files, implemented log rotation, added disk I/O monitoring",
        metrics={"cpu": 45.0, "memory": 67.0, "disk_busy": 98.5, "network_rx": 125.3},
        hostname="Sampleserver1"
    )
