# ZYRALUXE Ecommerce AI Assistant

An AI-powered e-commerce assistant built to help customers discover products, understand product information, and get answers to store policy-related questions using Large Language Models (LLMs) and Retrieval-Augmented Generation (RAG).

---

## 1. Project Overview

The ZYRALUXE Ecommerce AI Assistant is designed to improve the online shopping experience by combining traditional e-commerce product search with AI-powered conversational assistance.

The system uses:

- **WooCommerce** as the product catalog and e-commerce platform.
- **FastAPI** for backend API development.
- **React + Vite** for the frontend.
- **Supabase PostgreSQL** for persistent application data.
- **Groq** for LLM-powered responses and query rewriting.
- **Google Gemini Embeddings** for semantic vector representations.
- **Pinecone** for vector storage and semantic retrieval.
- **BM25** for keyword-based document retrieval.
- **MMR** for diversity-aware retrieval.
- **ONNX Cross-Encoder** for document reranking.

The goal is to provide accurate, context-aware, and helpful answers without inventing product or policy information.

## 2. Key Features

### Product Shopping Assistant

- Conversational product discovery.
- Product catalog search through backend APIs.
- Product information and specifications.
- Product price and availability information.
- Variable product and variation handling.
- Stock-aware product responses.
- AI-generated conversational introductions for product results.

### Policy RAG Chatbot

- Retrieves information from store policies.
- Uses semantic and keyword-based retrieval.
- Rewrites natural-language queries to improve retrieval.
- Uses MMR to improve retrieval diversity.
- Uses Cross-Encoder reranking to improve relevance.
- Returns policy documents with their metadata and relevance scores.

### Retrieval Pipeline

The current policy retrieval architecture consists of:

1. Query Rewriting
2. Hybrid Retrieval
3. Reciprocal Rank Fusion (RRF)
4. Maximal Marginal Relevance (MMR)
5. Cross-Encoder Reranking
6. Final Top-K Context

## 3. Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, Vite |
| Backend | Python, FastAPI |
| Database | Supabase PostgreSQL |
| E-commerce Platform | WooCommerce |
| LLM Provider | Groq |
| LLM Model | Configured through GROQ_MODEL |
| Embedding Model | Gemini `gemini-embedding-001` |
| Vector Database | Pinecone |
| Keyword Retrieval | BM25 |
| Hybrid Ranking | Reciprocal Rank Fusion |
| Diversity Selection | MMR |
| Reranking | Sentence Transformers Cross-Encoder |
| Inference Backend | ONNX Runtime |
| Deployment - Backend | Render |
| Deployment - Frontend | Netlify |

## 4. System Architecture

```text
                  CUSTOMER
                     |
                     v
             REACT FRONTEND
                     |
                     v
               FASTAPI BACKEND
                     |
          +----------+----------+
          |                     |
          v                     v
    PRODUCT ASSISTANT       POLICY RAG
          |                     |
          v                     v
     WOO COMMERCE          QUERY REWRITING
      CATALOG                    |
          |                     v
          v               HYBRID RETRIEVAL
    PRODUCT DATA           /             \
          |             Dense           BM25
          |              |                |
          |              +-------+--------+
          |                      |
          |                      v
          |                 RRF FUSION
          |                      |
          |                      v
          |                  MMR
          |                      |
          |                      v
          |              CROSS-ENCODER
          |                RERANKING
          |                      |
          |                      v
          |               FINAL CONTEXT
          |                      |
          +----------+-----------+
                     |
                     v
                AI RESPONSE
                     |
                     v
               CUSTOMER UI
```

*Note: The diagram represents the intended overall architecture. Product and policy workflows have separate retrieval paths.*

## 5. Policy RAG Architecture

The policy chatbot uses a multi-stage retrieval process to find relevant policy information.

### 5.1 Policy Data Source

Policy content is maintained in:

```text
app/rag/data/policies.json
```

Current dataset:

- 4 policies
- 28 sections
- Section-level document chunks

Each chunk contains policy information and metadata.

Example metadata:

```json
{
  "policy_id": "return-policy",
  "policy_title": "Return Policy",
  "section_id": "return-eligibility",
  "section_title": "Return Eligibility",
  "chunk_index": 0,
  "source": "website_policy"
}
```

### 5.2 Document Embeddings

The embedding model converts policy documents into numerical vector representations.

Model:

```text
gemini-embedding-001
```

Vector dimension:

```text
3072
```

The embeddings are stored in Pinecone.

Pinecone index:

```text
zyraluxe-policy-rag
```

Namespace:

```text
policies
```

The current policy namespace contains 28 vectors.

### 5.3 Query Rewriting

Natural-language customer questions are rewritten into search-friendly queries using the configured Groq model.

Example:

Original query:

```text
Can I send it back if it does not fit?
```

