
import imaplib
import os
import re
import uuid

from pathlib import Path, PurePosixPath
from email import policy
from email.parser import BytesParser
from email.header import decode_header, make_header
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")

EMAIL_FOLDER = os.getenv("EMAIL_FOLDER", "[Gmail]/All Mail")
ATTACHMENT_DIR = Path(os.getenv("ATTACHMENT_DIR", "attachments")).expanduser()
if not ATTACHMENT_DIR.is_absolute():
    ATTACHMENT_DIR = BASE_DIR / ATTACHMENT_DIR

IMAP_SERVER = "imap.gmail.com"
IMAP_PORT = 993


# --------------------------------------------------
# 1. Connect to Gmail
# --------------------------------------------------

def connect_to_gmail():

    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
        raise ValueError("Gmail credentials missing in .env")

    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        mail.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
        return mail

    except imaplib.IMAP4.error as e:
        raise ConnectionError(f"Gmail login failed: {e}")


# --------------------------------------------------
# 2. Decode email headers
# --------------------------------------------------

def decode_email_header(value):

    if not value:
        return ""

    return str(make_header(decode_header(value)))



# --------------------------------------------------
# 3. Find email using RFC Message-ID
# --------------------------------------------------

def find_email_uid(mail, message_id):

    message_id = message_id.strip()

    if not message_id.startswith("<") or not message_id.endswith(">"):
        raise ValueError("Invalid RFC Message-ID format")

    # Search for exact Message-ID header
    # Quote the header value as an IMAP search string.
    quoted_message_id = '"' + message_id.replace("\\", "\\\\").replace('"', '\\"') + '"'

    status, data = mail.uid(
        "search",
        None,
        "HEADER",
        "Message-ID",
        quoted_message_id
    )

    if status != "OK":
        raise RuntimeError("Unable to search for Message-ID")

    uids = data[0].split()

    if not uids:
        raise LookupError(
            f"No email found for Message-ID: {message_id}"
        )

    if len(uids) > 1:
        raise RuntimeError(
            "Multiple emails matched the Message-ID"
        )

    return uids[0]




# --------------------------------------------------
# 5. Extract email body
# --------------------------------------------------

def extract_email_body(msg):

    plain_text = None
    html_text = None

    for part in msg.walk():

        if part.get_content_disposition() == "attachment":
            continue

        content_type = part.get_content_type()

        if content_type not in ["text/plain", "text/html"]:
            continue

        try:
            content = part.get_content()
        except Exception:
            continue

        if content_type == "text/plain" and plain_text is None:
            plain_text = content

        elif content_type == "text/html" and html_text is None:
            html_text = content

    return plain_text or html_text or ""


# --------------------------------------------------
# 6. Download attachments
# --------------------------------------------------

def download_attachments(msg, email_uid):

    ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)

    saved_files = []

    for part in msg.walk():

        if part.get_content_disposition() != "attachment":
            continue

        filename = part.get_filename()

        if not filename:
            continue

        filename = decode_email_header(filename)

        filename = PurePosixPath(
            filename.replace("\\", "/")
        ).name

        payload = part.get_payload(decode=True)

        if not filename or payload is None:
            continue

        unique_name = (
            f"{email_uid}_{uuid.uuid4().hex[:8]}_{filename}"
        )

        file_path = ATTACHMENT_DIR / unique_name

        with open(file_path, "wb") as f:
            f.write(payload)

        saved_files.append(str(file_path.resolve()))

    return saved_files


# --------------------------------------------------
# 7. Validate extracted email
# --------------------------------------------------

def validate_email(email_data):

    if not email_data["sender"]:
        raise ValueError("Email sender is missing")

    if not email_data["subject"]:
        raise ValueError("Email subject is missing")

    if not email_data["body"].strip():
        raise ValueError("Email body is empty")

    for file_path in email_data["attachments"]:

        if not Path(file_path).is_file():
            raise FileNotFoundError(
                f"Attachment missing: {file_path}"
            )

    return True


# --------------------------------------------------
# 8. Fetch specific email
# --------------------------------------------------


def fetch_email_by_message_id(message_id):

    mail = connect_to_gmail()

    try:

        status, _ = mail.select('"[Gmail]/All Mail"', readonly=True)

        if status != "OK":
            raise RuntimeError("Unable to open mailbox")

        email_uid = find_email_uid(mail, message_id)

        status, data = mail.uid(
            "fetch", email_uid, "(BODY.PEEK[])"
        )

        if status != "OK":
            raise RuntimeError("Email retrieval failed")

        raw_email = next(
            item[1] for item in data
            if isinstance(item, tuple)
        )

        msg = BytesParser(
            policy=policy.default
        ).parsebytes(raw_email)

        # Verify exact Message-ID
        retrieved_id = str(msg["Message-ID"] or "").strip()

        if retrieved_id != message_id.strip():
            raise ValueError("Message-ID verification failed")

        email_data = {
            "message_id": retrieved_id,
            "email_uid": email_uid.decode(),
            "sender": decode_email_header(msg["From"]),
            "subject": decode_email_header(msg["Subject"]),
            "date": str(msg["Date"] or ""),
            "body": extract_email_body(msg),
            "attachments": download_attachments(
                msg, email_uid.decode()
            )
        }

        validate_email(email_data)

        print("Email successfully fetched and validated.")

        return email_data

    finally:
        try:
            mail.logout()
        except Exception:
            pass
