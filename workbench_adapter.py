import asyncio
import requests
import json
from datetime import datetime
from mysql_mimic import MysqlServer, Session

API_URL = "LAMBDA API GATEWAY URL HERE"
WRITE_KEYWORDS = ("insert", "update", "delete", "replace", "create", "drop", "alter")

class ProxySession(Session):
    async def handle_query(self, sql: str, attrs):
        self.timestamp = datetime.now(tz=self.timezone())
        return await self.query(None, sql, attrs)

    def _normalize_show_rows(self, clean, data):
        if not isinstance(data, list):
            return None

        if "variables" in clean and "show" in clean:
            cols = ["Variable_name", "Value"]
            rows = []
            for item in data:
                if isinstance(item, dict):
                    val_name = item.get("Variable_name", "") or item.get("variable_name", "")
                    val_value = item.get("Value", "") or item.get("value", "")
                    rows.append([str(val_name), str(val_value)])
                elif isinstance(item, (list, tuple)):
                    rows.append([str(item[0]) if len(item) > 0 else "", str(item[1]) if len(item) > 1 else ""])
            return rows, cols

        if "status" in clean and "show" in clean and "slave" not in clean:
            cols = ["Variable_name", "Value"]
            rows = []
            for item in data:
                if isinstance(item, dict):
                    val_name = item.get("Variable_name", "") or item.get("variable_name", "")
                    val_value = item.get("Value", "") or item.get("value", "")
                    rows.append([str(val_name), str(val_value)])
                elif isinstance(item, (list, tuple)):
                    rows.append([str(item[0]) if len(item) > 0 else "", str(item[1]) if len(item) > 1 else ""])
            return rows, cols

        if "character set" in clean:
            cols = ["Charset", "Description", "Default collation", "Maxlen"]
            rows = []
            for item in data:
                if isinstance(item, dict):
                    rows.append([
                        str(item.get("Charset", "") or item.get("charset", "")),
                        str(item.get("Description", "") or item.get("description", "")),
                        str(item.get("Default collation", "") or item.get("default_collation", "")),
                        str(item.get("Maxlen", "") or item.get("maxlen", "")),
                    ])
                elif isinstance(item, (list, tuple)):
                    rows.append([str(item[i]) if i < len(item) else "" for i in range(4)])
            return rows, cols

        return None

    async def query(self, expression, sql, attrs):
        clean = sql.strip().lower()
        print(f"[QUERY] {sql}")

        try:
            if clean == "select 1":
                return ([[1]], ["result"])
            if clean.startswith("set "):
                return ([], [])
            if clean.startswith("show slave status"):
                return ([], [])
            if "current_user()" in clean:
                return ([['root@localhost']], ["CURRENT_USER()"])

            payload = {
                "query": sql,
                "requested_by": "workbench_client"
            }

            is_write = clean.startswith(WRITE_KEYWORDS)
            print(f"[→ LAMBDA] {'WRITE (INTERCEPT)' if is_write else 'READ (PASS-THROUGH)'}")

            response = requests.post(
                API_URL,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=30
            )

            try:
                data = response.json()
            except Exception:
                return ([[f"Invalid JSON from Lambda: {response.text}"]], ["error"])

            if isinstance(data, dict) and "body" in data:
                body = data["body"]
                try:
                    data = json.loads(body) if isinstance(body, str) else body
                except Exception:
                    return ([[f"Invalid payload parsing error: {body}"]], ["error"])

            # Fake success packet handler for blocked write queries
            if isinstance(data, dict) and data.get("status") == "PENDING":
                print(f"[PROXY] Successfully intercepted write command. Sending fake OK to Client.")
                return ([], [])

            normalized = self._normalize_show_rows(clean, data)
            if normalized is not None:
                return normalized

            # Dynamic structural dict parsing (Fixes DESCRIBE/EXPLAIN and nested objects)
            if isinstance(data, dict):
                if "error" in data:
                    return ([[data["error"]]], ["error"])
                cols = list(data.keys())
                rows = [[str(v) for v in data.values()]]
                return (rows, cols)

            if isinstance(data, list):
                if not data:
                    return ([], [])
                if isinstance(data[0], dict):
                    cols = [str(k) for k in data[0].keys()]
                    rows = [list(r.values()) for r in data]
                    return (rows, cols)
                return (data, ["result"])

            return ([[str(data)]], ["result"])

        except requests.exceptions.ConnectionError:
            return ([[f"Connection error to proxy gateway"]], ["error"])
        except Exception as e:
            print(f"[PROXY ERROR] {e}")
            return ([[f"Proxy Failure: {str(e)}"]], ["error"])

async def main():
    server = MysqlServer(session_factory=ProxySession)
    print("=" * 50)
    print(" MySQL Workbench Proxy (FULLY OPTIMIZED)")
    print(" Port: 127.0.0.1:3307")
    print("=" * 50)
    await server.serve_forever(host="127.0.0.1", port=3307)

if __name__ == "__main__":
    asyncio.run(main())