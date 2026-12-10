from app.services.woocommerce import fetch_all_products
from app.services.database_sync import sync_product


def main():
    print("Fetching products from WooCommerce...")

    result = fetch_all_products(per_page=100)

    products = result["products"]

    print(f"Products in WooCommerce: {result['total']}")
    print(f"Products fetched: {len(products)}")
    print("\nStarting Supabase sync...\n")

    success_count = 0
    failed_count = 0

    for index, product in enumerate(products, start=1):
        try:
            saved = sync_product(product)
            success_count += 1

            print(
                f"[{index}/{len(products)}] Saved: "
                f"{saved['woo_product_id']} - {saved['name']}"
            )

        except Exception as error:
            failed_count += 1
            print(
                f"[{index}/{len(products)}] FAILED: "
                f"Product ID {product.get('id')} - {error}"
            )

    print("\n========== SYNC SUMMARY ==========")
    print(f"Total fetched: {len(products)}")
    print(f"Successfully synced: {success_count}")
    print(f"Failed: {failed_count}")
    print("=================================")


if __name__ == "__main__":
    main()