import secrets
from datetime import datetime, timedelta

from services.common import now_text

DURATION_UNITS = {
    "minute": 1,
    "hour": 60,
    "day": 24 * 60,
}
MAX_DURATION_MINUTES = 10 * 365 * 24 * 60
UNIT_LABELS = {
    "minute": "分钟",
    "hour": "小时",
    "day": "天",
}


def parse_duration(mode, value, unit):
    mode = (mode or "permanent").strip()
    if mode != "custom":
        return None, None
    raw_value = ("" if value is None else str(value)).strip()
    if raw_value == "":
        return None, "请填写自定义时长的数值"
    try:
        amount = int(raw_value)
    except (TypeError, ValueError):
        return None, "自定义时长必须是正整数"
    if amount <= 0:
        return None, "自定义时长必须大于 0"
    unit = (unit or "hour").strip()
    if unit not in DURATION_UNITS:
        return None, "自动退出时间单位无效"
    minutes = amount * DURATION_UNITS[unit]
    if minutes > MAX_DURATION_MINUTES:
        return None, "自动退出时间过长"
    return minutes, None


def _expiry_text(duration_minutes):
    if duration_minutes is None:
        return None
    expires = datetime.now() + timedelta(minutes=int(duration_minutes))
    return expires.strftime("%Y-%m-%d %H:%M:%S")


def describe_user_agent(user_agent):
    ua = (user_agent or "").lower()
    if "ipad" in ua or "tablet" in ua:
        device = "平板"
    elif "mobile" in ua or "iphone" in ua or "android" in ua:
        device = "手机"
    else:
        device = "电脑"
    if "iphone" in ua or "ipad" in ua or "ios" in ua:
        os_name = "iOS"
    elif "android" in ua:
        os_name = "Android"
    elif "windows" in ua:
        os_name = "Windows"
    elif "mac os" in ua or "macintosh" in ua:
        os_name = "macOS"
    elif "linux" in ua:
        os_name = "Linux"
    else:
        os_name = "未知系统"
    if "edg/" in ua or "edgios/" in ua or "edga/" in ua:
        browser = "Microsoft Edge"
    elif "firefox/" in ua or "fxios/" in ua:
        browser = "Firefox"
    elif "chrome/" in ua or "crios/" in ua:
        browser = "Chrome"
    elif "safari/" in ua:
        browser = "Safari"
    else:
        browser = "未知浏览器"
    return "%s · %s · %s" % (device, os_name, browser)


def create_session(conn, account_id, duration_minutes=None, ip="", user_agent=""):
    token = secrets.token_urlsafe(32)
    created_at = now_text()
    expires_at = _expiry_text(duration_minutes)
    label = describe_user_agent(user_agent)
    conn.execute(
        "INSERT INTO user_sessions "
        "(token, account_id, created_at, last_seen_at, expires_at, ip, user_agent, device_label) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            token,
            int(account_id),
            created_at,
            created_at,
            expires_at,
            (ip or "")[:80],
            (user_agent or "")[:500],
            label[:120],
        ),
    )
    conn.commit()
    return token


def validate_session(conn, token, account_id):
    if not token:
        return None
    row = conn.execute(
        "SELECT * FROM user_sessions WHERE token = ? AND account_id = ?",
        (token, int(account_id)),
    ).fetchone()
    if row is None:
        return None
    now = now_text()
    if row["expires_at"] and row["expires_at"] <= now:
        conn.execute("DELETE FROM user_sessions WHERE id = ?", (row["id"],))
        conn.commit()
        return None
    conn.execute(
        "UPDATE user_sessions SET last_seen_at = ? WHERE id = ?",
        (now, row["id"]),
    )
    conn.commit()
    return dict(row)


def list_sessions(conn, account_id):
    now = now_text()
    conn.execute(
        "DELETE FROM user_sessions WHERE account_id = ? "
        "AND expires_at IS NOT NULL AND expires_at <= ?",
        (int(account_id), now),
    )
    conn.commit()
    rows = conn.execute(
        "SELECT id, account_id, created_at, last_seen_at, expires_at, ip, device_label "
        "FROM user_sessions WHERE account_id = ? "
        "ORDER BY last_seen_at DESC, id DESC",
        (int(account_id),),
    ).fetchall()
    return [dict(row) for row in rows]


def get_session(conn, session_id, account_id):
    row = conn.execute(
        "SELECT * FROM user_sessions WHERE id = ? AND account_id = ?",
        (int(session_id), int(account_id)),
    ).fetchone()
    return dict(row) if row is not None else None


def revoke_session(conn, session_id, account_id):
    cursor = conn.execute(
        "DELETE FROM user_sessions WHERE id = ? AND account_id = ?",
        (int(session_id), int(account_id)),
    )
    conn.commit()
    return cursor.rowcount > 0


def revoke_token(conn, token, account_id):
    if not token:
        return False
    cursor = conn.execute(
        "DELETE FROM user_sessions WHERE token = ? AND account_id = ?",
        (token, int(account_id)),
    )
    conn.commit()
    return cursor.rowcount > 0


def revoke_all_for_account(conn, account_id):
    cursor = conn.execute(
        "DELETE FROM user_sessions WHERE account_id = ?",
        (int(account_id),),
    )
    conn.commit()
    return cursor.rowcount


def clear_all(conn):
    cursor = conn.execute("DELETE FROM user_sessions")
    conn.commit()
    return cursor.rowcount
