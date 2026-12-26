from flask import has_request_context, request

PAGE_SIZE_MIN = 1
PAGE_SIZE_MAX = 100
DEFAULT_PAGE_SIZE = 10


def normalize_page_size(value, default=DEFAULT_PAGE_SIZE):
    fallback = default
    try:
        fallback = int(fallback)
    except (TypeError, ValueError):
        fallback = DEFAULT_PAGE_SIZE
    if fallback < PAGE_SIZE_MIN or fallback > PAGE_SIZE_MAX:
        fallback = DEFAULT_PAGE_SIZE
    try:
        size = int(value)
    except (TypeError, ValueError):
        return fallback
    if size < PAGE_SIZE_MIN or size > PAGE_SIZE_MAX:
        return fallback
    return size


def request_page_size(args=None, default=DEFAULT_PAGE_SIZE):
    fallback = normalize_page_size(default)
    if not has_request_context():
        return fallback
    cookie_value = request.cookies.get("classmate_page_size")
    if cookie_value is not None:
        fallback = normalize_page_size(cookie_value, fallback)
    if args is not None and args.get("page_size") is not None:
        return normalize_page_size(args.get("page_size"), fallback)
    return fallback


def parse_page(value):
    try:
        page = int(value)
    except (TypeError, ValueError):
        return 1
    return page if page >= 1 else 1


def parse_page_args(args, default_size=DEFAULT_PAGE_SIZE):
    page = parse_page(args.get("page", 1))
    page_size = request_page_size(args, default_size)
    return page, page_size


def page_meta(total, page, page_size):
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(max(1, page), pages)
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "offset": (page - 1) * page_size,
    }


def like_pattern(text):
    escaped = str(text).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "%" + escaped + "%"
