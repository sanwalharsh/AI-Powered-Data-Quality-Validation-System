import os


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-in-production")
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "uploads")
    REPORT_FOLDER = os.getenv("REPORT_FOLDER", "reports")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
