
"""
Bulk Email Sender - Configured Version
Personalized inspector outreach using Gmail SMTP.

Configuration:
    .env                  Gmail credentials, state, attachments
    inspectors_<state>.csv Recipient list
"""

import smtplib
import csv
import os
import time

from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

# Load environment variables from .env in script directory
load_dotenv(BASE_DIR / ".env")

GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS", "").strip()
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "").strip()

STATE_NAME = os.getenv("STATE_NAME", "").strip()

ATTACHMENTS = [
    path.strip().strip('"').strip("'")
    for path in os.getenv("ATTACHMENTS", "").split(",")
    if path.strip()
]

# Default email template
DEFAULT_TEMPLATE = """
Dear Dr. {name},
I hope this email finds you well. My name is Anek Anjireddy, and I recently graduated from IIT Hyderabad with a Bachelor's Degree. I’m currently in Austin and would like an opportunity to work in your lab.

I am writing to express my interest in exploring a potential on site/ remote research collaboration with your group. I have a strong background in Machine Learning and have a personal interest in economics. I am very new to economics with no professional experience or college learning, everything I know is purely from online courses by institutes across the US. I’m putting my recently learned knowledge to test by analysing the effects of minimum wage across the US after the COVID 19 Pandemic.

I am eager to further develop my research experience and would be excited to contribute to ongoing or exploratory projects in your group. I am open to doing any data visualisation or data cleaning work as well and I’m not currently expecting any monetary compensation.

I would be grateful for the opportunity to discuss whether there might be a suitable way for me to contribute.

Thank you very much for your time and consideration.

Regards,
Anek Anjireddy
5087339022
"""


# ---------------------------------------------------------
# EMAIL SENDER CLASS
# ---------------------------------------------------------

