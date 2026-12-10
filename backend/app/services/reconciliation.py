
import logging

from app.services.woocommerce import (
    fetch_all_products,
    fetch_all_product_variations,
)

from app.services.database_sync import (
    sync_product,
    sync_variation,
    deactivate_product_variations,
    deactivate_stale_product_variations,
)

logger = logging.getLogger(__name__)


def reconcile_catalog() -> dict:
    """
    Reconcile WooCommerce products and variations with Supabase.

    Safety:
    - Fetch the complete product catalog before syncing.
    - Deactivate stale variations only after successful variation sync.
    - Never deactivate products merely because they are missing
      from the fetched catalog.
    """

    logger.info("Starting WooCommerce catalog reconciliation.")

    # 1. Fetch the complete WooCommerce product catalog.
    catalog = fetch_all_products(per_page=100)

    products = catalog.get("products", [])
    fetched_count = catalog.get("fetched_count", len(products))
    total = catalog.get("total")

    if not isinstance(products, list):
        raise RuntimeError("Invalid WooCommerce product catalog response.")

    if fetched_count != len(products):
        raise RuntimeError(
            "Product catalog appears incomplete. "
            "Reconciliation stopped before database updates."
        )

    if total is not None and fetched_count != total:
        raise RuntimeError(
            f"Incomplete catalog: fetched {fetched_count} "
            f"out of {total} products."
        )

    if not products:
        raise RuntimeError(
            "WooCommerce returned an empty catalog. "
            "Reconciliation stopped for safety."
        )

    logger.info("Fetched %s WooCommerce products.", len(products))

    # 2. Track reconciliation results.
    summary = {
        "success": True,
        "products_fetched": len(products),
        "products_synced": 0,
        "variations_synced": 0,
        "variations_deactivated": 0,
        "products_failed": 0,
        "errors": [],
    }

    # 3. Synchronize products one by one.
    for product in products:
        product_id = product.get("id")

        try:
            if not product_id:
                raise ValueError("WooCommerce product ID is missing.")

            product_result = sync_product(product)

            if not product_result.get("success"):
                raise RuntimeError(
                    f"Product sync failed: {product_id}"
                )

            summary["products_synced"] += 1

            # Unpublished products must not expose variations.
            if product.get("product_status") != "publish":
                result = deactivate_product_variations(product_id)

                summary["variations_deactivated"] += result.get(
                    "deactivated_variations", 0
                )
                continue

            # Simple products do not need variation records.
            if product.get("type") != "variable":
                result = deactivate_product_variations(product_id)

                summary["variations_deactivated"] += result.get(
                    "deactivated_variations", 0
                )
                continue

            # 4. Fetch all variations before changing existing ones.
            variation_result = fetch_all_product_variations(
                product_id=product_id,
                per_page=100,
            )

            variations = variation_result.get("variations", [])

            if not isinstance(variations, list):
                raise RuntimeError(
                    f"Invalid variation response for product {product_id}."
                )

            # 5. Synchronize all current variations.
            active_variation_ids = []

            for variation in variations:
                variation_sync_result = sync_variation(variation)

                if not variation_sync_result.get("success"):
                    raise RuntimeError(
                        f"Variation sync failed for product {product_id}."
                    )

                active_variation_ids.append(
                    variation["woo_variation_id"]
                )

                summary["variations_synced"] += 1

            # 6. Only after successful sync, deactivate stale variations.
            stale_result = deactivate_stale_product_variations(
                product_id=product_id,
                active_variation_ids=active_variation_ids,
            )

            summary["variations_deactivated"] += stale_result.get(
                "deactivated_variations", 0
            )

            logger.info(
                "Product %s reconciled successfully.",
                product_id,
            )

        except Exception as error:
            summary["products_failed"] += 1
            summary["errors"].append({
                "woo_product_id": product_id,
                "error": str(error),
            })

            logger.exception(
                "Reconciliation failed for product %s.",
                product_id,
            )

    # 7. Mark the entire reconciliation as failed if any product failed.
    if summary["products_failed"] > 0:
        summary["success"] = False

    logger.info("Catalog reconciliation completed: %s", summary)

    return summary


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    result = reconcile_catalog()

    print("\n=== CATALOG RECONCILIATION RESULT ===")
    print(result)

    if not result["success"]:
        raise SystemExit(1)

    print("\nCatalog reconciliation successful.")
