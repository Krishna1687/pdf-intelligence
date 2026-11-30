
from services.rag_engine import ask_question


print("=" * 50)
print("       PDF INTELLIGENCE - AI CHATBOT")
print("=" * 50)

print("\nAsk questions about your indexed PDF.")
print("Type 'exit' to stop the application.")

while True:
    question = input("\nYou: ").strip()

    if question.lower() == "exit":
        print("PDF Intelligence stopped.")
        break

    if not question:
        continue

    print("\nSearching documents and generating answer...")

    try:
        result = ask_question(question)

        print("\nPDF Intelligence:")
        print(result["answer"])

        print("\nRetrieved sources:")

        for index, source in enumerate(
            result["sources"], start=1
        ):
            print(
                f"[Source {index}] "
                f"{source['document']} | "
                f"Page {source['page']}"
            )

    except Exception as error:
        print(f"\nError: {error}")

    print("\n" + "-" * 50)
