SETTING_DEFAULTS = {
    "class_name": "",
    "class_term": "",
    "class_school": "",
    "class_note": "",
}

CLASS_KEYS = ("class_name", "class_term", "class_school", "class_note")


def get_all_settings(conn):
    result = dict(SETTING_DEFAULTS)
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    for row in rows:
        if row["key"] in result:
            result[row["key"]] = row["value"]
    return result


def get_setting(conn, key, default=None):
    row = conn.execute(
        "SELECT value FROM settings WHERE key = ?", (key,)
    ).fetchone()
    if row is not None:
        return row["value"]
    if default is not None:
        return default
    return SETTING_DEFAULTS.get(key, "")


def set_settings(conn, values):
    for key, value in values.items():
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
    conn.commit()


def update_class_info(conn, form):
    class_name = (form.get("class_name") or "").strip()
    class_term = (form.get("class_term") or "").strip()
    class_school = (form.get("class_school") or "").strip()
    class_note = (form.get("class_note") or "").strip()
    if not class_name:
        return False, "班级名称不能为空"
    if len(class_name) > 100:
        return False, "班级名称不能超过 100 个字符"
    if len(class_term) > 100:
        return False, "学年学期不能超过 100 个字符"
    if len(class_school) > 200:
        return False, "学校不能超过 200 个字符"
    if len(class_note) > 200:
        return False, "备注不能超过 200 个字符"
    set_settings(
        conn,
        {
            "class_name": class_name,
            "class_term": class_term,
            "class_school": class_school,
            "class_note": class_note,
        },
    )
    return True, "班级信息已保存"
