
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter


def create_policy_chunks(
    policies: list[dict[str, Any]],
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[dict[str, Any]]:

    if not policies:
        raise ValueError("Policies list cannot be empty.")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        length_function=len,
    )

    chunks = []

    for policy in policies:
        policy_id = policy["id"]
        policy_title = policy["title"]

        for section in policy["sections"]:
            section_id = section["id"]
            section_title = section["title"]

            content_parts = [
                f"Policy: {policy_title}",
                f"Section: {section_title}",
            ]

            for paragraph in section.get("paragraphs", []):
                content_parts.append(paragraph)

            bullets = section.get("bullets", [])

            if bullets:
                content_parts.append(
                    "Details:\n" +
                    "\n".join(f"- {bullet}" for bullet in bullets)
                )

            notes = section.get("notes", [])

            if isinstance(notes, str):
                notes = [notes]

            for note in notes:
                content_parts.append(f"Note: {note}")

            section_text = "\n\n".join(content_parts)

            section_chunks = splitter.split_text(section_text)

            for chunk_index, chunk_text in enumerate(section_chunks):
                chunks.append({
                    "text": chunk_text,
                    "metadata": {
                        "policy_id": policy_id,
                        "policy_title": policy_title,
                        "section_id": section_id,
                        "section_title": section_title,
                        "chunk_index": chunk_index,
                        "source": "website_policy",
                    },
                })

    return chunks
