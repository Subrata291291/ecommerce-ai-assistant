
import httpx

from fastapi import APIRouter, HTTPException, Query

from app.services.woocommerce import (
    fetch_products_page,
    fetch_all_products,
)

router = APIRouter(
    prefix="/api",
    tags=["Products"],
)


@router.get("/products")
def get_products(
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=5, ge=1, le=100),
):
    try:
        with httpx.Client(timeout=30.0) as client:
            result = fetch_products_page(
                client=client,
                page=page,
                per_page=per_page,
            )

        return {
            "success": True,
            **result,
        }

    except httpx.HTTPStatusError as error:
        status_code = error.response.status_code

        raise HTTPException(
            status_code=502,
            detail=f"WooCommerce returned HTTP {status_code}.",
        ) from error

    except httpx.RequestError as error:
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to WooCommerce.",
        ) from error

    except RuntimeError as error:
        raise HTTPException(
            status_code=500,
            detail=str(error),
        ) from error


@router.get("/products/sync")
def sync_all_products():
    try:
        result = fetch_all_products(per_page=100)

        return {
            "success": True,
            "message": "Full product fetch completed.",
            "total_products_in_store": result["total"],
            "total_pages": result["total_pages"],
            "fetched_count": result["fetched_count"],
            "products": result["products"],
            "persisted": False,
        }

    except httpx.HTTPStatusError as error:
        status_code = error.response.status_code

        raise HTTPException(
            status_code=502,
            detail=f"WooCommerce returned HTTP {status_code}.",
        ) from error

    except httpx.RequestError as error:
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to WooCommerce.",
        ) from error

    except RuntimeError as error:
        raise HTTPException(
            status_code=500,
            detail=str(error),
        ) from error
