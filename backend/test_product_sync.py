from app.services.woocommerce import fetch_products_page
from app.services.database_sync import sync_product

import httpx

with httpx.Client(timeout=30.0) as client:
    result = fetch_products_page(
        client=client,
        page=1,
        per_page=2,
    )

for product in result["products"]:
    saved = sync_product(product)
    print("Saved:", saved)