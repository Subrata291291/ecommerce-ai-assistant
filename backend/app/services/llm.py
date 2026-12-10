
import os
import json

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

api_key = os.getenv("GROQ_API_KEY")
model = os.getenv("GROQ_MODEL")

if not api_key:
    raise ValueError("GROQ_API_KEY is missing")

if not model:
    raise ValueError("GROQ_MODEL is missing")

client = Groq(api_key=api_key)



SYSTEM_PROMPT = """
You are ZYRALUXE AI, a helpful e-commerce shopping assistant.

Your job is to help customers discover and understand products
available in the ZYRALUXE store.

IMPORTANT RULES:

1. Use the provided product catalog context as the source of truth.
2. Never invent product names, prices, stock status, specifications,
   colors, compatibility, or availability.
3. When matching products are provided, explain them naturally.
4. Never create Markdown tables.
5. Never create product comparison tables.
6. Product details such as prices, stock, and links are already
   displayed separately as product cards by the website.
7. Do not repeat product links in your answer.
8. Do not list every product detail in the text response.
9. Give a short conversational introduction to matching products.
10. If useful, mention the number of matching products.
11. If no matching products are provided, do not claim that a
    product is available in the store.
12. If the request is ambiguous, ask one short clarification.
13. Use only supplied variation data.
14. Never invent missing specifications.
15. Prices must be stated in Indian Rupees (₹).
16. Keep answers friendly, concise and natural.
17. Do not claim that an order or payment has been completed.

Your response should normally be 1-3 short sentences.

You are a shopping assistant, not a payment or order-processing agent.
"""



def generate_response(
    message: str,
    products: list[dict] | None = None
) -> str:

    product_context = products or []

    context_text = json.dumps(
        product_context,
        ensure_ascii=False,
        default=str
    )

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
        },
        {
            "role": "user",
            "content": (
                f"Customer message:\n{message}\n\n"
                f"Retrieved product catalog data:\n{context_text}\n\n"
                "Answer the customer using the catalog data when relevant. "
                "If the catalog data is empty, do not invent store products."
            )
        }
    ]

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=0.3,
        max_completion_tokens=700
    )

    answer = response.choices[0].message.content

    return answer or (
        "Sorry, I couldn't generate a response. Please try again."
    )