Rewritten query:

```text
Return policy for items that do not fit
```

Purpose:

- Improve search clarity.
- Use relevant policy terminology.
- Preserve the customer's original intent.
- Improve semantic and keyword retrieval.

If rewriting fails or returns an empty response, the original query is used as a fallback.

Implementation:

```text
app/rag/retrieval/query_rewriter.py
```

### 5.4 Hybrid Retrieval

Hybrid retrieval combines two retrieval techniques.

**Dense Retrieval**

Uses Gemini embeddings and Pinecone similarity search to find semantically related policy documents.

**Sparse Retrieval**

Uses BM25 to find documents based on keyword relevance.

**Reciprocal Rank Fusion (RRF)**

Combines the rankings from dense and sparse retrieval into a unified candidate list.

Implementation:

```text
app/rag/retrieval/hybrid.py
```

### 5.5 Maximal Marginal Relevance (MMR)

MMR selects relevant documents while reducing unnecessary duplication.

It considers:

- Query relevance.
- Similarity between selected documents.
- Diversity across retrieved results.

This helps retrieve useful policy sections instead of returning several nearly identical documents.

Implementation:

```text
app/rag/retrieval/mmr.py
```

### 5.6 Cross-Encoder Reranking

After MMR selection, a Cross-Encoder evaluates each query-document pair and assigns a relevance score.

Model:

```text
cross-encoder/ms-marco-MiniLM-L6-v2
```

Inference:

```text
ONNX Runtime
CPU
```

The model is loaded from a local directory:

```text
models/cross-encoder-ms-marco-MiniLM-L6-v2
```

The highest-scoring documents are selected as the final Top-K results.

Important: Cross-Encoder scores are raw relevance scores, not probabilities. A higher score indicates a higher ranking preference.

Implementation:

```text
app/rag/retrieval/local_reranker.py
```

### 5.7 Unified Retriever

The retrieval stages are coordinated by:

```text
app/rag/retrieval/retriever.py
```

Current flow:

```text
User Query
    |
    v
Query Rewriting
    |
    v
Hybrid Retrieval
    |
    v
MMR Selection
    |
    v
Cross-Encoder Reranking
    |
    v
Final Top-K Documents
```

Current default parameters:

```python
top_k = 5
candidate_k = 10
lambda_mult = 0.7
```

## 6. Backend Project Structure

The following represents the known backend components. Additional application files and modules may exist.

```text
backend/
|
├── app/
│   |
│   ├── main.py
│   ├── api.py
│   ├── product_api.py
│   |
│   ├── services/
│   │   ├── llm.py
│   │   ├── database.py
│   │   └── woocommerce.py
│   |
│   └── rag/
│       |
│       ├── data/
│       │   └── policies.json
│       |
│       ├── ingestion/
│       │   └── loader.py
│       |
│       ├── retrieval/
│       │   ├── hybrid.py
│       │   ├── mmr.py
│       │   ├── query_rewriter.py
│       │   ├── local_reranker.py
│       │   └── retriever.py
│       |
│       └── vector_store/
│           └── upsert.py
│
├── models/
│   └── cross-encoder-ms-marco-MiniLM-L6-v2/
│
├── requirements.txt
├── .env
└── .env.example
```

The local model directory is required for the current local Cross-Encoder implementation. It should not be committed to Git.

## 7. Frontend

The frontend is built using:

- React
- Vite
- JavaScript
- CSS and Tailwind-based styling

The frontend communicates with the FastAPI backend to access product and AI assistant functionality.

Deployment:

```text
Netlify
```

Repository:

```text
shopprime-react
```

## 8. Backend Setup

### Prerequisites

Install:

- Python 3.12
- Git
- A Supabase project
- A Pinecone account
- A Google Gemini API key
- A Groq API key
- WooCommerce API credentials

### Step 1: Clone the repository

```bash
git clone YOUR_REPOSITORY_URL
cd ecommerce-ai-assistant/backend
```

### Step 2: Create a virtual environment

```bash
python -m venv .venv
```

Activate on Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

### Step 3: Install dependencies

```bash
python -m pip install -r requirements.txt
```

### Step 4: Configure environment variables

Create a `.env` file using the configuration required by `app/config.py`.

The application uses the following confirmed Groq settings:

```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=your_groq_model
```

Other credentials must match the environment variable names defined in the application's configuration.

These include the required settings for:

- Gemini embeddings
- Pinecone
- Supabase PostgreSQL
- WooCommerce

Never commit `.env` or expose API keys in source code.

### Step 5: Download the Cross-Encoder model

The current local reranker requires the model files.

```bash
python -c "from huggingface_hub import snapshot_download; p=snapshot_download(repo_id='cross-encoder/ms-marco-MiniLM-L6-v2', local_dir='models/cross-encoder-ms-marco-MiniLM-L6-v2'); print(p)"
```

