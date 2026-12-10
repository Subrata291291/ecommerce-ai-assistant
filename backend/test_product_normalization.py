from app.services.woocommerce import fetch_products_page
import httpx

with httpx.Client(timeout=30.0) as client:
    result = fetch_products_page(
        client=client,
        page=1,
        per_page=2,
    )

for product in result["products"]:
    print("ID:", product["id"])
    print("Name:", product["name"])
    print("Type:", product["type"])
    print("Price:", product["price"])
    print("Status:", product["product_status"])
    print("Attributes:", len(product["attributes"]))
    print("Raw data available:", bool(product["raw_data"]))
    print("-" * 40)