import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://modbackport:modbackport-local@localhost/modbackport")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
PUBLIC_ORIGIN = os.getenv("PUBLIC_ORIGIN", "http://localhost:3000")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() == "true"
UPLOAD_LIMIT = min(int(os.getenv("UPLOAD_LIMIT", "33554432")), 32 * 1024 * 1024)
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "24"))
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "7"))
MODRINTH_BASE = os.getenv("MODRINTH_BASE", "https://api.modrinth.com/v2")
MODRINTH_USER_AGENT = os.getenv("MODRINTH_USER_AGENT", "ModBackport/0.1")

SOURCE_ANALYSIS_ENABLED = os.getenv("SOURCE_ANALYSIS_ENABLED", "false").lower() == "true"
SOURCE_COMPILE_ENABLED = SOURCE_ANALYSIS_ENABLED and os.getenv("SOURCE_COMPILE_ENABLED", "false").lower() == "true"
SOURCE_BUILD_ENABLED = SOURCE_ANALYSIS_ENABLED and os.getenv("SOURCE_BUILD_ENABLED", "false").lower() == "true"
SOURCE_RECOVERY_ENABLED = os.getenv("SOURCE_RECOVERY_ENABLED", "false").lower() == "true"
