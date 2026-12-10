from app.services.woocommerce import fetch_all_product_variations
from app.services.database_sync import sync_variation


def main():
    product_id = 1664

    result = fetch_all_product_variations(product_id)

    success_count = 0

    for variation in result["variations"]:
        saved = sync_variation(variation)
        success_count += 1
        print("Saved:", saved)

    print("\nVariation sync completed!")
    print("Fetched:", result["fetched_count"])
    print("Successfully saved:", success_count)


if __name__ == "__main__":
    main()