class EmailSender:
    """Main class to handle email sending operations."""

    def __init__(self):
        self.server = None
        self.sender_email = None

    # -----------------------------------------------------
    # CONNECT TO GMAIL
    # -----------------------------------------------------

    def connect_to_gmail(self):
        """Connect to Gmail using credentials from .env."""

        try:
            print("\n🔄 Connecting to Gmail server...")

            if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
                raise ValueError(
                    "GMAIL_ADDRESS or GMAIL_APP_PASSWORD "
                    "is missing from .env"
                )

            smtp_server = "smtp.gmail.com"
            smtp_port = 587

            self.server = smtplib.SMTP(smtp_server, smtp_port)
            self.server.starttls()

            self.server.login(
                GMAIL_ADDRESS,
                GMAIL_APP_PASSWORD
            )

            self.sender_email = GMAIL_ADDRESS

            print("✅ Successfully connected to Gmail!")
            print(f"📧 Logged in as: {GMAIL_ADDRESS}\n")

            return True

        except smtplib.SMTPAuthenticationError:
            print("❌ Authentication failed!")
            print("💡 Check your Gmail address and App Password.")
            return False

        except Exception as e:
            print(f"❌ Connection error: {str(e)}")
            return False

    # -----------------------------------------------------
    # READ RECIPIENTS FROM STATE CSV
    # -----------------------------------------------------

    def read_emails_from_csv(self, csv_path):
        """Read inspector names and email addresses from CSV."""

        recipients = []

        try:
            with open(csv_path, "r", encoding="utf-8-sig") as file:

                reader = csv.DictReader(file)

                if not reader.fieldnames:
                    raise ValueError("CSV has no header row.")

                # Accept the column names used by the project's CSV exports.
                name_column = next(
                    (column for column in
                     ("Name", "Inspector name", "inspector_name")
                     if column in reader.fieldnames),
                    None
                )
                email_column = next(
                    (column for column in
                     ("Email", "Email ID", "Email_address")
                     if column in reader.fieldnames),
                    None
                )

                if not name_column or not email_column:
                    raise ValueError(
                        "CSV must contain a supported name/email column pair. "
                        "Supported names: Name, Inspector name, inspector_name; "
                        "supported emails: Email, Email ID, Email_address."
                    )

                for row in reader:

                    name = (row.get(name_column) or "").strip()
                    email = (row.get(email_column) or "").strip()

                    if name and email and "@" in email:
                        recipients.append({
                            "name": name,
                            "email": email
                        })

            print(
                f"Found {len(recipients)} valid recipients."
            )

            return recipients

        except Exception as e:
            print(f"❌ Error reading CSV: {str(e)}")
            return []

    # -----------------------------------------------------
    # VALIDATE ATTACHMENTS
    # -----------------------------------------------------

    def validate_attachments(self, attachment_paths):
        """Validate attachment files and their combined size."""

        if not attachment_paths:
            return []

        valid_attachments = []
        total_size = 0
        max_size = 25 * 1024 * 1024

        print("\n📎 Validating attachments...")

        for path in attachment_paths:

            # Resolve relative paths against script directory
            file_path = Path(path).expanduser()

            if not file_path.is_absolute():
                file_path = BASE_DIR / file_path

            if not file_path.exists():
                print(f"❌ File not found: {file_path}")
                return None

            if not file_path.is_file():
                print(f"❌ Not a file: {file_path}")
                return None

            file_size = file_path.stat().st_size
            total_size += file_size

            if file_size > max_size:
                size_mb = file_size / (1024 * 1024)
                print(
                    f"❌ File too large: "
                    f"{file_path} ({size_mb:.2f}MB)"
                )
                return None

            valid_attachments.append(str(file_path))

            print(
                f"   ✅ {file_path.name} "
                f"({file_size / 1024:.2f}KB)"
            )

        if total_size > max_size:
            total_mb = total_size / (1024 * 1024)
            print(
                f"\n❌ Total attachments too large: "
                f"{total_mb:.2f}MB"
            )
            return None

        print(
            f"\n✅ All attachments valid! "
            f"Total size: {total_size / (1024 * 1024):.2f}MB"
        )

        return valid_attachments

    # -----------------------------------------------------
    # CREATE EMAIL MESSAGE
    # -----------------------------------------------------

    def create_email_message(
        self,
        recipient,
        subject,
        body,
        sender_name=None,
        attachments=None
    ):
        """Create email message with attachments."""

        message = MIMEMultipart()

        message["Subject"] = subject

        message["From"] = (
            f"{sender_name} <{self.sender_email}>"
            if sender_name
            else self.sender_email
        )

        message["To"] = recipient

        # Add email body
        message.attach(
            MIMEText(body, "plain")
        )

        # Add attachments
        if attachments:

            for file_path in attachments:

                try:
                    filename = os.path.basename(file_path)

                    with open(file_path, "rb") as attachment_file:

                        part = MIMEBase(
                            "application",
                            "octet-stream"
                        )

                        part.set_payload(
                            attachment_file.read()
                        )

                    encoders.encode_base64(part)

                    part.add_header(
                        "Content-Disposition",
                        "attachment",
                        filename=filename
                    )

                    message.attach(part)

                except Exception as e:
                    print(
                        f"⚠️ Warning: Could not attach "
                        f"{file_path}: {str(e)}"
                    )
                    raise

        return message

    # -----------------------------------------------------
    # SEND BULK EMAILS
    # -----------------------------------------------------

    def send_bulk_emails(
        self,
        emails,
        subject,
        body,
        sender_name=None,
        attachments=None,
        delay=2
    ):
        """Send personalized emails to multiple inspectors."""

        if not self.server:
            print("❌ Not connected to server.")
            return

        total_emails = len(emails)

        sent_count = 0
        failed_count = 0
        failed_emails = []

        if attachments:
            print(
                f"\n📎 Attachments to include: "
                f"{len(attachments)} file(s)"
            )

            for att in attachments:
                print(f"   - {os.path.basename(att)}")

        print(
            f"\n📨 Starting to send "
            f"{total_emails} emails...\n"
        )

        print("=" * 60)

        for index, recipient in enumerate(emails, 1):

            try:
                name = recipient["name"]
                email = recipient["email"]

                # Personalize default email template
                personalized_body = body.format(
                    name=name
                )

                message = self.create_email_message(
                    email,
                    subject,
                    personalized_body,
                    sender_name,
                    attachments
                )

                self.server.send_message(message)

                sent_count += 1

                print(
                    f"✅ Sent to {name} <{email}>"
                )

                if index < total_emails:
                    time.sleep(delay)

            except Exception as e:

                failed_count += 1
                failed_emails.append(
                    recipient["email"]
                )

                print(
                    f"❌ Failed: "
                    f"{recipient['email']}: {str(e)}"
                )

        # Summary
        print("\n" + "=" * 60)

        print("\n📊 SUMMARY")

        print(
            f"✅ Successfully sent: "
            f"{sent_count}/{total_emails}"
        )

        print(
            f"❌ Failed: "
            f"{failed_count}/{total_emails}"
        )

        if attachments:
            print(
                f"📎 Attachments included: "
                f"{len(attachments)} file(s)"
            )

        if failed_emails:

            print("\n⚠️ Failed email addresses:")

            for email in failed_emails:
                print(f"   - {email}")

    # -----------------------------------------------------
    # DISCONNECT
    # -----------------------------------------------------

    def disconnect(self):
        """Close Gmail SMTP connection."""

        if self.server:

            try:
                self.server.quit()
                print("\n✅ Disconnected from server.")

            except Exception as e:
                print(
                    f"⚠️ Disconnect error: {str(e)}"
                )

            finally:
                self.server = None


# ---------------------------------------------------------
# PRINT BANNER
# ---------------------------------------------------------

def print_banner():

    banner = """
    ╔═══════════════════════════════════════════════════════════╗
    ║                                                           ║
    ║           📧 BULK EMAIL SENDER - SIMPLE & SECURE 📧       ║
    ║                                                           ║
    ║          Your Personal Email Automation Tool v2.0         ║
    ║                  📎 Now with Attachments! 📎              ║
    ║                                                           ║
    ╚═══════════════════════════════════════════════════════════╝
    """

    print(banner)


# ---------------------------------------------------------
# MAIN FUNCTION
# ---------------------------------------------------------