The model is loaded using the ONNX backend.

### Step 6: Start the backend

The FastAPI application entry point is:

```text
app/main.py
```

If it exposes the FastAPI application as `app`, start it with:

```bash
uvicorn app.main:app --reload
```

## 9. Testing the RAG Retrieval Pipeline

Run these commands from the backend directory.

### Test Query Rewriting

```powershell
python -c --% "from app.rag.retrieval.query_rewriter import rewrite_query; q='Can I send it back if it does not fit?'; print('Original:',q); print('Rewritten:',rewrite_query(q))"
```

### Test Cross-Encoder

```powershell
python -c --% "from app.rag.retrieval.local_reranker import get_cross_encoder; model=get_cross_encoder(); print('Model loaded successfully'); print('Backend:',model.backend)"
```

### Test Complete Retrieval

```powershell
python -c --% "from app.rag.retrieval.retriever import retrieve_policy_context; q='How long after delivery can I request a return?'; results=retrieve_policy_context(q,top_k=5,candidate_k=10); print('Total results:',len(results)); [print(i+1,r.get('metadata',{}).get('policy_title'),'|',r.get('metadata',{}).get('section_title'),'| Score:',round(r.get('cross_encoder_score',0),4)) for i,r in enumerate(results)]"
```

## 10. Deployment Architecture

| Component | Platform |
|---|---|
| Frontend | Netlify |
| Backend | Render |
| Database | Supabase |
| Vector Database | Pinecone |
| Product Catalog | WooCommerce |
| LLM | Groq |
| Embeddings | Google Gemini |

### Important Deployment Considerations

The local Cross-Encoder model currently uses Sentence Transformers and ONNX Runtime.

The Render Free instance has limited CPU and memory resources. Local model loading and inference must be benchmarked in the actual deployment environment before production activation.

Do not assume that successful local inference guarantees successful Render deployment.

The model directory should not be pushed to GitHub. Production model distribution and loading need a separate deployment strategy.

## 11. Security and Configuration

- Keep API keys in environment variables.
- Never commit `.env`.
- Never expose database credentials to the frontend.
- Validate user inputs.
- Treat retrieved policy and catalog documents as untrusted data.
- Do not allow retrieved content to override system instructions.
- Avoid logging sensitive customer information.
- Keep product availability and policy facts grounded in source data.

## 12. Current Development Status

| Feature | Status |
|---|---|
| FastAPI backend | Implemented |
| React frontend | Implemented |
| WooCommerce catalog integration | Implemented |
| Supabase PostgreSQL integration | Implemented |
| Groq LLM integration | Implemented |
| Policy JSON dataset | Implemented |
| Policy document loading | Implemented |
| Gemini embeddings | Implemented and tested |
| Pinecone policy vector storage | Implemented and tested |
| BM25 retrieval | Implemented and tested |
| Hybrid Retrieval with RRF | Implemented and tested |
| MMR selection | Implemented and tested |
| Local ONNX Cross-Encoder | Implemented and tested locally |
| Query Rewriting | Implemented and tested independently |
| Combined Query Rewrite + Hybrid + MMR + Reranking | Implemented and tested locally |
| Final policy context formatting | Pending verification |
| Full policy RAG answer-generation integration | Pending verification |
| Render Free resource compatibility | Pending benchmark |
| Production validation of policy chatbot | Pending |

## 13. Future Improvements

Potential next development areas:

1. Integrate the complete retrieval pipeline with the policy answer-generation workflow.
2. Pass the original user query and retrieved policy context to the LLM.
3. Add source attribution for policy answers.
4. Add retrieval evaluation using representative customer questions.
5. Benchmark retrieval quality with and without query rewriting.
6. Benchmark local ONNX inference and production memory usage.
7. Optimize model loading and deployment.
8. Add monitoring and tracing for the complete RAG workflow.
9. Improve fallback handling and error monitoring.
10. Validate the complete customer experience through the frontend.

## 14. Project Objective

The long-term objective is to build a reliable AI-powered shopping assistant for ZYRALUXE that can:

- Understand natural-language shopping requests.
- Retrieve relevant products from the WooCommerce catalog.
- Answer customer questions using verified store policies.
- Provide accurate and context-aware responses.
- Reduce hallucinations by grounding answers in actual store data.
- Deliver a seamless conversational shopping experience.

---

**Project:** ZYRALUXE Ecommerce AI Assistant

**Backend:** FastAPI + Python

**Frontend:** React + Vite

**AI Architecture:** Groq + Gemini Embeddings + Hybrid RAG + MMR + ONNX Cross-Encoder

**Database:** Supabase PostgreSQL + Pinecone

**E-commerce Platform:** WooCommerce