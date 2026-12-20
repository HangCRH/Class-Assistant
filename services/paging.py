ALLOWED_PAGE_SIZES = (10, 20, 50)
DEFAULT_PAGE_SIZE = 10


def parse_page(value):
    try:
        page = int(value)
    except (TypeError, ValueError):
        return 1
    return page if page >= 1 else 1


def parse_page_args(args, default_size=DEFAULT_PAGE_SIZE):
    if default_size not in ALLOWED_PAGE_SIZES:
        default_size = DEFAULT_PAGE_SIZE
    page = parse_page(args.get("page", 1))
    try:
        page_size = int(args.get("page_size", default_size))
    except (TypeError, ValueError):
        page_size = default_size
    if page_size not in ALLOWED_PAGE_SIZES:
        page_size = default_size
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