def main():

    print_banner()

    sender = EmailSender()

    try:

        # STEP 1: CONNECT TO GMAIL

        print("\n📝 STEP 1: CONNECT TO GMAIL")
        print("-" * 60)

        if not sender.connect_to_gmail():
            print("\n⚠️ Connection failed. Exiting.")
            return

        # STEP 2: LOAD STATE CSV

        print("\n📝 STEP 2: LOAD INSPECTOR EMAIL LIST")
        print("-" * 60)

        if not STATE_NAME:
            raise ValueError(
                "STATE_NAME is missing from .env"
            )

        csv_filename = f"inspectors_{STATE_NAME}.csv"
        candidate_paths = [
            BASE_DIR / "data" / csv_filename,
            BASE_DIR / csv_filename,
        ]
        csv_path = next(
            (path for path in candidate_paths if path.is_file()),
            candidate_paths[0]
        )

        print(f"📂 State selected: {STATE_NAME}")
        print(f"📄 CSV file: {csv_filename}")

        if not csv_path.exists():
            raise FileNotFoundError(
                f"Inspector CSV not found: {csv_path}"
            )

        emails = sender.read_emails_from_csv(
            csv_path
        )

        if not emails:
            print(
                "\n⚠️ No valid emails found. "
                "Please check your CSV file."
            )
            return

        # Preview recipients

        print("\n📋 Preview of email list:")

        for i, recipient in enumerate(
            emails[:5], 1
        ):
            print(
                f"{i}. {recipient['name']} - "
                f"{recipient['email']}"
            )

        if len(emails) > 5:
            print(
                f"   ... and {len(emails) - 5} more"
            )

        proceed = input(
            f"\n✅ Proceed to send emails to "
            f"{len(emails)} recipients? (yes/no): "
        ).strip().lower()

        if proceed not in ["yes", "y"]:
            print("\n❌ Operation cancelled.")
            return

        # STEP 3: COMPOSE EMAIL

        print("\n📝 STEP 3: COMPOSE EMAIL")
        print("-" * 60)

        sender_name = input(
            "Enter your name "
            "(optional, press Enter to skip): "
        ).strip()

        subject = input(
            "Enter email subject: "
        ).strip()

        body = DEFAULT_TEMPLATE

        # STEP 4: LOAD ATTACHMENTS

        print("\n📝 STEP 4: LOAD ATTACHMENTS")
        print("-" * 60)

        attachment_paths = ATTACHMENTS

        validated_attachments = sender.validate_attachments(
            attachment_paths
        )

        if validated_attachments is None:

            print(
                "\n❌ Attachment validation failed. "
                "Please check your .env file and files."
            )

            retry = input(
                "Continue without attachments? (yes/no): "
            ).strip().lower()

            if retry not in ["yes", "y"]:
                print("\n❌ Operation cancelled.")
                return

            validated_attachments = []

        elif not validated_attachments:
            print(
                "📧 No attachments - "
                "sending text-only emails."
            )

        # STEP 5: SENDING EMAILS

        print("\n📝 STEP 5: SENDING EMAILS")
        print("-" * 60)

        print(
            "\n💡 Recommended delay: "
            "2-3 seconds between emails."
        )

        delay_input = input(
            "Enter delay in seconds "
            "(press Enter for 2): "
        ).strip()

        delay = (
            int(delay_input)
            if delay_input.isdigit()
            else 2
        )

        # Final confirmation

        print("\n📊 READY TO SEND:")

        print(
            f"   👤 From: "
            f"{sender_name or GMAIL_ADDRESS}"
        )

        print(f"   📍 State: {STATE_NAME}")

        print(
            f"   📧 To: {len(emails)} recipients"
        )

        print(f"   📝 Subject: {subject}")

        if validated_attachments:

            print(
                f"   📎 Attachments: "
                f"{len(validated_attachments)} file(s)"
            )

            for att in validated_attachments:
                print(
                    f"      - {os.path.basename(att)}"
                )

        else:
            print("   📎 Attachments: None")

        print(
            f"   ⏱️ Delay: {delay} seconds "
            f"between emails"
        )

        final_confirm = input(
            "\n🚀 Start sending? (yes/no): "
        ).strip().lower()

        if final_confirm not in ["yes", "y"]:
            print("\n❌ Operation cancelled.")
            return

        # Send emails

        sender.send_bulk_emails(
            emails,
            subject,
            body,
            sender_name,
            validated_attachments,
            delay
        )

        print("\n🎉 Process completed!")

        print(
            f"📅 Finished at: "
            f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        print(
            "\n💡 Tip: Check your Gmail 'Sent' "
            "folder to verify emails were sent."
        )

    finally:
        sender.disconnect()


# ---------------------------------------------------------
# EXECUTION
# ---------------------------------------------------------

if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:
        print("\n\n⚠️ Process interrupted by user.")

    except Exception as e:
        print(
            f"\n❌ Unexpected error: {str(e)}"
        )

    finally:
        print(
            "\n👋 Thank you for using Bulk Email Sender!"
        )
