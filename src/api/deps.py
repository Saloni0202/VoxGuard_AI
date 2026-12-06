from fastapi import HTTPException


def page_params(page: int = 1, page_size: int = 25):
    if page < 1 or not (1 <= page_size <= 200):
        raise HTTPException(422, "page >= 1 and 1 <= page_size <= 200")
    return page, page_size
