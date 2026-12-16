"""Small SQLite upgrades for existing FitZone installations."""
import re


def allow_members_without_mobile(engine):
    if engine.dialect.name != "sqlite":
        return
    connection = engine.raw_connection()
    cursor = connection.cursor()

    def requires_mobile():
        return any(row[1] == "mobile" and row[3] for row in cursor.execute("PRAGMA table_info(users)"))

    try:
        if not requires_mobile():
            return
        version = cursor.execute("SELECT sqlite_version()").fetchone()[0]
        can_alter = tuple(map(int, version.split("."))) >= (3, 53, 0)
        if not can_alter:
            cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.execute("BEGIN IMMEDIATE")
        if requires_mobile():
            if can_alter:
                cursor.execute("ALTER TABLE users ALTER COLUMN mobile DROP NOT NULL")
            else:
                recreate_users_with_optional_mobile(cursor)
            if requires_mobile() or cursor.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("FitZone could not update the member schema safely.")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
        connection.close()


def recreate_users_with_optional_mobile(cursor):
    old_sql, = cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    new_sql, table_replaced = re.subn(r'^CREATE TABLE (?:users|"users")(?=\s*\()',
                                      'CREATE TABLE fitzone_users_upgrade', old_sql, flags=re.I)
    new_sql, mobile_replaced = re.subn(r'(?m)^(\s*"?(?:mobile)"?\s+TEXT)\s+NOT\s+NULL(?=\s*,)',
                                       r'\1', new_sql, flags=re.I)
    if table_replaced != 1 or mobile_replaced != 1:
        raise RuntimeError("Unexpected users table definition. The database was not updated.")
    objects = cursor.execute("SELECT sql FROM sqlite_master WHERE tbl_name='users' "
                             "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
    cursor.execute(new_sql)
    columns = ", ".join('"' + row[1].replace('"', '""') + '"' for row in cursor.execute("PRAGMA table_info(users)"))
    cursor.execute(f"INSERT INTO fitzone_users_upgrade ({columns}) SELECT {columns} FROM users")
    cursor.execute("DROP TABLE users")
    cursor.execute("ALTER TABLE fitzone_users_upgrade RENAME TO users")
    for sql, in objects:
        cursor.execute(sql)
