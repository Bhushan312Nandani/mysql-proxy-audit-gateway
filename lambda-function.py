import json
import os
import re
import pymysql


# ─────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────
DB_ENDPOINT = os.environ["DB_ENDPOINT"]
DB_NAME = os.environ["DB_NAME"]
DB_USER = os.environ["PENDING_DB_USER"]
DB_PASS = os.environ["PENDING_DB_PASSWORD"]
# Ensure you add ADMIN_SECRET_KEY to your Lambda Environment Variables
ADMIN_SECRET = os.environ["ADMIN_SECRET_KEY"]

def get_admin_conn():
    return pymysql.connect(
        host=DB_ENDPOINT, user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
        database=DB_NAME, cursorclass=pymysql.cursors.DictCursor, autocommit=True
    )

# Helper to verify Admin Identity
def is_request_admin(event):
    # Check headers for the secret key
    headers = event.get("headers", {})
    # Handle different casing for headers
    sent_secret = headers.get("X-Admin-Secret") or headers.get("x-admin-secret")
    return sent_secret == ADMIN_SECRET

def truncate_table(table_name):
    allowed_tables = ["pendingrequests", "interns"]
    if table_name.lower() not in allowed_tables:
        return {"error": "Unauthorized table for cleanup"}
    
    conn = get_admin_conn() # Ensure this is your Admin/Root user
    try:
        with conn.cursor() as cursor:
            cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")
            cursor.execute(f"TRUNCATE TABLE `{table_name}`")
            cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")
            return {"status": f"Table {table_name} truncated successfully"}
    finally:
        conn.close()

def execute_as_admin(sql):
    conn = get_admin_conn() # Uses your Admin credentials
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql)
            return {"status": "Success", "affected_rows": cursor.rowcount}
    finally:
        conn.close()

def get_proxy_conn():
    return pymysql.connect(
        host=DB_ENDPOINT, user=DB_USER, password=DB_PASS,
        database=DB_NAME, cursorclass=pymysql.cursors.DictCursor, autocommit=True
    )

# ─────────────────────────────────────────────────────────────
# SECURITY & PARSING
# ─────────────────────────────────────────────────────────────
def sanitize_and_parse(raw_sql):
    # Strip comments to prevent bypasses
    clean = re.sub(r'/\*.*?\*/', '', raw_sql, flags=re.DOTALL)
    clean = re.sub(r'(--|#).*$', '', clean, flags=re.MULTILINE)
    clean = clean.strip()
    
    # Check for your custom Admin Shortcut
    if clean.upper().startswith("CLEAN "):
        target = clean.split(" ")[1]
        return clean, "CLEAN", target

    words = clean.lower().split()
    action = words[0].upper() if words else "UNKNOWN"
    
    target_table = "UNKNOWN"
    for i, word in enumerate(words):
        if word in ["from", "into", "update", "table"]:
            if i + 1 < len(words):
                target_table = words[i+1].strip("`();")
                break
    return clean, action, target_table

def log_pending(raw_sql, action, target_table, requested_by):
    conn = get_proxy_conn()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO PendingRequests (action_type, target_table, payload, status, requested_by, created_at)
                VALUES (%s, %s, %s, 'PENDING', %s, NOW())
            """, (action, target_table, json.dumps({"raw_sql": raw_sql}), requested_by))
    finally:
        conn.close()

# ─────────────────────────────────────────────────────────────
# MAIN HANDLER
# ─────────────────────────────────────────────────────────────
def lambda_handler(event, context):
    body = json.loads(event.get("body")) if isinstance(event.get("body"), str) else event
    raw_sql = body.get("query", "").strip()
    requested_by = body.get("requested_by", "unknown")
    
    is_admin = is_request_admin(event) # SECURE AUTH CHECK
    
    if not raw_sql:
        return {"statusCode": 400, "body": json.dumps({"error": "Empty query"})}
        
    clean_sql, action, target_table = sanitize_and_parse(raw_sql)
    
    # 1. READ Operations
    if action in ("SELECT", "SHOW", "DESCRIBE", "EXPLAIN"):
        conn = get_proxy_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(raw_sql)
                return {"statusCode": 200, "body": json.dumps(cursor.fetchall(), default=str)}
        finally:
            conn.close()
            
    elif action == "CLEAN":
        if not is_admin:
            return {"statusCode": 403, "body": json.dumps({"error": "Unauthorized."})}
        
        result = truncate_table(target_table)
        return {"statusCode": 200, "body": json.dumps(result)}

    # 2. WRITE/DDL Operations
    elif action in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE", "CREATE"):
        
        # BLOCK: Self-manipulation of the audit table for non-admins
        if "pendingrequests" in target_table.lower() and not is_admin:
            return {"statusCode": 403, "body": json.dumps({"error": "Audit table manipulation is forbidden."})}

        if is_admin and action == "INSERT":
            res = execute_as_admin(clean_sql)
            return {"statusCode": 200, "body": json.dumps(res)}
            
        if is_admin and action == "TRUNCATE":
            # Using your existing Admin Truncate logic...
            # (Note: You can now consolidate this into your truncate_table function)
            pass 

        # Normal User flow: Log it
        log_pending(clean_sql, action, target_table, requested_by)
        return {
            "statusCode": 202, 
            "body": json.dumps({"status": "PENDING", "message": "Query logged for admin approval."})
        }
        
    else:
        return {"statusCode": 403, "body": json.dumps({"error": "Command not permitted."})}