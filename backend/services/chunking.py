
from langchain_text_splitters import RecursiveCharacterTextSplitter


def create_chunks(pages):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=800,
        chunk_overlap=120
    )

    chunks = []

    for page in pages:
        texts = splitter.split_text(page["text"])

        for index, text in enumerate(texts):
            chunks.append({
                "document": page["document"],
                "page": page["page"],
                "chunk_id": index,
                "text": text
            })

    return chunks
