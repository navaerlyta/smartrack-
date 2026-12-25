import os, pymysql
CFG = dict(host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
           user=os.getenv("DB_USER", "root"), password=os.getenv("DB_PASS", ""),
           charset="utf8mb4", init_command="SET time_zone='+07:00'",
           cursorclass=pymysql.cursors.DictCursor, autocommit=False)

def connect(db=None):
    if db is None:
        db = os.getenv("DB_NAME", "smart_rack")
    return pymysql.connect(database=db, **CFG) if db else pymysql.connect(**CFG)