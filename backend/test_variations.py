from app.services.woocommerce import fetch_all_product_variations


def main():
    product_id = 1664

    print(f"Fetching variations for product ID: {product_id}")

    result = fetch_all_product_variations(product_id)

    print(f"\nTotal variations: {result['total']}")
    print(f"Fetched variations: {result['fetched_count']}")

    for variation in result["variations"]:
        print("\n-------------------------")
        print("Variation ID:", variation["woo_variation_id"])
        print("Parent ID:", variation["woo_product_id"])
        print("SKU:", variation["sku"])
        print("Price:", variation["price"])
        print("Stock:", variation["stock_status"])
        print("Attributes:", variation["attributes"])


if __name__ == "__main__":
    main()