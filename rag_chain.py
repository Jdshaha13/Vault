from langchain_anthropic import ChatAnthropic
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough

from app.config import settings
from app.vectorstore import get_vectorstore

SYSTEM_PROMPT = """You are a research assistant answering questions using only \
the person's own notes, provided as context below. Answer directly and concisely.

Rules:
- Only use information found in the provided context.
- If the context doesn't contain the answer, say so plainly — don't guess.
- When you use a note, cite it inline like [source: {{title}}].
- Prefer synthesizing across multiple notes over quoting a single one.

Context from notes:
{context}"""

prompt = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        ("human", "{question}"),
    ]
)


def _format_docs(docs) -> str:
    blocks = []
    for d in docs:
        title = d.metadata.get("title", "untitled")
        path = d.metadata.get("source_path", "")
        blocks.append(f"### {title} ({path})\n{d.page_content}")
    return "\n\n---\n\n".join(blocks) if blocks else "No matching notes found."


def get_rag_chain(k: int = 5):
    vs = get_vectorstore()
    retriever = vs.as_retriever(search_kwargs={"k": k})
    llm = ChatAnthropic(
        model=settings.claude_model,
        api_key=settings.anthropic_api_key,
        temperature=0.2,
        max_tokens=1000,
    )

    chain = (
        {
            "context": retriever | _format_docs,
            "question": RunnablePassthrough(),
        }
        | prompt
        | llm
        | StrOutputParser()
    )
    return chain, retriever


def answer_question(question: str, k: int = 5) -> dict:
    chain, retriever = get_rag_chain(k=k)
    answer = chain.invoke(question)
    sources = retriever.invoke(question)
    return {
        "answer": answer,
        "sources": [
            {
                "title": d.metadata.get("title"),
                "source_path": d.metadata.get("source_path"),
                "chunk_index": d.metadata.get("chunk_index"),
            }
            for d in sources
        ],
    }
