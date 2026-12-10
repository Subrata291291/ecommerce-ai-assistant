
from app.services.llm import generate_response

answer = generate_response(
    "Explain what a wireless charger is in 2 sentences."
)

print("\nAI Response:")
print(answer)
