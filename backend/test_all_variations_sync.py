from app.services.woocommerce import (
    fetch_all_products,
    fetch_all_product_variations,
)
from app.services.database_sync import sync_variation


def main():
    print("Fetching WooCommerce products...")

    product_result = fetch_all_products(per_page=100)
    products = product_result["products"]

    variable_products = [
        product for product in products
        if product.get("type") == "variable"
    ]

    print(f"Total products: {len(products)}")
    print(f"Variable products: {len(variable_products)}")

    total_fetched = 0
    total_saved = 0
    total_failed = 0

    for product in variable_products:
        product_id = product["id"]
        product_name = product["name"]

        print(f"\nProcessing: {product_name} (ID: {product_id})")

        try:
            result = fetch_all_product_variations(product_id)

            total_fetched += result["fetched_count"]

            for variation in result["variations"]:
                try:
                    sync_variation(variation)
                    total_saved += 1

                    print(
                        f"  Saved variation: "
                        f"{variation['woo_variation_id']}"
                    )

                except Exception as error:
                    total_failed += 1
                    print(f"  Variation sync failed: {error}")

        except Exception as error:
            total_failed += 1
            print(f"  Product variation fetch failed: {error}")

    print("\n========== VARIATION SYNC SUMMARY ==========")
    print(f"Variable products: {len(variable_products)}")
    print(f"Variations fetched: {total_fetched}")
    print(f"Variations saved: {total_saved}")
    print(f"Failed: {total_failed}")
    print("============================================")


if __name__ == "__main__":
    main()